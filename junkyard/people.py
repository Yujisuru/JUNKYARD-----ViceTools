"""The game's characters, dressed the way the game dresses them: what each one wears (web/characters.json), and the
models of it from the player's own game.

Each character has a file of their own in packs.rpf (character_kits_streamed.rpf/<model>.zkit) with a copy of every piece
they can wear and their outfits. How an outfit is written there is as vicerpf reads it (src/catalog.rs, MIT, 0x000NULL):
a list of pieces and shapes, tagged "character" when it is a whole person, that can name other lists (a head, a body).
"""
from __future__ import annotations

import functools
import json
import os
import re
import xml.etree.ElementTree as ET

from . import game, garments, kits, vicemod

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "characters.json")
F_OUTFITS, F_LIST, F_TAGS = "_0x9BCF5F90", "_0xFB5BB20D", "_0x12F85293"
KITTYPE, CHARACTER = vicemod.joaat("kittype"), vicemod.joaat("character")
SKIN = re.compile(r"^(?:player_story\d+_\d+_)?(?:head|hand|feet|hair|beard|brow|lash|eye|teeth|tooth|tongue|body|moustache|chesthair|scalp)")
# another shape of the same skin or what hides in a mouth: not worth its time to show
INSIDE = re.compile(r"^(?:player_story\d+_\d+_)?(?:teeth|tooth|tongue)")
CHILD = re.compile(r"_[mf][ki]\d")  # a child's or a baby's body in the game's names: none is in the app's list, and none is shown or dressed here
GARMENT = re.compile(r"(?:player_story\d+_\d+_)?([a-z]+_[a-z]{1,2}\d_\d+)")  # a file's garment: the wardrobe's name for its model
MODEL = re.compile(r"[a-z0-9_]{3,80}")


class Cast:
    def __init__(self, g: game.Game, shelf: garments.Shelf):
        self.game, self.shelf = g, shelf
        self._own: dict[str, tuple] = {}

    def own(self, model: str) -> tuple[dict, list]:
        """What the character's own file says: ({piece: {shape: [models]}}, [outfits, each [(piece, shape)]])."""
        if model not in self._own:
            try:
                text = self.game.converted(entry(model), ".xml")
                by_hash = self.game.index()["by_hash"]
                k = kits.Kits.of(text, [h for h, n in by_hash.items() if n])
                got = {i: garments.models_of(k, i, by_hash) for i in k.kits}, outfits_in(text)
            except (game.GameError, kits.KitError, ET.ParseError):  # no file of that name, or not laid out as expected
                got = {}, []
            self._own[model] = got
            while len(self._own) > 6:
                del self._own[next(iter(self._own))]
        return self._own[model]

    def look(self, p: dict, outfit: int = 0) -> dict:
        """A character in one of their outfits: the pieces, each with the key of its model (garments.Shelf)."""
        lead = p["i"].startswith("look/")
        own, more = ({}, []) if lead else self.own(p["m"])
        skin, wears = pairs(p.get("s", "")), pairs(p["c"])
        name = {}

        def files(code, state):
            if (code, state) not in name:
                name[code, state] = self.shelf.worn(code, state, own)
            return name[code, state]

        outfits = [wears]
        seen = [{c for c, s in wears if files(c, s)}]
        for o in more:
            clothes = [x for x in o if files(*x) and not SKIN.match(files(*x)[0])]
            these = {c for c, _s in clothes}
            if these and these not in seen:
                outfits.append(clothes)
                seen.append(these)
        outfit = outfit if 0 <= outfit < len(outfits) else 0
        rows = [{"c": c, "names": files(c, s), "skin": False} for c, s in outfits[outfit]]
        if lead:
            rows += [{"c": n, "names": [n], "skin": True} for n in game.BODY_PARTS["jason" if p["w"] == "J" else "lucia"]]
        else:
            rows += [{"c": c, "names": files(c, s), "skin": True} for c, s in skin]
        if any(CHILD.search(n) for r in rows for n in r["names"]):
            raise game.GameError("This character isn't shown here.")
        seen, want = set(), []  # files: two pieces can name one
        for r in rows:
            r["names"] = [n for n in r["names"] if n not in seen and not INSIDE.match(n)]
            seen.update(r["names"])
            if r["names"]:
                want.append({"g": r["c"], "names": r["names"]})
        got = self.shelf.take(want)
        parts = [{"c": r["c"], "key": got["made"][r["c"]], "skin": r["skin"], "m": r["names"][0]} for r in rows if r["c"] in got["made"]]
        tone = next((self.shelf.mean(x["key"]) for x in parts if x["skin"] and "head_" in x["m"]), None)
        for x in parts:  # vicerpf gives each part a stand-in skin: the head's for all of them
            if x["skin"] and re.search(r"(?:^|_)(?:hand|feet|body)_", x["m"]):
                x["tone"] = tone
        return {"outfits": [[c for c, _s in o] for o in outfits], "outfit": outfit, "parts": parts, "own": bool(own),
                "models": {c: GARMENT.match(files(c, s)[0]).group(1) for o in outfits for c, s in o if files(c, s) and GARMENT.match(files(c, s)[0])},
                "files": {c: files(c, s)[0] for o in outfits for c, s in o if files(c, s)}, "without": [r["c"] for r in rows if not r["skin"] and r["c"] not in got["made"]]}


def entry(model: str) -> str:
    if not MODEL.fullmatch(model):
        raise game.GameError("not a character's name")
    return f"{kits.OUTFITS}/{model}.zkit"


def pairs(text: str) -> list[tuple[str, str]]:
    return [(c.partition(".")[0], c.partition(".")[2] or f"{vicemod.joaat('Base'):08x}") for c in text.split()]


@functools.cache
def everyone() -> dict[str, dict]:
    with open(DATA, encoding="utf-8") as f:
        d = json.load(f)
    return {p["i"]: p for p in d["people"] + d["looks"]}


def _hash(t: str | None) -> int | None:
    t = (t or "").strip()
    if not t:
        return None
    return int(t, 16) if re.fullmatch(r"0x[0-9A-Fa-f]{1,8}", t) else vicemod.joaat(t)


def outfits_in(text: str) -> list[list[tuple[str, str]]]:
    """Every whole person in a character's file, with the lists it names opened."""
    root = ET.fromstring(text)
    box = root if root.tag == F_OUTFITS else root.find(f".//{F_OUTFITS}")
    lists, whole = {}, []
    for o in box if box is not None else ():
        rows = o.find(F_LIST)
        if rows is None:
            continue
        key = _hash(o.findtext(kits.F_ID))
        lists.setdefault(key, []).append([(_hash(i.findtext(kits.F_ID)), _hash(i.findtext(kits.F_VARIANT))) for i in rows])
        for t in o.find(F_TAGS) if o.find(F_TAGS) is not None else ():
            if _hash(t.findtext(kits.F_KIND)) == KITTYPE and any(_hash(v.text) == CHARACTER for v in t.iter() if v is not t and (v.text or "").strip()):
                whole.append(lists[key][-1])
                break

    def opened(rows, above):
        for item, shape in rows:
            if item is None:
                continue
            if item in lists and item not in above:
                for inner in lists[item]:
                    yield from opened(inner, above | {item})
            elif item not in lists:
                yield f"{item:08x}", f"{shape if shape is not None else vicemod.joaat('Base'):08x}"

    out = []
    for w in whole:
        rows = list(dict.fromkeys(opened(w, frozenset())))
        if rows and rows not in out:
            out.append(rows)
    return out[:60]
