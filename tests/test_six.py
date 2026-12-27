"""The characters as SixNG shows them: getting it ready, picking the outfit, one light file, and what goes wrong."""
import json
import os
import sys
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kits_fixture as kf  # noqa: E402
from test_people import joined  # noqa: E402,F401
from test_server import page  # noqa: E402,F401

from junkyard import game, gltf, launchers, six  # noqa: E402

WORN = ["c679fde8", "0505c0fb", "614a8cef"]
FILES = {"c679fde8": kf.SHORTS, "0505c0fb": kf.TANK}


@pytest.fixture
def sixng(tmp_path):
    g = tmp_path / "game"
    g.mkdir()
    (g / "packs.rpf").write_bytes(b"x")
    s = six.Six(str(g), os.path.join(HERE, "fake_six.py"), str(tmp_path / "data"))
    s.prepare(lambda part, text: None)
    return s


def test_getting_ready(tmp_path):
    g = tmp_path / "game"
    g.mkdir()
    (g / "packs.rpf").write_bytes(b"x")
    s = six.Six(str(g), os.path.join(HERE, "fake_six.py"), str(tmp_path / "data"))
    assert not s.ready()
    with pytest.raises(six.SixError, match="hasn't read this game"):
        s.person("cs_vicki", WORN)
    said = []
    s.prepare(lambda part, text: said.append((part, text)))
    assert s.ready() and [p for p, _t in said] == sorted(p for p, _t in said) and any("%" in t for _p, t in said)


def test_the_outfit_that_is_worn(sixng):
    r = sixng.person("cs_vicki", WORN, FILES)
    by = {v["c"]: n for n, v in r["parts"].items() if v["c"] in WORN}
    assert by == {"0505c0fb": "tanktopcropped_fr1_004_slim_cc_undertshirt", "c679fde8": "shortsjeans_fr1_018_slim_lw_short_full"}  # the tank as a twin
    assert r["same"] and r["hair"] and r["parts"]["cs_vicki_head_fr1_cau_004_m_full"]["skin"] and not r["parts"]["necklacechain_fr1_007_full"]["skin"]
    assert r["tone"] and abs(int(r["tone"][1:3], 16) - 190) < 5
    other = sixng.person("cs_vicki", ["9bf9244d"], {})
    assert other["key"] != r["key"] and "jackettrack_fr1_001_regular_full" in other["parts"]
    strange = sixng.person("cs_vicki", ["12345678"], {})  # an outfit SixNG doesn't have: only the person is used
    assert not strange["same"]
    n = len(open(os.path.join(sixng.data, "asked.txt")).read().splitlines())
    assert sixng.person("cs_vicki", WORN, FILES)["key"] == r["key"] and len(open(os.path.join(sixng.data, "asked.txt")).read().splitlines()) == n  # kept


def test_one_light_file(sixng):
    r = sixng.person("cs_vicki", WORN, FILES)
    at = sixng.path(r["key"])
    assert os.path.getsize(at) < 3 << 20
    with open(at, "rb") as f:
        doc, _ = gltf._read_glb(f.read())
    text = json.dumps(doc)
    assert "uri" not in text and "targets" not in text and "_REGION" not in text and "texCoord" in text
    assert all(i["mimeType"] == "image/jpeg" for i in doc["images"]) and len(doc["images"]) == len(doc["textures"]) == 2 * len(doc["materials"])
    assert all(n["extras"]["part"] for n in doc["nodes"] if "mesh" in n) and doc["skins"][0]["joints"] == [0, 1]
    mesh = gltf.read(at)
    assert sum(len(p.faces) for p in mesh) > 1000 and all(p.skin for p in mesh)
    from PIL import Image
    import io
    assert max(Image.open(io.BytesIO(gltf.material_images(at)[0])).size) == 1024
    with open(sixng.path(r["key"], "-hair"), "rb") as f:
        hair, _ = gltf._read_glb(f.read())
    assert "COLOR_0" in hair["meshes"][0]["primitives"][0]["attributes"] and "images" not in hair


def test_what_goes_wrong(sixng, monkeypatch):
    with pytest.raises(six.SixError, match="no outfit of this character"):
        sixng.person("cs_nobody", WORN)
    with pytest.raises(six.SixError, match="isn't shown here"):  # a child's body
        sixng.person("cs_kid", [])
    assert six.named("npc_1154cd7a") == "0x1154cd7a" and sixng.person("npc_1154cd7a", WORN, FILES)["key"]
    monkeypatch.setenv("FAKE_SIX_OLD", "1")
    sixng._looks.clear()
    with pytest.raises(six.SixError, match="too old"):
        sixng.person("cs_vicki", WORN)


