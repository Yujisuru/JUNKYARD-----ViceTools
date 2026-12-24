"""Which launcher runs the player's game, the mods folder it takes, and whether the game really read what was installed.

A mod in another launcher's folder is "installed" and never seen, so nothing is assumed: the folder is the one where a game
has run with mods (ViceHook, Kerosene and vicerpf's loader each leave a log there), or where Kerosene was installed. The
folders are those that Kerosene's and ViceHook's installers know (their docs and scripts; none of their code is used). On Linux and on a
Mac the launchers are the same Windows programs, each in a "prefix" that stands for a Windows PC: see wine.py.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass

from . import files, wine

LOG = "vicerpf_mods.log"  # vicerpf's loader starts it anew each time the game loads it
RAN = ("ViceHook.log", "ViceHookLoader.log", LOG)
PROGRAMS = ("larp-launcher.exe", "larp.exe", "larp-znver5.exe", "vodka.exe", "vodka-launcher.exe", "shadder.exe", "minixs.exe", "bandaid.exe", "victory.exe", "darner.exe", "foxhound.exe", "oceandrive.exe", "nerr launcher.exe")
WINDOWS = os.name == "nt"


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
    return "victory" if any(x in n for x in ("victory", "foxhound", "ocean")) else "darner" if "darner" in n else "vodka" if any(x in n for x in ("vodka", "kovak")) else "larp"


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


def mods_in(path: str) -> str:
    """The mods folder of what the player picked: that folder, a launcher's own folder, or the program itself."""
    path = path.strip().strip('"').rstrip("/\\") or path
    if os.path.isfile(path):
        path = os.path.dirname(path)
    if os.path.basename(path).lower() == "mods":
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
    if os.path.basename(path).lower() == "bin" and names & set(PROGRAMS):
        up, beside = wine.real(os.path.dirname(path), "mods"), wine.real(path, "mods")
        return up if os.path.isdir(up) or not os.path.isdir(beside) else beside
    if "mods" in names or names & {*PROGRAMS, "winmac.exe"}:
        return wine.real(path, "mods")
    return path


# --- the game, while it is open ----------------------------------------------------------------------------------------
# These launchers run the game inside their own program, so that is what to look for; their start windows don't count.
GAME = re.compile(r"^(?:larp(?:-znver\d+)?|vodka(?:-rdna)?|(?:re)?victory(?:-\w+)?|darner|foxhound|oceandrive|minixs|bandaid|kovak|kelvaroq|winmac|shadder-.*engine|game_\w+_master)\.exe$", re.I)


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


def folder_of(program: str, env=None) -> str:
    """The mods folder that a launcher's program uses."""
    env = os.environ if env is None else env
    program, _, prefix = program.partition("|")
    local, at, stem = env.get("LOCALAPPDATA") or "", os.path.dirname(program), os.path.basename(program).lower()
    if not WINDOWS and not local:
        if not prefix and "/drive_c/" in program:
            prefix = program.partition("/drive_c/")[0]
        rows = [h[0] for p in ([prefix] if prefix else wine.prefixes(env)) for h in wine.homes(p)]
        name = layer_of(stem)
        local = next((h for h in rows if os.path.isdir(os.path.join(h, name))), rows[0] if rows else "")
    if "revictory" not in stem and layer_of(stem) in ("victory", "darner"):
        home = env.get("VICTORY_HOME" if layer_of(stem) == "victory" else "DARNER_HOME")
        return os.path.join(home, "mods") if home else os.path.join(local, layer_of(stem), "mods")
    if stem.startswith("minixs"):
        return next((p for p in (os.path.join(local, x, "mods") for x in ("minixs", "larp")) if os.path.isdir(p)), os.path.join(local, "larp", "mods"))
    beside, above = wine.real(at, "mods"), wine.real(os.path.dirname(at), "mods")
    order = [above, beside] if os.path.basename(at).lower() == "bin" else [beside]
    if stem.startswith("larp"):
        order.append(os.path.join(local, "larp", "mods"))
    return next((p for p in order if os.path.isdir(p)), order[0])


