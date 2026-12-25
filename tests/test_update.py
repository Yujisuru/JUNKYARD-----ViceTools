"""The updater: which zip it takes, what it replaces, and that a fault leaves the old version as it was."""
import importlib.util
import json
import os
import sys
import zipfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "tools", "windows", "update.py")


def copy_of(folder, version, extra=()):
    """A small JUNKYARD folder with the updater in it, loaded from there."""
    for n, text in {"JUNKYARD.exe": f"exe {version}", "README.md": version, "app/python/python.exe": f"py {version}", f"app/python/only_{version}.txt": "x",
                    "app/junkyard/__init__.py": f'__version__ = "{version}"\n', "app/start.pyw": version, "docs/a.md": version, "Update JUNKYARD.bat": f"bat {version}", **dict(extra)}.items():
        at = folder.joinpath(*n.split("/"))
        at.parent.mkdir(parents=True, exist_ok=True)
        at.write_text(text)
    with open(SRC, encoding="utf-8") as f:
        (folder / "app" / "update.py").write_text(f.read().replace('GITHUB = "Yuji', 'GITHUB = "" and "Yuji'))  # the tests stay off the internet
    return folder


def load(folder):
    spec = importlib.util.spec_from_file_location(f"update_{abs(hash(str(folder)))}", folder / "app" / "update.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def zipped(folder, to, top="JUNKYARD/"):
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED) as z:
        for r, _, fs in os.walk(folder):
            for f in fs:
                p = os.path.join(r, f)
                z.write(p, top + os.path.relpath(p, folder).replace(os.sep, "/"))
    return to


@pytest.fixture
def place(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("JUNKYARD_DATA", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "project.json").write_text("mine")
    old = copy_of(tmp_path / "apps" / "JUNKYARD", "0.11.0", {"my notes.txt": "keep", "app/mine.txt": "keep"})
    return tmp_path, home / "Downloads", old


def make(tmp, version, to, **kw):
    f = tmp / f"src-{version}"
    if not f.exists():
        copy_of(f, version)
    return zipped(f, to, **kw)


def test_the_newest_zip_is_taken(place, monkeypatch, capsys):
    tmp, down, old = place
    u = load(old)
    assert u.main(["/y"]) == 1 and "No JUNKYARD zip was found" in capsys.readouterr().out
    make(tmp, "0.9.0", down / "JUNKYARD-0.9.0-Windows.zip")
    assert u.main(["/y"]) == 0 and "older" in capsys.readouterr().out
    make(tmp, "0.11.2", down / "JUNKYARD-0.11.2-Windows.zip")
    make(tmp, "0.11.10", down / "JUNKYARD-0.11.10-Windows (1).zip")
    (down / "JUNKYARD-0.12.0-Windows.zip").write_bytes((down / "JUNKYARD-0.11.2-Windows.zip").read_bytes()[:-50])  # still downloading
    make(tmp, "0.13.0", down / "JUNKYARD-0.13.0-source.zip", top="JUNKYARD/deep/er/still/")
    with zipfile.ZipFile(down / "JUNKYARD-0.14.0-source.zip", "w") as z:
        z.writestr("JUNKYARD/junkyard/__init__.py", '__version__ = "0.14.0"')
    assert u.newest_zip()[0] == "0.11.10"
    assert u.main(["/check"]) == 0 and "0.11.0 to 0.11.10" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda q: "n")
    assert u.main([]) == 2 and not os.path.exists(os.path.join(u.WORK, "new"))
    assert u.main(["/y"]) == u.GO_ON and u.version_of(os.path.join(u.WORK, "new")) == "0.11.10"
    assert u.version_of(old) == "0.11.0"  # nothing replaced yet


def test_a_zip_dropped_on_it(place, capsys):
    tmp, down, old = place
    u = load(old)
    z = make(tmp, "0.12.0", tmp / "else (1).zip")
    assert u.main([str(z), "/Y"]) == u.GO_ON
    bad = tmp / "bad.zip"
    bad.write_bytes(b"PK no")
    assert u.main([str(bad), "/y", "", ""]) == 1 and "isn't a JUNKYARD Windows zip" in capsys.readouterr().out