def test_a_change_of_mind(sixng, monkeypatch):
    monkeypatch.setenv("FAKE_SIX_SLOW", "0x1154cd7a")
    got = []

    def first():
        try:
            sixng.person("0x1154cd7a", WORN, FILES)
        except six.SixError as e:
            got.append(e)

    t = threading.Thread(target=first)
    t.start()
    time.sleep(2.5)
    t0 = time.time()
    assert sixng.person("cs_vicki", WORN, FILES)["key"]
    t.join(5)
    assert got and time.time() - t0 < 15  # the first one was stopped, not waited for


def test_through_the_app(joined):  # noqa: F811
    page = joined
    assert page.ok("/api/person/real", {"id": "lucia/vicki", "codes": WORN}) == {"none": True}
    code, r = page.ask("/api/settings", {"six": HERE})
    assert code == 400 and "sixng" in r["error"]
    page.app.project.settings["six"] = os.path.join(HERE, "fake_six.py")
    st = page.ok("/api/status?fresh")
    assert st["six"] and not st["six_ready"]
    page.ok("/api/job", {"do": "six"})
    j = page.wait()
    assert not j["error"], j
    assert page.ok("/api/status")["six_ready"]
    plain = page.ok("/api/person", {"id": "lucia/vicki"})
    r = page.ok("/api/person/real", {"id": "lucia/vicki", "codes": plain["outfits"][0], "files": plain["files"]})
    assert r["same"] and r["hair"]
    assert page.ok(f"/api/person.glb?key={r['key']}")[:4] == b"glTF" and page.ok(f"/api/person.glb?key={r['key']}&hair=1")[:4] == b"glTF"
    assert page.ask("/api/person.glb?key=../../x")[0] == 400
    lead = page.ok("/api/person/real", {"id": "look/10003", "codes": ["0505c0fb"], "files": {"0505c0fb": kf.TANK}})
    assert any(v["skin"] for v in lead["parts"].values())


def test_a_garment_by_its_hash(sixng, monkeypatch):
    from PIL import Image
    import io
    data = sixng.garment("0505c0fb")
    at = os.path.join(sixng.data, "one.glb")
    with open(at, "wb") as f:
        f.write(data)
    img = Image.open(io.BytesIO(gltf.material_images(at)[0])).convert("RGB")  # it lies outside the model's folder
    assert img.size == (1024, 1024) and abs(img.getpixel((500, 600))[0] - 240) < 12
    assert not os.path.exists(os.path.join(sixng.data, "taking"))
    for code in ("12345678", "00000bad"):
        with pytest.raises(six.NoPicture):
            sixng.garment(code)
    assert sixng.pictured() == {"have": [], "none": []}
    sixng.keep("0505c0fb", b"RIFF")
    sixng.keep("00000bad", None)
    assert sixng.pictured() == {"have": ["0505c0fb"], "none": ["00000bad"]}
    monkeypatch.setenv("FAKE_SIX_SLOW", "c679fde8")
    got = []

    def slow():
        try:
            sixng.garment("c679fde8")
        except six.SixError as e:
            got.append(e)

    t = threading.Thread(target=slow)
    t.start()
    time.sleep(2.5)
    assert sixng.person("cs_vicki", WORN, FILES)["key"]  # a character comes first
    t.join(10)
    assert isinstance(got[0], six.Interrupted)
    with open(os.path.join(sixng.game, "packs.rpf"), "wb") as f:
        f.write(b"a newer game")
    assert sixng.pictured()["have"] == []


def test_many_pictures_in_a_row(sixng, monkeypatch):
    lead, before = "player_story000_00", sixng.wanted
    seen = sixng.wearing(lead, "11112222")["key"]  # looked at: stays
    keys = [sixng.wearing(lead, f"0000000{i}", True)["key"] for i in range(4)]
    assert [os.path.isfile(sixng.path(k)) for k in (seen, *keys)] == [True, False, False, True, True] and sixng.wanted == before + 1
    # a character that the player picks comes first, and the picture is asked for again later
    monkeypatch.setenv("FAKE_SIX_SLOW", lead)
    got = []

    def slow():
        try:
            sixng.wearing(lead, "33334444", True)
        except six.SixError as e:
            got.append(e)

    t = threading.Thread(target=slow)
    t.start()
    time.sleep(2.5)
    assert sixng.person("cs_vicki", WORN, FILES)["key"]
    t.join(10)
    assert isinstance(got[0], six.Interrupted)


def test_two_garments_at_once(sixng, monkeypatch):
    monkeypatch.setenv("FAKE_SIX_WAIT", "1.5")
    got = {}

    def one(code):
        try:
            got[code] = sixng.garment(code)
        except six.SixError as e:
            got[code] = e

    codes = ("0505c0fb", "c679fde8", "12345678")
    many = [threading.Thread(target=one, args=(c,)) for c in codes]
    t = time.monotonic()
    for x in many:
        x.start()
    time.sleep(0.8)
    assert len(sixng.running) == 2  # the third waits
    for x in many:
        x.join(30)
    assert time.monotonic() - t < 5 and not sixng.running
    assert got["0505c0fb"][:4] == b"glTF" == got["c679fde8"][:4] and isinstance(got["12345678"], six.NoPicture)
    assert not [n for n in os.listdir(sixng.data) if n.startswith("taking")]


