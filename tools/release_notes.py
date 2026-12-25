"""The text of a release: what CHANGELOG.md says about this version, and which file is for whom. python tools/release_notes.py [tags] > notes.md
tags: the releases that are published already (v0.22.0 ...). Versions between the newest of them and this one were never downloads of their own,
so what they brought is told as well."""
import os
import re
import sys

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(*at: str) -> str:
    with open(os.path.join(root, *at), encoding="utf-8") as f:
        return f.read()


def notes(published: tuple = ()) -> str:
    v = re.search(r'__version__ = "(.+?)"', read("junkyard", "__init__.py"))[1]
    rows = re.findall(r"^## (\d[\d.]*)\n+(.+?)(?=^## |\Z)", read("CHANGELOG.md"), re.M | re.S)
    if not rows or rows[0][0] != v:
        raise SystemExit(f"CHANGELOG.md says nothing about {v} yet")
    out = {t.lstrip("v") for t in published}
    last = next((i for i, (n, _) in enumerate(rows) if n in out), 1)
    new = "\n\n".join((f"### Also new, from {n}\n\n" if i else "") + text.strip() for i, (n, text) in enumerate(rows[:max(last, 1)]))
    new = re.sub(r"\n  (?=\S)", " ", new)  # one line for each point: GitHub shows a line's end in a release
    return f"""## New

{new}

## Which file

| Your system | File | Then |
|---|---|---|
| **Windows** 10, 11 | `JUNKYARD-{v}-Windows.zip` | Unzip the whole folder, open `JUNKYARD.exe`. Windows may ask: "More info", then "Run anyway". |
| **Linux**, Steam Deck | `JUNKYARD-{v}-Linux-x86_64.tar.xz` | Unpack the whole folder, open `JUNKYARD`. |
| **Mac**, macOS 12.3 or later | `JUNKYARD-{v}-macOS.zip` | Move both apps to Applications, then allow them as "READ ME FIRST" says. |

**Have it already?** On Windows and Linux, start `Update JUNKYARD` in its folder: it gets this by itself (from 0.21.1 on). Older, or still called VRC2GTAVI? Unpack this to a new folder and open it, then delete the old folder. Your mods, settings and pictures stay either way.

To install clothes you also need GTA VI with a launcher that loads mods, [vicerpf](https://github.com/0x000NULL/vicerpf/releases) for your system, and about 7 GB of room. The [README](https://github.com/Yujisuru/JUNKYARD-----ViceTools#readme) has step-by-step guides.

**Experimental:** start with one piece. A standard PS5 or Xbox can't load this modded clothing. A problem? In Setup press "Copy a help report", then "Report a problem".

Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage). A modified version, not the official one."""


if __name__ == "__main__":
    print(notes(tuple(sys.argv[1:])))
