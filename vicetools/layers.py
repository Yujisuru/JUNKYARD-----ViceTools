"""Paint layers: a part's picture as a stack, from the cloth up. Each layer is a colour, a fabric, a picture or a tint of what lies under it, with a
mask that says where it shows. The stack is kept beside the picture that it makes (part["picture"]), so everything else goes on working with
that one picture: options, packs, Blender.

Clothes from Cyberpunk 2077 mods come with their own layers (junkyard/locker.py). Any other picture can be taken apart by its colours."""
from __future__ import annotations

import re
import uuid
from functools import lru_cache

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

from junkyard import bake, locker, outfits

from . import cloth, mesh as M, store

KINDS = ("colour", "fabric", "picture", "tint")
WHERE = ("all", "edge", "below", "shape")  # everywhere, along the open edges, up to a height, or a mask of its own
MOST = 40  # layers of one part
SIDE = 1024  # of a mask that is made here


class LayerError(ValueError):
    pass


def new(kind: str, name: str = "", **more) -> dict:
    return {"id": uuid.uuid4().hex[:6], "name": store.clean(name, 60) or {"colour": "Colour", "fabric": "Fabric", "picture": "Picture", "tint": "Tint"}[kind], "on": True, "kind": kind, "colour": "#c2334d", "first": "", "shade": 0,
            "paint": "", "light": 0.0, "opacity": 1.0, "where": "all", "mask": "", "width": 0.02, "up": 0.35, "soft": 0.2, "fabric": None, "picture": "", **more}


def clean(d: dict, old: dict) -> dict:
    """A layer with the changes that the window asks for, as far as they make sense."""
    out = dict(old)
    num = lambda v, lo, hi: round(min(max(float(v), lo), hi), 4)  # noqa: E731
    if "name" in d:
        out["name"] = store.clean(d["name"], 60) or old["name"]
    if "on" in d:
        out["on"] = bool(d["on"])
    if isinstance(d.get("colour"), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", d["colour"]):
        out["colour"] = d["colour"].lower()
    for k, lo, hi in (("opacity", 0, 1), ("light", -1, 1), ("width", 0.002, 0.3), ("up", 0, 1), ("soft", 0, 1)):
        if isinstance(d.get(k), (int, float)) and not isinstance(d[k], bool):
            out[k] = num(d[k], lo, hi)
    if d.get("where") in WHERE and (d["where"] != "shape" or out["mask"]):
        out["where"] = d["where"]
    if d.get("kind") in ("colour", "fabric", "tint") and old["kind"] != d["kind"]:
        out["kind"] = d["kind"]
    if isinstance(d.get("fabric"), dict) or out["kind"] == "fabric" and not out["fabric"]:
        out["fabric"] = clean_fabric({**(out["fabric"] or {"a": out["colour"], "seams": False}), **(d.get("fabric") or {})})
    if out["kind"] == "fabric":
        out["colour"] = out["fabric"]["a"]
    return out


def clean_fabric(d: dict) -> dict:
    f = next((f for f in cloth.FABRICS if f[0] == d.get("kind")), cloth.FABRICS[1])
    hexa = lambda v, or_: v.lower() if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) else or_  # noqa: E731
    return {"kind": f[0], "a": hexa(d.get("a"), f[2]), "b": hexa(d.get("b"), f[3]), "scale": float(np.clip(float(d.get("scale", 1.0)), 0.2, 5)), "seams": bool(d.get("seams", True)),
            "side": int(d["side"]) if d.get("side") in (512, 1024, 2048) else 1024}


# --- a stack to begin with ---------------------------------------------------------------------------------------------

def begin(w: store.Work, p: dict) -> list[dict]:
    """The part's layers. One without any gets its picture (or its fabric) as the first."""
    if not p.get("layers"):
        if p.get("fabric") and not p.get("painted"):
            low = new("fabric", next(f[1] for f in cloth.FABRICS if f[0] == p["fabric"]["kind"]), fabric=dict(p["fabric"]), colour=p["fabric"]["a"])
            p["under"] = ""
        else:
            low = new("picture", "The picture", picture=p["picture"])
            p["under"] = p.get("bump_map") or ""
        p["layers"] = [low]
    return p["layers"]


