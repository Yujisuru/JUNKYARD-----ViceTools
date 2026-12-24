"""JUNKYARD-files.dll beside vicerpf's mod loader: it gives the game the rebuilt archives under a launcher that starts its mods late.

larp-more-better maps the game first and loads the mods last. vicerpf's loader waits for the game to be mapped, so there it does nothing
and no swap can show. tools/windows/files/files.c does the same job in that case, and nothing in any other. It goes in and out with the
swaps, and writes what it did to JUNKYARD-files.log.
"""
from __future__ import annotations

import os

FROM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "native", "JUNKYARD-files.dll")
HELPER, LOG = "JUNKYARD-files.dll", "JUNKYARD-files.log"
WAS, LOG_WAS = "VRC2GTAVI-files.dll", "VRC2GTAVI-files.log"  # up to 0.19


def write(at: str, data: bytes) -> None:
    """Only when it is another one: a file that the game has open can't be replaced."""
    try:
        with open(at, "rb") as f:
            if f.read() == data:
                return
    except OSError:
        pass
    with open(at + ".new", "wb") as f:
        f.write(data)
    try:
        os.replace(at + ".new", at)
    except OSError:
        os.remove(at + ".new")
        raise


def rename(mods: str, pairs) -> None:
    """Files that the app put there under its first name get their new one; the first of them is a program, which goes: only one of the
    two may run. It can't go while the game has it open: then nothing is changed, and the next time does it."""
    (program, _), *rest = pairs
    if not os.path.isfile(os.path.join(mods, program)):
        return
    os.remove(os.path.join(mods, program))
    for old, new in rest:
        a, b = os.path.join(mods, old), os.path.join(mods, new)
        if os.path.isfile(a) and not os.path.isfile(b):
            os.replace(a, b)


def put(mods: str | None) -> bool:
    """Whether it is there now."""
    if not mods or not os.path.isdir(mods) or not os.path.isfile(FROM):
        return False
    rename(mods, ((WAS, HELPER), (LOG_WAS, LOG)))
    with open(FROM, "rb") as f:
        write(os.path.join(mods, HELPER), f.read())
    return True


def there(mods: str | None) -> bool:
    return bool(mods) and any(os.path.isfile(os.path.join(mods, n)) for n in (HELPER, WAS))


def take(mods: str | None) -> None:
    for n in (HELPER, LOG, WAS, LOG_WAS) if mods else ():
        try:
            os.remove(os.path.join(mods, n))
        except OSError:
            pass
