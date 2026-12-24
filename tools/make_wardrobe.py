"""Write junkyard/web/wardrobe.json and wardrobe-others.json from Save Garage's wardrobe tables.

    python tools/make_wardrobe.py <save-garage folder>

Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage): the garments, their names, colours, codes and
outfit slots are its tables (engine/garmentfamilies.py, garmentnames.py, itemcatalog.py, npcweardata.py, npcpiecedata.py), grouped the way
its Wardrobe page groups them. See NOTICE-SaveGarage.txt. Only the layout of the file is new.
"""
import collections
import json
import os
import re
import sys

sg = sys.argv[1]
sys.path.insert(0, os.path.join(sg, "engine"))
import charlookshash  # noqa: E402
import garmentfamilies  # noqa: E402
import garmentnames  # noqa: E402
import itemcatalog  # noqa: E402
import npcpiecedata  # noqa: E402
import npcweardata  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "junkyard", "web")

# the outfit slots, in the page's order: Save Garage's 18 (its Custom hash section) and the ones its items have besides
MORE = {"69705384": "Leggings", "1023711e": "Full body", "f3d6b88d": "Gilet", "54c8d2be": "Helmet", "1078a25f": "Headphones",
        "259c49af": "Rings", "9fd13851": "Body armour"}
NO_HASH = ["Gloves", "Neckwear", "Belts and straps", "Costume pieces"]  # garments the game sells in no outfit slot
SLOTS = dict(charlookshash.SLOTS)
order = list(SLOTS.values())
for name, after in (("Leggings", "Trousers, shorts or skirt"), ("Full body", "Leggings"), ("Gilet", "Jacket"), ("Helmet", "Hat"),
                    ("Headphones", "Helmet"), ("Rings", "Bracelet"), ("Body armour", "Swimsuit")):
    order.insert(order.index(after) + 1, name)
order += NO_HASH
ALL = {**SLOTS, **MORE}

# a garment type (the longest start that fits) for garments the item catalogue gives no slot
TYPES = {
    "tshirt": "Top", "tanktop": "Top", "bodice": "Top", "basetops": "Top", "shirt": "Shirt", "sweatshirt": "Sweater or hoodie",
    "hoodie": "Sweater or hoodie", "jacket": "Jacket", "coat": "Jacket", "gilet": "Gilet", "pants": "Trousers, shorts or skirt",
    "shorts": "Trousers, shorts or skirt", "skirt": "Trousers, shorts or skirt", "dress": "Full body", "shirtdress": "Full body",
    "basebottoms": "Leggings", "fullbody": "Full body", "shoes": "Shoes", "boots": "Shoes", "socks": "Socks", "hat": "Hat",
    "bandana": "Hat", "helmet": "Helmet", "camerahelmet": "Helmet", "masks": "Mask", "wrap": "Mask", "headphones": "Headphones",
    "shades": "Glasses", "specs": "Glasses", "goggles": "Glasses", "watch": "Watch", "bracelet": "Bracelet", "anklets": "Bracelet",
    "rings": "Rings", "necklace": "Necklace", "piercing": "Earrings", "bra": "Bra or bikini top", "tapepasties": "Bra or bikini top",
    "undies": "Underwear", "lingerie": "Underwear", "swimsuit": "Swimsuit", "backpack": "Bag", "armor": "Body armour",
    "gloves": "Gloves", "neckwear": "Neckwear", "beltattachment": "Belts and straps", "costume": "Costume pieces",
}
WORDS = [  # for a garment known only by its description
    (r"earmuff|headset|headphone|ear defender", "Headphones"), (r"helmet|hard hat", "Helmet"), (r"glove|mitten", "Gloves"),
    (r"belt|holster|harness|suspender|braces|pouch", "Belts and straps"), (r"necktie|bow tie|\btie\b|scarf|cravat|lanyard|bandana around", "Neckwear"),
    (r"mask|balaclava|bandana|gaiter|face paint", "Mask"), (r"shades|glasses|goggles|specs|aviator|spectacle", "Glasses"),
    (r"watch|crowex", "Watch"), (r"bracelet|bangle|wristband|anklet", "Bracelet"), (r"\bring|rings", "Rings"),
    (r"necklace|chain|pendant|choker|dog tag|rosary", "Necklace"), (r"earring|piercing|stud|hoop", "Earrings"),
    (r"swimsuit|bikini set", "Swimsuit"), (r"\bbra\b|bikini top|pasties", "Bra or bikini top"),
    (r"brief|thong|g-string|underwear|panties|boxer|tanga|lingerie|bikini bottom", "Underwear"),
    (r"legging|tights|stocking", "Leggings"), (r"sock", "Socks"),
    (r"sneaker|shoe|boot|sandal|heel|flip-flop|slipper|loafer|clog|flipper|slides|trainers|moccasin|oxford|brogue", "Shoes"),
    (r"dress pants|trouser|pants|jeans|shorts|skirt|chino|jogger|cargo", "Trousers, shorts or skirt"),
    (r"jumpsuit|coverall|bodysuit|romper|dress|boiler suit|unitard|gown|robe|onesie", "Full body"),
    (r"gilet|vest\b|hi-vis", "Gilet"), (r"armou?r|plate carrier|guard", "Body armour"),
    (r"hoodie|sweat|jumper|sweater|pullover|cardigan", "Sweater or hoodie"), (r"jacket|coat|blazer|windbreaker|parka", "Jacket"),
    (r"t-shirt|tank|crop|vest top|corset|bustier|\btop\b|jersey|singlet|tee\b", "Top"), (r"shirt|blouse|polo", "Shirt"),
    (r"hat|cap|beanie|visor|headband|headwear|crown|hairnet|turban|hood", "Hat"), (r"bag|backpack|rucksack", "Bag"),
]
CATS = {"shoes/feet": "Shoes", "shoes": "Shoes", "bottoms": "Trousers, shorts or skirt", "glasses": "Glasses", "hats/headwear": "Hat",
        "hats": "Hat", "tops": "Top", "chains/necklaces": "Necklace", "underwear": "Underwear", "watches": "Watch", "bracelets": "Bracelet",
        "piercings": "Earrings", "rings": "Rings", "full-body": "Full body", "neckwear": "Neckwear", "bags": "Bag", "jewellery": "Necklace"}
