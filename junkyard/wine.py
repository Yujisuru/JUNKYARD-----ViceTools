"""Where GTA VI's launchers are on Linux and on a Mac.

They are Windows programs there too, and run through Wine, Proton or a program built on them. Each keeps a "prefix": a folder that
is the Windows PC (drive_c inside it is C:). What is %LOCALAPPDATA% on Windows is a folder in there. The places are the ones that
the installers of Kerosene and ViceHook know (their scripts and guides say them; none of their code is used). Nothing is changed here.
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
import time

MAC = sys.platform == "darwin"

STEAM = (".local/share/Steam", ".steam/steam", ".steam/root", ".var/app/com.valvesoftware.Steam/.local/share/Steam", ".var/app/com.valvesoftware.Steam/data/Steam", "snap/steam/common/.local/share/Steam")
LINUX_PREFIXES = (".wine", "Games/*", "Games/*/*", "Games/*/pfx", "Games/*/prefix", "Games/umu/*", "Games/Heroic/Prefixes/*", "Games/Heroic/Prefixes/*/*", "Games/Heroic/Prefixes/*/pfx", "Games/Heroic/Prefixes/*/*/pfx",
                  ".var/app/com.heroicgameslauncher.hgl/config/heroic/Prefixes/*", ".var/app/com.heroicgameslauncher.hgl/config/heroic/Prefixes/*/*", ".var/app/com.usebottles.bottles/data/bottles/bottles/*",
                  ".var/app/net.lutris.Lutris/data/lutris/runners/wine/prefixes/*")
SHARE_PREFIXES = ("*/pfx", "*/prefix", "*/*/pfx", "umu/*", "bottles/bottles/*", "lutris/runners/wine/prefixes/*", "wineprefixes/*")  # in ~/.local/share
MAC_PREFIXES = (".wine", "Library/Application Support/CrossOver/Bottles/*", "Library/Containers/com.isaacmarovitz.Whisky/Bottles/*", "Library/Application Support/*/pfx", "Library/Application Support/*/prefix", "Applications/Sikarugir/*.app/Contents/SharedSupport/prefix",
                "Applications/Kegworks/*.app/Contents/SharedSupport/prefix", "Applications/Wineskin/*.app/Contents/SharedSupport/prefix", "Games/*", "Games/*/*")
# folders that a search for a launcher does not go into
SKIP = {"windows", "program files", "program files (x86)", "programdata", "users", "appdata", "node_modules", "target", "steamapps", "compatdata", "shadercache", "proc", "sys", "dev", "run", "tmp", "library", "kerosene-backup",
        "junkyard-backup", "vicehook-backup", "__pycache__", "drive_c", "dosdevices", "snap", "lost+found"}


def share(env=None) -> str:
    env = os.environ if env is None else env
    return env.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")


def _steam(home: str) -> list[str]:
    """Steam's libraries, also those on other drives."""
    out = [os.path.join(home, *s.split("/")) for s in STEAM]
    for top in list(out):
        for at in ("steamapps/libraryfolders.vdf", "config/libraryfolders.vdf"):
            try:
                with open(os.path.join(top, *at.split("/")), encoding="utf-8", errors="replace") as f:
                    out += [m.replace("\\\\", "\\") for m in re.findall(r'"path"\s+"([^"]+)"', f.read())]
            except OSError:
                pass
    return out


def steam_games(name: str, env=None) -> list[str]:
    """The folders where a Steam game of this name can be."""
    return [os.path.join(x, "steamapps", "common", name) for x in _steam(os.path.expanduser("~"))]


def prefixes(env=None) -> list[str]:
    """Every prefix of this player that is in a usual place."""
    env = os.environ if env is None else env
    home, rows = os.path.expanduser("~"), [env.get("WINEPREFIX") or ""]
    if MAC:
        rows += [p for x in MAC_PREFIXES for p in glob.glob(os.path.join(glob.escape(home), x))]
    else:
        rows += [p for s in _steam(home) for p in glob.glob(os.path.join(glob.escape(s), "steamapps", "compatdata", "*", "pfx"))]
        rows += [p for x in LINUX_PREFIXES for p in glob.glob(os.path.join(glob.escape(home), x))]
        rows += [p for x in SHARE_PREFIXES for p in glob.glob(os.path.join(glob.escape(share(env)), x))]
    out: dict[str, str] = {}
    for p in rows:
        if p and os.path.isdir(os.path.join(p, "drive_c")):
            out.setdefault(os.path.realpath(p), p)
    return list(out.values())


def homes(prefix: str) -> list[tuple[str, str]]:
    """(%LOCALAPPDATA%, %APPDATA%) of everybody in a prefix."""
    out = []
    for p in sorted(glob.glob(os.path.join(glob.escape(prefix), "drive_c", "users", "*"))):
        data = os.path.join(p, "AppData")
        if os.path.basename(p).lower() not in ("public", "default") and os.path.isdir(os.path.join(data, "Local")):
            out.append((os.path.join(data, "Local"), os.path.join(data, "Roaming")))
    return out


def real(top: str, *parts: str) -> str:
    """top/parts as it is written on the disk: Windows programs don't mind upper and lower case, a Linux drive does."""
    for n in parts:
        at = os.path.join(top, n)
        if not os.path.exists(at) and os.path.isdir(top):
            try:
                at = os.path.join(top, next((x for x in os.listdir(top) if x.lower() == n.lower()), n))
            except OSError:
                pass
        top = at
    return top


