"""The batches: every character and every hairstyle in 3D, against the stand-in for SixNG."""
import csv
import json
import os
import re
import subprocess
import sys
import time

import numpy as np
import pytest
from PIL import Image

from junkyard import gltf, project, render, six, studio

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake_six.py")


@pytest.fixture
def place(tmp_path, monkeypatch):
    game = tmp_path / "game"
    game.mkdir()
    (game / "packs.rpf").write_bytes(b"the game")
    data = tmp_path / "data"
    monkeypatch.setenv("JUNKYARD_DATA", str(data))
    monkeypatch.delenv("FAKE_SIX_NO_CARDS", raising=False)
    here = project.Project(str(data))
    here.settings.update(game=str(game), six=FAKE)
    here.save_settings()
    six.Six(str(game), FAKE, str(data / "sixng")).prepare(lambda share, text: None)
    return tmp_path


def go(place, *args):
    from junkyard import cli
    return cli.main(["render", args[0], "--out", str(place / "out"), "--quality", "light", *args[1:]])


def test_every_character(place, capsys):
    assert go(place, "characters") == 0
    said = capsys.readouterr().out
    out = place / "out" / "characters"
    assert said.index("Found cs_mandy (hash d7c0cdff)") < said.index("Test 1 of 1: Mandy ... ok") < said.index("Finding every character") < said.index("Abe Gonzales") < said.index("to go, in light quality")
    rows = json.loads((out / "list.json").read_text("utf-8"))["rows"]
    assert {k: r["state"] for k, r in rows.items()} == {"cs_mandy": "ok", "cs_vicki": "ok", "cs_abe_gonzales": "ok", "player_story000_00": "ok", "0x1154cd7a": "ok", "a_f_y_bare": "ok", "cs_kid": "child", "cs_gone": "failed", "0x00000bad": "none"}
    assert not [n for n in os.listdir(out) if "kid" in n]
    m = rows["cs_mandy"]
    assert (m["name"], m["kind"], m["hash"], m["where"]) == ("Mandy", "Story", "d7c0cdff", "packs.rpf@0x30") and set(m["files"]) == {"whole", "face", "model"}
    parts = {n["extras"]["part"] for n in gltf.document((out / "cs_mandy.glb").read_bytes())[0]["nodes"] if "part" in n.get("extras", {})}
    assert "jackettrack_fr1_001_regular_full" in parts and "hair_1a2b" in parts
    # who has nothing on is shown by the head alone, in the pictures and in the model
    bare = rows["a_f_y_bare"]
    assert set(bare["files"]) == {"face", "model"} and bare["note"] == "portrait only"
    parts = {n["extras"]["part"] for n in gltf.document((out / bare["files"]["model"]).read_bytes())[0]["nodes"] if "mesh" in n}
    assert parts == {"cs_vicki_head_fr1_cau_004_m_full", "cs_vicki_eyes_fr1_000", "hair_1a2b"}
    p = np.concatenate([m.points for m in studio.load((out / bare["files"]["model"]).read_bytes())])
    assert np.ptp(p[:, 1]) < 0.5
    with open(out / "characters.csv", encoding="utf-8-sig") as f:
        table = list(csv.DictReader(f))
    assert [r["Name"] for r in table][:2] == ["Abe Gonzales", "Lucia"] and table[0]["Hash"] == "746c70fb"
    page = (out / "characters.html").read_text("utf-8")
    assert page.count("<article") == 6 and 'src="cs_mandy.webp"' in page
    assert project.Project(str(place / "data")).renders() == str(place / "out")
    # the next run only does what didn't work
    with open(place / "data" / "sixng" / "asked.txt", "w"):
        pass
    assert go(place, "characters") == 0
    asked = (place / "data" / "sixng" / "asked.txt").read_text().split("\n")
    assert [a for a in asked if a.startswith("outfit")] == ["outfit cs_gone"]


def test_every_hairstyle(place, capsys):
    assert go(place, "hairstyles") == 0
    out = place / "out" / "hairstyles"
    rows = json.loads((out / "list.json").read_text("utf-8"))["rows"]
    assert set(rows) == {"1a2b3c4d", "9f8e7d6c"} and all(r["state"] == "ok" for r in rows.values())
    r = rows["1a2b3c4d"]
    assert r["hash"] == "49ac91c5" and r["model"] == "hairlong_fr1_003" and r["where"] == "packs.rpf@0x40" and r["wearers"] == 4 and r["who"] == "Mandy"
    meshes = studio.load((out / r["files"]["model"]).read_bytes())
    assert len(meshes) == 1 and meshes[0].cutoff and r["triangles"] == len(meshes[0].faces) <= 350 * 14  # cards, and nothing of the head
    im = np.asarray(Image.open(out / r["files"]["front"]).convert("RGB")).astype(int)
    assert im.shape == (320, 320, 3)
    side, middle = im[150:200, 105:120].reshape(-1, 3).mean(0), im[60:100, 150:170].reshape(-1, 3).mean(0)
    assert side[0] > 90 and side[2] < 110 and middle[0] > 150  # brown hair beside the face, and the face is what one sees