def from_rows(w: store.Work, p: dict, got: dict) -> bool:
    """The layers that a mod's maker painted a part in, where they do make its picture. got: as OpenOutfit.layers gives them."""
    rows, names = got.get("layers") or [], {}
    if len(rows) < 2:
        return False
    out = []
    for r in rows[-MOST:]:
        names[r["name"]] = names.get(r["name"], 0) + 1
        x = new("colour", r["name"] if names[r["name"]] == 1 else f"{r['name']} {names[r['name']]}", colour=r["colour"], first=r["first"], shade=int(r["shade"]), paint=str(r["paint"]), opacity=round(float(r["opacity"]), 4))
        if r["mask"] is not None:
            x["where"], x["mask"] = "shape", put_mask(w, r["mask"])
        out.append(x)
    if got.get("dye") or got.get("light"):
        out += dye_layers("Your dye", got["dye"], got["amount"], got["light"])
    q = {**p, "layers": out, "under": p.get("bump_map") or ""}
    want, made = w.picture(p["picture"]), compose(w, q)[0]
    if want.shape != made.shape:
        made = np.asarray(Image.fromarray(made).resize(want.shape[1::-1], Image.BILINEAR))
    if np.abs(made[..., :3].astype(int) - want[..., :3]).mean() > 4:  # not what the piece looks like: something else was done to it
        return False
    p["layers"], p["under"], p["painted"] = out, q["under"], True
    return True


def dye_layers(name: str, dye, amount, light) -> list[dict]:
    """A part's dye and its brightness as layers over everything."""
    return ([new("tint", name, colour=dye, opacity=round(float(amount), 3))] if dye else []) + ([new("tint", "Brightness", colour="#808080", first="#808080", light=float(light))] if light else [])


def by_colours(w: store.Work, p: dict, most: int = 6) -> int:
    """Take a part's picture apart by its colours: a tint over it for each, which does nothing until its colour is changed. -> how many"""
    rgba = w.picture(p["picture"])
    small = np.asarray(Image.fromarray(rgba).resize((min(rgba.shape[1], 512), min(rgba.shape[0], 512)), Image.NEAREST))
    used = np.asarray(cloth._shape(w.mesh(p["mesh"]), 256).resize(small.shape[1::-1], Image.NEAREST)) > 0
    take = used & (small[..., 3] > 128) if (used & (small[..., 3] > 128)).sum() > 400 else small[..., 3] > 128
    if take.sum() < 64:
        raise LayerError("There is nothing on this picture to take apart.")
    lab = _lab(small[..., :3].reshape(-1, 3)).reshape(*small.shape[:2], 3) * np.sqrt(WEIGH)
    step = sum(ndimage.maximum_filter(lab[..., i], 3) - ndimage.minimum_filter(lab[..., i], 3) for i in range(3))
    calm = take & (step < 30)  # where two colours meet, a picture has all that lie between them: those are none of its own
    mid = _clusters(lab[calm if calm.sum() > take.sum() * 0.15 else take] / np.sqrt(WEIGH), most)
    mid = _thin(lab[take] / np.sqrt(WEIGH), mid, most)
    if len(mid) < 2:
        raise LayerError("This picture has one colour only. Use a tint to change it.")
    full = _lab(rgba[..., :3].reshape(-1, 3)).reshape(*rgba.shape[:2], 3)
    full = ndimage.uniform_filter(full, (3, 3, 1), mode="nearest")
    near = np.argmin(np.stack([((full - m) ** 2 * WEIGH).sum(2) for m in mid]), axis=0)
    where = near[rgba[..., 3] > 128] if (rgba[..., 3] > 128).any() else near.reshape(-1)
    p["layers"], p["under"] = [new("picture", "The picture", picture=p["picture"])], p.get("bump_map") or ""
    order = sorted(range(len(mid)), key=lambda i: -(where == i).sum())
    seen: dict[str, int] = {}
    for i in order:
        on = near == i
        c = rgba[..., :3][on].astype(np.float32)
        c = np.median(c, 0) if len(c) else np.zeros(3)
        colour, name = "#" + "".join(f"{int(v):02x}" for v in c), called(c)
        seen[name] = seen.get(name, 0) + 1
        soft = ndimage.uniform_filter((on * 255).astype(np.float32), 3, mode="nearest").astype(np.uint8)
        p["layers"].append(new("tint", name if seen[name] == 1 else f"{name} {seen[name]}", colour=colour, first=colour, where="shape", mask=put_mask(w, soft)))
    return len(mid)


