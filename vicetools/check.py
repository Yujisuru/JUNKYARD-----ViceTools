"""Look a project over before it goes to JUNKYARD: what would go wrong in the game, in plain words, with what to do about each. Nothing is changed
here: a row can carry the tool that puts it right, and the window offers it as a button."""
from __future__ import annotations

import os

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from junkyard import fitting, poses, slots

from . import cloth, mesh as M, store

MOST = fitting.TRIANGLES["+hi"]  # what the game's own garments come to: more is thinned when it is built
SAID = {"up": "raises her arms", "bent": "bends her arms", "walk": "walks", "sit": "sits down"}
POSE = {"up": "Arms up", "bent": "Arms bent", "walk": "Walking", "sit": "Sitting"}
SKIN = {"Top", "Shirt", "Jacket", "Sweater or hoodie", "Gilet", "Bra or bikini top", "Swimsuit", "Full body", "Trousers, shorts or skirt", "Leggings", "Underwear", "Socks", "Gloves"}  # clothes that lie on the body


def row(level: str, title: str, text: str, part: dict | None = None, **more) -> dict:
    """level: "stop" (it would look broken), "warn" (worth a look) or "tip". more: "fix" {"label", "path", "body"}, "go" (a tab) or "pose"."""
    return {"level": level, "title": title, "text": text, "part": part["id"] if part else "", "name": part["name"] if part else "", **more}


def tool(label: str, do: str, **more) -> dict:
    return {"label": label, "path": "/api/change", "body": {"do": do, **more}}


def count(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


# --- what is measured -------------------------------------------------------------------------------------------------------

def openings(m: M.Mesh) -> np.ndarray:
    """How far around each opening in the cloth is, in metres. The ends of a cord or a zip don't count: only what is in a larger piece."""
    inv = M.weld(m.p)[0]
    e = M.borders(m.f, inv)[:, :2]
    if not len(e):
        return np.zeros(0)
    n = inv.max() + 1
    lab = connected_components(coo_matrix((np.ones(len(e)), (inv[e[:, 0]], inv[e[:, 1]])), (n, n)), False)[1][inv[e[:, 0]]]
    long = np.bincount(lab, np.linalg.norm(m.p[e[:, 0]] - m.p[e[:, 1]], axis=1))
    of = M.pieces(m)
    size = np.bincount(of, fitting._areas(m.p, m.f))
    hole = np.zeros(len(long))
    hole[lab] = size[of[M.borders(m.f, inv)[:, 2]]]
    return long[(np.bincount(lab) > 0) & (hole > 0.02)]


def loose(m: M.Mesh) -> np.ndarray:
    """(triangles,) those of small bits that float beside the piece."""
    lab = M.pieces(m)
    n = int(lab.max()) + 1
    out = np.zeros(len(m.f), bool)
    if n < 2 or n > 4000:
        return out
    a = fitting._areas(m.p, m.f)
    size = np.bincount(lab, a, n)
    small = np.nonzero((size < size.sum() * 0.002) & (size < 0.0015))[0]
    if not len(small) or len(small) == n:
        return out
    big = np.unique(m.f[~np.isin(lab, small)])
    d = cKDTree(m.p[big]).query(m.p[m.f].mean(1))[0]
    for i in small:
        mine = lab == i
        if d[mine].min() > 0.025:
            out |= mine
    return out


def stretch(m: M.Mesh, body, pose: str) -> float:
    """How much of the cloth (0 to 1) is pulled apart in a pose: sides that become four times as long and more than 4 cm longer."""
    q = poses.bend(m.p, m.names, m.bi, m.bw, poses.turns(body, pose))
    e = m.f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 3, 2)
    was, now = (np.linalg.norm(x[e[..., 0]] - x[e[..., 1]], axis=2) for x in (m.p, q))
    bad = ((now > was * 4) & (now - was > 0.04)).any(1)
    a = fitting._areas(m.p, m.f)
    return float(a[bad].sum() / max(a.sum(), 1e-9))


def turned(m: M.Mesh, near: np.ndarray, way: np.ndarray) -> float:
    """How much of the piece shows its inside to the world. near, way: the body's nearest point to the middle of each triangle, and outward there."""
    n = np.cross(m.p[m.f[:, 1]] - m.p[m.f[:, 0]], m.p[m.f[:, 2]] - m.p[m.f[:, 0]])
    a = np.linalg.norm(n, axis=1)
    return float(a[(n * way).sum(1) < 0].sum() / max(a.sum(), 1e-12))


# --- the rows ----------------------------------------------------------------------------------------------------------------