def test_an_older_sixng(place, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_SIX_NO_CARDS", "1")
    assert go(place, "characters", "--only", "mandy") == 0
    rows = json.loads((place / "out" / "characters" / "list.json").read_text("utf-8"))["rows"]
    assert rows["cs_mandy"]["state"] == "ok" and not rows["cs_mandy"]["cards"] and os.path.isfile(place / "out" / "characters" / "cs_mandy.glb")
    # with the same one she is done; a newer one joins the strands, so she is made anew, once
    asked = lambda: (place / "data" / "sixng" / "asked.txt").read_text("utf-8").count("outfit cs_mandy")  # noqa: E731
    n = asked()
    assert go(place, "characters", "--only", "mandy") == 0 and asked() == n
    monkeypatch.delenv("FAKE_SIX_NO_CARDS")
    assert go(place, "characters", "--only", "mandy") == 0 and asked() == n + 1
    assert json.loads((place / "out" / "characters" / "list.json").read_text("utf-8"))["rows"]["cs_mandy"]["cards"]
    assert go(place, "characters", "--only", "mandy") == 0 and asked() == n + 1


def test_a_better_quality_makes_them_anew(place):
    asked = lambda: (place / "data" / "sixng" / "asked.txt").read_text("utf-8").count("outfit cs_mandy")  # noqa: E731
    at = place / "out" / "characters" / "list.json"
    assert go(place, "characters", "--only", "mandy") == 0
    n = asked()
    d = json.loads(at.read_text("utf-8"))
    assert d["rows"]["cs_mandy"].pop("level") == "light"
    at.write_text(json.dumps(d), "utf-8")  # as the first version wrote it, without the quality
    assert go(place, "characters", "--only", "mandy") == 0 and asked() == n
    assert go(place, "characters", "--only", "mandy", "--quality", "medium") == 0 and asked() == n + 1
    assert Image.open(place / "out" / "characters" / "cs_mandy.webp").size == (560, 840)
    assert go(place, "characters", "--only", "mandy", "--quality", "medium") == 0 and go(place, "characters", "--only", "mandy", "--quality", "low") == 0 and asked() == n + 1


def test_it_doesnt_start_when_mandy_fails(place, monkeypatch, capsys):
    real = six.Six.run
    monkeypatch.setattr(six.Six, "run", lambda self, *a, **k: real(self, *a, **k) if a[0] != "outfit" else (_ for _ in ()).throw(six.SixError("no.")))
    assert go(place, "characters") == 1
    said = capsys.readouterr().out
    assert "The first test didn't work" in said and "to go" not in said


def test_its_time_ends(place, monkeypatch, capsys):
    monkeypatch.setattr(render, "HOURS", 0.02)
    real = render.Run.plan

    def late(self, left):
        real(self, left)
        self.end = time.monotonic() + 0.1
    monkeypatch.setattr(render.Run, "plan", late)
    assert go(place, "characters") == 0
    said = capsys.readouterr().out
    assert "Start it again to go on from here" in said


def test_no_room_and_no_tools(place, monkeypatch, capsys):
    from collections import namedtuple
    monkeypatch.setattr(render.shutil, "disk_usage", lambda p: namedtuple("U", "total used free")(9, 9, 10 ** 8))
    assert go(place, "characters") == 1 and "Free some space" in capsys.readouterr().out
    here = project.Project(str(place / "data"))
    here.settings["six"] = ""
    monkeypatch.setattr("builtins.input", lambda q: "")
    with pytest.raises(render.Halt, match="SixNG wasn't found"):
        render._tools(here)
    here.settings["game"] = ""
    with pytest.raises(render.Halt, match="packs.rpf"):
        render._tools(here)
    here.settings["game"] = str(place / "game")
    monkeypatch.setattr(render.six, "find_six", lambda p: p)
    assert render._tools(here, ask=lambda q: FAKE).exe == FAKE and project.Project(str(place / "data")).settings["six"] == FAKE  # the app knows it too now


def test_what_a_look_shows():
    p = lambda s, d: (s, d, "1", False)  # noqa: E731
    woman, man = [p("head", "head_fr1_000_full"), p("body upper", "hand_fr1_000_nude_full"), p("body lower", "feet_fr1_000_nude_full")], [p("head", "head_mr1_000_full"), p("body upper", "hand_mr1_000_nude_full")]
    jeans, top, bikini = p("bottom", "pantsjeans_fr1_001_slim_full"), p("top", "tanktop_fr1_001_full"), [p("bra", "bikinitop_fr1_000_full"), p("underwear", "bikinibottom_fr1_000_full")]
    assert not render.dressed(woman) and not render.dressed(woman + [jeans]) and not render.dressed(woman + [top]) and render.dressed(woman + [top, jeans]) and render.dressed(woman + bikini)
    assert render.dressed(man + [jeans]) and not render.dressed(man) and not render.dressed(woman + [top, jeans, p("nipples", "bodynipples_fr1_000")])
    assert render.child([p("head", "head_fk1_000")]) and render.joaat("cs_mandy") == "d7c0cdff" and render.hash_of("0x1154cd7a") == "1154cd7a"
    assert render._cell({"name": "=1+1"}, "name") == "'=1+1"


def test_the_picture_maker():
    """A red square in front of a green one, the green one a little higher; each pixel shows what is nearest, from both sides."""
    sq = lambda z, y, c: studio.Mesh("", np.array([[-1, -1 + y, z], [1, -1 + y, z], [1, 1 + y, z], [-1, 1 + y, z]], np.float32), np.array([[0, 1, 2], [0, 2, 3]]), np.tile(np.array([[0, 0, -1]], np.float32), (4, 1)), tint=np.tile(np.array([c], np.float32), (4, 1)))  # noqa: E731
    ms = [sq(-0.5, 0, (.8, 0, 0)), sq(0.5, 1, (0, .8, 0))]
    a = np.asarray(studio.picture(ms, (120, 120), (0, 0.5, 0), 4.2)).astype(int)
    b = np.asarray(studio.picture(ms, (120, 120), (0, 0.5, 0), 4.2, 180)).astype(int)
    r, g = lambda c: c[0] > 90 and c[1] < 60, lambda c: c[1] > 90 and c[0] < 60  # noqa: E731
    assert r(a[70, 60]) and g(a[25, 60]) and g(b[45, 60]) and r(b[95, 60]) and max(a[4, 4]) < 60


def test_the_bat_files():
    update = os.path.join(HERE, "..", "tools", "windows", "update.py")
    for n in ("characters", "hairstyles"):
        with open(os.path.join(HERE, "..", "tools", "windows", f"Render {n}.bat"), "rb") as f:
            t = f.read()
        assert t.count(b"\n") == t.count(b"\r\n") > 20 and t.isascii() and f'start.pyw" render {n} --open %*'.encode() in t
        assert f"Render {n}.bat" in open(update, encoding="utf-8").read()
        with open(os.path.join(HERE, "..", "tools", "linux", f"Render {n}"), "rb") as f:
            assert f'render {n} --open "$@"'.encode() in f.read()


def test_by_the_start_file(place):
    """As the .bat starts it: a program of its own, stopped by its window being closed or finished."""
    r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(HERE, "..", "tools", "windows", "start.pyw"), "render", "characters", "--test", "--only", "mandy|vicki", "--quality", "light", "--out", str(place / "o")],
                       capture_output=True, text=True, encoding="utf-8", timeout=240, stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": os.path.join(HERE, "..")})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Finished." in r.stdout and not r.stderr