def test_replacing(place, capsys):
    tmp, down, old = place
    u = load(old)
    make(tmp, "0.12.0", down / "JUNKYARD-0.12.0-Windows.zip")
    assert u.main(["/y"]) == u.GO_ON
    new = load(__import__("pathlib").Path(u.WORK) / "new")
    assert new.main(["--finish", str(old) + os.sep + ".", "/nostart"]) == 0
    assert new.version_of(old) == "0.12.0" and (old / "JUNKYARD.exe").read_text() == "exe 0.12.0" and (old / "Update JUNKYARD.bat").read_text() == "bat 0.12.0"
    assert (old / "app/python/only_0.12.0.txt").exists() and not (old / "app/python/only_0.11.0.txt").exists()
    assert (old / "my notes.txt").read_text() == "keep" == (old / "app/mine.txt").read_text() and (tmp / "data" / "project.json").read_text() == "mine"
    back = old / "JUNKYARD-backup" / "0.11.0"
    assert os.listdir(old / "JUNKYARD-backup") == ["0.11.0"]
    assert (back / "JUNKYARD.exe").read_text() == "exe 0.11.0" and (back / "app/python/only_0.11.0.txt").exists()
    # the next update keeps only the version before it
    make(tmp, "0.13.0", down / "JUNKYARD-0.13.0-Windows.zip")
    u = load(old)
    assert u.main(["/y"]) == u.GO_ON and load(__import__("pathlib").Path(u.WORK) / "new").main(["--finish", str(old), "/nostart"]) == 0
    assert os.listdir(old / "JUNKYARD-backup") == ["0.12.0"] and u.version_of(old) == "0.13.0"


def files(folder):
    return {os.path.relpath(os.path.join(r, f), folder): open(os.path.join(r, f), "rb").read() for r, _, fs in os.walk(folder) for f in fs}


@pytest.mark.parametrize("where", ["copy", "old one in use", "half way"])
def test_a_fault_leaves_the_old_one(place, monkeypatch, capsys, where):
    tmp, down, old = place
    u = load(old)
    make(tmp, "0.12.0", down / "JUNKYARD-0.12.0-Windows.zip")
    assert u.main(["/y"]) == u.GO_ON
    new = load(__import__("pathlib").Path(u.WORK) / "new")
    before = files(old)
    monkeypatch.setattr(new.time, "sleep", lambda s: None)
    if where == "copy":
        real, n = new.copy_file, []
        monkeypatch.setattr(new, "copy_file", lambda a, b: n.append(1) or (real(a, b) if len(n) < 5 else (_ for _ in ()).throw(OSError("disk full"))))
    else:
        real = new.os.replace
        stop = os.path.join("app", "junkyard") if where == "old one in use" else os.path.join("new", "app", "junkyard")

        def replace(a, b):
            if str(a).endswith(stop):
                raise PermissionError("in use")
            real(a, b)
        monkeypatch.setattr(new.os, "replace", replace)
    assert new.main(["--finish", str(old), "/nostart"]) == 1 and "still in its place" in capsys.readouterr().out
    monkeypatch.undo()
    assert files(old) == before


def test_a_zip_that_points_outside(place, capsys):
    tmp, down, old = place
    u = load(old)
    z = make(tmp, "0.12.0", tmp / "evil.zip")
    with zipfile.ZipFile(z, "a") as f:
        f.writestr("JUNKYARD/../../../out.txt", "x")
    assert u.main([str(z), "/y"]) == 1 and "points outside" in capsys.readouterr().out
    assert not list(tmp.rglob("out.txt")) and u.version_of(old) == "0.11.0"


def test_from_github(place, capsys):
    tmp, down, old = place
    u = load(old)
    assert u.repo() == u.GITHUB
    (old / "update-from.txt").write_text("off\n")
    assert u.repo() is None
    (old / "update-from.txt").write_text("https://github.com/some-one/JUNKYARD\n")
    assert u.repo() == "some-one/JUNKYARD"
    z = make(tmp, "0.12.0", tmp / "z.zip")
    data = z.read_bytes()
    sha = __import__("hashlib").sha256(data).hexdigest()
    rows = [{"draft": True, "assets": [{"name": "JUNKYARD-9.0.0-Windows.zip", "browser_download_url": "https://x/9"}]},
            {"assets": [{"name": "JUNKYARD-0.12.0-Windows.zip", "browser_download_url": "https://x/12", "size": len(data), "digest": "sha256:" + sha}, {"name": "JUNKYARD-0.12.0-source.zip", "browser_download_url": "https://x/s"}]},
            {"assets": [{"name": "JUNKYARD-0.11.5-Windows.zip", "browser_download_url": "https://x/11"}]}]

    def get(url, to, kind=""):
        with open(to, "wb") as f:
            f.write(json.dumps(rows).encode() if "api.github.com/repos/some-one/JUNKYARD" in url else data)

    os.makedirs(u.WORK)
    rel = u.newest_release("some-one/JUNKYARD", get)
    assert rel[:2] == ("0.12.0", "https://x/12")
    assert u.look_in(u.download(rel, get))[0] == "0.12.0"
    with pytest.raises(u.Stop, match="SHA-256"):
        u.download((*rel[:3], "0" * 64, rel[4]), get)
    with pytest.raises(u.Stop, match="cut short"):
        u.download((*rel[:2], 5, *rel[3:]), get)


