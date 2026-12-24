"""Linux and Mac: where the launchers are, the system's own windows, and the Linux package's updater."""
import importlib.util
import io
import os
import subprocess
import sys
import tarfile
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from junkyard import closet, dialog, game, launchers, server, six, system, wine  # noqa: E402
from vicetools import exchange, link  # noqa: E402

pytestmark = pytest.mark.skipif(os.name == "nt", reason="for Linux and Mac")
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="where Linux keeps things; a Mac has test_a_mac")


def touch(path, text="", when=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if when:
        os.utime(path, (when, when))
    return path


def prefix(at, user="steamuser", drives=()):
    (at / "drive_c" / "users" / "Public").mkdir(parents=True)
    local = at / "drive_c" / "users" / user / "AppData" / "Local"
    local.mkdir(parents=True)
    (at / "dosdevices").mkdir()
    for n, to in (("c:", "../drive_c"), ("z:", "/"), *drives):
        (at / "dosdevices" / n).symlink_to(to)
    return local


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    for n in ("WINEPREFIX", "XDG_DATA_HOME", "LOCALAPPDATA", "WINMAC_DIR", "LARP_MODS_DIR", "VICTORY_HOME", "DARNER_HOME"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setattr(wine, "programs", lambda: [])
    launchers._looked.clear()
    return h


# --- where the launchers are ---------------------------------------------------------------------------------------------

@linux_only
def test_every_kind_of_prefix(home, tmp_path):
    share, sd = home / ".local" / "share", tmp_path / "sdcard"
    prefix(share / "Steam" / "steamapps" / "compatdata" / "42" / "pfx")
    prefix(sd / "steamapps" / "compatdata" / "7" / "pfx")
    touch(share / "Steam" / "steamapps" / "libraryfolders.vdf", f'"libraryfolders"\n{{\n "1"\n {{\n  "path"\t\t"{sd}"\n }}\n}}\n')
    (home / ".steam").mkdir()
    (home / ".steam" / "steam").symlink_to(share / "Steam")  # Steam's own second name for the same folder
    for at in (home / ".wine", home / "Games" / "gta", home / "Games" / "Heroic" / "Prefixes" / "default" / "x", share / "bottles" / "bottles" / "Games", share / "larp" / "pfx",
               home / ".var" / "app" / "com.usebottles.bottles" / "data" / "bottles" / "bottles" / "B"):
        prefix(at, "me")
    got = wine.prefixes()
    assert len(got) == 8 == len({os.path.realpath(p) for p in got})
    assert wine.homes(str(home / ".wine")) == [(str(home / ".wine/drive_c/users/me/AppData/Local"), str(home / ".wine/drive_c/users/me/AppData/Roaming"))]  # not Public


@linux_only
def test_windows_paths(home, tmp_path):
    prefix(tmp_path / "p", drives=(("d:", str(tmp_path / "Big Drive")),))
    touch(tmp_path / "Big Drive" / "Larp" / "Bin" / "larp.exe")
    touch(tmp_path / "p" / "drive_c" / "Vice City" / "Vodka.exe")
    p = str(tmp_path / "p")
    assert wine.path_of(r"D:\larp\bin\LARP.exe", p) == str(tmp_path / "Big Drive/Larp/Bin/larp.exe")  # upper and lower case are one to Windows
    assert wine.path_of(r"\\?\C:\vice city\vodka.exe", p) == str(tmp_path / "p/drive_c/Vice City/Vodka.exe")
    assert wine.path_of(r"Z:\usr\bin", p) == os.path.realpath("/usr/bin") and wine.path_of("/usr/bin") == "/usr/bin"
    assert wine.path_of(r"E:\x", p) == "" == wine.path_of("larp.exe", p)


@linux_only
def test_the_launcher_that_is_used(home):
    now = time.time()
    pfx = home / ".local" / "share" / "Steam" / "steamapps" / "compatdata" / "42" / "pfx"
    local = prefix(pfx)
    assert launchers.spots() == []
    touch(local / "victory" / "mods" / "ViceHook.log", when=now - 9000)
    lmb = home / "Downloads" / "GTA VI" / "larp-more-better"
    touch(lmb / "larp-launcher.exe")
    touch(lmb / "mods" / "ViceHook.log", when=now - 50)
    rows = launchers.spots(fresh=True)
    assert [(r.name, r.mods, r.layer) for r in rows] == [("larp-more-better", str(lmb / "mods"), "larp"), ("VIctory, foxhound or Ocean Drive", str(local / "victory" / "mods"), "victory")]
    assert launchers.best(rows).name == "larp-more-better"
    # Kerosene's installer writes down where it went: here, or in the prefix with Windows' names
    other, third = home / "x" / "darner things" / "mods", pfx / "drive_c" / "Nerr"
    touch(other / "Kerosene.asi")
    touch(third / "Mods" / "Kerosene.asi")
    touch(home / ".local" / "share" / "Kerosene" / "installs.txt", f"darner|vd|darner|{other}\n")
    touch(local / "Kerosene" / "installs.txt", "Nerr|larp|C:\\Nerr|C:\\nerr\\mods\r\n")
    names = {r.mods: r.name for r in launchers.spots()}
    assert names[str(other)] == "darner" and names[str(third / "Mods")] == "Nerr"
    # the program that ran the game while the app was open, with its prefix
    b = launchers.best(launchers.spots(ran_with=f"{now:.0f}|{pfx}/drive_c/victory/victory.exe|{pfx}"))
    assert b.mods == str(local / "victory" / "mods")
    assert launchers.is_game(f"{pfx}/drive_c/victory/victory.exe|{pfx}") and not launchers.is_game(f"/a/larp-launcher.exe|{pfx}") and not launchers.is_game("/larp.exe/other.exe|/larp.exe")


@linux_only
def test_what_the_player_picks(home, tmp_path):
    p = tmp_path / "bottle"
    local = prefix(p, "crossover")
    touch(local / "victory" / "mods" / "Kerosene.asi")
    assert launchers.mods_in(str(p)) == str(local / "victory" / "mods")  # a whole prefix
    touch(tmp_path / "WinMac" / "target" / "release" / "winmac.exe")
    assert launchers.mods_in(str(tmp_path / "WinMac/target/release")) == str(tmp_path / "WinMac/target/release/mods")
    touch(tmp_path / "Larp" / "Mods" / "a.txt")
    assert launchers.mods_in(str(tmp_path / "Larp")) == str(tmp_path / "Larp" / "Mods")


def test_a_mac(home, monkeypatch):
    monkeypatch.setattr(wine, "MAC", True)
    bottle = prefix(home / "Library" / "Application Support" / "CrossOver" / "Bottles" / "GTA", "crossover")
    touch(bottle / "victory" / "mods" / "ViceHook.dll")
    touch(home / "WinMac-main" / "target" / "x86_64-pc-windows-gnu" / "release" / "winmac.exe")
    touch(home / "Downloads" / "secret" / "larp.exe")  # macOS would ask before letting an app look there
    rows = launchers.spots(fresh=True)
    assert [(r.name, r.menu) for r in rows] == [("VIctory, foxhound or Ocean Drive", True), ("WinMac", False)]
    assert rows[1].mods.endswith("release/mods") and not os.path.exists(rows[1].mods)  # shown, and made when it is chosen
    monkeypatch.setattr(wine.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"/sbin/launchd\nC:\\Program Files\\x\\larp.exe -a\n/Users/me/WinMac/target/release/winmac.exe run /g/game.exe\n"))
    assert [w[0] for w, _, _ in wine._mac()] == [r"C:\Program Files\x\larp.exe", "/Users/me/WinMac/target/release/winmac.exe"]


# --- programs and folders of the system --------------------------------------------------------------------------------------

def test_programs_for_another_system(tmp_path):
    win = touch(tmp_path / "w" / "vicerpf.exe", "MZ")
    assert game.find_vicerpf(str(win)) is None and game.find_vicerpf(str(tmp_path / "w")) is None
    assert "for Windows" in server._not_there("vicerpf", str(tmp_path / "w")) and "for Windows" in server._not_there("vicerpf", str(win))
    assert "isn't in" in server._not_there("sixng", str(tmp_path))
    mine = tmp_path / "l" / "vicerpf-v1-linux-x64" / "vicerpf"
    mine.parent.mkdir(parents=True)
    mine.write_bytes(b"\x7fELF..")
    mine.chmod(0o644)
    assert game.find_vicerpf(str(tmp_path / "l")) == str(mine) and os.access(mine, os.X_OK)  # a zip loses the mark that says it may run
    app = tmp_path / "SixNG.app" / "Contents" / "MacOS" / "sixng"
    app.parent.mkdir(parents=True)
    app.write_bytes(b"\xcf\xfa\xed\xfe")
    for picked in (tmp_path / "SixNG.app", tmp_path, app):
        assert six.find_six(str(picked)) == str(app)


@linux_only
def test_browser_folders(home):
    f = system.browser_folder
    assert f("/usr/bin/google-chrome", "/d/junkyard") == "/d/junkyard/window"
    assert f("/snap/bin/chromium", "/d/junkyard") == str(home / "snap/chromium/common/junkyard-window")
    assert f("/var/lib/flatpak/exports/bin/com.google.Chrome", "/d/junkyard/ViceTools") == str(home / ".var/app/com.google.Chrome/data/vicetools-window")


def test_the_app_menu(home, tmp_path):
    root = tmp_path / 'My "apps" 100% $x'
    touch(root / "JUNKYARD")
    touch(root / "ViceTools")
    made = system.add_to_menu(str(root))
    assert [os.path.basename(m) for m in made] == ["junkyard.desktop", "vicetools.desktop"]
    text = open(made[0], encoding="utf-8").read()
    assert "Exec=" in text and "100%%" in text and '\\\\"apps\\\\"' in text and "\\\\$x" in text
    assert system.add_to_menu(str(tmp_path)) == []


def test_blender(tmp_path, monkeypatch):
    exe = touch(tmp_path / "Blender.app" / "Contents" / "MacOS" / "Blender")
    assert system.is_blender(str(tmp_path / "Blender.app/")) == str(exe) == system.is_blender(f'"{exe}"')
    assert system.is_blender(str(touch(tmp_path / "blender-4.2.tar.xz"))) == "" == system.is_blender("/bin/sh")
    assert exchange.find_blender(str(exe)) == str(exe)


def tool(folder, name, code):
    p = touch(folder / name, f"#!{sys.executable}\nimport sys\n{code}")
    p.chmod(0o755)


def test_the_file_window(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setattr(dialog, "plain", lambda what: "plain")
    (tmp_path / "bin").mkdir()
    assert dialog.linux("game") == "plain"  # neither is there
    note = tmp_path / "said.txt"
    tool(tmp_path / "bin", "zenity", f"open({str(note)!r}, 'w').write('\\n'.join(sys.argv[1:])); print('/a folder/ünit.zip')")
    tool(tmp_path / "bin", "kdialog", "sys.exit(1)")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    assert dialog.linux("outfit") == "/a folder/ünit.zip"
    said = note.read_text().splitlines()
    assert "--directory" not in said and any("*.unitypackage" in x and "*.UNITYPACKAGE" in x for x in said) and "--file-filter=All files | *" in said
    dialog.linux("mods")
    assert "--directory" in note.read_text()
    dialog.linux("vicerpf")
    assert "filter" not in note.read_text()  # a program has no ending there
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert dialog.linux("outfit") == ""  # closed without a choice
    tool(tmp_path / "bin", "kdialog", "sys.stderr.write('could not connect to display'); sys.exit(1)")
    assert dialog.linux("outfit") == "/a folder/ünit.zip"


@linux_only
def test_sims_folder(home):
    at = home / ".local" / "share" / "Steam" / "steamapps" / "common" / "The Sims 4"
    (at / "Data" / "Client").mkdir(parents=True)
    assert closet.find_sims4() == str(at)


def test_the_other_program_of_the_package(tmp_path, monkeypatch):
    got = []
    monkeypatch.delenv("VICETOOLS_NO_START", raising=False)
    monkeypatch.setattr(link, "ROOT", str(tmp_path))
    monkeypatch.setattr(link.subprocess, "Popen", lambda cmd, **k: got.append(cmd))
    link.start("ViceTools")
    assert got[-1][1:] == ["-m", "vicetools"]
    script = touch(tmp_path / "app" / "vicetools.pyw")
    link.start("ViceTools")
    assert got[-1] == [sys.executable, "-I", "-X", "utf8", str(script)]


# --- the Linux package ----------------------------------------------------------------------------------------------------

def package(folder, version, extra=()):
    py = f'#!/bin/sh\nexec "{sys.executable}" "$@"\n'
    rows = {"JUNKYARD": f"#!/bin/sh\necho started {version} > \"$(dirname \"$0\")/started.txt\"\n", "ViceTools": "#!/bin/sh\n", "README.md": version, "app/python/bin/python3.12": py, f"app/python/only_{version}.txt": "x",
            "app/junkyard/__init__.py": f'__version__ = "{version}"\n', "app/start.pyw": version, "docs/a.md": version, "update-from.txt": "off", **dict(extra)}
    for n, src in (("Update JUNKYARD", ("tools", "linux", "Update JUNKYARD")), ("app/update.py", ("tools", "windows", "update.py"))):
        with open(os.path.join(HERE, "..", *src), encoding="utf-8") as f:
            rows[n] = f.read()
    for n, text in rows.items():
        p = touch(folder.joinpath(*n.split("/")), text)
        p.chmod(0o755 if text.startswith("#!") else 0o644)
    return folder


def packed(folder, to, cut=0):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:xz", preset=0) as t:
        t.add(folder, "JUNKYARD")
    to.write_bytes(b.getvalue()[:-cut] if cut else b.getvalue())
    return to


@pytest.fixture
def linux(home, tmp_path):
    (home / "Downloads").mkdir()
    old = package(tmp_path / "my apps" / "JUNKYARD", "0.21.0", {"my notes.txt": "keep", "app/mine.txt": "keep"})
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "XDG_DATA_HOME": str(tmp_path / "share")}
    (tmp_path / "share" / "junkyard").mkdir(parents=True)
    go = lambda *a: subprocess.run([str(old / "Update JUNKYARD"), *a], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd="/")  # noqa: E731
    return tmp_path, home / "Downloads", old, go


def test_updating_the_linux_package(linux):
    tmp, down, old, go = linux
    r = go("/y")
    assert r.returncode == 1 and "Linux-x86_64.tar.xz" in r.stdout
    package(tmp / "n", "0.22.0")
    packed(tmp / "n", down / "JUNKYARD-0.23.0-Linux-x86_64.tar.xz", cut=40)  # still downloading
    packed(tmp / "n", down / "JUNKYARD-0.22.0-Linux-x86_64.tar.xz")
    r = go("/check")
    assert "to update 0.21.0 to 0.22.0" in r.stdout and (old / "README.md").read_text() == "0.21.0"
    assert go().returncode == 2  # nobody said yes
    r = go("/y")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (old / "README.md").read_text() == "0.22.0" and (old / "my notes.txt").exists() and (old / "app" / "mine.txt").exists()
    assert not (old / "app" / "python" / "only_0.21.0.txt").exists() and os.access(old / "app/python/bin/python3.12", os.X_OK) and os.access(old / "Update JUNKYARD", os.X_OK)
    assert (old / "JUNKYARD-backup" / "0.21.0" / "README.md").read_text() == "0.21.0" and not (tmp / "share" / "junkyard" / "update" / "new").exists()
    for _ in range(50):
        if (old / "started.txt").exists():
            break
        time.sleep(0.1)
    assert "0.22.0" in (old / "started.txt").read_text()
    assert "the version you have" in go("/y").stdout


def test_an_update_that_was_cut_off(linux):
    tmp, down, old, go = linux
    back = old / "JUNKYARD-backup"
    (back / "0.21.0" / "app").mkdir(parents=True)
    os.rename(old / "app" / "python", back / "0.21.0" / "app" / "python")
    os.rename(old / "README.md", back / "0.21.0" / "README.md")
    touch(old / "README.md", "0.22.0")
    touch(old / "app" / "python" / "half.txt")
    touch(back / "unfinished.txt", "0.21.0\n")
    r = go("/check")
    assert "0.21.0 is back" in r.stdout, r.stdout + r.stderr
    assert (old / "README.md").read_text() == "0.21.0" and not (old / "app" / "python" / "half.txt").exists() and not (back / "unfinished.txt").exists()


def test_a_package_that_reaches_outside(linux):
    tmp, down, old, go = linux
    package(tmp / "n", "0.22.0")
    at = down / "JUNKYARD-0.22.0-Linux-x86_64.tar.xz"
    with tarfile.open(at, "w:xz", preset=0) as t:
        t.add(tmp / "n", "JUNKYARD")
        i = tarfile.TarInfo("JUNKYARD/../../evil.txt")
        i.size = 1
        t.addfile(i, io.BytesIO(b"x"))
    r = go("/y")
    assert r.returncode == 1 and "points outside" in r.stdout and (old / "README.md").read_text() == "0.21.0"


def test_the_window_asks_first(linux, monkeypatch):
    """What the window reads from the updater's /check."""
    import re
    tmp, down, old, go = linux
    package(tmp / "n", "0.22.0")
    packed(tmp / "n", down / "JUNKYARD-0.22.0-Linux-x86_64.tar.xz")
    with open(server.__file__, encoding="utf-8") as f:
        pattern = re.search(r'found = re\.search\(r"([^"]+)"', f.read()).group(1)
    assert re.search(pattern, go("/check").stdout).group(2) == "0.22.0"


def test_one_file_for_both_macs():
    spec = importlib.util.spec_from_file_location("make_unix", os.path.join(HERE, "..", "tools", "make_unix.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    import struct
    arm, intel = (b"\xcf\xfa\xed\xfe" + struct.pack("<II", c, 3) + bytes(n) for c, n in ((0x100000C, 100), (0x1000007, 20000)))
    b = m.both(arm, intel)
    n = struct.unpack_from(">II", b)
    assert n == (0xCAFEBABE, 2)
    for i, want in ((0, intel), (1, arm)):
        cpu, _, at, size, align = struct.unpack_from(">IIIII", b, 8 + 20 * i)
        assert at % (1 << align) == 0 and b[at:at + size] == want and struct.unpack_from("<I", want, 4)[0] == cpu


def test_a_library_that_comes_wrapped(tmp_path):
    """scipy's libgcc_s is a universal file with one kind of Mac in it: the other half went missing once, and the app didn't open on an Intel Mac."""
    import struct
    spec = importlib.util.spec_from_file_location("make_unix", os.path.join(HERE, "..", "tools", "make_unix.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    thin = {c: b"\xcf\xfa\xed\xfe" + struct.pack("<II", c, 3) + bytes([k]) * 50 for k, c in ((1, m.ARM), (2, m.INTEL))}
    wrap = lambda c: struct.pack(">II", 0xCAFEBABE, 1) + struct.pack(">IIIII", c, 3, 4096, len(thin[c]), 12) + bytes(4096 - 28) + thin[c]  # noqa: E731
    for top, c, extra in (("arm", m.ARM, {}), ("intel", m.INTEL, {"only.dylib": thin[m.INTEL]})):
        for n, b in {"lib/a.so": thin[c], "libgcc_s.dylib": wrap(c), "x.class": b"\xca\xfe\xba\xbe\x00\x00\x00\x34" + bytes(40), "a.py": b"1", **extra}.items():
            p = tmp_path / top / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b)
    assert m.join(str(tmp_path / "arm"), str(tmp_path / "intel")) == 2
    for n in ("lib/a.so", "libgcc_s.dylib"):
        b = (tmp_path / "arm" / n).read_bytes()
        assert m.part_of(b, m.ARM) == thin[m.ARM] and m.part_of(b, m.INTEL) == thin[m.INTEL]
    assert (tmp_path / "arm" / "only.dylib").read_bytes() == thin[m.INTEL] and (tmp_path / "arm" / "a.py").read_bytes() == b"1"
