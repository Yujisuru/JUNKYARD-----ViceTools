"""The swaps as one vicerpf mod: every VRChat piece's own mesh in the files of the garment it replaces.

One mod for all of them, because they share one picture (atlas.py): the game has one spare pair to show it with
(kits.py), so installing again always replaces the whole set.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import struct
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from . import cover, fitting, game, kits, part, people, vicemod


@dataclass
class Job:
    """One swap, ready to build."""
    label: str  # "Parker for Eris Basics Zip Hoodie"
    who: str
    items: list[str]  # Save Garage's item codes of the garment
    prepared: fitting.Prepared
    wearers: list[tuple[str, str]] = field(default_factory=list)  # characters it was put on: (the game's model, name)
    hides: dict = field(default_factory=dict)  # the skin it covers: cover.hidden's layer -> regions


@dataclass
class Report:
    swaps: list = field(default_factory=list)  # per job: label, garments, colours, others, notes
    warnings: list = field(default_factory=list)
    files: int = 0
    folder: str = ""


class BuildError(ValueError):
    pass


def png(rgb: np.ndarray) -> bytes:
    b = io.BytesIO()
    Image.fromarray(rgb).save(b, "PNG", compress_level=3)
    return b.getvalue()


def build(g: game.Game, jobs: list[Job], folder: str, say=lambda step, text: None, side: int = 2048, bodies: dict | None = None) -> Report:
    """Write the mod folder. say(fraction, text) tells how far it is."""
    if not jobs:
        raise BuildError("There is no swap to build yet: put a piece on a garment first.")
    rep = Report(folder=folder)
    say(0.03, "Reading your game's clothes")
    g.index(lambda s: say(0.06, s))
    say(0.12, "Reading the wardrobe data")
    main = kits.Kits(g.kits_xml())

    targets, owner = [], {}
    own = {}  # the characters' own files, by where they are in the game: (whose, the file)

    def file_of(where: str, name: str, read) -> kits.Kits | None:
        if where not in own:
            try:
                own[where] = name, read()
            except (kits.KitError, game.GameError) as e:
                own[where] = name, None
                rep.warnings.append(f"{name}'s own outfit file couldn't be changed ({e}), so a piece may show the old garment's colours on them.")
        return own[where][1]

    for j in jobs:
        for model, name in j.wearers:
            file_of(people.entry(model), name, lambda: kits.Kits.of(g.converted(people.entry(model), ".xml"), [h for h, n in g.index()["by_hash"].items() if n]))
        pieces = main.pieces(j.items) or list(dict.fromkeys(p for model, _n in j.wearers if own[people.entry(model)][1] for p in own[people.entry(model)][1].pieces(j.items)))
        if not pieces:
            raise BuildError(f"{j.label}: this garment has no model in your version of the game. Pick another garment.")
        for p in pieces:
            if p in owner:
                raise BuildError(f"{owner[p]} and {j.label} use the same garment model in the game. Move one of them to another garment.")
            owner[p] = j.label
        targets.append([(p, *g.garment(p)) for p in pieces])

    say(0.2, "Shaping the pieces")
    colour, surface, done, facts = fitting.finish([j.prepared for j in jobs], side)
    say(0.45, "Writing the models")
    templates, moves = {}, {}  # moves: does the game move the old garment's cloth by itself
    shutil.rmtree(folder, ignore_errors=True)
    files: list[str] = []

    def put(rel: str, data: bytes) -> None:
        to = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(to), exist_ok=True)
        with open(to, "wb") as f:
            f.write(data)
        files.append(to)

    total = sum(len(t) for t in targets)
    n = 0
    for j, goals, fin in zip(jobs, targets, done):
        if j.who not in templates:
            templates[j.who] = g.template(j.who)
            if set(templates[j.who]) != set(game.ENDS):
                raise BuildError("the garment used as a mould isn't complete in this game: vicerpf may need its names read again (Setup).")
        try:  # the first of its models tells for all of them
            moves[j.label] = part.simulated(*g.garment_file(goals[0][1]))
        except (part.PartError, game.GameError, IndexError, ValueError, TypeError, struct.error):
            pass
        for _piece, name, ends in goals:
            n += 1
            say(0.45 + 0.3 * n / total, f"Writing {j.label}")
            for end, archive in ends.items():
                data, virt = templates[j.who][end]
                data = part.plain_image(part.named(data, virt, game.TEMPLATES[j.who], name), virt)
                v, ph = part.write(data, virt, fin.levels[end])
                put(f"{archive}/{name}{end}.zdd", part.sized(v, ph))

    say(0.8, "Writing the pictures")
    put(f"{kits.STORE}/{kits.COLOUR}.png", png(colour))
    put(f"{kits.STORE}/{kits.SURFACE}.png", png(surface))

    say(0.86, "Changing the wardrobe data")
    before = {where: k.xml for where, (_name, k) in own.items() if k}
    for who in dict.fromkeys(j.who for j in jobs):
        file_of(f"{kits.OUTFITS}/{kits.OWN_OUTFIT[who]}", who.title(), lambda: kits.Kits.of(g.outfit_xml(who), [p for t in targets for p, *_ in t]))
    # how this file writes its lists of hidden skin, told by the game's own garments; where they don't tell, no skin is hidden
    order, facts["hide_lists"] = None, {}
    for who, b in (bodies or {}).items():
        if order is None and any(j.hides for j in jobs if j.who == who):
            order, facts["hide_lists"] = cover.order_of(main.lists(), b)

    def hides(j: Job, k: kits.Kits) -> dict | None:
        if order is None or not j.hides or not j.prepared.info["adjust"]["hide_skin"]:
            return None
        same = order if k.high_first == main.high_first else order.replace("low", "high") if order.startswith("low") else order.replace("high", "low")
        return {layer: cover.text_of(bits, same) for layer, bits in j.hides.items() if bits}

    for j, goals, fin in zip(jobs, targets, done):
        ps = [p for p, *_ in goals]
        did = main.show_picture(ps, hides=hides(j, main))
        notes = []
        if did["skin_inherited"]:
            notes.append("the old garment still hides some skin under it: a hole can show where the new piece is smaller")
        if moves.get(j.label):
            notes.append("the game moves the old garment's cloth by itself, which can push the hair about: if it does, pick a plain garment for this piece")
        mine = {i.lower() for i in j.items}
        others = [k.id for k in main.items_of(main.wearers(ps)) if k.id not in mine]
        rep.swaps.append({"label": j.label, "garments": len(goals), "colours": len(mine), "others": len(others), "wearers": [n for _m, n in j.wearers],
                          "levels": fin.info["levels"], "notes": notes, "pictures": j.prepared.pictures(), "changed": did, "moves": moves.get(j.label), "models": [name for _p, name, _e in goals]})
        hair = j.prepared.slot == "Hair"
        if hair:
            asked = main.hide_hair(ps)
            did["hair"] = asked
            if not asked["asked"]:
                notes.append("this garment can't make the game hide the lead's own hair, so it shows under the new one: put the hair on a full-head mask")
        for where, (name, k) in own.items():
            n = k.show_picture(ps, hides=hides(j, k))["variants"] if k else 0
            if hair and k:
                k.hide_hair(ps)
            did["own"] = did.get("own", 0) + n
            if k and not n and any(people.entry(m) == where for m, _n in j.wearers):
                notes.append(f"{name}'s own file doesn't name this garment, so the old one may still show on them")
    put(f"{kits.KITS_ENTRY}.xml", main.xml.encode("utf-8"))
    for where, (_name, k) in own.items():
        if k and k.xml != before.get(where):
            put(f"{where}.xml", k.xml.encode("utf-8"))

    vicemod.write_manifest(folder, game.MOD_NAME, files, g.build_id(), "Clothes in place of GTA VI garments (made with JUNKYARD)")
    rep.files = len(files)
    say(0.95, "Checking the mod with vicerpf")
    errors, warns = g.check(folder)
    if errors:
        raise BuildError("vicerpf's check found a problem, so nothing was installed: " + "; ".join(errors[:3]))
    rep.warnings += [w for w in warns if "no such entry" not in w]
    with open(folder.rstrip("/\\") + "-report.json", "w", encoding="utf-8") as f:  # beside it: a mod folder holds game files only
        json.dump({"swaps": rep.swaps, "warnings": rep.warnings, "picture": facts}, f, indent=1, default=float)
    say(1.0, "Ready")
    return rep
