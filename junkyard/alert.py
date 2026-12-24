"""JUNKYARD in the game: a page in Kerosene's menu that puts the swaps on the lead, and messages that say whether they are on.

tools/windows/alert/alert.c is the plugin (JUNKYARD.asi). It runs on ViceHook, which Kerosene comes with, so it only goes
into a mods folder that has ViceHook. Beside it JUNKYARD.txt lists the swaps; it writes what it found to JUNKYARD.log and what to
keep on to JUNKYARD.ini.
"""
from __future__ import annotations

import os
import re

from .files import rename as _rename, write as _write

FROM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "native", "JUNKYARD.asi")
PLUGIN, LIST, LOG, KEEP = "JUNKYARD.asi", "JUNKYARD.txt", "JUNKYARD.log", "JUNKYARD.ini"
WAS = tuple("VRC2GTAVI" + n[len("JUNKYARD"):] for n in (PLUGIN, LIST, LOG, KEEP))  # up to 0.19


def possible(mods: str | None) -> str:
    """"" when it can be put there, else why not: "app" (it isn't in this copy of the app), "hook" (no ViceHook there)."""
    if not os.path.isfile(FROM):
        return "app"
    return "" if mods and os.path.isfile(os.path.join(mods, "ViceHook.dll")) else "hook"


_seen: dict = {}


def menu(mods: str | None) -> str:
    """Whether the page in Kerosene's menu can put clothes on: "yes", "none" (no Kerosene there), "old" (its ViceHook is older than 0.29.2)."""
    try:
        at = os.path.join(mods or "", "ViceHook.dll")
        if not mods or not os.path.isfile(os.path.join(mods, "Kerosene.asi")):
            return "none"
        s = os.stat(at)
        key = (at, s.st_mtime_ns, s.st_size)
        if key not in _seen:
            with open(at, "rb") as f:
                got = b"\0pedWornEquip\0" in f.read(1 << 27)
            _seen.clear()
            _seen[key] = got
        return "yes" if _seen[key] else "old"
    except OSError:
        return "none"


def lines(swaps: list[dict], outfits: dict[str, str]) -> str:
    """outfits: a mod's id -> its name, as the page calls it."""
    clean = lambda t: re.sub(r"[|\r\n\t]+", " ", str(t or "")).strip()  # noqa: E731
    rows = [f"{'L' if s['who'] == 'lucia' else 'J'}|{clean(s.get('piece') or s.get('mesh')) or 'A piece'}|{clean(s.get('gta')) or 'a garment'}|{','.join(s['items'][:48])}|{clean(s.get('slot'))}|{clean(outfits.get(s.get('outfit')))}" for s in swaps if s.get("items")]
    return "".join(r + "\n" for r in rows)


def rename(mods: str | None) -> None:
    """The plugin of an older version, called VRC2GTAVI, becomes this one, with what it was told and what the player chose to keep on."""
    if mods and not possible(mods) and os.path.isfile(os.path.join(mods, WAS[0])):
        with open(FROM, "rb") as f:
            plugin = f.read()
        _rename(mods, tuple(zip(WAS, (PLUGIN, LIST, LOG, KEEP))))
        _write(os.path.join(mods, PLUGIN), plugin)


def put(mods: str, swaps: list[dict], outfits: dict[str, str]) -> bool:
    """Whether it is there now. The list goes first: without it the plugin stays quiet."""
    if possible(mods) or not swaps:
        return False
    with open(FROM, "rb") as f:
        plugin = f.read()
    rename(mods)
    _write(os.path.join(mods, LIST), lines(swaps, outfits).encode("utf-8"))
    _write(os.path.join(mods, PLUGIN), plugin)
    return True


def take(mods: str | None) -> None:
    for n in (PLUGIN, LIST, LOG, KEEP, *WAS) if mods else ():
        try:
            os.remove(os.path.join(mods, n))
        except OSError:
            pass


def there(mods: str | None) -> bool:
    return bool(mods) and any(os.path.isfile(os.path.join(mods, n)) for n in (PLUGIN, WAS[0]))


def found(mods: str | None, since: float = 0) -> dict:
    """What it found the last time the game ran, after `since`: item code -> "worn", "owned" or "not owned"."""
    try:
        at = os.path.join(mods or "", LOG)
        if os.stat(at).st_mtime < since:
            return {}
        with open(at, encoding="utf-8", errors="replace") as f:
            return {m.group(1): m.group(2) for m in re.finditer(r"^  [LJ] .* \(([0-9a-f]{8})(?:, \.\.\.)?\): (worn|owned|not owned)$", f.read(1 << 20), re.M)}
    except OSError:
        return {}


def log_lines(mods: str) -> list[str]:
    try:
        with open(os.path.join(mods, LOG), encoding="utf-8", errors="replace") as f:
            return [x.rstrip()[:240] for x in f][-60:]
    except OSError:
        return []