TYPE_WORDS = {  # what a garment with no name in the game is called
    "tshirtcrewneck": "Crew neck T-shirt", "tanktopcasual": "Tank top", "pantsjeans": "Jeans"}


def by_type(t):
    best = max((k for k in TYPES if t.startswith(k)), key=len, default=None)
    return TYPES.get(best)


def by_words(text):
    low = re.sub(r"\(worn by.*", "", text).lower()
    return next((slot for rx, slot in WORDS if re.search(rx, low)), None)


def shape(t, slot, name):
    """The drawing a tile gets (web/shapes.js)."""
    low = (name or "").lower()
    t = t or ""
    rules = [("tshirt", "tee"), ("tanktop", "tank"), ("bodice", "corset"), ("basetops", "tee"), ("shirtdress", "dress"), ("shirt", "shirt"),
             ("sweatshirt", "sweater"), ("hoodie", "hoodie"), ("jacketcardigan", "cardigan"), ("jacketblazer", "blazer"), ("jacketsuit", "blazer"),
             ("jacket", "jacket"), ("coat", "coat"), ("gilet", "gilet"), ("pants", "trousers"), ("shorts", "shorts"), ("skirt", "skirt"),
             ("dress", "dress"), ("basebottoms", "leggings"), ("fullbody", "bodysuit"), ("shoesflipflops", "sandals"), ("shoessandals", "sandals"),
             ("shoescourts", "heels"), ("shoesslippers", "sandals"), ("shoes", "sneakers"), ("boots", "boots"), ("socks", "socks"),
             ("hatbucket", "bucket"), ("hatsun", "sunhat"), ("hatfedora", "sunhat"), ("hatcowboy", "cowboy"), ("hatbeanie", "beanie"),
             ("hatvisor", "visor"), ("hat", "cap"), ("bandana", "bandana"), ("helmet", "helmet"), ("camerahelmet", "helmet"), ("wrapbalaclava", "balaclava"),
             ("wrap", "bandana"), ("masks", "mask"), ("headphones", "headphones"), ("shades", "sunglasses"), ("specs", "glasses"), ("goggles", "goggles"),
             ("watch", "watch"), ("bracelet", "bracelet"), ("anklets", "bracelet"), ("rings", "ring"), ("necklace", "necklace"), ("piercing", "earrings"),
             ("brabikini", "bikini"), ("bra", "bra"), ("tapepasties", "bra"), ("undies", "briefs"), ("lingerie", "briefs"), ("swimsuit", "swimsuit"),
             ("backpack", "bag"), ("armor", "armour"), ("gloves", "gloves"), ("neckweartie", "tie"), ("neckwear", "tie"), ("beltattachment", "belt"),
             ("costume", "costume")]
    best = max((r for r in rules if t.startswith(r[0])), key=lambda r: len(r[0]), default=None)
    if best:
        return best[1]
    words = [("heel", "heels"), ("boot", "boots"), ("sandal", "sandals"), ("flip-flop", "sandals"), ("slides", "sandals"), ("skirt", "skirt"),
             ("shorts", "shorts"), ("dress pants", "trousers"), ("dress", "dress"), ("hoodie", "hoodie"), ("tank", "tank"), ("corset", "corset"),
             ("blazer", "blazer"), ("t-shirt", "tee"), ("beanie", "beanie"), ("bucket", "bucket"), ("bandana", "bandana"), ("balaclava", "balaclava"),
             ("goggles", "goggles"), ("shades", "sunglasses"), ("sunglasses", "sunglasses"), ("aviator", "sunglasses"), ("coat", "coat"), ("jacket", "jacket"),
             ("bikini", "bikini")]
    for w, s in words:
        if w in low:
            return s
    return {"Top": "tee", "Shirt": "shirt", "Jacket": "jacket", "Gilet": "gilet", "Sweater or hoodie": "sweater",
            "Trousers, shorts or skirt": "trousers", "Leggings": "leggings", "Full body": "bodysuit", "Shoes": "sneakers", "Socks": "socks",
            "Hat": "cap", "Helmet": "helmet", "Headphones": "headphones", "Mask": "mask", "Glasses": "glasses", "Watch": "watch",
            "Bracelet": "bracelet", "Rings": "ring", "Necklace": "necklace", "Earrings": "earrings", "Bra or bikini top": "bra",
            "Underwear": "briefs", "Swimsuit": "swimsuit", "Body armour": "armour", "Bag": "bag", "Gloves": "gloves", "Neckwear": "tie",
            "Belts and straps": "belt"}.get(slot, "costume")