def _where(env) -> list[tuple[str, str, str]]:
    """(%LOCALAPPDATA%, %APPDATA%, the prefix they are in) for each Windows that a launcher can be in: this one, or every prefix."""
    if WINDOWS or env.get("LOCALAPPDATA"):
        return [(env.get("LOCALAPPDATA") or "", env.get("APPDATA") or "", "")]
    return [(*h, p) for p in wine.prefixes(env) for h in wine.homes(p)]


def name_of(program: str) -> str:
    """What the player calls the launcher that a program belongs to."""
    program = program.partition("|")[0]
    stem = os.path.splitext(os.path.basename(program))[0]
    return next((n for n in ("larp-more-better", "larp-amd", "Nerr", "WinMac") if n.lower() in program.lower()), "larp" if stem.lower() == "larp-launcher" else stem)


_looked: dict = {}


def _look(tops: list[str], fresh: bool) -> list[str]:
    """The launchers that were only unzipped somewhere. Looked for once, and again with "Check again"."""
    k = tuple(tops)
    if fresh or k not in _looked:
        _looked.clear()
        _looked[k] = wine.look((*PROGRAMS, "winmac.exe"), list(tops))
    return _looked[k]


def spots(env=None, ran_with: str = "", fresh: bool = False) -> list[Spot]:
    """Every mods folder on this PC that a launcher may use, the likeliest first. ran_with: "when|program" (and "|prefix"), the launcher
    that was open with the game while this app looked. fresh: look for unzipped launchers again (Linux and Mac)."""
    env = os.environ if env is None else env
    where = _where(env)
    others = not WINDOWS and not env.get("LOCALAPPDATA")
    return _found(where, env, ran_with, [p for p in dict.fromkeys(w[2] for w in where) if p] if others else None, fresh, wine.share(env) if others else "")


def _found(where: list, env=None, ran_with: str = "", look_in: list[str] | None = None, fresh: bool = True, share: str = "") -> list[Spot]:
    env, rows, used = {} if env is None else env, [], ""

    def add(name, *parts, layer=""):
        if all(parts):
            rows.append((name, wine.real(*parts) if len(parts) > 1 else parts[0], layer or layer_of(name)))

    when, _, program = ran_with.partition("|")
    if program:
        used = folder_of(program, env)
        add(name_of(program), used)
        when = float(when) if re.fullmatch(r"\d+(?:\.\d+)?", when) else 0.0
    # what Kerosene's installer wrote down: on Windows in %LOCALAPPDATA%, on Linux in ~/.local/share (and in a prefix, by install.bat)
    for local, prefix in [*((w[0], w[2]) for w in where), (share, "")]:
        if not local:
            continue
        here = (lambda p, x=prefix: wine.path_of(p, x)) if share else (lambda p: p)
        for line in reversed(_lines(os.path.join(local, "Kerosene", "installs.txt"))):  # launcher|zip|what was named|mods folder
            p = line.split("|")
            if len(p) == 4:
                add(p[0].strip(), here(p[3].strip()))
        for f, name in (("installer-larp-folder.txt", "larp"), ("installer-vodka-folder.txt", "Vodka")):
            for line in _lines(os.path.join(local, "Kerosene", f))[:1]:
                root = here(line.strip('"'))
                add(name, root, "mods")
                add(name, root, "bin", "mods")
    add("larp", env.get("LARP_MODS_DIR"))
    add("VIctory", env.get("VICTORY_HOME"), "mods")
    add("darner", env.get("DARNER_HOME"), "mods")
    for local, roaming, _ in where:
        for name, *at in (("larp-more-better", "larp-more-better", "mods"), ("VIctory, foxhound or Ocean Drive", "victory", "mods"), ("larp", "larp", "mods"), ("MiniXS", "minixs", "mods"), ("darner", "darner", "mods"),
                          ("Vodka", "VODKA", "mods"), ("Vodka", "AmericasLauncher", "sources", "vodka", "target", "release", "mods"), ("larp", "CNF-Larp-Community", "mods"), ("larp-amd", "CNF-Larp-AMD", "mods"), ("ReVIctory", "revictory", "mods")):
            add(name, local, *at)
        add("vodka-rdna", roaming, "app.vglalala.vodka-rdna", "mods")
        add("Kovak", roaming, "app.kovak", "mods")
    there = set()  # a launcher that has no mods folder yet can be chosen too
    for exe in _look(look_in, fresh) if look_in is not None else ():
        there.add(at := mods_in(exe))
        add(name_of(exe), at)
    out: dict[str, Spot] = {}
    for name, mods, layer in rows:
        k = os.path.normcase(os.path.realpath(mods) if look_in is not None else os.path.normpath(mods))
        if k not in out and (os.path.isdir(mods) or mods in there):
            has = {n.lower() for n in os.listdir(mods)} if os.path.isdir(mods) else set()
            out[k] = Spot(name, os.path.normpath(mods), layer, last_run(mods), bool(has & {"kerosene.asi", "vicehook.dll"}))
    if program:
        s = next((s for s in out.values() if os.path.normcase(os.path.normpath(used)) == os.path.normcase(s.mods)), None)
        if s:
            s.ran = max(s.ran, when)
    return sorted(out.values(), key=lambda s: (-s.ran, not s.menu))