def test_it_closes_the_app(place, tmp_path):
    sys.path.insert(0, os.path.join(HERE, ".."))
    from junkyard import server
    tmp, down, old = place
    u = load(old)
    a = server.App(str(tmp / "data"))
    srv = server.serve(a, 0)
    (tmp / "data" / "running.json").write_text(json.dumps({"port": srv.server_address[1], "token": a.token}))
    a.job = server.Job("install")
    with pytest.raises(u.Stop, match="in the middle"):
        u.close_app()
    assert not a.quit.is_set()
    a.job.done = True
    u.close_app()
    assert a.quit.wait(3)
    srv.shutdown()
    srv.server_close()
    u.close_app()  # nobody there: no fault


def test_it_covers_the_whole_folder():
    """Whatever make_windows.py puts at the top is in the updater's list."""
    with open(os.path.join(HERE, "..", "tools", "make_windows.py"), encoding="utf-8") as f:
        text = f.read()
    spec = importlib.util.spec_from_file_location("update_src", SRC)
    u = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(u)
    for n in __import__("re").findall(r'"([^"/]+\.(?:txt|md|cmd|bat|exe|pyw))"|"(LICENSE)"', text.split("ignore = shutil")[1].split("lic = ")[0]):
        n = n[0] or n[1]
        assert n in u.OURS or f"app/{n}" in u.OURS, n


def release(feed, version, data, name="JUNKYARD-{}-Windows.zip", **more):
    """A folder that stands for GitHub (JUNKYARD_UPDATE_FEED), with one release."""
    feed.mkdir(exist_ok=True)
    name = name.format(version)
    (feed / name).write_bytes(data)
    row = {"name": name, "browser_download_url": f"https://github.com/x/y/releases/download/v{version}/{name}", "size": len(data), "digest": "sha256:" + __import__("hashlib").sha256(data).hexdigest(), **more}
    (feed / "releases.json").write_text(json.dumps([{"tag_name": f"v{version}", "assets": [row]}]))
    return feed


@pytest.fixture
def github(place, monkeypatch):
    tmp, down, old = place
    monkeypatch.setenv("JUNKYARD_UPDATE_FEED", str(tmp / "feed"))
    u = load(old)
    monkeypatch.setattr(u, "GITHUB", "some-one/JUNKYARD")
    return tmp, down, old, u


def test_straight_from_the_release(github, monkeypatch, capsys):
    tmp, down, old, u = github
    make(tmp, "0.11.5", down / "JUNKYARD-0.11.5-Windows.zip")  # what lies in Downloads doesn't matter when GitHub answers
    release(tmp / "feed", "0.12.0", make(tmp, "0.12.0", tmp / "z.zip").read_bytes())
    assert u.main(["/check"]) == 0
    said = capsys.readouterr().out
    assert "github.com/some-one/JUNKYARD" in said and "to update 0.11.0 to 0.12.0" in said and "0.11.5" not in said
    asked = []
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or "n")
    assert u.main([]) == 2 and "ViceTools from 0.11.0 to 0.12.0" in asked[0] and not (tmp / "data" / "update" / "new").exists()
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or "y")
    assert u.main([]) == u.GO_ON and len(asked) == 2  # asked once, not again after the download
    said = capsys.readouterr().out
    assert "matches the release's SHA-256" in said and u.version_of(os.path.join(u.WORK, "new")) == "0.12.0"
    assert not [n for n in os.listdir(u.WORK) if n.endswith(".zip")]


def test_nothing_newer_on_github(github, capsys):
    tmp, down, old, u = github
    release(tmp / "feed", "0.11.0", b"never read")
    assert u.main(["/y"]) == 0
    said = capsys.readouterr().out
    assert "newest one already" in said and "drag it" not in said
    make(tmp, "0.12.0", down / "JUNKYARD-0.12.0-Windows.zip")
    assert u.main(["/y"]) == 0 and "drag it onto this file" in capsys.readouterr().out  # told, not taken


