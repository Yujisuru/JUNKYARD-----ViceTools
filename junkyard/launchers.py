"""Which launcher runs the player's game, the mods folder it takes, and whether the game really read what was installed.

A mod in another launcher's folder is "installed" and never seen, so nothing is assumed: the folder is the one where a game
has run with mods (ViceHook, Kerosene and vicerpf's loader each leave a log there), or where Kerosene was installed. The
folders are those that Kerosene's and ViceHook's installers know (their docs and scripts; none of their code is used). On Linux and on a
Mac the launchers are the same Windows programs, each in a "prefix" that stands for a Windows PC: see wine.py.

Many launchers go through more than one mods folder. VODKA looks in an extra one first (its launcher and AmericasLauncher name it), then
beside vodka.exe, and skips a file whose name it had already: a second mod loader is never started, and what is next to it never seen.
So chain() says which folders a launcher goes through, and pick() takes the one its mods really come from.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass

from . import files, wine

LOG = "vicerpf_mods.log"  # vicerpf's loader starts it anew each time the game loads it
RAN = ("ViceHook.log", "ViceHookLoader.log", LOG)
LOADER = "vicerpf_mods.dll"
PROGRAMS = ("larp-launcher.exe", "larp.exe", "larp-znver5.exe", "native-vi.exe", "vodka.exe", "vodka-launcher.exe", "vodka-continued.exe", "tequila.exe", "shadder.exe", "minixs.exe", "bandaid.exe", "victory.exe", "darner.exe", "foxhound.exe", "oceandrive.exe", "nerr launcher.exe")
WINDOWS = os.name == "nt"
HALF_A_DAY = 12 * 3600.0  # logs of one evening belong together: ViceHook writes its log while you play, vicerpf's loader at the start
# the launchers whose folder is always the same: (its name, in %APPDATA% instead of %LOCALAPPDATA%, the way there)
HOMES = (("larp-more-better", 0, "larp-more-better", "mods"), ("VIctory, foxhound or Ocean Drive", 0, "victory", "mods"), ("larp", 0, "larp", "mods"), ("MiniXS", 0, "minixs", "mods"), ("darner", 0, "darner", "mods"),
         ("VODKA", 0, "VODKA", "mods"), ("VODKA (built by AmericasLauncher)", 0, "AmericasLauncher", "sources", "vodka", "target", "release", "mods"), ("Vodka Continued", 0, "vodka-continued", "mods"), ("Tequila", 0, "tequila", "runner", "mods"),
         ("larp (CNF, from AmericasLauncher)", 0, "CNF-Larp-Community", "mods"), ("larp-amd", 0, "CNF-Larp-AMD", "mods"), ("ReVIctory", 0, "revictory", "mods"), ("Bogdy's VIctory", 0, "VIctoryBogdy", "mods"),
         ("Vodka-RDNA", 1, "app.vglalala.vodka-rdna", "mods"), ("Kovak", 1, "app.kovak", "mods"))


@dataclass
class Spot:
    name: str  # what the player calls it
    mods: str
    layer: str  # vicerpf's word for it
    ran: float = 0.0  # when a game last ran with mods from here
    menu: bool = False  # Kerosene or ViceHook is in it

    def row(self) -> dict:
        return {"name": self.name, "mods": self.mods, "ran": int(self.ran)}


def layer_of(name: str) -> str:
    n = name.lower()
    return "victory" if any(x in n for x in ("victory", "foxhound", "ocean")) else "darner" if "darner" in n else "vodka" if any(x in n for x in ("vodka", "kovak", "tequila")) else "larp"


def last_run(mods: str) -> float:
    out = 0.0
    for n in RAN:
        try:
            out = max(out, os.stat(os.path.join(mods, n)).st_mtime)
        except OSError:
            pass
    return out


def _lines(path: str) -> list[str]:
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return [x.strip() for x in f if x.strip()]
    except OSError:
        return []


def _json(path: str) -> dict:
    """A launcher's settings file. Only folder names are taken from it."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            got = json.loads(f.read(1 << 20))
        return {str(k).lower(): v for k, v in got.items()} if isinstance(got, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def expand(path: str, env=None) -> str:
    """A path as people write it down for each other: with quotes, %LOCALAPPDATA% or ~ in it."""
    env = os.environ if env is None else env
    path = path.strip().strip('"').strip()
    m = re.match(r"^%(\w+)%[\\/]*(.*)$", path, re.S)
    if m:
        name = m.group(1).upper()
        tops = [next((v for k, v in env.items() if k.upper() == name and v), "")]
        if not tops[0] and not WINDOWS and name in ("LOCALAPPDATA", "APPDATA"):  # in the prefixes of this player: the one where it is
            tops = [h[name == "APPDATA"] for p in wine.prefixes(env) for h in wine.homes(p)]
        rows = [os.path.join(t, m.group(2)) if WINDOWS else wine.real(t, *(x for x in re.split(r"[\\/]+", m.group(2)) if x)) for t in tops if t]
        path = next((os.path.normpath(r) for r in rows if os.path.exists(r)), os.path.normpath(rows[0]) if rows else path)
    return os.path.expanduser(path)


def mods_in(path: str) -> str:
    """The mods folder of what the player picked: that folder, a launcher's own folder, or the program itself."""
    path = path.strip().strip('"').rstrip("/\\") or path
    named = path if os.path.isfile(path) and is_game(path) else ""
    if os.path.isfile(path):
        path = os.path.dirname(path)
    if os.path.basename(path).lower() == "mods" and not named:
        return path
    if os.path.isdir(os.path.join(path, "drive_c")):  # a whole prefix: the launcher in it that is really used
        rows = _found([(*h, "") for h in wine.homes(path)], look_in=[path])
        if rows:
            return (best(rows) or rows[0]).mods
    names = {n.lower() for n in os.listdir(path)} if os.path.isdir(path) else set()
    if names & {"kerosene.asi", "vicehook.dll", "vicerpf_mods.dll"}:
        return path  # a mods folder under another name
    if "shadder.exe" in names:
        return wine.real(path, "engine", "mods")
    # these don't take them from beside their program, or not only: vodka-launcher.exe stands for the vodka.exe next to it
    exe = named or next((os.path.join(path, n) for n in (sorted(os.listdir(path)) if names else ()) if is_game(n) and not n.lower().startswith("game_")), "") or ("vodka-launcher.exe" in names and os.path.join(path, "vodka.exe"))
    if exe and family(exe) != "larp":
        rows = chain(exe)
        if rows:
            return pick(rows)
    for inner in (("runtime", "bin"), ("runner", "bin")):  # Nerr, Tequila
        if os.path.isdir(at := wine.real(path, *inner)):
            return wine.real(os.path.dirname(at), "mods")
    if os.path.basename(path).lower() == "bin" and names & set(PROGRAMS):
        up, beside = wine.real(os.path.dirname(path), "mods"), wine.real(path, "mods")
        return up if os.path.isdir(up) or not os.path.isdir(beside) else beside
    if "mods" in names or names & {*PROGRAMS, "winmac.exe"} or "bin" in names and any(is_game(n) for n in os.listdir(wine.real(path, "bin"))):
        return wine.real(path, "mods")
    if any(os.path.basename(path).lower() == at[0].lower() and len(at) == 2 for _, _, *at in HOMES) and os.path.basename(os.path.dirname(path)).lower() in ("local", "roaming"):
        return wine.real(path, "mods")  # a launcher's folder in AppData that has none yet
    return path


# --- the game, while it is open ----------------------------------------------------------------------------------------
# These launchers run the game inside their own program, so that is what to look for; their start windows don't count.
GAME = re.compile(r"^(?:larp(?:-(?:znver\d+|nerr|amd))?|vodka(?:-(?:rdna|continued))?|tequila|native-vi|(?:re)?victory(?:-\w+)?|darner|foxhound|oceandrive|minixs|bandaid|kovak|kelvaroq|winmac|shadder-.*engine|game_\w+_master)\.exe$", re.I)


def is_game(path: str) -> bool:
    n = re.split(r"[\\/]", path.partition("|")[0])[-1]
    return bool(GAME.match(n)) and "launcher" not in n.lower()


def programs() -> list[str]:
    """The full path of every program that is open. On Linux and a Mac: the Windows programs, each as "path|its prefix"."""
    if not WINDOWS:
        return wine.programs()
    import ctypes
    from ctypes import wintypes
    k, out = ctypes.WinDLL("kernel32", use_last_error=True), []
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    k.K32EnumProcesses.argtypes = (ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    ids, got = (wintypes.DWORD * 8192)(), wintypes.DWORD()
    if not k.K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got)):
        return []
    for pid in ids[:got.value // ctypes.sizeof(wintypes.DWORD)]:
        h = k.OpenProcess(0x1000, False, pid) if pid else None  # PROCESS_QUERY_LIMITED_INFORMATION: its name and no more
        if h:
            text, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
            if k.QueryFullProcessImageNameW(h, 0, text, ctypes.byref(size)):
                out.append(text.value)
            k.CloseHandle(h)
    return out


_open: list = [None, ""]


def running() -> str:
    """The program that runs GTA VI right now ("path|its prefix" where it runs in one), '' when none does. Looked up at most every 10 seconds."""
    if _open[0] is None or time.monotonic() - _open[0] > 10:
        try:
            _open[1] = next((p for p in programs() if is_game(p)), "")
        except (OSError, AttributeError, ValueError, subprocess.SubprocessError):
            _open[1] = ""
        _open[0] = time.monotonic()
    return _open[1]


def _below(program: str) -> str:
    """A program's path in small letters, without the name of the player's own folder: that says nothing about the launcher."""
    return re.sub(r"/(?:users|home)/[^/]+/", "/", program.partition("|")[0].replace("\\", "/").lower())


def family(program: str) -> str:
    """Which launcher's way of finding mods a program has. Many are builds of another one, under its name."""
    path = _below(program)
    stem = path.rsplit("/", 1)[-1]
    for n in ("vodka-rdna", "vodka-continued", "kovak", "tequila", "revictory", "bogdy"):
        if n in path:
            return n
    return "minixs" if stem.startswith("minixs") else "vodka" if stem.startswith("vodka") else "darner" if stem.startswith("darner") else "victory" if layer_of(stem) == "victory" else "larp"


def _home(program: str, env) -> tuple[str, str, str]:
    """(%LOCALAPPDATA%, %APPDATA%, the prefix) of the Windows that a program runs in."""
    program, _, prefix = program.partition("|")
    local, roaming = env.get("LOCALAPPDATA") or "", env.get("APPDATA") or ""
    if WINDOWS or local:
        return local, roaming, prefix
    if not prefix and "/drive_c/" in program:
        prefix = program.partition("/drive_c/")[0]
    rows = [(*h, p) for p in ([prefix] if prefix else wine.prefixes(env)) for h in wine.homes(p)]
    name = {"larp": "larp", "vodka": "vodka", "darner": "darner", "victory": "victory"}.get(family(program), "")
    return next((h for h in rows if name and os.path.isdir(wine.real(h[0], name))), rows[0] if rows else ("", "", prefix))


def _told(local: str, roaming: str, prefix: str = "") -> dict:
    """The folders that the player set in VODKA's launcher and in AmericasLauncher, by name."""
    here = (lambda p: p if os.path.isabs(p) else "") if WINDOWS or not prefix else (lambda p: wine.path_of(p, prefix))
    paths, more = _json(os.path.join(roaming, "app.skuza.vodka", "launcher-config.json")).get("paths") if roaming else None, _json(os.path.join(local, "AmericasLauncher", "config.json")) if local else {}
    rows = {"extra": paths.get("modsDir") if isinstance(paths, dict) else None, "exe": paths.get("larpExe") if isinstance(paths, dict) else None, **{k: more.get(k.lower()) for k in ("VodkaInstallDir", "CnfCommunityFolder", "CnfAmdFolder", "CustomRunnersDir", "ReVIctoryFolder")}}
    return {k: p for k, v in rows.items() if isinstance(v, str) and v.strip() and "\0" not in v and (p := here(v.strip()))}


def chain(program: str, env=None, game: str = "") -> list[tuple[str, bool]]:
    """The mods folders that a launcher's program goes through, the first one first: (folder, whether it surely looks there). game: the
    folder of the game. By each launcher's own source code or guide, or by the installers of ViceHook and Kerosene."""
    env = os.environ if env is None else env
    kind, (local, roaming, prefix) = family(program), _home(program, env)
    program = program.partition("|")[0]
    at, rows = os.path.dirname(program), []

    def add(sure, *parts):
        if parts[0]:
            rows.append((os.path.normpath(wine.real(*parts) if len(parts) > 1 else parts[0]), sure))

    def beside(sure=True):
        if os.path.basename(at).lower() == "bin":
            add(sure, os.path.dirname(at), "mods")
        add(sure, at, "mods")

    if kind == "victory":
        own = "" if os.path.basename(program).lower().startswith("foxhound") else env.get("VICTORY_HOME")
        add(True, own, "mods")
        add(not own, local, "victory", "mods")
        if os.path.isdir(os.path.join(at, "mods")):  # a build like Bogdy's, which brings its mods along
            beside(False)
    elif kind == "darner":
        moved = next((x.partition("=")[2].strip() for x in _lines(os.path.join(local, "darner", "folders.txt")) if re.match(r"DARNER_HOME\s*=", x)), "") if local else ""
        own = env.get("DARNER_HOME") or (moved if WINDOWS or not prefix else wine.path_of(moved, prefix))
        add(True, own, "mods")
        add(not own, local, "darner", "mods")
        add(False, env.get("VICTORY_HOME"), "mods")
    elif kind == "revictory":
        add(False, game, "mods")
        add(True, local, "revictory", "mods")
        beside(False)
    elif kind == "minixs":
        add(True, local, "minixs", "mods")
        add(True, local, "larp", "mods")
        if not (os.path.isdir(rows[0][0]) if rows else False):
            rows.reverse()  # where Kerosene goes for it
        beside(False)
    elif kind == "vodka-rdna":
        add(True, roaming, "app.vglalala.vodka-rdna", "mods")
        beside()
    elif kind == "kovak":
        add(True, env.get("KOVAK_MODS_DIR"))
        add(True, roaming, "app.kovak", "mods")
        beside()
    elif kind in ("vodka", "vodka-continued", "tequila"):
        told = _told(local, roaming, prefix)
        add(False, env.get("LARP_MODS_DIR"))
        if kind == "vodka":  # one of these is looked through first, when the launcher that starts it says so
            add(False, told.get("extra"))
            add(False, told.get("VodkaInstallDir"), "mods")
            add(False, local, "VODKA", "mods")
        beside()
    elif kind == "larp":
        beside()
        if os.path.basename(program).lower().startswith(("larp", "native-vi")):
            add(False, os.path.dirname(at), "mods")  # larp.exe is in no bin folder since larp-more-better 0.9.0, and looks there all the same
            add(False, env.get("LARP_MODS_DIR"))
            add(True, local, "larp", "mods")
    else:
        beside()
    out: dict[str, tuple[str, bool]] = {}
    for p, sure in rows:
        k = _key(p)
        out[k] = (out[k][0], out[k][1] or sure) if k in out else (p, sure)
    return list(out.values())


def _key(path: str) -> str:
    """The same for every way to write one folder: in capitals or not, through a link, or by Windows' short names."""
    try:
        st = os.stat(path)
        if st.st_ino:
            return f"{st.st_dev}:{st.st_ino}"
    except (OSError, ValueError):
        pass
    return os.path.normcase(os.path.normpath(path) if WINDOWS else os.path.realpath(path))


def same(a: str, b: str) -> bool:
    """Whether two paths are one folder."""
    return _key(a) == _key(b)


def _in(folder: str) -> set[str]:
    try:
        return {n.lower() for n in os.listdir(folder)}
    except OSError:
        return set()


def pick(rows: list[tuple[str, bool]], when: float = 0.0) -> str:
    """Which folder of a chain() to install into: the one the last game took its mods from, by the logs in them; else the first
    one where mods are kept; else the first that the launcher surely looks through. when: the launcher was open with the game then."""
    there = [(p, sure, _in(p)) for p, sure in rows if os.path.isdir(p)]
    kept = {p for p, _, n in there if any(x.endswith((".dll", ".asi")) for x in n)}
    logs = {p: last_run(p) if p in kept or not kept else 0.0 for p, _, _ in there}
    # vicerpf's loader says it best: it is what our swaps need, and the launcher starts only one
    loads = {p: _read(os.path.join(p, LOG))[0] if LOADER in n else 0.0 for p, _, n in there}
    since = max([when, *logs.values()]) - HALF_A_DAY
    for by in (loads, logs):
        p = max(by, key=by.get, default="")
        if p and by[p] > max(since, 0.0):
            return p
    for want in ({LOADER}, {"kerosene.asi", "vicehook.dll"}):
        p = next((p for p, _, n in there if n & want), "")
        if p:
            return p
    return next((p for p, _, _ in there if p in kept), "") or next((p for p, sure, _ in there if sure), "") or next((p for p, sure in rows if sure), rows[0][0] if rows else "")


def folder_of(program: str, env=None, when: float = 0.0, game: str = "") -> str:
    """The mods folder that a launcher's program uses."""
    return pick(chain(program, env, game), when)


def _where(env) -> list[tuple[str, str, str]]:
    """(%LOCALAPPDATA%, %APPDATA%, the prefix they are in) for each Windows that a launcher can be in: this one, or every prefix."""
    if WINDOWS or env.get("LOCALAPPDATA"):
        return [(env.get("LOCALAPPDATA") or "", env.get("APPDATA") or "", "")]
    return [(*h, p) for p in wine.prefixes(env) for h in wine.homes(p)]


def name_of(program: str) -> str:
    """What the player calls the launcher that a program belongs to."""
    program = program.partition("|")[0]
    stem = os.path.splitext(os.path.basename(program))[0]
    nice = {"larp-launcher": "larp", "vodka": "VODKA", "vodka-launcher": "VODKA", "victory": "VIctory", "minixs": "MiniXS", "oceandrive": "Ocean Drive", "revictory": "ReVIctory", "kovak": "Kovak"}
    return next((n for n in ("larp-more-better", "larp-amd", "Nerr", "WinMac", "Vodka-RDNA", "Vodka Continued", "Tequila") if n.lower().replace(" ", "-") in _below(program)), "Bogdy's VIctory" if family(program) == "bogdy" else nice.get(stem.lower(), stem))


_looked: dict = {}


def _look(tops: list[str], fresh: bool) -> list[str]:
    """The launchers that were only unzipped somewhere. Looked for once, and again with "Check again"."""
    k = tuple(tops)
    if fresh or k not in _looked:
        _looked.clear()
        _looked[k] = wine.look((*PROGRAMS, "winmac.exe"), list(tops))
    return _looked[k]


def spots(env=None, ran_with: str = "", fresh: bool = False, game: str = "") -> list[Spot]:
    """Every mods folder on this PC that a launcher may use, the likeliest first. ran_with: "when|program" (and "|prefix"), the launcher
    that was open with the game while this app looked. fresh: look for unzipped launchers again (Linux and Mac). game: the game's folder."""
    env = os.environ if env is None else env
    where = _where(env)
    others = not WINDOWS and not env.get("LOCALAPPDATA")
    return _found(where, env, ran_with, [p for p in dict.fromkeys(w[2] for w in where) if p] if others else None, fresh, wine.share(env) if others else "", game)


def _found(where: list, env=None, ran_with: str = "", look_in: list[str] | None = None, fresh: bool = True, share: str = "", game: str = "") -> list[Spot]:
    env, rows, used, goes = {} if env is None else env, [], "", []

    def add(name, *parts, layer=""):
        if all(parts):
            rows.append((name, wine.real(*parts) if len(parts) > 1 else parts[0], layer or layer_of(name)))

    when, _, program = ran_with.partition("|")
    if program:
        when = float(when) if re.fullmatch(r"\d+(?:\.\d+)?", when) else 0.0
        goes = chain(program, env, game)
        used = pick(goes, when)
        for p, _ in goes:
            add(name_of(program), p)
    # what Kerosene's installer wrote down: on Windows in %LOCALAPPDATA%, on Linux in ~/.local/share (and in a prefix, by install.bat)
    for local, prefix in [*((w[0], w[2]) for w in where), (share, "")]:
        if not local:
            continue
        here = (lambda p, x=prefix: wine.path_of(p, x)) if share else (lambda p: p)
        for line in reversed(_lines(os.path.join(local, "Kerosene", "installs.txt"))):  # launcher|zip|what was named|mods folder
            p = line.split("|")
            if len(p) == 4:
                add(p[0].strip(), here(p[3].strip()))
        for f, name in (("larp", "larp"), ("vodka", "VODKA"), ("vodka-rdna", "Vodka-RDNA"), ("vodka-continued", "Vodka Continued"), ("tequila", "Tequila")):
            for line in _lines(os.path.join(local, "Kerosene", f"installer-{f}-folder.txt"))[:1]:
                root = here(line.strip('"'))
                add(name, root, "mods")
                add(name, root, "bin", "mods")
    add("larp", env.get("LARP_MODS_DIR"))
    add("VIctory", env.get("VICTORY_HOME"), "mods")
    add("darner", env.get("DARNER_HOME"), "mods")
    known = {}  # a folder that is always one launcher's has its name, also when another one looks through it too
    for local, roaming, prefix in where:
        for name, far, *at in HOMES:
            add(name, (local, roaming)[far], *at)
            if (local, roaming)[far]:
                known[_key(rows[-1][1])] = (rows[-1][0], rows[-1][2])
        told = _told(local, roaming, prefix)
        add("VODKA", told.get("extra"))
        add("VODKA", os.path.dirname(told.get("exe", "")), "mods")
        add("VODKA", told.get("VodkaInstallDir"), "mods")
        add("larp (CNF, from AmericasLauncher)", told.get("CnfCommunityFolder"), "mods")
        add("larp-amd", told.get("CnfAmdFolder"), "mods")
        add("VODKA (built by AmericasLauncher)", told.get("CustomRunnersDir"), "sources", "vodka", "target", "release", "mods")
    there = {used} if used and os.path.isfile(program.partition("|")[0]) else set()  # a launcher that has no mods folder yet can be chosen too
    for exe in _look(look_in, fresh) if look_in is not None else ():
        there.add(at := mods_in(exe))
        add(name_of(exe), at)
    out: dict[str, Spot] = {}
    for name, mods, layer in rows:
        k = _key(mods)
        if k not in out and (os.path.isdir(mods) or mods in there):
            name, layer = known.get(k, (name, layer))
            out[k] = Spot(name, os.path.normpath(mods), layer, last_run(mods), bool(_in(mods) & {"kerosene.asi", "vicehook.dll"}))
    s = out.get(_key(used)) if used else None
    if s:  # the launcher was open with the game: its mods come from this one of its folders, whichever other one has the newest log
        others = [out[k].ran for k in (_key(p) for p, _ in goes) if k in out]
        s.ran = max(s.ran, when, *(x for x in others if x < max(s.ran, when) + HALF_A_DAY))
    return sorted(out.values(), key=lambda x: (-x.ran, x is not s, not x.menu))


def best(rows: list[Spot], layer: str = "") -> Spot | None:
    """The folder of the launcher that is really used, or None when nothing says so. layer: only of this kind of launcher."""
    return next((s for s in rows if (s.ran or s.menu) and layer in ("", s.layer)), None)


def stays(mods: str | None, found: Spot | None, goes: list[tuple[str, bool]]) -> bool:
    """Whether swaps in `mods` are fine where they are: the game read them there, though another folder of the same launcher has the
    newer log (ViceHook in the one, vicerpf's loader in the other: VODKA goes through both)."""
    if not mods or found is None or _key(mods) == _key(found.mods):
        return False
    one = {_key(p) for p, _ in goes}
    if not (one >= {_key(mods), _key(found.mods)} if goes else found.layer == layer_of(mods) == "vodka"):
        return False
    got, other = loader_said(mods), loader_said(found.mods)
    return bool(got and got["opened"] and got["when"] > found.ran - HALF_A_DAY and (other is None or other["when"] <= got["when"]) and os.path.isfile(os.path.join(mods, LOADER)))


def _read(at: str) -> tuple[float, str]:
    try:
        with open(at, encoding="utf-8-sig", errors="replace") as f:
            return os.fstat(f.fileno()).st_mtime, f.read(4 << 20).replace("\r\n", "\n")
    except OSError:
        return 0.0, ""


def loader_said(mods: str) -> dict | None:
    """What vicerpf's loader, or our own helper (files.py), wrote the last time the game loaded them: {"when", "packs": our archive was
    there, "opened": the game opened ours in place of its own, "refused": the signature check could not be switched off, "late": the
    launcher had mapped the game before it loaded the loader, so the loader did nothing, and the helper wasn't there}."""
    when, text = _read(os.path.join(mods, LOG))
    ours, more = max(_read(os.path.join(mods, n)) for n in (files.LOG, files.LOG_WAS))
    helped = ("too late for vicerpf's loader" in more or "ways that vicerpf's loader doesn't see" in more) and ours > when - 120  # both start their log anew with each game
    if not when and not helped:
        return None
    said = more if helped else text
    return {"when": max(when, ours) if helped else when, "packs": bool(re.search(r"^  packs\.rpf\s*$", said, re.M | re.I)), "opened": bool(re.search(r"^open [^\n]*packs\.rpf\s*\n\s*-> ", said, re.M | re.I)),
            "refused": bool(re.search(r"signature switch(?: not found|: unexpected bytes|: VirtualProtect failed)|the game keeps its own files", said)),
            "late": not helped and "loader notification: registered" in text and not re.search(r"^game image at|own executable", text, re.M),
            "left": _left(mods, more) if helped else []}


def _left(mods: str, said: str) -> list[str]:
    """Rebuilt files that lie in the mods folder and that our helper didn't find when the game started. Up to 0.24.1 it could pass over
    folders, by what the launcher had left in its memory: the clothes were there, and their pictures stayed the game's own."""
    listed = {x.strip().replace("/", "\\").lower() for x in re.findall(r"^  (?!->)([^\n]+?)\s*$", said, re.M)}
    refused = {x.strip().replace("/", "\\").lower() for x in re.findall(r"^(?:not used, it is empty or cut off: |too many files: )([^\n]+?)(?: is left out)?\s*$", said, re.M)}
    top, out = os.path.join(mods, "rpf"), []
    for at, dirs, names in os.walk(top):
        if at[len(top):].count(os.sep) >= 8:
            dirs.clear()
        out += [os.path.relpath(os.path.join(at, n), top).replace("/", "\\") for n in names if n.lower().endswith((".rpf", ".ttpf"))]
    return sorted(n for n in out if n.lower() not in listed | refused)[:20]


def seen(mods: str | None, since: float, rows: list[Spot]) -> dict:
    """Whether the game has read what was installed in `mods` at `since`: {"state", "when", "name", "mods"}.
    read; part (it read the clothes, and some of their files were left out: "left"); refused; late (see loader_said); stopped (the loader ran, the game never got to the archive); empty (it ran and our archive
    wasn't there); ignored (the launcher used this folder and left the loader out); elsewhere (the game ran with another folder); waiting."""
    got = loader_said(mods) if mods else None
    if got and got["when"] > since:
        state = "empty" if not got["packs"] else "refused" if got["refused"] else "read" if got["opened"] else "late" if got["late"] else "stopped"
        if state == "read" and got["left"]:
            return {"state": "part", "when": int(got["when"]), "left": got["left"]}
        return {"state": state, "when": int(got["when"])}
    for s in rows:
        if s.ran > since:
            return {"state": "ignored" if mods and same(s.mods, mods) else "elsewhere", "when": int(s.ran), "name": s.name, "mods": s.mods}
    return {"state": "waiting", "when": 0}


def log_lines(mods: str, most: int = 40) -> list[str]:
    """The lines of the loader's log that say what went wrong, for the help report."""
    rows = [x for x in _lines(os.path.join(mods, files.LOG)) or _lines(os.path.join(mods, files.LOG_WAS))][:60] + [x for x in _lines(os.path.join(mods, LOG)) if not x.startswith(("read ", "command line"))]
    keep = [i for i, x in enumerate(rows) if i < 26 or "packs.rpf" in x.lower() or x.startswith("->") or re.search(r"not found|refused|error|failed|not used", x, re.I)]
    return [rows[i][:240] for i in keep[:most]]
