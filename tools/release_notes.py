"""The text of a release: what CHANGELOG.md says about this version, and which file is for whom. python tools/release_notes.py > notes.md"""
import os
import re

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(*at: str) -> str:
    with open(os.path.join(root, *at), encoding="utf-8") as f:
        return f.read()


def notes() -> str:
    v = re.search(r'__version__ = "(.+?)"', read("junkyard", "__init__.py"))[1]
    m = re.search(rf"^## {re.escape(v)}\n+(.+?)(?=^## |\Z)", read("CHANGELOG.md"), re.M | re.S)
    if not m:
        raise SystemExit(f"CHANGELOG.md says nothing about {v} yet")
    new = re.sub(r"\n  (?=\S)", " ", m[1].strip())  # one line for each point: GitHub shows a line's end in a release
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
    print(notes())