WEIGH = np.array([0.35, 1.0, 1.0])  # light and dark of one colour are folds, not two colours


def _lab(rgb: np.ndarray) -> np.ndarray:
    x = locker.linear(rgb)
    xyz = x @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]]) / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1).astype(np.float32)


def _clusters(lab: np.ndarray, most: int) -> np.ndarray:
    """The colours that a picture is made of: enough of them, and far enough from each other."""
    q = lab[np.random.default_rng(0).permutation(len(lab))[:20000]] * np.sqrt(WEIGH)
    mid = q[:1] * 0 + np.median(q, 0)
    while len(mid) < most + 3:  # the next one: what is farthest from those there are, but not a lone pixel
        d = np.min(((q[:, None] - mid[None]) ** 2).sum(2), 1)
        far = np.percentile(d, 98.5)
        if far < 120:
            break
        mid = np.concatenate([mid, q[np.abs(d - far).argmin()][None]])
    for _ in range(14):
        of = np.argmin(((q[:, None] - mid[None]) ** 2).sum(2), 1)
        mid = np.stack([q[of == i].mean(0) if (of == i).any() else mid[i] for i in range(len(mid))])
    while len(mid) > 1:  # two that are nearly one, or one that is hardly there
        of = np.argmin(((q[:, None] - mid[None]) ** 2).sum(2), 1)
        many = np.bincount(of, minlength=len(mid))
        d = ((mid[:, None] - mid[None]) ** 2).sum(2) + np.eye(len(mid)) * 1e9
        i, j = np.unravel_index(d.argmin(), d.shape)
        if d[i, j] < 110:
            mid[i] = (mid[i] * many[i] + mid[j] * many[j]) / max(many[i] + many[j], 1)
            mid = np.delete(mid, j, 0)
        elif many.min() < len(q) * 0.004 or len(mid) > most:
            mid = np.delete(mid, many.argmin(), 0)
        else:
            break
    return mid / np.sqrt(WEIGH)


def _thin(lab: np.ndarray, mid: np.ndarray, most: int) -> np.ndarray:
    """With the colours of thin lines (a leopard's rings, lettering), which lie on no calm spot: what is far from all found so far and from all their mixtures."""
    q, c = lab[np.random.default_rng(1).permutation(len(lab))[:20000]] * np.sqrt(WEIGH), mid * np.sqrt(WEIGH)
    while len(c) < most:
        far = np.sqrt(((q[:, None] - c[None]) ** 2).sum(2).min(1))
        for i in range(len(c)):
            for j in range(i):
                way = c[j] - c[i]
                t = np.clip((q - c[i]) @ way / max(way @ way, 1e-6), 0, 1)
                far = np.minimum(far, np.linalg.norm(q - c[i] - t[:, None] * way, axis=1))
        on = far > 13
        if on.mean() < 0.012:
            break
        c = np.concatenate([c, np.median(q[on & (far >= np.median(far[on]))], 0)[None]])
    return c / np.sqrt(WEIGH)


NAMES = {"Black": "1c1c1e", "Dark grey": "444447", "Grey": "7d7e80", "Light grey": "b8b9bb", "White": "efefec", "Cream": "e8dcc0", "Beige": "c9b795", "Tan": "b08e69", "Brown": "573c2a", "Red": "b3202a", "Dark red": "561523", "Pink": "e08fae",
         "Hot pink": "e0418f", "Orange": "d9702a", "Yellow": "e0bc33", "Olive": "5a5a34", "Lime": "9fc437", "Green": "38783d", "Dark green": "1f3d2a", "Mint": "9ad0b5", "Teal": "1f6f72", "Cyan": "2ea9b8", "Sky blue": "7fafd6", "Blue": "2d56a8", "Deep blue": "1f2f9c",
         "Navy": "1f2a48", "Purple": "5f3585", "Lilac": "b59dcb", "Magenta": "b32483"}
_POINTS = _lab(np.array([[int(h[i:i + 2], 16) for i in (0, 2, 4)] for h in NAMES.values()], float))