def test_as_many_at_once_as_the_memory_allows(place, monkeypatch):
    from junkyard import game
    monkeypatch.setattr(render.os, "cpu_count", lambda: 16)
    run = render.Run("characters", str(place / "out"), six.Six(str(place / "game"), FAKE, str(place / "data" / "sixng"), tidy=False), 1, "light", 0, False)
    assert (run.workers, run.most) == (2, 4)
    clock = [time.monotonic()]
    monkeypatch.setattr(render.time, "monotonic", lambda: clock[0])
    said = []
    for free in (9, 9, 9, 9, 2, 1, 1, 1, 1, 0):
        monkeypatch.setattr(game, "free_memory", lambda f=free: f << 30)
        run.balance()
        clock[0] += 61
        said.append(run.workers)
    assert said == [2, 3, 4, 4, 4, 3, 2, 1, 1, 1]
    # and the ones that aren't at work now stand by, without holding up the end
    monkeypatch.undo()
    run = render.Run("characters", str(place / "out"), run.six, 1, "light", 0, False)
    run.most, run.workers = 3, 1
    seen, busy = [], [0]

    def make(k):
        busy[0] += 1
        seen.append((k, busy[0]))
        time.sleep(0.05)
        busy[0] -= 1
        return {"state": "none", "why": ""}
    run.all([(str(k), str(k), lambda k=k: make(k)) for k in range(6)])
    assert sorted(k for k, _ in seen) == list(range(6)) and max(n for _, n in seen) == 1


def test_every_name_is_in_one_part():
    for n in ("cs_mandy", "cs_abe", "cs_0", "csb_x", "cab", "a_f_y", "ped_0x12345678", "ped_0xabcdef01", "ped_0xf0000000", "ped_0x88888888", "player_zero", "peter", "ped_a", "ped_0y", "0x1234", "mp_x", "cs-x", "pedx"):
        assert sum(bool(re.search(p, n, re.I)) for p in render.NAMES) == 1, n