def test_when_github_has_nothing(github, capsys):
    tmp, down, old, u = github
    assert u.main(["/y"]) == 1 and "https://github.com/some-one/JUNKYARD/releases" in capsys.readouterr().out  # no internet
    (tmp / "feed").mkdir()
    (tmp / "feed" / "releases.json").write_text("[]")
    assert u.main(["/y"]) == 1 and "no Windows download on that page yet" in capsys.readouterr().out
    make(tmp, "0.12.0", down / "JUNKYARD-0.12.0-Windows.zip")
    assert u.main(["/y"]) == u.GO_ON and (down / "JUNKYARD-0.12.0-Windows.zip").exists()  # a zip of the player's stays


def test_a_download_that_was_changed(github, capsys):
    tmp, down, old, u = github
    release(tmp / "feed", "0.12.0", make(tmp, "0.12.0", tmp / "z.zip").read_bytes(), digest="sha256:" + "0" * 64)
    assert u.main(["/y"]) == 1 and "doesn't match" in capsys.readouterr().out and u.version_of(old) == "0.11.0"


def test_a_file_with_another_name(github):
    tmp, down, old, u = github
    release(tmp / "feed", "0.12.0", b"x", name="JUNKYARD.Windows.zip")
    os.makedirs(u.WORK)
    assert u.newest_release("some-one/JUNKYARD")[0] == "0.12.0"
    release(tmp / "feed", "0.12.0", b"x", name="JUNKYARD-{}-macOS.zip")
    assert u.newest_release("some-one/JUNKYARD") is None


def test_when_github_was_asked_too_often(github):
    tmp, down, old, u = github
    os.makedirs(u.WORK)

    def get(url, to, kind="", more=()):
        if "api.github.com" in url:
            raise u.Stop("The download didn't work: curl: (22) The requested URL returned error: 403")
        assert url == "https://github.com/a/b/releases/latest"
        return "https://github.com/a/b/releases/tag/v0.12.0"
    assert u.newest_release("a/b", get)[:2] == ("0.12.0", "https://github.com/a/b/releases/download/v0.12.0/JUNKYARD-0.12.0-Windows.zip")

    def gone(url, to, kind="", more=()):
        raise u.Stop("The download didn't work: curl: (6) Could not resolve host")
    with pytest.raises(u.Stop, match="resolve"):
        u.newest_release("a/b", gone)


@pytest.mark.skipif(not os.environ.get("JUNKYARD_NET"), reason="goes on the internet: set JUNKYARD_NET=1")
def test_curl_and_the_real_github(place, monkeypatch):
    """The system's own curl, GitHub's way to its files, and a file whose SHA-256 is known."""
    tmp, down, old = place
    u = load(old)
    os.makedirs(u.WORK)
    url = "https://github.com/0x000NULL/vicerpf-modloader/releases/download/v0.2.5/vicerpf_mods.dll"
    at = u.download(("0.2.5", url, 0, "345c13d16087f68435574a35525fad9b110b6db51bbcfe0513bc300c277df789", "vicerpf_mods.dll"))
    assert os.path.getsize(at) > 10000
    end = u.curl("https://github.com/0x000NULL/vicerpf-modloader/releases/latest", str(tmp / "l.html"), "text/html", ("-w", "%{url_effective}"))
    assert "/releases/tag/v" in end
    with pytest.raises(u.Stop, match="404"):
        u.curl("https://github.com/0x000NULL/vicerpf-modloader/releases/download/v0.0.0/none", str(tmp / "n"))


