"""Building, checking, installing and undoing a set of swaps, over a stand-in vicerpf and game folder."""
import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(__file__))
import fake_game  # noqa: E402
import kits_fixture as kf  # noqa: E402
from PIL import Image  # noqa: E402

from junkyard import body, build, fitting, game, kits, part, source  # noqa: E402

HERE = os.path.dirname(__file__)
VRC = os.path.join(HERE, "data", "bones", "vrc", "Outfit.fbx")


@pytest.fixture
def g(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    for k in ("VICTORY_HOME", "FAKE_FAIL"):
        monkeypatch.delenv(k, raising=False)
    folder = fake_game.make(str(tmp_path / "game"))
    return game.Game(folder, os.path.join(HERE, "fake_vicerpf.py"), str(tmp_path / "cache"))


def job(who="lucia", items=("98a3197b",), label="Top for Hoodie", b=None):
    return build.Job(label, who, list(items), fitting.prepare(source.load(VRC), b or body.stand_in(who), "Top"))


def test_setup_steps(g):
    s = g.status()
    assert s["folder"] and s["vicerpf"] and not s["names"] and not s["loader"]
    with pytest.raises(game.GameError, match="names"):
        g.index()
    said = []
    g.build_names(said.append)
    assert said and g.status()["names"]
    g.get_loader()
    assert g.status()["loader"]


def test_the_leads_own_body(g):
    g.build_names()
    b = g.body("lucia")
    want = body.stand_in("lucia")
    assert b.real and {x.name for x in b.bones} == {x.name for x in want.bones} and len(b.positions) == len(want.positions)
    assert abs(b.landmarks.shoulder_width - want.landmarks.shoulder_width) < 1e-4
    os.remove(os.path.join(g.folder, "files", "lucia.glb"))  # read once, then kept
    assert g.body("lucia").real
    p = fitting.prepare(source.load(VRC), b, "Top")
    d = fitting.surface_of(b).closest(p.positions)[2]
    assert ((d < -0.0005) & (d > -0.05)).mean() < 0.01


def test_swap_install_and_undo(g, tmp_path):
    g.build_names()
    mod = str(tmp_path / "out" / "vrc2gtavi")
    steps = []
    rep = build.build(g, [job()], mod, lambda f, t: steps.append(f), side=256)
    assert steps == sorted(steps) and steps[-1] == 1
    assert rep.swaps[0]["garments"] == 2 and rep.swaps[0]["others"] == 2 and not rep.warnings
    with open(os.path.join(mod, "vicerpf-mod.json"), encoding="utf-8") as f:
        m = json.load(f)
    assert m["name"] == "vrc2gtavi" and m["build"] == "1.0.2.1" and len(m["files"]) == 2 * 3 + 2 + 2
    # every file of both of the garment's models holds the new mesh under the garment's own name
    sizes = []
    for stem in (kf.HOODIE, kf.HOODIE_ALT):
        for end in game.ENDS:
            with open(os.path.join(mod, "packs.rpf", "packs", "base", "models", "metapeds_h.rpf", stem + end + ".zdd"), "rb") as f:
                data, virt = part.unsized(f.read())
            assert data.count(np.array([part.joaat(stem)], "<u4").tobytes(), 0, virt) == 1
            assert np.array([part.joaat(game.TEMPLATES["lucia"])], "<u4").tobytes() not in data[:virt]
            sizes.append(len(part.read_mesh(data, virt)["faces"]))
    assert sizes[0] >= sizes[1] >= sizes[2] > 100 and sizes[:3] == sizes[3:]
    with open(os.path.join(mod, "packs.rpf", "packs", "base", "data", "character_kits_streamed.zmt.xml"), encoding="utf-8") as f:
        k = kits.Kits(f.read())
    assert k.kits["98a3197b"].look == "00000000" and kits.swap_hex(kits.COLOUR) in k.xml
    with open(os.path.join(mod, "packs.rpf", "packs", "base", "data", "character_kits_streamed.rpf", "player_story000_00.zkit.xml"), encoding="utf-8") as f:
        assert kits.swap_hex(kits.COLOUR) in f.read()
    store = os.path.join(mod, *kits.STORE.split("/"))
    assert sorted(os.listdir(store)) == sorted([kits.COLOUR + ".png", kits.SURFACE + ".png"])
    assert Image.open(os.path.join(store, kits.COLOUR + ".png")).size == (256, 256)
    with pytest.raises(game.GameError, match="mod loader"):
        g.install(mod)
    g.get_loader()
    g.install(mod)
    assert g.installed()
    g.uninstall()
    assert not g.installed()


def test_hair_in_place_of_a_mask(g, tmp_path):
    import hair_fixture
    g.build_names()
    b = g.body("lucia")
    hair = fitting.prepare(source.load(hair_fixture.write(str(tmp_path / "Twintail.glb"))), b, "Hair")
    mod = str(tmp_path / "out" / "vrc2gtavi")
    rep = build.build(g, [job(b=b), build.Job("Hair in place of a mask", "lucia", ["0a5c0001"], hair)], mod, side=256)
    row = rep.swaps[1]
    assert row["changed"]["hair"] == {"asked": 1, "silent": 0} and not row["notes"] and "hair" not in rep.swaps[0]["changed"]
    with open(os.path.join(mod, "packs.rpf", "packs", "base", "data", "character_kits_streamed.zmt.xml"), encoding="utf-8") as f:
        k = kits.Kits(f.read())
    rec = "\n".join(k.lines[k.kits["aa00000a"].first:k.kits["aa00000a"].last])
    assert rec.count(kits.NO_HAIR) == 3 and "f" * 64 not in rec and not any(x in rec for x in kits.NO_FACE)
    with open(os.path.join(mod, "packs.rpf", "packs", "base", "models", "metapeds_m.rpf", kf.MASK + "+hi.zdd"), "rb") as f:
        data, virt = part.unsized(f.read())
    m = part.read_mesh(data, virt)
    assert len(m["faces"]) > 10000 and set(m["bone_hashes"]) == {part.joaat(n) for n in ("SKEL_Head", "SKEL_Neck1", "SKEL_Spine3")}


def test_what_cannot_be_built(g, tmp_path, monkeypatch):
    g.build_names()
    out = str(tmp_path / "out" / "m")
    with pytest.raises(build.BuildError, match="no swap"):
        build.build(g, [], out)
    with pytest.raises(build.BuildError, match="no model"):
        build.build(g, [job(items=["12345678"])], out)
    with pytest.raises(build.BuildError, match="same garment model"):
        build.build(g, [job(), job("jason", ["31b04eab"], "Other")], out, side=256)
    monkeypatch.setenv("FAKE_FAIL", "mod")
    monkeypatch.setenv("FAKE_SAYS", "writing packs.rpf: No space left on device")
    with pytest.raises(game.GameError, match="drive is full"):
        g.uninstall()
    g.vicerpf = str(tmp_path / "gone.exe")
    with pytest.raises(game.GameError, match="could not be started"):
        g.rows("ls", "packs.rpf")


def test_picking_the_folders(tmp_path, g):
    assert game.find_game(g.folder) == game.find_game(os.path.join(g.folder, "packs.rpf")) == game.find_game(os.path.dirname(g.folder)) == g.folder
    assert game.find_game(str(tmp_path / "local")) is None
    (tmp_path / "v").mkdir()
    (tmp_path / "v" / "vicerpf.exe").write_bytes(b"")
    assert game.find_vicerpf(str(tmp_path / "v")).endswith("vicerpf.exe") and game.find_vicerpf(str(tmp_path / "game")) is None


def test_the_games_version(g):
    with open(os.path.join(g.folder, "game_x_master.exe"), "wb") as f:
        b = bytearray(0x200)
        b[0x3C:0x40] = (0x80).to_bytes(4, "little")
        b[0x80:0x84] = b"PE\0\0"
        b[0x88:0x8C] = (1794606036).to_bytes(4, "little")
        f.write(b)
    assert g.build_id() == "pe-1794606036"
    with open(os.path.join(g.folder, "appxmanifest.xml"), "w") as f:
        f.write('<Package>\n <Identity Name="x"\n Version="1.0.2.1" />\n</Package>')
    assert g.build_id() == "1.0.2.1"


def test_stopping(g, tmp_path, monkeypatch):
    import threading
    import time
    g.build_names()
    g.get_loader()
    monkeypatch.setenv("FAKE_SLOW", "1")
    threading.Timer(1.5, g.stop).start()
    t = time.time()
    with pytest.raises(game.GameError):
        g.install(str(tmp_path), lambda s: None)
    assert time.time() - t < 15 and not g.installed()

    def no(line):
        raise build.BuildError("Stopped.")

    t = time.time()
    with pytest.raises(build.BuildError, match="Stopped"):
        g.install(str(tmp_path), no)
    assert time.time() - t < 15
