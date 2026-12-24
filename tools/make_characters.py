"""Write junkyard/web/characters.json: the game's characters with what each one wears, and ready-made looks.

    python tools/make_characters.py <save-garage folder> <astra-xo folder>

The characters, their pieces and what a piece is are Save Garage's tables (engine/charlooksnpc.py, charlooksworn.py,
charlooksdata.py), based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage), GPL-3.0 with the terms in
NOTICE-SaveGarage.txt. From Astra XO (GPL-3.0 with the terms in its NOTICE.md, kept in CREDITS.md):

Astra XO by JazzBuzz (https://github.com/jazzbuzz/astraxo-gta6-save-editor) - Discord: https://discord.gg/vmpcVMerAN

- ui/look-builder-data.js: which character each numbered look is; the numbers are XENO Custom Build's, by Xeno;
- engine/neon/story_looks.json: the outfits of the story, modded looks and costumes for Lucia and Jason (from Save
  Garage 1.64.0; the names of the modded and costume looks are Astra XO's);
- engine/new_looks_data.py: 26 more characters, whose pieces are from VIce Studio by Loomirr (GPL-3.0,
  https://github.com/Loomirr/VIceStudio). Its last row, Bella, was given to Astra XO alone by Mic Scripts: left out here.

Every table is read as data: none of these programs' code runs. Only the layout of the file is new.
"""
import ast
import collections
import json
import os
import re
import sys

SG, AX = (os.path.join(sys.argv[1], "engine"), sys.argv[2])
OUT = os.path.join(os.path.dirname(__file__), "..", "junkyard", "web", "characters.json")
BASE = "44e21c90"  # a piece as it is worn at first
SHOWN = {"head", "eyes", "eyecaps", "hands", "feet", "hair", "brows", "lashes", "teeth"}  # what of a face and body has a model to show


def table(path, name):
    with open(path, encoding="utf-8") as f:
        t = ast.parse(f.read())
    return next(ast.literal_eval(n.value) for n in t.body if isinstance(n, ast.Assign) and any(getattr(x, "id", "") == name for x in n.targets))


roles = {}
for f in ("charlooksdata.py", "charlooksnpc.py"):
    r = table(os.path.join(SG, f), "ROLES")
    for k, v in r.items():
        if isinstance(v, str) and " " in v or k in SHOWN:  # role: codes
            roles.update({c: k for c in v.split()})
        else:  # code: role
            roles[k] = v
extra = table(os.path.join(AX, "engine", "new_looks_data.py"), "ROLES")
for k, v in extra.items():
    if isinstance(v, str) and re.match(r"^[0-9a-f]{8}\b", v):
        roles.update({c: k for c in v.split()})
    else:
        roles.setdefault(k, v)
text = lambda rows: " ".join(c if s in ("", BASE) else f"{c}.{s}" for c, s in rows)  # noqa: E731
split = lambda t: [(c.partition(".")[0], c.partition(".")[2]) for c in t.split()]  # noqa: E731


def skin(codes):
    return text([(c, s) for c, s in codes if roles.get(c) in SHOWN or c not in roles])


people, ALL_SKIN = {}, set()


def add(who, pid, model, name, kind, face, hair, body, outfit, looks=1):
    ALL_SKIN.update(c for c, _s in face + hair + body)
    people[(who, pid)] = {"i": f"{who}/{pid}", "w": "L" if who == "lucia" else "J", "m": model, "n": name, "k": kind, "s": skin(face + hair + body), "c": text(outfit), "o": looks}


worn = table(os.path.join(SG, "charlooksworn.py"), "LOOKS")
for p in table(os.path.join(SG, "charlooksdata.py"), "PRESETS"):
    if p["id"].startswith("story_"):
        continue  # a face of a story look, not a person
    w = worn.get(p["id"], p)
    add(p["who"], p["id"], p["model"], p["name"], "cast", *([tuple(x) for x in w[k]] for k in ("face", "hair", "body", "outfit")), looks=p["outfits"])
for pid, model, who, kind, name, outfits, face, hair, body, outfit in table(os.path.join(SG, "charlooksnpc.py"), "LOOKS"):
    add(who, pid, model, name, kind, split(face), split(hair), split(body), split(outfit), looks=outfits)
for who, pid, name, _words, kind, model, _own, face, hair, body, outfit in table(os.path.join(AX, "engine", "new_looks_data.py"), "NEW"):
    if pid == "bella" or (who, pid) in people:
        continue
    add(who, pid, model, name, "cast" if kind == "story" else "monster", split(face), split(hair), split(body), split(outfit))

with open(os.path.join(AX, "ui", "look-builder-data.js"), encoding="utf-8") as f:
    js = f.read()
numbers = json.loads(js[js.index("({") + 1:js.rindex("})") + 1])["numbers"]
lost = collections.Counter()
OTHER_IDS = {"older_jason": "jason_old", "andres": "andres_deleon", "cesar": "cesar_navarro", "gustavo": "gustavo_herrera", "celine": "hotel_widow"}  # Astra XO's -> Save Garage's
for who, rows in numbers.items():
    for n, pid in rows.items():
        p = people.get((who, OTHER_IDS.get(pid, pid)))
        if p:
            p.setdefault("x", []).append(int(n))
        else:
            lost[f"{who}/{pid}"] += 1
for p in people.values():
    if "x" in p:
        p["x"].sort()

with open(os.path.join(AX, "engine", "neon", "story_looks.json"), encoding="utf-8") as f:
    story = json.load(f)
looks = []
for x in story["looks"]:
    group = x.get("group") or {"modded": "Modded looks", "costume": "Costumes"}[x["set"]]
    looks.append({"i": f"look/{x['n']}", "w": "J" if x["nth"] else "L", "n": x["name"], "k": x["set"], "g": group, "c": text([tuple(k) for k in x["kits"]])})

# lashes and the like that some tables list with the clothes
web = os.path.dirname(OUT)
known = set()
for f in ("wardrobe.json", "wardrobe-others.json"):
    with open(os.path.join(web, f), encoding="utf-8") as h:
        for g in json.load(h)["garments"]:
            known |= {c if isinstance(c, str) else c[0] for c in g["c"]}
for p in people.values():
    skinny = [x for x in split(p["c"]) if x[0] not in known and x[0] in ALL_SKIN]
    p["c"], p["s"] = text([x for x in split(p["c"]) if x not in skinny]), " ".join(filter(None, (p["s"], text(skinny))))

rows = sorted(people.values(), key=lambda p: ({"cast": 0, "monster": 1, "people": 2}[p["k"]], p["n"].lower(), p["i"]))
out = {"from": ["Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)",
                "Astra XO by JazzBuzz (https://github.com/jazzbuzz/astraxo-gta6-save-editor) - Discord: https://discord.gg/vmpcVMerAN",
                "Contains material from VIce Studio by Loomirr, GPL-3.0 (https://github.com/Loomirr/VIceStudio)",
                "The look numbers are those of XENO Custom Build by Xeno"],
       "people": rows, "looks": looks}
with open(OUT, "w", encoding="utf-8", newline="\n") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
print(os.path.getsize(OUT) // 1024, "KB;", len(rows), "characters:", dict(collections.Counter(p["k"] for p in rows)), "|", len(looks), "looks:", dict(collections.Counter(x["k"] for x in looks)))
print("numbers:", sum(len(p.get("x", [])) for p in rows), "on", sum("x" in p for p in rows), "characters; without a character:", dict(lost))
codes = {c.partition(".")[0] for p in rows + looks for c in p["c"].split()}
print("garments worn:", len(codes), "of them without a name here:", len(codes - known), sorted(codes - known)[:8])