@pytest.mark.skipif(os.name != "nt", reason="runs the real .bat")
def test_the_bat_itself(place):
    """Update JUNKYARD.bat on a real Windows, from a double-click to the new version in its place."""
    import shutil
    import subprocess
    tmp, down, old = place
    py = tmp / "py"
    skip = shutil.ignore_patterns("test", "tests", "site-packages", "idlelib", "tkinter", "ensurepip", "__pycache__", "turtledemo", "lib2to3")
    shutil.copytree(os.path.join(sys.base_prefix, "Lib"), py / "Lib", ignore=skip)
    shutil.copytree(os.path.join(sys.base_prefix, "DLLs"), py / "DLLs")
    for n in os.listdir(sys.base_prefix):
        if n.lower().endswith(".dll") or n.lower() == "python.exe":
            shutil.copy(os.path.join(sys.base_prefix, n), py)
    for n in ("zlib.dll", "vcruntime140.dll", "python312.dll"):  # the .bat looks for them before it starts Python; the Python of these tests keeps zlib elsewhere
        if not (py / n).exists():
            (py / n).write_bytes(b"")
    here = tmp / "My Apps (new) & more"
    for v, at in (("0.21.0", here / "JUNKYARD"), ("0.22.0", tmp / "n")):
        copy_of(at, v, {"my notes.txt": "keep"} if v == "0.21.0" else {})
        shutil.rmtree(at / "app" / "python")
        shutil.copytree(py, at / "app" / "python")
        shutil.copy(os.path.join(HERE, "..", "tools", "windows", "Update JUNKYARD.bat"), at)
    for at in (here / "JUNKYARD", tmp / "n"):  # the real address in it; what answers is the folder "feed"
        shutil.copy(SRC, at / "app" / "update.py")
    release(tmp / "feed", "0.22.0", zipped(tmp / "n", tmp / "n.zip").read_bytes())
    env = {**os.environ, "JUNKYARD_UPDATE_FEED": str(tmp / "feed")}
    go = lambda *a: subprocess.run(["cmd", "/d", "/c", "Update JUNKYARD.bat", *a, "/nopause"], cwd=here / "JUNKYARD", env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)  # noqa: E731
    r = go("/check")
    assert "to update 0.21.0 to 0.22.0" in r.stdout and "Yujisuru" in r.stdout, r.stdout + r.stderr
    r = go("/y")
    assert r.returncode == 0 and "Done: 0.21.0 is now 0.22.0" in r.stdout, r.stdout + r.stderr
    old = here / "JUNKYARD"
    assert (old / "README.md").read_text() == "0.22.0" and (old / "my notes.txt").read_text() == "keep" and (old / "JUNKYARD-backup" / "0.21.0" / "README.md").read_text() == "0.21.0"
    assert "newest one already" in go("/y").stdout


def listed(folder):
    """As the downloads are made: with the list of their files."""
    spec = importlib.util.spec_from_file_location("parts_list", os.path.join(HERE, "..", "tools", "parts_list.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.write(str(folder))
    return folder


def test_missing_files_come_back(github, capsys):
    tmp, down, old, u = github
    listed(copy_of(tmp / "n", "0.11.0"))
    release(tmp / "feed", "0.11.0", zipped(tmp / "n", tmp / "n.zip").read_bytes())
    assert u.main(["/y"]) == 0 and "newest one already" in capsys.readouterr().out  # no list in this copy: nothing to compare
    listed(old)
    assert u.lost(str(old)) == []
    os.remove(old / "app" / "start.pyw")
    (old / "README.md").write_text("cut o")
    assert u.main(["/check"]) == 0
    said = capsys.readouterr().out
    assert "2 of its files are missing or damaged here" in said and "app/start.pyw" in said
    assert u.main(["/y"]) == u.GO_ON
    new = load(__import__("pathlib").Path(u.WORK) / "new")
    assert new.finish(str(old), start=False) == 0 and u.lost(str(old)) == [] and (old / "app" / "start.pyw").exists()


def test_an_antivirus_that_takes_a_file(place, monkeypatch, capsys):
    tmp, down, old = place
    n = load(listed(copy_of(tmp / "n", "0.12.0")))
    real, bad = n.copy_file, "python.exe"

    def copy_file(a, b):
        real(a, b)
        if b.endswith(bad):
            os.remove(b)
    monkeypatch.setattr(n, "copy_file", copy_file)
    assert n.main(["--finish", str(old), "/nostart"]) == 1
    said = capsys.readouterr().out
    assert bad in said and "antivirus" in said and "old version is still in its place" in said and n.version_of(str(old)) == "0.11.0"


def test_the_old_name_goes(place):
    tmp, down, old = place
    (old / "VRC2GTAVI.exe").write_text("x")
    (old / "app" / "vrc2gtavi").mkdir()
    (old / "Update VRC2GTAVI.bat").write_text("rem  VRC2GTAVI - updater")
    (old / "VRC2GTAVI-backup").mkdir()
    n = load(listed(copy_of(tmp / "n", "0.12.0")))
    assert n.main(["--finish", str(old), "/nostart"]) == 0
    left = [os.path.join(r, x) for r, ds, fs in os.walk(old) for x in ds + fs if "vrc2gtavi" in x.lower() and "JUNKYARD-backup" not in r]
    assert left == []