def called(rgb) -> str:
    """A colour's name for people."""
    return list(NAMES)[int(((_POINTS - _lab(np.asarray(rgb, float)[None])) ** 2).sum(1).argmin())]


# --- where a layer shows -----------------------------------------------------------------------------------------------

def put_mask(w: store.Work, a: np.ndarray) -> str:
    """A mask as a picture of the project: white where the layer is."""
    return w.put_picture(np.dstack([a, a, a]))


def places(m: M.Mesh, side: int) -> tuple[np.ndarray, np.ndarray]:
    """(which pixels of the picture lie on the cloth, where each of them is in the world)."""
    q = m.uv * side
    u, v = q[m.f[:, 1]] - q[m.f[:, 0]], q[m.f[:, 2]] - q[m.f[:, 0]]
    f = m.f[np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) > 0.05]  # a turned-in edge has no place of its own on the picture
    ids = bake._rasterize_ids(q, f, side, side)
    on = ids > 0
    t = f[ids[on] - 1]
    y, x = np.nonzero(on)
    b = np.clip(bake._bary(np.stack([x + 0.5, y + 0.5], 1), q[t[:, 0]], q[t[:, 1]], q[t[:, 2]]), 0, 1)
    b /= np.maximum(b.sum(1, keepdims=True), 1e-9)
    return on, (m.p[t] * b[..., None]).sum(1)


@lru_cache(maxsize=1)
def _kept_places(folder: str, name: str, side: int, work) -> tuple:
    return places(work.mesh(name), side)


class _By:  # a project that the cache doesn't compare
    def __init__(self, w):
        self.mesh = w.mesh

    def __hash__(self):
        return 0

    def __eq__(self, o):
        return isinstance(o, _By)