def test_a_garment_that_hangs(sixng, monkeypatch):
    monkeypatch.setenv("FAKE_SIX_SLOW", "c679fde8")
    monkeypatch.setattr(six, "HANGS", 1.5)
    t = time.monotonic()
    with pytest.raises(six.SixError) as e:
        sixng.garment("c679fde8")
    assert time.monotonic() - t < 10 and not isinstance(e.value, (six.NoPicture, six.Interrupted))
    assert sixng.garment("0505c0fb")[:4] == b"glTF"
    os.makedirs(os.path.join(sixng.data, "taking-left"))
    six.Six(sixng.game, sixng.exe, sixng.data)
    assert not os.path.exists(os.path.join(sixng.data, "taking-left"))


def test_pictures_wait_while_the_game_is_open(joined, monkeypatch):  # noqa: F811
    page = joined
    page.app.project.settings["six"] = os.path.join(HERE, "fake_six.py")
    page.ok("/api/job", {"do": "six"})
    assert not page.wait()["error"] and page.ok("/api/real")["lanes"] in (1, 2)
    monkeypatch.setattr(launchers, "running", lambda: os.path.join(page.app.folder, "larp-more-better", "bin", "larp.exe"))
    assert page.ok("/api/real/take", {"code": "0505c0fb", "aside": True}) == {"busy": True, "playing": True}
    assert page.ok("/api/real/take", {"code": "0505c0fb"}) == {"made": True}  # one that is looked at is made
    monkeypatch.setattr(launchers, "running", lambda: "")
    assert page.ok("/api/real/take", {"code": "c679fde8", "aside": True}) == {"made": True}
    assert page.ok("/api/real.glb?c=0505c0fb")[:4] == b"glTF" == page.ok("/api/real.glb?c=c679fde8")[:4]


def test_whether_the_game_is_open():
    assert all(launchers.is_game(x) for x in (r"D:\lmb\bin\larp.exe", r"D:\lmb\bin\larp-znver5.exe", "vodka.exe", "victory-nvidia.exe", "darner.exe", "shadder-v10-engine.exe"))
    assert not any(launchers.is_game(x) for x in (r"D:\lmb\larp-launcher.exe", "vodka-launcher.exe", "Shadder.exe", "explorer.exe", r"C:\larp.exe\notes.exe"))
    assert launchers.running() == "" and game.lanes() in (1, 2)


def test_real_pictures_through_the_app(joined):  # noqa: F811
    import base64
    import io

    from PIL import Image
    page = joined
    assert page.ok("/api/real") == {"ready": False, "lanes": 1, "have": [], "none": []}
    assert "none" in page.ok("/api/real/take", {"code": "0505c0fb"})
    page.app.project.settings["six"] = os.path.join(HERE, "fake_six.py")
    page.ok("/api/job", {"do": "six"})
    assert not page.wait()["error"]
    assert {k: v for k, v in page.ok("/api/real").items() if k != "lanes"} == {"ready": True, "have": [], "none": []}
    assert page.ok("/api/real/take", {"code": "0505c0fb"}) == {"made": True}
    assert page.ok("/api/real.glb?c=0505c0fb")[:4] == b"glTF" and page.ask("/api/real.glb?c=c679fde8")[0] == 404
    b = io.BytesIO()
    Image.new("RGBA", (384, 384), (240, 120, 170, 255)).save(b, "PNG")
    page.ok("/api/real/keep", {"code": "0505c0fb", "data": "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()})
    assert Image.open(io.BytesIO(page.ok("/api/real.webp?c=0505c0fb"))).format == "WEBP"
    assert "none" in page.ok("/api/real/take", {"code": "12345678"})
    assert {k: v for k, v in page.ok("/api/real").items() if k != "lanes"} == {"ready": True, "have": ["0505c0fb"], "none": ["12345678"]}
    for bad in ({"code": "../x"}, {"code": "0505c0fb", "data": "data:text/html;base64,AAAA"}, {"code": "0505c0fb", "data": "data:image/webp;base64,AAAA"}):
        assert page.ask("/api/real/keep", bad)[0] == 400
    assert page.ask("/api/real.webp?c=../../x")[0] == 400


def test_finding_it(tmp_path):
    (tmp_path / "SixNG-v0.53.2").mkdir()
    exe = tmp_path / "SixNG-v0.53.2" / "sixng.exe"
    exe.write_bytes(b"")
    (tmp_path / "SixNG-v0.53.2" / "sixng-gui.exe").write_bytes(b"")
    for given in (tmp_path, exe.parent, exe, exe.parent / "sixng-gui.exe"):
        assert six.find_six(str(given)) == str(exe)
    (tmp_path / "SixNG-v0.53.2" / "assets").mkdir()
    assert six.find_six(str(tmp_path / "SixNG-v0.53.2" / "assets")) == ""
