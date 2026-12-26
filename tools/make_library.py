"""Write junkyard/web/library.json: hairstyles, beards, brows, lashes, hair colours and tattoos with their hash keys, from Save Garage's tables.

    python tools/make_library.py <save-garage folder>

Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage): the items, their names and who they are for are its tables (engine/
barberdata.py, hairdata.py, storyhair.py, tattoodata.py, tattoonames_extra.py; the shades of barber.py). See NOTICE-SaveGarage.txt. Only the
layout of the file is new. The tables are read as text: nothing of the folder is run. Clothes and people are in wardrobe.json and characters.json;
make-up is in no table, ViceTools lists it from the player's own game.
"""
import ast
import json
import os
import re
import sys

SG = os.path.join(sys.argv[1], "engine")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "junkyard", "web", "library.json")


def tables(name: str) -> dict:
    out = {}
    with open(os.path.join(SG, name), encoding="utf-8") as f:
        for n in ast.parse(f.read()).body:
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
                try:
                    out[n.targets[0].id] = ast.literal_eval(n.value)
                except ValueError:
                    pass
    return out


barber, game, story, tattoo, extra, shades = (tables(n) for n in ("barberdata.py", "hairdata.py", "storyhair.py", "tattoodata.py", "tattoonames_extra.py", "barber.py"))
ONE = {"lucia": "L", "jason": "J"}


def swatch(h: str, shown: str = "") -> list:
    name, label = barber["NAMES"].get(h, shown), re.sub(r" \d{3}$", "", game["NAMES"].get(h, ""))
    for k, v in shades["NAME_TONES"].items():
        if name.startswith(k):
            return ["#" + x for x in v if x]
    if label in shades["TONES"]:
        return ["#" + x for x in shades["TONES"][label] if x]
    fit = max((k for k in shades["TONES"] if all(w in f"{name} {label}".split() for w in k.split())), key=len, default=None)
    return ["#" + x for x in shades["TONES"][fit] if x] if fit else []


hair: dict = {}


def style(h, n, w, k, m="", o=""):
    r = hair.setdefault(h, {"h": h, "n": n, "w": w, "k": k})
    if w not in r["w"]:
        r["w"] += w
    if m and "_" in m:
        r["m"] = m
    if o:
        r["o"] = o


for who, rows in barber["STYLES"].items():
    for h, n in rows:
        style(h, n, ONE[who], "barber")
for h, n, m, _t in story["STYLES"]:
    style(h, n, "L", "story", m)
for h, n, m, _t in story["JASON_STYLES"]:
    style(h, n, "J", "story", m)
for h, n, m, worn in story["NPC_STYLES"]:
    style(h, n, "L", "npc", m, ", ".join(worn))
colour = re.compile(r" \d{3}$")
for h, n in game["NAMES"].items():
    if h not in hair and not colour.search(n):
        style(h, barber["NAMES"].get(h, n), "", "game")

colours: dict = {}
for who, rows in barber["COLOURS"].items():
    for h, n in rows:
        r = colours.setdefault(h, {"h": h, "n": n, "w": "", "k": "barber", "c": swatch(h, n)})
        r["w"] += ONE[who]
for h, n in game["NAMES"].items():
    if h not in colours and colour.search(n):
        colours[h] = {"h": h, "n": n, "w": "", "k": "game", "c": swatch(h, n)}

ZONES = {"torso": "Front", "back": "Back", "left arm": "Left arm", "right arm": "Right arm", "left leg": "Left leg", "right leg": "Right leg", "back left leg": "Left leg", "back right leg": "Right leg", "head": "Head", "neck": "Neck"}
tattoos = []
for h, (who, n, y, g, _only) in tattoo["TATTOOS"].items():
    n = n or extra["EXTRA"].get(h) or f"Tattoo {h}"
    m = re.fullmatch(r"(.*?) \(([A-Z][A-Za-z ]+)\)", n)
    z = ZONES.get(m.group(2).lower()) if m else None
    tattoos.append({"h": h, "n": m.group(1) if z else n, "w": ONE[who], "g": g, **({"y": y} if y is not None else {}), **({"z": z} if z else {})})

plain = lambda rows, w: [{"h": h, "n": n, "w": w, "k": "story", "m": m} for h, n, m, _t in rows]  # noqa: E731
beards = {h: {"h": h, "n": n, "w": "J", "k": "barber"} for h, n in barber["BEARDS"]}
for r in plain(story["BEARDS"], "J"):
    beards[r["h"]] = {**r, **{k: v for k, v in beards.get(r["h"], {}).items() if k == "k"}}
by_name = lambda r: (r["k"] == "game", r["n"].lower())  # noqa: E731
d = {"from": "Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)", "styles": list(tattoo["STYLES"]), "hair": sorted(hair.values(), key=by_name), "colours": sorted(colours.values(), key=by_name),
     "beards": sorted(beards.values(), key=by_name), "beard_colours": [{"h": h, "n": n, "w": "J", "k": "barber", "c": swatch(h, n)} for h, n in barber["BEARD_COLOURS"]],
     "brows": plain(story["BROWS"], "L"), "lashes": plain(story["LASHES"], "L"), "tattoos": sorted(tattoos, key=lambda r: (r["n"].startswith("Tattoo "), r["n"].lower(), r["w"]))}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
print({k: len(v) for k, v in d.items() if isinstance(v, list)}, os.path.getsize(OUT) // 1000, "kB")
print("no shade:", sum(not c["c"] for c in d["colours"]))