def edge_points(m: M.Mesh) -> np.ndarray:
    """Points along the hems, cuffs and necklines: the open edges that go round something, no pinholes."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    inv = M.weld(m.p)[0]
    e = M.borders(m.f, inv)[:, :2]
    if not len(e):
        return np.zeros((0, 3))
    n = inv.max() + 1
    lab = connected_components(coo_matrix((np.ones(len(e)), (inv[e[:, 0]], inv[e[:, 1]])), (n, n)), False)[1][inv[e[:, 0]]]
    long = np.linalg.norm(m.p[e[:, 0]] - m.p[e[:, 1]], axis=1)
    e = e[np.bincount(lab, long)[lab] > 0.12]
    return np.concatenate([m.p[e[:, 0]] * (1 - t) + m.p[e[:, 1]] * t for t in np.linspace(0, 0.875, 8)]) if len(e) else np.zeros((0, 3))


def mask_of(w: store.Work, p: dict, x: dict) -> np.ndarray | None:
    """Where a layer shows, 0 to 255; None: everywhere."""
    if x["where"] == "shape" and x["mask"]:
        with Image.open(w.picture_path(x["mask"])) as im:
            return np.asarray(im.convert("L"))
    if x["where"] not in ("edge", "below"):
        return None
    m = w.mesh(p["mesh"])
    on, at = _kept_places(w.folder, p["mesh"], SIDE, _By(w))
    out = np.zeros((SIDE, SIDE), np.float32)
    if x["where"] == "edge":
        q = edge_points(m)
        if len(q):
            far = cKDTree(q).query(at, distance_upper_bound=x["width"] * 1.4)[0]
            step = max(x["width"] * x["soft"], cloth.scale_of(m) / SIDE)
            out[on] = np.clip((x["width"] - np.minimum(far, 9)) / step + 0.5, 0, 1)
    else:
        lo, hi = m.p[:, 1].min(), m.p[:, 1].max()
        h = (at[:, 1] - lo) / max(hi - lo, 1e-6)
        t = np.clip((x["up"] - h) / max(x["soft"], 0.004) + 0.5, 0, 1)
        out[on] = t * t * (3 - 2 * t) if x["up"] > 0 else 0
    # a little past the panels' edges, so that no seam shows
    off = ~on
    d, (iy, ix) = ndimage.distance_transform_edt(off, return_indices=True)
    near = off & (d <= 6)
    out[near] = out[iy[near], ix[near]]
    return np.rint(out * 255).astype(np.uint8)


# --- one picture of it all --------------------------------------------------------------------------------------------

@lru_cache(maxsize=6)
def _fabric(kind: str, side: int, wide: float, a: str, b: str, scale: float):
    return cloth.fabric(kind, side, wide, a, b, scale)


def _wide(w: store.Work, p: dict) -> float:
    return p.get("wide") or round(cloth.scale_of(w.mesh(p["mesh"])), 3)


def shape_of(w: store.Work, p: dict) -> tuple[int, int]:
    """(height, width) of the picture that the layers make: as fine as the finest of them."""
    h = v = 8
    for x in p["layers"]:
        s = [(x["fabric"]["side"],) * 2] if x["kind"] == "fabric" and x["fabric"] else []
        s += [_size(w, n) for n in (x["picture"] if x["kind"] == "picture" else "", x["mask"] if x["where"] == "shape" else "") if n]
        s += [(SIDE, SIDE)] if x["where"] in ("edge", "below") else []
        for a, b in s:
            h, v = max(h, a), max(v, b)
    return h, v


def _size(w: store.Work, name: str) -> tuple[int, int]:
    with Image.open(w.picture_path(name)) as im:
        return im.height, im.width


def alone(w: store.Work, p: dict, x: dict, size: tuple[int, int]) -> Image.Image:
    """What a layer is made of, without its mask (height, width). A tint has only its colour."""
    h, v = size
    if x["kind"] == "fabric":
        f = x["fabric"]
        side = min(max(h, v), 2048)
        rgba = _fabric(f["kind"], side, _wide(w, p), f["a"], f["b"], f["scale"])[0]
        if f.get("seams"):
            rgba = cloth.seams(rgba, w.mesh(p["mesh"]), _wide(w, p))
        im = Image.fromarray(rgba)
    elif x["kind"] == "picture":
        with Image.open(w.picture_path(x["picture"])) as got:
            im = got.convert("RGBA")
    else:
        c = locker.shaded(cloth.rgb(x["colour"]), x["shade"])
        im = Image.new("RGBA", (v, h), (*(int(round(float(i))) for i in c), 255))
    if im.size != (v, h):
        im = im.resize((v, h), Image.LANCZOS if im.width > v else Image.BICUBIC)
    if x["light"] and x["kind"] != "tint":
        im = Image.fromarray(outfits.dyed(np.asarray(im), None, 1.0, x["light"]))
    return im


def cover_of(w: store.Work, p: dict, x: dict, size: tuple[int, int]) -> Image.Image | None:
    """A layer's mask with its strength, in the picture's size; None: all of it."""
    h, v = size
    a = mask_of(w, p, x)
    if a is None and x["opacity"] >= 1:
        return None
    im = Image.new("L", (v, h), 255) if a is None else Image.fromarray(a)
    if im.size != (v, h):
        im = im.resize((v, h), Image.BILINEAR)
    return im if x["opacity"] >= 1 else im.point([int(round(i * x["opacity"])) for i in range(256)])


def quiet(x: dict) -> bool:
    """A tint that has the colour it found changes nothing."""
    return x["kind"] == "tint" and bool(x["first"]) and x["colour"] == x["first"] and not x["light"]


def compose(w: store.Work, p: dict) -> tuple[np.ndarray, np.ndarray | None]:
    """(the picture, the relief) of a part's layers, from the cloth up."""
    rows, size = [x for x in p["layers"] if x["on"] and not quiet(x)], shape_of(w, p)
    h, v = size
    out: Image.Image | None = None
    woven = None  # the relief of the fabrics among them
    for x in rows:
        m = cover_of(w, p, x, size)
        if x["kind"] == "tint":
            if out is None:
                continue
            a = np.asarray(out)
            region = np.dstack([a[..., :3], np.asarray(m) if m is not None else a[..., 3]])  # what is light and what is dark there
            t = Image.fromarray(outfits.dyed(region, x["colour"] if not x["light"] or x["colour"] != x["first"] else None, 1.0, x["light"])[..., :3]).convert("RGBA")
            t.putalpha(out.getchannel("A"))
            out = Image.composite(t, out, m) if m is not None else t
            continue
        im = alone(w, p, x, size)
        if x["kind"] == "fabric":
            high = _fabric(x["fabric"]["kind"], min(max(h, v), 2048), _wide(w, p), x["fabric"]["a"], x["fabric"]["b"], x["fabric"]["scale"])[1]
            n = cloth.relief(high)[..., :2].astype(np.float32) / 127.5 - 1
            if n.shape[:2] != size:
                n = np.stack([np.asarray(Image.fromarray(n[..., i]).resize((v, h), Image.BILINEAR)) for i in (0, 1)], 2)
            k = np.asarray(m, np.float32)[..., None] / 255 if m is not None else 1.0
            woven = n * k if woven is None else woven * (1 - k) + n * k
        if out is None:
            out = im
            if m is not None:  # the lowest one is the cloth itself: where it is thin, a plain cloth shows
                out = Image.composite(im, Image.new("RGBA", (v, h), (205, 205, 205, 255)), m)
            continue
        if x["kind"] == "picture":
            a = im.getchannel("A")
            m = a if m is None else Image.fromarray((np.asarray(a).astype(np.uint16) * np.asarray(m) // 255).astype(np.uint8))
        clear = out.getchannel("A") if x["kind"] != "picture" and x["where"] != "shape" and out.getextrema()[3][0] < 255 else None
        top = im.copy()
        top.putalpha(255)
        out = Image.composite(top, out, m) if m is not None else top
        if clear is not None:  # a hole stays a hole under what goes over everything
            out.putalpha(clear)
    if out is None:
        out = Image.new("RGBA", (v, h), (205, 205, 205, 255))
    return np.asarray(out), _relief(w, p, woven, size)


def _relief(w: store.Work, p: dict, woven: np.ndarray | None, size: tuple[int, int]) -> np.ndarray | None:
    """The part's own relief (seams, folds) with the weave of the fabrics on it."""
    own = w.picture(p["under"])[..., :3] if p.get("under") else None
    if woven is None:
        return own
    n = np.zeros((*size, 3), np.float32)
    n[..., 2] = 1
    if own is not None:
        im = Image.fromarray(own)
        n = np.asarray(im if im.size == size[::-1] else im.resize(size[::-1], Image.BILINEAR), np.float32) / 127.5 - 1
        n = n.copy()
    n[..., :2] += woven
    n[..., 2] = np.maximum(n[..., 2], 0.05)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return np.rint((n + 1) * 127.5).clip(0, 255).astype(np.uint8)


def paint(w: store.Work, p: dict) -> None:
    """Make the part's picture (and relief) from its layers."""
    rgba, bump = compose(w, p)
    p["picture"] = w.put_picture(rgba)
    had = bool(p.get("bump_map"))
    p["bump_map"] = w.put_picture(bump) if bump is not None else ""
    p["painted"] = True
    if p["bump_map"] and not had and not p["look"]["bump"]:
        p["look"] = {**p["look"], "bump": 0.8}


def seen(w: store.Work, p: dict, x: dict, side: int = 96) -> np.ndarray:
    """A small picture of one layer: what it is made of, where it is."""
    size = (side, side)
    im = alone(w, {**p, "layers": [x]}, {**x, "fabric": {**x["fabric"], "side": 512, "seams": False}} if x["kind"] == "fabric" else x, (512, 512) if x["kind"] == "fabric" else size)
    im = im.crop((0, 0, 256, 256)) if x["kind"] == "fabric" else im
    im = im.resize(size[::-1], Image.LANCZOS)
    a = mask_of(w, p, x)
    if a is not None:
        m = Image.fromarray(a).resize(size[::-1], Image.BOX)
        if x["kind"] == "picture":
            m = Image.fromarray((np.asarray(im.getchannel("A")).astype(np.uint16) * np.asarray(m) // 255).astype(np.uint8))
        im.putalpha(m)
    return np.asarray(im)


def found(w: store.Work, p: dict, x: dict) -> np.ndarray:
    """The part's picture with one layer lit up and everything else in the dark: to see where it is."""
    rgba = w.picture(p["picture"])
    size = rgba.shape[:2]
    m = cover_of(w, p, {**x, "opacity": 1.0}, size)
    k = np.full(size, 1.0, np.float32) if m is None else np.asarray(m, np.float32) / 255
    if x["kind"] == "picture":
        with Image.open(w.picture_path(x["picture"])) as im:
            k = k * np.asarray(im.convert("RGBA").getchannel("A").resize(size[::-1], Image.BILINEAR), np.float32) / 255
    grey = (rgba[..., :3] @ np.array([0.3, 0.59, 0.11]))[..., None] * 0.30 + 12
    lit = rgba[..., :3] * 0.35 + np.array([255, 84, 160]) * 0.65
    out = grey + (lit - grey) * k[..., None]
    return np.dstack([np.rint(out).clip(0, 255).astype(np.uint8), rgba[..., 3]])


# --- the brushes --------------------------------------------------------------------------------------------------------

def _same_size(new_: np.ndarray, size) -> np.ndarray:
    return new_ if new_.shape[:2] == tuple(size) else np.asarray(Image.fromarray(new_).resize((size[1], size[0]), Image.BILINEAR))


def strokes(old: np.ndarray, now: np.ndarray, colour: str | None, more: int = 3) -> np.ndarray | None:
    """What a brush put on a picture, as a picture of its own (RGBA). colour: the brush's, where it has one: then soft edges stay soft."""
    now = _same_size(now, old.shape[:2])
    a, b = old.astype(np.float32), now.astype(np.float32)
    on = np.abs(a - b).max(2) > more
    if not on.any():
        return None
    out = np.zeros_like(now)
    out[on] = now[on]
    out[on, 3] = np.where(now[on, 3] > 127, 255, now[on, 3])
    if colour:
        c = cloth.rgb(colour)
        way = c - a[on, :3]
        t = np.clip(((b[on, :3] - a[on, :3]) * way).sum(1) / np.maximum((way ** 2).sum(1), 1), 0, 1)
        fits = np.abs(a[on, :3] + way * t[:, None] - b[on, :3]).max(1) < 9
        rows = out[on]
        rows[fits, :3], rows[fits, 3] = c.astype(np.uint8), np.rint(t[fits] * 255)
        out[on] = rows
    return out


def over(under: np.ndarray, top: np.ndarray) -> np.ndarray:
    """One see-through picture on another."""
    size = (max(under.shape[0], top.shape[0]), max(under.shape[1], top.shape[1]))
    return np.asarray(Image.alpha_composite(Image.fromarray(_same_size(under, size)), Image.fromarray(_same_size(top, size))))


def painted_on(w: store.Work, p: dict, now: np.ndarray, colour: str | None = None, dyed: dict | None = None) -> None:
    """A brush went over the part: what it painted becomes a layer on top. dyed: the part's dye and brightness that were painted into it first."""
    rows = p["layers"]
    if dyed and (dyed.get("dye") or dyed.get("light")):
        rows += dye_layers("Dye", dyed.get("dye"), dyed.get("amount", 1.0), dyed.get("light"))
        paint(w, p)
    got = strokes(w.picture(p["picture"]), now, colour, 7 if dyed else 3)  # the window's own way of dyeing rounds a little differently
    if got is None:
        return
    top = rows[-1]
    if top["kind"] == "picture" and top.get("brush") and top["on"] and top["where"] == "all" and top["opacity"] >= 1 and not top["light"]:
        top["picture"] = w.put_picture(over(w.picture(top["picture"]), got))
    else:
        full(rows)
        rows.append(new("picture", "Painted", picture=w.put_picture(got), brush=True))
    paint(w, p)


def mask_on(w: store.Work, p: dict, x: dict, now: np.ndarray, marker: str, take: bool) -> None:
    """A brush went over the part to say where a layer shows, or no longer does."""
    old = w.picture(p["picture"])
    got = strokes(old, now, marker)
    if got is None:
        return
    a = mask_of(w, p, x)
    a = np.full((max(SIDE, old.shape[0]),) * 2 if max(old.shape) < SIDE else old.shape[:2], 255, np.uint8) if a is None else a
    k = np.asarray(Image.fromarray(got[..., 3]).resize(a.shape[::-1], Image.BILINEAR), np.float32) / 255
    a = a.astype(np.float32)
    a = a * (1 - k) if take else a + (255 - a) * k
    x["where"], x["mask"] = "shape", put_mask(w, np.rint(a).astype(np.uint8))
    paint(w, p)


def full(rows: list) -> None:
    if len(rows) >= MOST:
        raise LayerError(f"{MOST} layers are the most. Make one picture of some of them first, or take one away.")