def tidy(s):
    """A garment's label without its colour or what it was seen in."""
    s = re.sub(r"\s*\((?:costume|worn |[a-z ,&]*(?:red|navy|brown|black|white|blue|green|yellow|pink|grey|gray|purple|orange|beige|gold|silver|khaki|tan|cream|teal|olive|maroon))[^()]*\)", "", s, flags=re.I)
    s = re.sub(r"\s*\(shop colour \d+\)", "", s)
    return s.strip() or "Unnamed garment"


ITEMS = {i["id"]: i for i in itemcatalog.ITEMS}
V, L = garmentfamilies.VARIANTS, garmentnames.LABELS
hair = ("hair", "beard", "brows", "lashes", "chesthair", "bodyhair", "fingernails", "toenails", "lights", "towel")

out, skipped = [], collections.Counter()
for key, (who, model, typ, _style, name, _words, items) in garmentfamilies.FAMILIES.items():
    label = tidy(name or (L.get(items[0]) or ["Unnamed garment"])[0])
    votes = collections.Counter(ALL[ITEMS[i]["s"]] for i in items if i in ITEMS and ITEMS[i].get("s") in ALL)
    if not votes and typ and typ.startswith(hair) and not re.search(r"cap|hat", label, re.I):
        skipped[typ] += 1
        continue
    if not votes and re.search(r"goatee|buzz cut|slick back|\bfade\b|look setting", label, re.I):
        skipped["hair and look settings"] += 1
        continue
    slot = votes.most_common(1)[0][0] if votes else (by_type(typ) if typ else None) or by_words(label) or "Costume pieces"
    number = "" if name or not model else " " + model.rsplit("_", 1)[-1].lstrip("0")
    colours = []
    for i in items:
        v = V.get(i) or [None] * 6
        colours.append([i, v[1] or "", v[3] or ""])
    row = {"k": key, "w": "L" if who == "lucia" else "J", "n": label + (number if number != " " else ""), "s": order.index(slot),
           "d": shape(typ, slot, label), "c": colours}
    if model and not re.match(r"^[id][0-9a-f]{8}$", model):
        row["m"] = model
    out.append(row)

shop = {i["id"] for i in itemcatalog.ITEMS if i["l"] == 4}
missing = shop - {c[0] for r in out for c in r["c"]}
if missing:
    raise SystemExit(f"{len(missing)} wardrobe items are in no group: {sorted(missing)[:5]}")