def of_part(w: store.Work, p: dict, body, facts: dict | None = None) -> list[dict]:
    out, m, f = [], w.mesh(p["mesh"]), facts if facts is not None else {}
    she = "her" if w.now["who"] == "lucia" else "him"
    said = lambda t: t.replace("her arms", "his arms") if she == "him" else t  # noqa: E731
    slot = w.now["slot"]
    # how it moves
    have = {b.name for b in body.bones}
    known = np.isin(np.array(m.names), list(have))
    held = (m.bw * known[m.bi]).sum(1)
    lost = int((held < 0.5).sum())
    f["lost"] = lost / max(len(m.p), 1)
    if lost > max(2, len(m.p) * 0.0005):
        out.append(row("stop", "Parts of it hang on no bone", f"{count(lost, 'point')} would stay behind when {'she' if she == 'her' else 'he'} moves. Take the movement from the skin under the piece.", p, fix=tool("Take it from the skin", "skin_weights")))
    else:
        tall = float(np.ptp(m.p, axis=0).max())
        if len(m.names) == 1 and tall > 0.35 and slot in SKIN:
            out.append(row("warn", "It moves as one stiff piece", f"All of it follows one bone ({m.names[0]}). Clothes bend with the body when they take the movement from the skin.", p, fix=tool("Take it from the skin", "skin_weights")))
        else:
            worst = {k: stretch(m, body, k) for k in SAID}
            f["stretch"] = worst
            k = max(worst, key=worst.get)
            if worst[k] > 0.01:
                out.append(row("stop" if worst[k] > 0.06 else "warn", f"It tears when {'she' if she == 'her' else 'he'} {said(SAID[k])}", f"{worst[k]:.0%} of the cloth is pulled far apart there. Some of it follows the wrong bones.", p, pose=k, fix=tool("Take it from the skin", "skin_weights")))
    # where it is
    surf = fitting.surface_of(body)
    if surf is not None and len(m.f):
        some = np.random.default_rng(0).permutation(len(m.f))[:6000]
        t = m.p[m.f[some]].mean(1)
        _pt, way, d, _t, _b = surf.closest(t)
        few = M.Mesh(m.p, m.f[some], m.uv, m.names, m.bi, m.bw)
        f["inside"], f["far"], f["turned"] = float((d < -0.004).mean()), float(np.median(np.abs(d))), turned(few, None, way)
        if f["far"] > 0.30:
            out.append(row("stop", "It isn't on the body", f"Most of it is {f['far'] * 100:.0f} cm away from {she}. Move it with Size and place, or bring it in again with \"Fit it\".", p, go="model"))
        elif slot in SKIN:
            if f["inside"] > 0.12:
                out.append(row("warn", "Skin would poke through", f"{f['inside']:.0%} of it lies in the body.", p, fix=tool("Move it out of the skin", "out")))
            if f["turned"] > 0.75:
                out.append(row("stop" if not p["look"]["inside"] else "warn", "It is inside out", "Its outside looks at the body. The game shows a triangle from its front only.", p, fix=tool("Turn it round", "inside_out")))
    # its shape
    o = openings(m)
    small = int(((o > 0.02) & (o < 0.09)).sum())
    f["holes"] = small
    if small:
        out.append(row("warn" if small > 3 else "tip", f"It has {count(small, 'small hole')}", "Tears and pinholes less than 9 cm around. They are easy to miss here, and catch the eye in the game.", p, fix=tool("Close them", "close")))
    bits = loose(m)
    f["loose"] = int(bits.sum())
    if bits.any():
        n = len(np.unique(M.pieces(m)[bits]))
        out.append(row("warn", f"{count(n, 'bit')} float beside it" if n > 1 else "A bit floats beside it", "Small loose pieces that touch nothing, usually left over from another program.", p, fix=tool("Take them away", "bits")))
    # its picture
    out += of_picture(w, p, m, f)
    return out


def of_picture(w: store.Work, p: dict, m: M.Mesh, f: dict) -> list[dict]:
    out = []
    try:
        rgba = w.picture(p["picture"])
    except (OSError, store.StoreError, SyntaxError, ValueError):
        return [row("stop", "Its picture can't be read", "The file is missing or damaged. Undo, or choose the picture again.", p, go="picture")]
    if p.get("bump_map") and p["look"]["bump"] and not os.path.isfile(w.picture_path(p["bump_map"])):
        out.append(row("warn", "Its relief can't be read", "The file is missing. Make it anew from the picture.", p, fix={"label": "Make it from the picture", "path": "/api/material", "body": {"relief": True}}))
    h, v = rgba.shape[:2]
    on = np.asarray(cloth._shape(m, 256).resize((min(v, 256), min(h, 256)))) > 0
    few = rgba[np.linspace(0, h - 1, on.shape[0]).astype(int)][:, np.linspace(0, v - 1, on.shape[1]).astype(int)]
    a = few[on] if on.any() else few.reshape(-1, 4)
    clear, half = float((a[:, 3] < 90).mean()), float(((a[:, 3] >= 90) & (a[:, 3] < 215)).mean())
    f["clear"], f["half"] = clear, half
    if p["look"]["holes"] and clear > 0.97:
        out.append(row("stop", "All of it is cut out", "The picture is clear nearly everywhere, and what is clear is cut out: nothing would be left.", p, fix={"label": "Don't cut it out", "path": "/api/material", "body": {"look": {"holes": False}}}))
    elif not p["look"]["holes"] and clear > 0.02:
        out.append(row("warn", "Clear parts would be solid", f"{clear:.0%} of the picture is clear, but \"Cut out where the picture is clear\" is off.", p, fix={"label": "Cut them out", "path": "/api/material", "body": {"look": {"holes": True}}}))
    if half > 0.15:
        out.append(row("tip", "Half see-through cloth becomes solid", f"{half:.0%} of the picture is half clear, like lace or tights. The game's clothes are either there or not.", p, go="picture"))
    wide = p.get("wide") or cloth.scale_of(m)
    f["sharp"] = max(h, v) / max(wide, 1e-6)
    plain = float(few[..., :3].reshape(-1, 3).std(0).max()) < 1.5
    if plain and not p.get("layers") and not p["look"]["dye"] and tuple(few[0, 0, :3]) == (205, 205, 205):
        out.append(row("tip", "It has no picture yet", "It would be plain grey. Choose a fabric, paint it, or bring in a picture.", p, go="picture"))
    elif not plain and f["sharp"] < 160:
        out.append(row("tip", "Its picture is coarse", f"{v} x {h} pixels over {wide:.1f} m of cloth: it will look blurred from near. A picture of {'1024' if f['sharp'] * 2 > 160 and max(h, v) < 1024 else '2048'} pixels would be sharp.", p, go="picture"))
    uv = m.uv[m.f]
    a3 = fitting._areas(m.p, m.f)
    none = np.ptp(uv, axis=1).max(1) < 1e-6  # (a turned-in edge lies on the picture as a line: that is as it should be)
    f["no_place"] = float(a3[none].sum() / max(a3.sum(), 1e-9))
    if f["no_place"] > 0.15 and not plain:
        out.append(row("warn", "Part of it has no place on the picture", f"{f['no_place']:.0%} of it shows a single colour, because the model came without a layout (UV map) there. Unwrap it in Blender.", p, go="pack"))
    return out


