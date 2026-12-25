"""A project as a mod: one .glb with its parts, lying on the lead's body with their weights, and a page that says which garment they take the
place of, what skin they hide, and which options the player can choose from. The file is JUNKYARD's own kind (.junkpack)."""
from __future__ import annotations

import hashlib
import io
import os
import re

import numpy as np

from junkyard import __version__, cover, outfits, packs, project

from . import cloth, exchange, store


class PackError(ValueError):
    pass


def rows_of(w: store.Work, bump: bool = True, more: bool = False) -> list[dict]:
    """The project's parts that are switched on, ready to write. more: also those that only an option switches on."""
    out, extra = [], {pid for g in w.now["groups"] for x in g["options"] for pid, y in x["parts"].items() if y.get("on")} if more else set()
    for p in w.now["parts"]:
        if not p["on"] and p["id"] not in extra:
            continue
        m, pic = w.mesh(p["mesh"]), w.picture(p["picture"])
        out.append({"id": p["id"], "name": p["name"], "mesh": m, "picture": cloth.past_the_edges(pic, m, max(4, pic.shape[0] // 200)), "bump": relief(w, p) if bump else None, "look": p["look"], "slot": w.now["slot"]})
    if not out:
        raise PackError("There is nothing in this project to send yet. Make or bring in a piece first.")
    return out


def relief(w: store.Work, p: dict) -> np.ndarray | None:
    """A part's relief at the strength that is set."""
    k = p["look"]["bump"]
    if not p.get("bump_map") or k <= 0:
        return None
    n = w.picture(p["bump_map"])[..., :3].astype(np.float32) / 127.5 - 1
    n[..., :2] *= k
    n[..., 2] = np.maximum(n[..., 2], 0.05)
    n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)
    return np.rint((n + 1) * 127.5).clip(0, 255).astype(np.uint8)


def made_on(w: store.Work) -> dict:
    """Which body the piece lies on: what the project was made on, whatever is connected at the moment."""
    return {"body": "real" if w.now["real"] else "stand-in"}


def file_name(name: str, ending: str) -> str:
    return (re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip()[:80] or "Piece") + ending


def write(w: store.Work, body) -> tuple[str, bytes]:
    """(file name, the mod). The parts become one piece with a material each, so that they take one garment's place together."""
    now, rows = w.now, rows_of(w, more=True)
    glb = exchange.glb(rows, body, {"project": w.id, "made": int(now["changed"]), **made_on(w)}, dyed=True)
    glb = _as_one_piece(glb, now["name"], now["slot"])
    adjust = {**({} if now["hide_skin"] else {"hide_skin": False}), **({"skin": now["skin"]} if now["hide_skin"] and now["skin"] else {})}
    mesh = now["name"]
    swaps = []
    if now["garment"]:
        g = now["garment"]
        swaps.append({"mesh": mesh, "model": "", "who": now["who"], "garment": g["garment"], "gta": g["gta"], "gta_model": g["gta_model"], "items": g["items"], "slot": g["slot"] or now["slot"], "piece": now["name"],
                      "fit": now["slot"] or None, "adjust": adjust, "on": True})
    pictures: dict[str, bytes] = {}
    shots: dict[str, bytes] = {}
    still = _still(w, shots)
    for s in swaps:
        s["shot"] = still
    groups = []
    here = {p["id"]: p for p in now["parts"] if any(r["id"] == p["id"] for r in rows)}
    for g in now["groups"]:
        options = []
        for x in g["options"]:
            mats = {}
            for pid, y in x["parts"].items():
                if pid not in here:
                    continue
                on = y.get("on", True)
                if not on:
                    if here[pid]["on"]:
                        mats[here[pid]["name"]] = {"hide": True}
                    continue
                if not here[pid]["on"]:
                    mats[here[pid]["name"]] = {"show": True}
                if _pictured(here[pid], y):
                    continue  # as it is without the option
                m = w.mesh(here[pid]["mesh"])
                pic = w.picture(y["picture"]) if y.get("mesh") == here[pid]["mesh"] or y.get("painted", True) or not y.get("fabric") else cloth.woven(m, y["fabric"], here[pid].get("wide"))[0]
                pic = cloth.shown(cloth.past_the_edges(pic, m, 8), y["look"])
                data = outfits.png_bytes(pic)
                name = hashlib.sha256(data).hexdigest()[:16] + ".png"
                pictures[name] = data
                mats[here[pid]["name"]] = {**mats.get(here[pid]["name"], {}), "picture": name}
            options.append({"name": x["name"], "note": x.get("note", ""), "shot": _shot(w, x.get("shot"), shots, 512), "materials": mats, "shapes": {}, "off": []})
        if options:
            groups.append({"name": g["name"], "type": g["type"], "options": options, "start": g.get("start") or ([] if g["type"] == "many" else [options[0]["name"]])})
    note = "\n".join(x for x in (now["note"], now["link"]) if x)
    about = {"made_with": f"ViceTools {__version__}", "name": now["name"], "author": now["author"], "note": note, "version": now["version"], "cover": _shot(w, now.get("cover"), shots, 1280) or ("" if swaps else still)}
    info = {"name": now["name"], "author": now["author"], "note": note, "modversion": now["version"], "settings": {}, **({"from_game": True} if now["from_game"] else {}),
            "swaps": swaps, "pieces": [mesh], "groups": project.clean_groups(groups), "hidden": [p["name"] for p in here.values() if not p["on"]], "vicetools": w.id, "adjust": adjust, "fit": now["slot"], "who": now["who"],
            "outfit": {"file": "piece.glb", "size": len(glb), "sha256": hashlib.sha256(glb).hexdigest(), "included": "outfit/0/piece.glb"}}
    b = io.BytesIO()
    packs.bundle(b, about, [info], pictures, shots, [(glb, "outfit/0/piece.glb")])
    return file_name(now["name"], packs.ENDING), b.getvalue()


def _shot(w: store.Work, name, shots: dict, side: int) -> str:
    """A picture of the project among the pack's pictures to look at; its name there."""
    if not name or not os.path.isfile(w.picture_path(name)):
        return ""
    shots[name[:16] + ".webp"] = packs.shot(w.picture_path(name), side)
    return name[:16] + ".webp"


def _still(w: store.Work, shots: dict) -> str:
    """The piece by itself, as the list of projects shows it."""
    at = os.path.join(w.folder, "picture.webp")
    if not os.path.isfile(at):
        return ""
    data = packs.shot(at, 384)
    name = hashlib.sha256(data).hexdigest()[:16] + ".webp"
    shots[name] = data
    return name


def unseen(w: store.Work) -> bool:
    """Is what is on the stage now none of the options? Then nobody will see it once the mod is in JUNKYARD."""
    for g in w.now["groups"]:
        if g["type"] == "one" and g["options"] and not any(all(_same(p, x["parts"].get(p["id"])) for p in w.now["parts"]) for x in g["options"]):
            return True
    return False


def _same(p: dict, y: dict | None) -> bool:
    return y is None or bool(y.get("on", True)) == bool(p["on"]) and (not p["on"] or _pictured(p, y))


def _pictured(p: dict, y: dict) -> bool:
    """The same picture in the same colour, or the same fabric cut anew."""
    fabric = bool(p.get("fabric")) and p["fabric"] == y.get("fabric") and not p.get("painted") and not y.get("painted", True)
    return (y["picture"] == p["picture"] or fabric) and _dye(y["look"]) == _dye(p["look"])


def _dye(look: dict) -> list:
    return [look.get("dye"), look.get("amount") if look.get("dye") else 1, look.get("light")]


def _as_one_piece(glb: bytes, name: str, slot: str) -> bytes:
    """The file with all its parts as one mesh of several materials."""
    from junkyard import gltf
    doc, data = gltf._read_glb(glb)
    prims = [q for m in doc["meshes"] for q in m["primitives"]]
    doc["meshes"] = [{"name": name, "extras": {"slot": slot or ""}, "primitives": prims}]
    first = next(i for i, n in enumerate(doc["nodes"]) if "mesh" in n)
    doc["nodes"] = doc["nodes"][:first] + [{"name": name, "mesh": 0, "skin": 0}]
    doc["scenes"][0]["nodes"] = [i for i in doc["scenes"][0]["nodes"] if i < first] + [first]
    return gltf._pack(doc, data[:doc["buffers"][0]["byteLength"]])


def regions(body) -> dict | None:
    """Which region of the skin each point of the body is in, for choosing by hand: {"points": [...], "layers"}; None without the game's body."""
    if body.region is None:
        return None
    return {"regions": body.region.astype(np.uint16), "layers": cover.LAYERS[:2]}


def skin_text(bits: dict) -> str:
    return ":".join(cover.text_of(set(bits.get(layer, ())), "low") for layer in cover.LAYERS[:2])
