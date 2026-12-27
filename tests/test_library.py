"""The library: hair, makeup, tattoos and people with their pictures and places; taking changes back; the small things under them."""
import io
import json
import os
import re
import time

import numpy as np
import pytest
from PIL import Image

from junkyard import gltf, library, project, six, studio
from tests.test_server import Page
from tests.test_vicetools import Tools as ToolsPage

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake_six.py")
WEB = os.path.join(HERE, "..", "junkyard", "web")


@pytest.fixture
def game(tmp_path):
    g = tmp_path / "game"
    g.mkdir()
    (g / "packs.rpf").write_bytes(b"the game")
    d = tmp_path / "data"
    here = project.Project(str(d))
    here.settings.update(game=str(g), six=FAKE)
    here.save_settings()
    six.Six(str(g), FAKE, str(d / "sixng")).prepare(lambda share, text: None)
    return d


def until(page, what="/api/lib"):
    for _ in range(300):
        st = page.ok(what)
        if st["job"] and st["job"]["done"]:
            return st
        time.sleep(0.1)
    raise AssertionError("it never ended")


@pytest.mark.parametrize("kind", (Page, ToolsPage))
def test_reading_the_game(game, kind, monkeypatch):
    page = kind(game)
    st = page.ok("/api/lib")
    assert st["six"] and st["scan"] is None and st["job"] is None
    page.ok("/api/lib/read", {})
    st = until(page)
    assert not st["job"]["error"], st["job"]
    x = st["scan"]
    assert x["hair"] == [{"h": "a187dec1", "n": "Wavy Lob", "w": "L", "m": "hairlob_fr1_016_wavy_l07", "p": "packs.rpf@0x1234"}] and [r["n"] for r in x["makeup"]] == ["Smoky Eyes"] and not x["beards"]
    # a tattoo: what it is, where its drawing lies, and the drawing itself without its empty edge
    assert x["tattoos"][0] == {"h": "009af4d0", "n": "Flower", "w": "L", "z": "Upper", "t": "00000000000000aa", "p": "data/ttdb/peds/ttdb_peddeco.ttpf"} and x["tattoos"][1]["p"] == "data/ttdb/a/other.ttpf"
    assert st["shots"] == ["tattoos-009af4d0", "tattoos-33334444"]
    im = Image.open(io.BytesIO(page.ok("/api/lib/picture?kind=tattoos&id=009af4d0")))
    assert im.format == "WEBP" and im.size == (100, 200)
    assert page.ask("/api/lib/picture?kind=tattoos&id=12345678")[0] == 404 and page.ask("/api/lib/picture?kind=../x&id=12345678")[0] == 400 and page.ask("/api/lib/picture?kind=tattoos&id=..%2F..%2Fx")[0] == 400
    # on Lucia, and the picture the window takes of it
    r = page.ok("/api/lib/on", {"kind": "makeup", "code": "0badcafe", "who": "lucia"})
    assert page.ok(f"/api/person.glb?key={r['key']}")[:4] == b"glTF"
    b = io.BytesIO()
    Image.new("RGB", (64, 64), (9, 8, 7)).save(b, "PNG")
    import base64
    page.ok("/api/lib/keep", {"kind": "makeup", "id": "0badcafe", "picture": "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()})
    assert "makeup-0badcafe" in page.ok("/api/lib")["shots"]
    for bad in ({"kind": "makeup", "id": "../x", "picture": "data:image/png;base64,AAAA"}, {"kind": "makeup", "id": "0badcafe", "picture": "data:text/html;base64,AAAA"}):
        assert page.ask("/api/lib/keep", bad)[0] == 400
    assert page.ask("/api/lib/on", {"kind": "clothes", "code": "0badcafe", "who": "lucia"})[0] == 400
    # many in a row: one that has a picture, one that the game doesn't have (told once, remembered until the game is read again), one that is made
    many = lambda code: page.ok("/api/lib/on", {"kind": "makeup", "code": code, "who": "lucia", "aside": True})  # noqa: E731
    assert many("0badcafe") == {"have": True} and "doesn't find" in many("00000bad")["none"] and page.ok("/api/lib")["none"] == ["makeup-00000bad"] and many("00000bad")["none"] and many("12121212")["key"]
    # with its 3D model: of make-up the head alone, of a tattoo the whole person, with small pictures on the clothes
    solid = lambda kind, code, who="lucia": page.ok("/api/lib/on", {"kind": kind, "code": code, "who": who, "aside": True, "model": True})  # noqa: E731
    sizes = {}
    for kind, code in (("makeup", "0badcafe"), ("tattoos", "44445555")):
        page.ok("/api/lib/keep", {"kind": kind, "id": code, "key": solid(kind, code)["key"], "who": "lucia"})
        doc, blob = gltf._read_glb(page.ok(f"/api/lib/model.glb?kind={kind}&id={code}&who=lucia"))
        sizes[kind] = {}
        for n in (n for n in doc["nodes"] if "mesh" in n and not n["extras"]["part"].startswith("hair")):
            pic = doc["textures"][doc["materials"][doc["meshes"][n["mesh"]]["primitives"][0]["material"]]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]
            v = doc["bufferViews"][doc["images"][pic]["bufferView"]]
            sizes[kind][n["extras"]["part"]] = max(Image.open(io.BytesIO(blob[v.get("byteOffset", 0):][:v["byteLength"]])).size)
        assert page.ask(f"/api/lib/model.glb?kind={kind}&id={code}&who=jason")[0] == 404
    clothes = {p: s for p, s in sizes["tattoos"].items() if not library.SKIN.search(p)}
    assert any("head" in p for p in sizes["makeup"]) and not set(clothes) & set(sizes["makeup"]) - {p for p in clothes if "eyes" in p}
    assert len(clothes) >= 2 and max(clothes.values()) <= 384 < max(s for p, s in sizes["tattoos"].items() if "head" in p), sizes
    assert page.ok("/api/lib")["models"] == {"makeup-0badcafe": "L", "tattoos-44445555": "L"} and solid("makeup", "0badcafe") == {"have": True}
    assert "tattoos-44445555" not in page.ok("/api/lib")["shots"] and solid("tattoos", "44445555")["key"]  # it still wants its picture
    assert page.ask("/api/lib/keep", {"kind": "makeup", "id": "0badcafe", "key": "../../x", "who": "lucia"})[0] == 400
    monkeypatch.setattr(library, "SPARE", 1 << 60)
    assert "3 GB" in solid("makeup", "77778888")["full"]
    page.ok("/api/lib/read", {})
    assert until(page)["none"] == []
    assert page.ok("/api/lib/where", {"names": ["hairlong_fr1_003", "nothing_like_it", "../../x", 5]}) == {"hairlong_fr1_003": "packs.rpf@0x40"}


def test_what_the_batches_made(game, tmp_path, monkeypatch):
    from junkyard import render
    run = render.Run("characters", str(tmp_path / "out"), six.Six(str(tmp_path / "game"), FAKE, str(game / "sixng"), tidy=False), 1, "light", 1, False)
    run.tests([("cs_mandy", "Mandy", lambda: render.character(run.mk, run.book, "cs_mandy", ("Mandy", "cast"), {}))])
    run.book.close(render.COLUMNS["characters"], "x")
    project.Project(str(game)).note_renders(str(tmp_path / "out"))
    page = ToolsPage(game)
    st = page.ok("/api/lib")
    assert st["people"]["cs_mandy"]["whole"] and st["renders"]["characters"] == 1 and not st["renders"]["can"]
    assert Image.open(io.BytesIO(page.ok("/api/lib/picture?kind=people&id=cs_mandy"))).size == (320, 320) and Image.open(io.BytesIO(page.ok("/api/lib/picture?kind=people&id=cs_mandy&view=whole"))).size == (400, 600)
    assert page.ok("/api/lib/model.glb?kind=people&id=cs_mandy")[:4] == b"glTF"
    code, r = page.ask("/api/lib/render", {"what": "characters"})
    assert code == 400 and "terminal" in r["error"]
    # a list that somebody changed can't lead out of its folder
    at = tmp_path / "out" / "characters" / "list.json"
    d = json.loads(at.read_text("utf-8"))
    d["rows"]["cs_mandy"]["files"]["face"] = "../../data/settings.json"
    d["rows"]["cs_mandy"]["files"]["whole"] = ""
    at.write_text(json.dumps(d), "utf-8")
    os.utime(at, (1, 1))
    assert page.ask("/api/lib/picture?kind=people&id=cs_mandy")[0] == 404


def test_the_list_that_comes_with_the_app():
    with open(os.path.join(WEB, "library.json"), encoding="utf-8") as f:
        d = json.load(f)
    assert "NotHGM" in d["from"] and len(d["tattoos"]) == 772 and len(d["hair"]) > 1000
    for k in ("hair", "colours", "beards", "beard_colours", "brows", "lashes", "tattoos"):
        codes = [r["h"] for r in d[k]]
        assert len(codes) == len(set(codes)) and all(library.CODE.fullmatch(c) for c in codes) and all(r["n"] for r in d[k]), k
    assert any(r["n"] == "Very long straight, centre part" and "Camila Fuentes" in r["o"] for r in d["hair"])


# --- taking changes back ----------------------------------------------------------------------------------------------------

def swap(page, oid, mesh, garment):
    return page.ok("/api/swap", {"outfit": oid, "mesh": mesh, "who": "lucia", "fit": "Top", "piece": mesh, "slot": "Top", "garment": f"L:{garment}:x", "gta": garment, "gta_model": garment, "items": ["98a3197b"]})["state"]


def test_undo(tmp_path):
    page = Page(tmp_path / "d")
    p = page.app.project
    oid = page.ok("/api/import", {"path": os.path.join(HERE, "data", "vrc", "Outfit.fbx")})["outfits"][0]["id"]
    assert page.ok("/api/state")["undo"] == 0 and page.ok("/api/state")["changes"] == []
    a, b = [x["mesh"] for x in page.ok("/api/outfit?id=" + oid)["pieces"] if not x.get("body")][:2]
    assert swap(page, oid, a, "one")["undo"] == 1
    p.changed_at -= 5
    st = swap(page, oid, b, "two")
    assert [(c["do"], c["piece"], c["to"]) for c in st["changes"]] == [("on", a, "one"), ("on", b, "two")] and st["undo"] == 2
    st = swap(page, oid, b, "three")  # right after: one step with the last
    assert st["undo"] == 2 and len(st["swaps"]) == 3
    r = page.ok("/api/undo", {})
    assert r["done"] and [s["mesh"] for s in r["state"]["swaps"]] == [a] and r["state"]["undo"] == 1
    # what an install holds is what "Undo all" goes back to
    p.installed = {"when": 1, "signature": p.signature(), "swaps": ["x"], "look": p.look()}
    p.save()
    assert page.ok("/api/state")["changes"] == []
    p.changed_at -= 5
    sid = p.swaps[0]["id"]
    page.ok("/api/swap", {"id": sid, "on": False})
    p.changed_at -= 5
    st = swap(page, oid, b, "two")
    assert sorted(c["do"] for c in st["changes"]) == ["on", "switched off"]
    st = page.ok("/api/undo", {"all": True})["state"]
    assert st["changes"] == [] and len(st["swaps"]) == 1 and st["swaps"][0]["on"]
    st = page.ok("/api/undo", {})["state"]  # and that can be taken back too
    assert len(st["swaps"]) == 2
    page.ok("/api/swap/remove", {"id": sid})
    assert ("off", a) in [(c["do"], c["piece"]) for c in page.ok("/api/state")["changes"]]
    # with the mod gone there is no way back to it
    page.ok("/api/outfit/remove", {"id": oid})
    assert page.ok("/api/state")["undo"] == 0 and not page.ok("/api/undo", {})["done"]


def test_a_mod_from_another_drive_can_go(tmp_path, monkeypatch):
    page = Page(tmp_path / "d")
    oid = page.ok("/api/import", {"path": os.path.join(HERE, "data", "vrc", "Outfit.fbx")})["outfits"][0]["id"]
    real = os.path.relpath

    def other(path, start=os.curdir):
        if str(path).endswith("Outfit.fbx"):
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        return real(path, start)
    monkeypatch.setattr(os.path, "relpath", other)
    page.ok("/api/outfit/remove", {"id": oid})
    assert not page.ok("/api/state")["outfits"] and os.path.isfile(os.path.join(HERE, "data", "vrc", "Outfit.fbx"))


# --- models ----------------------------------------------------------------------------------------------------------------

def test_lean_files(game):
    """Only the UV set that a material uses stays, under the number it asks for, and the picture lands where it was."""
    x = six.Six(str(game / ".." / "game"), FAKE, str(game / "sixng"), tidy=False)
    data = x.garment("0505c0fb")
    small = gltf.join([data], lean=True)
    a, b = studio.load(data), studio.load(small)
    assert len(small) < len(data) and len(a) == len(b) == 1 and np.allclose(a[0].uv, b[0].uv)
    p = gltf.document(small)[0]["meshes"][0]["primitives"][0]["attributes"]
    assert "TEXCOORD_0" in p and "TEXCOORD_1" not in p and "TANGENT" not in p


def test_what_hangs_on_a_bone_that_moved():
    """A watch is modelled at the feet, and its bone is on the wrist."""
    p = np.array([[0, 0, 0], [0.1, 0, 0], [0, 0.1, 0]], np.float32)
    parts = [p.tobytes(), np.zeros((3, 4), np.uint8).tobytes(), np.tile(np.array([255, 0, 0, 0], np.uint8), (3, 1)).tobytes(), np.array([0, 1, 2], np.uint32).tobytes(), np.eye(4, dtype=np.float32).tobytes()]
    views, at = [], 0
    for b in parts:
        views.append({"buffer": 0, "byteOffset": at, "byteLength": len(b)})
        at += len(b)
    acc = [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}, {"bufferView": 1, "componentType": 5121, "count": 3, "type": "VEC4"}, {"bufferView": 2, "componentType": 5121, "count": 3, "type": "VEC4", "normalized": True},
           {"bufferView": 3, "componentType": 5125, "count": 3, "type": "SCALAR"}, {"bufferView": 4, "componentType": 5126, "count": 1, "type": "MAT4"}]
    doc = {"asset": {"version": "2.0"}, "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": at}], "materials": [{"name": "m"}], "skins": [{"joints": [1], "inverseBindMatrices": 4}],
           "meshes": [{"name": "watch", "primitives": [{"attributes": {"POSITION": 0, "JOINTS_0": 1, "WEIGHTS_0": 2}, "indices": 3, "material": 0}]}],
           "nodes": [{"name": "root", "children": [1, 2]}, {"name": "wrist", "translation": [0, 1.2, 0.5]}, {"name": "watch", "mesh": 0, "skin": 0}], "scenes": [{"nodes": [0]}], "scene": 0}
    data = gltf._pack(doc, b"".join(parts))
    m, = studio.load(data)
    assert np.allclose(m.points, p + [0, 1.2, 0.5])
    m, = studio.load(gltf.join([data], lean=True))
    assert np.allclose(m.points, p + [0, 1.2, 0.5]) and len(m.faces) == 1