def look(w: store.Work, body) -> dict:
    """{"rows": [...], "fine": [what is in order]}"""
    now, out = w.now, []
    parts = [p for p in now["parts"] if p["on"]]
    if not parts:
        return {"rows": [row("stop", "There is nothing to send", "Every part is left out, or the project is empty.", go="model")], "fine": []}
    if bool(now["real"]) != bool(body.real):
        out.append(row("warn", "It was made on another body", f"It lies on {'the body from your game' if now['real'] else 'the stand-in body'}, and {'that can' + chr(39) + 't be read now' if now['real'] else 'your game is connected now'}. Connect the game in JUNKYARD's Setup, then open the project again."))
    for p in parts:
        out += of_part(w, p, body)
    total = sum(len(w.mesh(p["mesh"]).f) for p in parts)
    if total > MOST:
        big = max(parts, key=lambda p: len(w.mesh(p["mesh"]).f))
        n = len(w.mesh(big["mesh"]).f)
        out.append(row("warn" if total > 3 * MOST else "tip", f"It has {total:,} triangles", f"The game's copy is thinned to {MOST:,} by itself. Make it lighter here first to see how that looks.", big,
                       fix=tool("Make it lighter", "lighter", share=round(float(np.clip((MOST - (total - n)) / n if total - n < MOST * 0.8 else MOST / total, 0.02, 0.95)), 3))))
    if now["slot"] not in slots.ALL:
        out.append(row("stop", "It has no slot yet", "Say what it is (a top, trousers, a hat), so that it goes over and under the right things.", go="wear"))
    elif not now["garment"]:
        out.append(row("tip", "It takes the place of nothing yet", "Pick the garment of the game that it replaces, or do that in JUNKYARD.", go="wear"))
    for g in now["groups"]:
        if len(g["options"]) == 1 and g["type"] == "one":
            out.append(row("tip", f"\"{g['name']}\" has one option only", "With \"Choose one\" there is nothing to choose. Add another, or delete the group.", go="options"))
        seen: dict[str, str] = {}
        for x in g["options"]:
            k = repr(sorted((i, bool(y.get("on", True)), y["picture"], sorted(y["look"].items())) for i, y in x["parts"].items()))
            if k in seen:
                out.append(row("warn", f"Two options look the same: {seen[k]} and {x['name']}", "Make the piece look as one of them should, then press the camera beside it.", go="options"))
            seen.setdefault(k, x["name"])
    if not now["author"] or not now.get("cover"):
        lack = " and ".join(t for t, no in (("who made it", not now["author"]), ("a cover picture", not now.get("cover"))) if no)
        out.append(row("tip", "Its page is still empty", f"Add {lack} if you want to share it.", go="pack"))
    if now["from_game"]:
        out.append(row("tip", "It began as a garment of the game", "The file holds Rockstar's model. It's meant for your own game: think twice before you share it."))
    bad = {r["title"] for r in out if r["level"] != "tip"}
    fine = [t for t, words in (("It moves with the body", ("bone", "stiff", "tears")), ("It lies on the body", ("on the body", "poke", "inside out")), ("No holes and no loose bits", ("hole", "beside it")),
                               ("Its pictures can be read", ("read", "cut out", "Clear"))) if not any(x in b for b in bad for x in words)]
    order = {"stop": 0, "warn": 1, "tip": 2}
    return {"rows": sorted(out, key=lambda r: order[r["level"]]), "fine": fine}
