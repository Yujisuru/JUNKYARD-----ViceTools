"""Up to 0.19 the app was called VRC2GTAVI. Nobody loses a mod, a setting or an install over that."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from junkyard import __version__, alert, app, files, game, launchers, project  # noqa: E402

from .test_update import copy_of, load, zipped  # noqa: E402


def test_a_players_folder_of_the_old_name_stays_in_use(tmp_path, monkeypatch):
    for k in ("JUNKYARD_DATA", "VRC2GTAVI_DATA"):
        monkeypatch.delenv(k, raising=False)
    for k in ("XDG_DATA_HOME", "LOCALAPPDATA", "HOME", "USERPROFILE"):
        monkeypatch.setenv(k, str(tmp_path))
    mac = sys.platform == "darwin"
    top, new, old = tmp_path / "Library" / "Application Support" if mac else tmp_path, *(("JUNKYARD", "VRC2GTAVI") if mac or os.name == "nt" else ("junkyard", "vrc2gtavi"))
    assert project.data_folder() == str(top / new)
    (top / old).mkdir(parents=True)
    assert project.data_folder() == str(top / old)
    (top / new).mkdir()
    assert project.data_folder() == str(top / new)
    monkeypatch.setenv("VRC2GTAVI_DATA", "/given/before")
    assert project.data_folder() == "/given/before"
    # the updater looks for it in the same way
    u = load(copy_of(tmp_path / "copy", "0.20.0"))
    assert u.data_folder() == "/given/before"
    monkeypatch.delenv("VRC2GTAVI_DATA")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert u.data_folder() == str(tmp_path / "local" / "JUNKYARD")
    (tmp_path / "local" / "VRC2GTAVI").mkdir(parents=True)
    assert u.data_folder() == str(tmp_path / "local" / "VRC2GTAVI")


def test_the_installed_mod_is_the_same_one():
    assert game.MOD_NAME == "vrc2gtavi"  # another name would put a second mod beside the first


@pytest.fixture
def mods(tmp_path, monkeypatch):
    m = tmp_path / "mods"
    m.mkdir()
    for n in ("ViceHook.dll", "VRC2GTAVI.asi", "VRC2GTAVI-files.dll"):
        (m / n).write_bytes(b"old " + n.encode())
    (m / "VRC2GTAVI.txt").write_text("L|A|B|0505c0fb|Top|O\n")
    (m / "VRC2GTAVI.ini").write_text("keep=1\n")
    (m / "VRC2GTAVI.log").write_text("  L A (0505c0fb): worn\n")
    (m / "VRC2GTAVI-files.log").write_text("too late for vicerpf's loader\n  packs.rpf\nopen X:\\packs.rpf\n  -> Y:\\packs.rpf\n")
    for mod, name in ((alert, "JUNKYARD.asi"), (files, "JUNKYARD-files.dll")):
        (tmp_path / name).write_bytes(b"new " + name.encode())
        monkeypatch.setattr(mod, "FROM", str(tmp_path / name))
    return m


def test_the_files_in_the_mods_folder_get_the_new_name(mods):
    names = lambda: sorted(p.name for p in mods.iterdir())  # noqa: E731
    assert alert.there(str(mods)) and files.there(str(mods)) and launchers.loader_said(str(mods))["opened"]
    alert.rename(str(mods))
    assert files.put(str(mods))
    assert names() == ["JUNKYARD-files.dll", "JUNKYARD-files.log", "JUNKYARD.asi", "JUNKYARD.ini", "JUNKYARD.log", "JUNKYARD.txt", "ViceHook.dll"]  # never two of them
    assert (mods / "JUNKYARD.asi").read_bytes().startswith(b"new") and (mods / "JUNKYARD.ini").read_text() == "keep=1\n"
    assert alert.found(str(mods)) == {"0505c0fb": "worn"} and launchers.loader_said(str(mods))["opened"]
    alert.take(str(mods))
    files.take(str(mods))
    assert names() == ["ViceHook.dll"]


def test_undo_takes_the_old_ones_out_too(mods):
    alert.take(str(mods))
    files.take(str(mods))
    assert [p.name for p in mods.iterdir()] == ["ViceHook.dll"]


def test_nothing_changes_while_the_game_has_them_open(mods, monkeypatch):
    before = {p.name: p.read_bytes() for p in mods.iterdir()}

    def locked(p):
        raise PermissionError(32, "in use", p)
    monkeypatch.setattr(files.os, "remove", locked)
    for f in (alert.rename, files.put):
        with pytest.raises(OSError):
            f(str(mods))
    assert {p.name: p.read_bytes() for p in mods.iterdir()} == before


def old_copy(folder, version="0.19.0"):
    """A folder as 0.19 left it, with its files' names."""
    for n, text in {"VRC2GTAVI.exe": "exe", "ViceTools.exe": "exe", "Start VRC2GTAVI.cmd": "app\\start.pyw", "Update VRC2GTAVI.bat": "rem  VRC2GTAVI - updater", "README.md": version, "app/python/python.exe": "py",
                    "app/vrc2gtavi/__init__.py": f'__version__ = "{version}"\n', "app/start.pyw": version, "app/update.py": "old", "my notes.txt": "mine"}.items():
        at = folder.joinpath(*n.split("/"))
        at.parent.mkdir(parents=True, exist_ok=True)
        at.write_text(text)
    return folder