def test_renders_of_another_copy(game, tmp_path):
    """Made in one JUNKYARD folder, shown in another: they are pointed at, and nothing is copied."""
    at = tmp_path / "Other JUNKYARD" / "JUNKYARD" / "Renders"
    (at / "characters").mkdir(parents=True)
    (at / "characters" / "list.json").write_text(json.dumps({"rows": {"cs_mandy": {"state": "ok", "name": "Mandy", "files": {"face": "cs_mandy.face.webp"}}, "cs_null": {"state": "failed"}}}), encoding="utf-8")
    page = Page(game)
    assert page.ok("/api/lib")["renders"]["characters"] == 0
    for named in (at, at / "characters", at.parent, at.parent.parent):
        project.Project(str(game)).note_renders("")
        assert page.ok("/api/lib/bring", {"folder": str(named)}) | {"can": 0} == {"folder": str(at), "characters": 1, "hairstyles": 0, "can": 0}
    assert list(page.ok("/api/lib")["people"]) == ["cs_mandy"] and page.ok("/api/lib/more")["people"] == []
    code, r = page.ask("/api/lib/bring", {"folder": str(tmp_path)})
    assert code == 400 and "Renders" in r["error"] and page.ok("/api/lib")["renders"]["characters"] == 1


def test_people_the_list_has_no_name_for(game, tmp_path):
    """A batch makes more characters than the app's list names: they are added, with what they wear, and no child ever is."""
    at = tmp_path / "Renders"
    (at / "characters").mkdir(parents=True)
    row = lambda head, *clothes, **d: {"state": "ok", "name": "x", "head": head, "clothes": list(clothes), "codes": [f"{i + 0x10:08x}" for i in range(len(clothes))], "files": {}, **d}  # noqa: E731
    rows = {"cs_mandy": row("head_fr1_a"), "hc_cs_mandy": row("head_fr1_cau_001_y_full"), "npc_nobody": row("", state="none"), "0x8ce923f7": row("x_head_fr1_gen_000_m_full"),
            "0xf713d8cb": row("head_fr1_afr_029_y_full", "shoessneakers_fr1_003_low_full", "fingernailsbeauty_fr1_000_long_full", "player_story000_00_pantscargo_fr1_002_full"),
            "0x0007f78b": row("head_mr1_cau_001_m_full", "hatcowboy_mr1_001_full"), "a_f_x_aa_tourist_swim_xxl_low_07": row(""), "cs_sc_alien": row("head_mo1_gen_000"),
            "0x00000001": row("head_mk1_cau_001"), "0x00000002": row("head_fr1_a", "tshirtcrewneck_fi1_001_full"), "../../x": row("head_fr1_a")}
    (at / "characters" / "list.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
    project.Project(str(game)).note_renders(str(at))
    for page in (Page(game), ToolsPage(game)):
        more = {p["m"]: p for p in page.ok("/api/lib/more")["people"]}
        assert list(more) == ["cs_sc_alien", "hc_cs_mandy", "a_f_x_aa_tourist_swim_xxl_low_07", "0x0007f78b", "0xf713d8cb"]
        assert [p["n"] for p in more.values()] == ["Alien #2", "Mandy #2", "Tourist Swim XXL (F)", "Man 0007F78B", "Woman F713D8CB"]
        assert [p["w"] for p in more.values()] == ["J", "L", "L", "J", "L"] and [p["k"] for p in more.values()] == ["cast", "cast", "people", "people", "people"]
        assert more["0xf713d8cb"]["c"] == "00000010 00000012" and more["0xf713d8cb"]["models"] == "shoessneakers_fr1_003 pantscargo_fr1_002"
        listed = page.ok("/characters.json")["people"]  # both kinds stand in one list: what they share means the same
        for k in {k for p in more.values() for k in p} & {k for p in listed for k in p}:
            assert {type(p[k]) for p in more.values()} <= {type(p[k]) for p in listed if k in p}, k
        assert "npc_8ce923f7" in page.ok("/api/lib")["people"]  # the list's name for a creature that the batch knows by its number
        assert page.app.library.someone("made/0xf713d8cb")["n"] == "Woman F713D8CB" and page.app.library.someone("made/0x00000001") is None


def test_names_of_pieces():
    """The words for a garment's model name a slot that the wardrobe has."""
    with open(os.path.join(WEB, "names.js"), encoding="utf-8") as f:
        text = f.read()
    with open(os.path.join(WEB, "wardrobe.json"), encoding="utf-8") as f:
        slots = set(json.load(f)["slots"])
    named = set(re.findall(r"\w+: \['([^']+)', '", text))
    assert len(named) > 20 and named <= slots, named - slots