def path_of(windows: str, prefix: str = "") -> str:
    """A path that a Windows program knows, as this system knows it: C:\\larp\\bin is <prefix>/drive_c/larp/bin. "" when it can't be said."""
    windows = windows.strip().strip('"')
    m = re.match(r"^(?:\\\\\?\\)?([A-Za-z]):[\\/]*(.*)$", windows, re.S)
    if not m:
        return windows if windows.startswith("/") else ""
    letter, rest = m.group(1).lower(), [x for x in re.split(r"[\\/]+", m.group(2)) if x]
    top = os.path.join(prefix, "dosdevices", letter + ":") if prefix else ""
    if not top or not os.path.isdir(top):
        top = "/" if letter == "z" else os.path.join(prefix, "drive_c") if letter == "c" and prefix else ""
    return real(os.path.realpath(top), *rest) if top else ""


# --- the programs that are open ----------------------------------------------------------------------------------------

def _prefix_of(env: dict[str, str]) -> str:
    if env.get("WINEPREFIX"):
        return env["WINEPREFIX"].rstrip("/")
    return os.path.join(env["STEAM_COMPAT_DATA_PATH"], "pfx") if env.get("STEAM_COMPAT_DATA_PATH") else ""


def _linux() -> list[tuple[list[str], str, str]]:
    """(the words it was started with, its prefix, its folder) of each program of this player."""
    out = []
    for pid in (n for n in os.listdir("/proc") if n.isdigit()):
        at = os.path.join("/proc", pid)
        try:
            with open(os.path.join(at, "cmdline"), "rb") as f:
                words = [os.fsdecode(x) for x in f.read(16384).split(b"\0") if x][:4]
            if not words or not (words[0].lower().endswith(".exe") or os.path.basename(words[0]).lower().startswith("wine") and any(w.lower().endswith(".exe") for w in words[1:])):
                continue  # Wine gives a program its Windows name; before that it is still wine itself
            with open(os.path.join(at, "environ"), "rb") as f:  # only these two are taken from it
                env = dict(x.split("=", 1) for x in map(os.fsdecode, f.read(1 << 20).split(b"\0")) if x.startswith(("WINEPREFIX=", "STEAM_COMPAT_DATA_PATH=")))
            out.append((words, _prefix_of(env), os.readlink(os.path.join(at, "cwd"))))
        except (OSError, ValueError):
            continue  # it ended, or is another user's
    return out


def _mac() -> list[tuple[list[str], str, str]]:
    got = subprocess.run(["/bin/ps", "-axww", "-o", "command="], capture_output=True, timeout=10).stdout.decode("utf-8", "replace")
    rows = (re.search(r"(?i)\b[a-z]:[\\/].*?\.exe\b", x) or re.match(r"(?i)/.*?\.exe\b", x) for x in got.splitlines())
    return [([m.group(0)], "", "") for m in rows if m]


def programs() -> list[str]:
    """Each Windows program that is open: "its path on this system|its prefix"."""
    out = []
    for words, prefix, folder in (_mac if MAC else _linux)():
        for w in words:
            if not w.lower().endswith(".exe"):
                continue
            if re.match(r"^[A-Za-z]:", w) or w.startswith("/"):
                tries = [path_of(w, p) for p in ([prefix] if prefix else ["", *prefixes()])]
            else:
                tries = [real(folder, *re.split(r"[\\/]+", w))] if folder else []
            tries = [t for t in tries if t]
            at = next((t for t in tries if os.path.isfile(t)), tries[0] if tries else w)
            out.append(f"{at}|{prefix}" if prefix else at)
            break
    return out


# --- a launcher that is just a folder somewhere --------------------------------------------------------------------------

def _winmac() -> list[str]:
    """WinMac's programs. It takes the mods folder beside its winmac.exe, when it is started with WINMAC_MODS=1."""
    home, out = os.path.expanduser("~"), []
    tops = [os.environ.get("WINMAC_DIR") or ""] + [p for x in ("WinMac*", "Applications/WinMac*", "Downloads/WinMac*", "Desktop/WinMac*") for p in glob.glob(os.path.join(glob.escape(home), x))]
    for t in tops:
        for deep in ("target/winmac.exe", "target/*/winmac.exe", "target/*/*/winmac.exe", "target/*/*/*/winmac.exe"):
            out += glob.glob(os.path.join(glob.escape(t), deep)) if t else []
    return out


def look(names: tuple[str, ...], inside: list[str], seconds: float = 2.0) -> list[str]:
    """The launchers' programs (names, in small letters) in the folders where people unzip things, three folders deep."""
    home, end = os.path.expanduser("~"), time.monotonic() + seconds
    if MAC:  # macOS asks before a program may look into Desktop, Downloads and Documents, so only WinMac's own folder is looked for there
        tops = [os.path.join(home, "Games")]
    else:
        tops = [os.path.join(home, n) for n in ("Games", "games", "Desktop", "Downloads", "Documents", "Applications")] + [home]
        tops += [p for x in ("/mnt/*", "/media/*/*", "/run/media/*/*", "/run/media/mmcblk*") for p in glob.glob(x)]
    out, seen = _winmac() if MAC else [], set()
    rows = [(t, 1 if t == home else 3) for t in tops] + [(os.path.join(p, "drive_c"), 3) for p in inside]
    while rows and time.monotonic() < end:
        at, deep = rows.pop(0)
        key = os.path.realpath(at)
        if key in seen:
            continue
        if at != home:
            seen.add(key)
        try:
            with os.scandir(at) as it:
                for e in it:
                    low = e.name.lower()
                    if low in names:
                        out.append(e.path)
                    elif deep and low not in SKIP and not low.startswith(".") and e.is_dir(follow_symlinks=False):
                        rows.append((e.path, deep - 1))
        except OSError:
            continue
    return list(dict.fromkeys(out))