STUB = {"VRC2GTAVI.exe": "exe", "app/vrc2gtavi/__init__.py": '"""renamed to JUNKYARD: ..."""\n__version__ = "0.20.0"\n', "Start JUNKYARD.cmd": "app\\start.pyw"}


def test_the_update_from_the_old_name(tmp_path, capsys):
    dest, new = old_copy(tmp_path / "VRC2GTAVI"), copy_of(tmp_path / "new", "0.20.0", STUB)
    u = load(new)
    assert u.main(["--finish", str(dest), "/nostart"]) == 0 and "0.19.0 is now 0.20.0" in capsys.readouterr().out
    left = sorted(str(p.relative_to(dest)).replace(os.sep, "/") for p in dest.rglob("*") if p.is_file() and "backup" not in str(p.relative_to(dest)))
    assert u.version_of(dest) == "0.20.0" and not any("VRC2GTAVI" in n and not n.endswith(".bat") or "vrc2gtavi" in n for n in left), left
    assert (dest / "my notes.txt").read_text() == "mine" and (dest / "JUNKYARD.exe").exists() and (dest / "Update JUNKYARD.bat").exists()
    kept = dest / "VRC2GTAVI-backup" / "0.19.0"  # where the .bat that is running looks
    assert (kept / "VRC2GTAVI.exe").exists() and (kept / "app" / "vrc2gtavi" / "__init__.py").exists() and (kept / "Update VRC2GTAVI.bat").exists() and not (dest / "VRC2GTAVI-backup" / "unfinished.txt").exists()
    # the next one is an ordinary update, and the first name's backup goes
    v = load(copy_of(tmp_path / "newer", "0.21.0"))
    assert v.main(["--finish", str(dest), "/nostart"]) == 0
    assert (dest / "JUNKYARD-backup" / "0.20.0" / "JUNKYARD.exe").exists() and not (dest / "VRC2GTAVI-backup").exists() and (dest / "my notes.txt").exists()


def test_a_fault_leaves_the_old_name_as_it_was(tmp_path, monkeypatch, capsys):
    dest, new = old_copy(tmp_path / "VRC2GTAVI"), copy_of(tmp_path / "new", "0.20.0", STUB)
    before = {str(p.relative_to(dest)): p.read_bytes() for p in dest.rglob("*") if p.is_file()}
    u = load(new)
    real = u.move

    def move(a, b):
        if a.endswith("start.pyw") and "new" in a:
            raise OSError("in use")
        real(a, b)
    monkeypatch.setattr(u, "move", move)
    assert u.main(["--finish", str(dest), "/nostart"]) == 1 and "still in its place" in capsys.readouterr().out
    after = {str(p.relative_to(dest)): p.read_bytes() for p in dest.rglob("*") if p.is_file()}
    assert {k: v for k, v in after.items() if "backup" not in k} == before


