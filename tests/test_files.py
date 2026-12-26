"""The helper that gives the game the rebuilt archives when a launcher starts its mods after the game (larp-more-better): run in a pretend
launcher that does things in the same order (needs mingw, and Wine off Windows)."""
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
CC = shutil.which("x86_64-w64-mingw32-gcc")
WINE = next((w for w in ("/usr/lib/wine/wine64", shutil.which("wine64"), shutil.which("wine")) if w and os.path.exists(w)), None)
pytestmark = pytest.mark.skipif(not CC or (os.name != "nt" and not WINE), reason="needs mingw-w64 and Wine")
OURS = "ours: packs"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("files")
    for a in (["-shared", "-O2", "-s", "-static", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type", os.path.join(HERE, "..", "tools", "windows", "files", "files.c"), "-o", out / "JUNKYARD-files.dll"],
              ["-shared", "-O1", "-static", os.path.join(HERE, "files", "title.c"), "-o", out / "title.dll"],
              ["-shared", "-O1", "-static", "-DTWICE", os.path.join(HERE, "files", "title.c"), "-o", out / "twice.dll"],
              ["-shared", "-O1", "-static", "-DOTHER", os.path.join(HERE, "files", "title.c"), "-o", out / "other.dll"],
              ["-shared", "-O2", "-static", os.path.join(HERE, "files", "loader.c"), "-o", out / "vicerpf_mods.dll"],
              ["-municode", "-O2", "-static", os.path.join(HERE, "files", "launcher.c"), "-o", out / "larp.exe"],
              ["-municode", "-O2", "-static", "-DNATIVE", os.path.join(HERE, "files", "launcher.c"), "-o", out / "native.exe"]):
        subprocess.run([CC, *map(str, a)], check=True)
    return out


@pytest.fixture
def run(built, tmp_path):
    mods, game, cache = tmp_path / "larp (ü)" / "mods", tmp_path / "GTA 6", tmp_path / "cache"
    for d in (mods / "rpf" / "data" / "ttdb" / "peds", game / "data" / "ttdb" / "peds", mods / "rpf" / "data" / "ui", game / "data" / "ui", game / "pack" / "data" / "ui", game / "copy", cache):
        d.mkdir(parents=True)

    def go(how="late", title="title.dll", helper=True, rebuilt=True, exe="game_scarlett_master.exe", program="larp.exe", **env):
        for d, who in ((game, "the game's"), (mods / "rpf", "ours")):
            (d / "packs.rpf").write_text(f"{who}: packs")
            (d / "data" / "ui" / "a.ttpf").write_text(f"{who}: store")
            (d / "data" / "ttdb" / "peds" / "ttdb_peds_3_3.ttpf").write_text(f"{who}: pictures")
            (d / "cut.rpf").write_bytes(b"the game's: cut" if d == game else bytes(5000))
        (game / "pack" / "data" / "ui" / "a.ttpf").write_text("the game's: other store")
        (game / "common.rpf").write_text("the game's: common")
        (game / "copy" / "packs.rpf").write_text("a copy")
        (game / exe).write_bytes(b"MZ")
        if not rebuilt:
            shutil.rmtree(mods / "rpf")
        shutil.copy(built / title, cache / "larp-image-0123456789abcdef.dll")
        shutil.copy(built / "vicerpf_mods.dll", mods)
        if helper:
            shutil.copy(built / "JUNKYARD-files.dll", mods)
        z = (lambda p: str(p)) if os.name == "nt" else (lambda p: "Z:" + str(p).replace("/", "\\"))
        e = {**(os.environ if os.name == "nt" else {k: os.environ[k] for k in ("HOME", "PATH") if k in os.environ}), "LC_ALL": "C.UTF-8", "WINEDEBUG": "-all", "WINEPREFIX": os.environ.get("WINEPREFIX", "/tmp/wineprefix"), **env}
        r = subprocess.run([*([] if os.name == "nt" else [WINE]), str(built / program), "run", how, z(cache / "larp-image-0123456789abcdef.dll"), z(mods), z(game / exe)], capture_output=True, timeout=120, env=e)
        text = r.stdout.decode("utf-8", "replace").replace("\r", "")
        assert text.endswith("done\n") and "busy, 0 failed" in text, text + r.stderr.decode("utf-8", "replace")
        log = mods / "JUNKYARD-files.log"
        return dict(x.split(": ", 1) for x in text.splitlines() if ": " in x), log.read_text(encoding="utf-8") if log.exists() else "", mods

    return go


def test_mods_after_the_game(run):
    """What larp-more-better does. Without the helper nothing of ours is ever opened."""
    got, _, mods = run(helper=False)
    assert got["packs"] == "the game's: packs" and got["signature looked at"] == "1" and "game image at" not in (mods / "vicerpf_mods.log").read_text()
    got, log, mods = run()
    for k in ("packs", "packs, long path", "packs, other letters", "packs, through a dot", "packs, CreateFile2"):
        assert got[k] == OURS, k
    assert got["signature looked at"] == "0" and got["size"] == str(len(OURS)) and got["store"] == "ours: store" and got["pictures"] == "ours: pictures"
    assert got["packs, DirectStorage"] == OURS and got["pictures, DirectStorage"] == "ours: pictures"
    assert got["packs, to write"] == got["packs, DirectStorage to write"] == got["packs, when ours is gone"] == "the game's: packs" and got["another folder's packs, DirectStorage"] == "a copy"
    assert (got["store of the same name"], got["untouched"], got["another folder's packs"], got["cut off"]) == ("the game's: other store", "the game's: common", "a copy", "the game's: cut")
    assert "too late for vicerpf's loader. 3 rebuilt files:" in log and "\n  packs.rpf\n" in log and "not used, it is empty or cut off: cut.rpf" in log and "ready: " in log and "did not open (error 2): the game gets its own" in log
    from junkyard import launchers
    x = launchers.loader_said(str(mods))
    assert x["packs"] and x["opened"] and not x["refused"] and not x["late"] and not x["left"]


@pytest.mark.parametrize("letter", ["x", "\\", "1"])
def test_what_the_launcher_left_in_its_memory(run, letter):
    """Issue 2 on GitHub: under larp-more-better the clothes had other clothes' pictures. The helper took what was left on the stack for a
    path that was too long and passed over the folder with the pictures, or over everything, by chance."""
    got, log, mods = run(LEFT=letter)
    assert got["packs"] == OURS and got["pictures"] == "ours: pictures" and "  data\\ttdb\\peds\\ttdb_peds_3_3.ttpf\n" in log and "too long" not in log
    (mods / "rpf" / "data" / "more.ttpf").write_text("new since then")
    from junkyard import launchers
    assert launchers.loader_said(str(mods))["left"] == ["data\\more.ttpf"]


def test_the_game_as_a_program_of_its_own(run):
    """larp-more-better 0.9.0 makes the game into its own larp.exe. vicerpf's loader does get hold of that one, and its DirectStorage opens the archives past it."""
    from junkyard import launchers
    got, _, _ = run("none", program="native.exe", helper=False, GOT_IT="1")
    assert got["packs, DirectStorage"] == "the game's: packs" and got["signature looked at"] == "1"
    got, log, mods = run("none", program="native.exe", GOT_IT="1")
    assert got["packs"] == got["packs, DirectStorage"] == OURS and got["pictures, DirectStorage"] == "ours: pictures" and got["signature looked at"] == "0"
    assert "ways that vicerpf's loader doesn't see. 3 rebuilt files:" in log and "not covered" not in log and "(by another way)" in log
    x = launchers.loader_said(str(mods))
    assert x["packs"] and x["opened"] and not x["refused"] and not x["late"] and not x["left"]


def test_the_program_has_another_name(run):
    got, log, _ = run(exe="gta.exe")
    assert got["packs"] == OURS and "GTA 6" in log.split("the game's folder: ")[1].splitlines()[0]


def test_where_the_loader_works(run):
    """larp and VIctory load the mods first: the helper leaves it to vicerpf's loader."""
    got, log, _ = run(how="early")
    assert got["packs"] == "the game's: packs" and got["signature looked at"] == "1" and "not needed: this launcher starts its mods before the game" in log
    got, log, _ = run(how="none")
    assert got["packs"] == "the game's: packs" and "not needed" in log


def test_a_game_version_nobody_knows(run):
    """A rebuilt archive would stop the game when its signature is looked at, so then the game keeps its own."""
    for title in ("other.dll", "twice.dll"):
        got, log, mods = run(title=title)
        assert got["packs"] == "the game's: packs" and got["signature looked at"] == "1" and "archive signature switch not found" in log
        from junkyard import launchers
        assert launchers.loader_said(str(mods))["refused"]


def test_nothing_to_give(run):
    got, log, _ = run(rebuilt=False)
    assert got["packs"] == "the game's: packs" and got["signature looked at"] == "1" and "0 rebuilt files" in log