out.sort(key=lambda r: (r["w"], r["s"], r["n"].lower(), r["k"]))
wardrobe = {"from": "Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)", "slots": order,
            "hash": {order.index(n): h for h, n in ALL.items()}, "garments": out}

KIND = {"tshirt": "T-shirt", "tanktop": "tank top", "basetops": "base top", "basebottoms": "leggings", "undies": "underwear", "neckwear": "", "masks": "mask",
        "beltattachment": "belt piece", "tapepasties": "pasties", "fullbody": "outfit", "camerahelmet": "camera helmet", "giletlife": "life"}
KIND_SAID = {"crewneck": "crew-neck", "vneck": "V-neck", "tube": "tube", "lifevest": "life vest", "jumpsuit": "jumpsuit"}


def by_model(model):
    """A garment's name from its model's: jackettrack_fr1_001 -> Track jacket."""
    t = re.sub(r"[^a-z].*$", "", model)
    kind = max((k for k in TYPES if t.startswith(k)), key=len, default="")
    rest = KIND_SAID.get(t[len(kind):], t[len(kind):])
    said = f"{rest} {KIND.get(kind, kind)}".strip() or "garment"
    return said[0].upper() + said[1:]


# the garments only other characters wear, one row for each model: a swap changes a model, whoever wears it
have = {c[0] for r in out for c in r["c"]}
named, tops = {}, {"tops": "Top", "bottoms": "Trousers, shorts or skirt", "full": "Full body", "under": "Underwear", "feet": "Shoes"}
for r in out:
    named.setdefault(r.get("m"), [r["s"], set()])[1].add(r["n"])
groups = {}
for h, p in npcweardata.WEAR_PIECES.items():
    if h in have:
        continue
    m = re.match(r"^(.*?)(?: \((.*)\))?$", p["label"])
    name, note = m.group(1), m.group(2) or ""
    slot = by_words(p["label"]) or CATS.get(p["cat"]) or "Costume pieces"
    if p["cat"] in ("shoes/feet", "shoes") and slot not in ("Socks",):
        slot = "Shoes"
    groups.setdefault((p["who"], slot, name, note, npcpiecedata.PIECES.get(h, ("",))[0]), []).append(h)
have |= set(npcweardata.WEAR_PIECES)
for h, (model, group, people) in npcpiecedata.PIECES.items():
    if h in have or not model:
        continue
    typ = re.sub(r"[^a-z].*$", "", model)
    slot = order[named[model][0]] if model in named else by_type(typ) or tops.get(group) or "Costume pieces"
    if slot == "Shirt" and typ.startswith("shirtdress"):
        slot = "Full body"
    name = next(iter(named[model][1])) if model in named and len(named[model][1]) == 1 else by_model(model)  # several names are several prints on one shape
    first = npcpiecedata.PEOPLE[people[0]][0] if people else ""
    note = f"worn by {first}" + (f" and {len(people) - 1} more" if len(people) > 1 else "") if first else ""
    who = "jason" if re.search(r"_m[a-z]\d", model) else "lucia"
    groups.setdefault((who, slot, name, note, model), []).append(h)
others = [{"w": "L" if who == "lucia" else "J", "s": order.index(slot), "n": name, "o": note, "d": shape(re.sub(r"[^a-z].*$", "", model), slot, name), "c": sorted(hs), **({"m": model} if model else {})}
          for (who, slot, name, note, model), hs in sorted(groups.items(), key=lambda g: (g[0][0], order.index(g[0][1]), g[0][2].lower(), g[0][3], g[0][4]))]

for name, data in (("wardrobe.json", wardrobe), ("wardrobe-others.json", {"from": wardrobe["from"], "garments": others})):
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(name, os.path.getsize(os.path.join(OUT, name)) // 1024, "KB")
for w in "LJ":
    rows = [r for r in out if r["w"] == w]
    n = collections.Counter(order[r["s"]] for r in rows)
    print(w, len(rows), "garments,", sum(len(r["c"]) for r in rows), "colours:", ", ".join(f"{s} {n[s]}" for s in order if n[s]))
    print("  others:", sum(1 for r in others if r["w"] == w), "groups,", sum(len(r["c"]) for r in others if r["w"] == w), "pieces")
print("left out (hair, nails, lights):", dict(skipped))