def best(rows: list[Spot]) -> Spot | None:
    """The folder of the launcher that is really used, or None when nothing says so."""
    return next((s for s in rows if s.ran or s.menu), None)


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
    helped = "too late for vicerpf's loader" in more and ours > when - 120  # both start their log anew with each game
    if not when and not helped:
        return None
    said = more if helped else text
    return {"when": max(when, ours) if helped else when, "packs": bool(re.search(r"^  packs\.rpf\s*$", said, re.M | re.I)), "opened": bool(re.search(r"^open [^\n]*packs\.rpf\s*\n\s*-> ", said, re.M | re.I)),
            "refused": bool(re.search(r"signature switch(?: not found|: unexpected bytes|: VirtualProtect failed)|the game keeps its own files", said)),
            "late": not helped and "loader notification: registered" in text and not re.search(r"^game image at|own executable", text, re.M)}


def seen(mods: str | None, since: float, rows: list[Spot]) -> dict:
    """Whether the game has read what was installed in `mods` at `since`: {"state", "when", "name", "mods"}.
    read; refused; late (see loader_said); stopped (the loader ran, the game never got to the archive); empty (it ran and our archive
    wasn't there); ignored (the launcher used this folder and left the loader out); elsewhere (the game ran with another folder); waiting."""
    got = loader_said(mods) if mods else None
    if got and got["when"] > since:
        state = "empty" if not got["packs"] else "refused" if got["refused"] else "read" if got["opened"] else "late" if got["late"] else "stopped"
        return {"state": state, "when": int(got["when"])}
    same = lambda a, b: os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))  # noqa: E731
    for s in rows:
        if s.ran > since:
            return {"state": "ignored" if mods and same(s.mods, mods) else "elsewhere", "when": int(s.ran), "name": s.name, "mods": s.mods}
    return {"state": "waiting", "when": 0}


def log_lines(mods: str, most: int = 40) -> list[str]:
    """The lines of the loader's log that say what went wrong, for the help report."""
    rows = [x for x in _lines(os.path.join(mods, files.LOG)) or _lines(os.path.join(mods, files.LOG_WAS))][:60] + [x for x in _lines(os.path.join(mods, LOG)) if not x.startswith(("read ", "command line"))]
    keep = [i for i, x in enumerate(rows) if i < 26 or "packs.rpf" in x.lower() or x.startswith("->") or re.search(r"not found|refused|error|failed|not used", x, re.I)]
    return [rows[i][:240] for i in keep[:most]]