def test_the_first_start_forgets_the_old_name(tmp_path):
    f = copy_of(tmp_path / "JUNKYARD", "0.20.0", {**STUB, "Update VRC2GTAVI.bat": "@echo off\nrem  VRC2GTAVI - updater\n", "Start VRC2GTAVI.cmd": "app\\start.pyw", "VRC2GTAVI notes.txt": "mine"})
    app.forget_the_old_name(str(f))
    assert (f / "VRC2GTAVI.exe").exists()  # updated a moment ago: the .bat may still run
    for p in f.rglob("__init__.py"):
        os.utime(p, (time.time() - 3600,) * 2)
    app.forget_the_old_name(str(f))
    assert sorted(p.name for p in f.iterdir() if "VRC2GTAVI" in p.name) == ["VRC2GTAVI notes.txt"] and not (f / "app" / "vrc2gtavi").exists() and (f / "JUNKYARD.exe").exists()
    # a file of the player's that only has the name stays, and so does everything in a folder that isn't ours
    (f / "Update VRC2GTAVI.bat").write_text("echo mine")
    app.forget_the_old_name(str(f))
    assert (f / "Update VRC2GTAVI.bat").exists()
    other = old_copy(tmp_path / "other")
    app.forget_the_old_name(str(other))
    assert (other / "VRC2GTAVI.exe").exists()


def test_the_old_updater_knows_the_new_zip(tmp_path):
    """By the rules of 0.19's look_in and newest_zip, written down here as they were."""
    import re
    import zipfile
    f = copy_of(tmp_path / "f", "0.20.0", STUB)
    at = zipped(f, tmp_path / "JUNKYARD-0.20.0-Windows-was-VRC2GTAVI.zip")
    assert re.search(r"VRC2GTAVI.*\.zip$", os.path.basename(at), re.I)
    names, init = set(zipfile.ZipFile(at).namelist()), "app/vrc2gtavi/__init__.py"
    tops = [n[:-len(init)] for n in names if n.endswith(init) and n.count("/") <= 4]
    assert len(tops) == 1 and {tops[0] + x for x in ("VRC2GTAVI.exe", "app/python/python.exe", "app/update.py")} <= names
    assert load(f).look_in(str(at)) == ("0.20.0", "JUNKYARD/") and tuple(int(x) for x in __version__.split(".")) >= (0, 20, 0)


def test_an_open_vicetools_is_closed_for_an_update(tmp_path, monkeypatch):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from .test_vicetools import Tools
    asked = []

    class Old(BaseHTTPRequestHandler):  # ViceTools 0.19: no page for tasks, and the header of the first name
        def do_GET(self):
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not here")

        def do_POST(self):
            asked.append((self.path, self.headers["X-VRC2GTAVI"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), Old)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    home = tmp_path / "data" / "ViceTools"
    home.mkdir(parents=True)
    (home / "running.json").write_text(json.dumps({"port": srv.server_address[1], "token": "x"}))
    monkeypatch.setenv("JUNKYARD_DATA", str(tmp_path / "data"))
    u = load(copy_of(tmp_path / "new", "0.20.0", STUB))
    monkeypatch.setattr(u.time, "sleep", lambda s: None)
    assert u.main(["--finish", str(old_copy(tmp_path / "VRC2GTAVI")), "/nostart"]) == 0
    assert asked == [("/api/quit", "1")]
    srv.shutdown()
    # and the one of today
    t = Tools(tmp_path / "data")
    (home / "running.json").write_text(json.dumps({"port": t.port, "token": t.app.token}))
    u.close_app()
    assert t.app.quit.is_set()
    t.srv.shutdown()
