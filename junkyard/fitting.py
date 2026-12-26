"""Fit a VRChat piece to Lucia or Jason and make the mesh that goes into the game: its place and size on the body, its
bone weights on the game's bones, its texture coordinates in the shared picture, and a lighter copy for each distance.

    prepared = prepare(outfit, body, slot, adjust)            one piece on the body
    colour, surface, meshes = finish([prepared, ...])         every piece's picture and meshes

Garments follow the body's landmarks (align.fit_bones: feet, knees, hips, shoulders, neck, head; sleeves by the arm
bones). Hats, glasses, masks and shoes keep their shape and are sized by the head or the foot instead: anime avatars
have big heads and small feet, and stretching a hat with the shoulders ruins it.
"""
from __future__ import annotations

import dataclasses
import re
from dataclasses import asdict, dataclass, field

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph
from scipy.spatial import cKDTree

from . import align, atlas, deform, meshopt, part, skeleton
from . import body as bodies
from .bake import closest_on_triangles
from .body import Body, bone_map
from .source import Outfit

VERSION = 5  # of the fit: a swap that was installed with an older one is worth installing again. 5: only what came from a .glb or .vrm
HEAD_SLOTS = {"Hat", "Mask", "Glasses", "Earrings", "Hair"}
TIGHT_SLOTS = {"Bra or bikini top", "Underwear", "Swimsuit", "Socks"}
TRIANGLES = {"+hi": 32000, "": 14000, "+lo": 4000}  # close up, middle distance, far away
# how far from the skin a garment stays at least, metres: what is worn over something else lies farther out
LAYER = {"Top": 0.0065, "Full body": 0.0065, "Shirt": 0.007, "Sweater or hoodie": 0.0085,
         "Gilet": 0.0095, "Jacket": 0.0105}
# what is worn over what: a piece keeps clear of those with a lower number that are worn with it
OVER = {"Bra or bikini top": 0, "Underwear": 0, "Swimsuit": 0, "Socks": 0, "Leggings": 1, "Top": 2, "Full body": 2, "Trousers, shorts or skirt": 2, "Shoes": 2, "Shirt": 3,
        "Sweater or hoodie": 4, "Gilet": 5, "Jacket": 6}
BACK_GAP = 0.0012  # the inside of a two-sided piece lies this far behind its outside, metres


@dataclass
class Adjust:
    """What the player sets by hand, on top of the automatic fit."""
    size: float = 1.0
    width: float = 1.0
    length: float = 1.0
    depth: float = 1.0
    up: float = 0.0  # metres
    forward: float = 0.0
    side: float = 0.0
    turn: float = 0.0  # degrees round the vertical
    loosen: float = 0.0  # metres outward from the body
    hide_skin: bool = True  # the game leaves out the skin that the piece covers
    follow_body: bool = True  # move points out of the skin, and draw swimwear and socks close to it
    inside: str = "auto"  # show the inside: auto (as the material says), yes, no
    weights: str = "auto"  # which bones it moves with: auto (the file's own when it is on the game's bones, else the body's), file, body
    skin: str = ""  # which regions of the body and of the legs it hides, chosen by hand in ViceTools: 64 hex digits, ":", 64 hex digits

    @classmethod
    def of(cls, d: dict | None) -> "Adjust":
        d = d or {}
        out = cls()
        lim = {"size": (0.3, 3), "width": (0.3, 3), "length": (0.3, 3), "depth": (0.3, 3), "up": (-1, 1),
               "forward": (-1, 1), "side": (-1, 1), "turn": (-180, 180), "loosen": (-0.03, 0.08)}
        for k, (lo, hi) in lim.items():
            if d.get(k) is not None:
                setattr(out, k, float(np.clip(float(d[k]), lo, hi)))
        out.follow_body = bool(d.get("follow_body", True))
        out.hide_skin = bool(d.get("hide_skin", True))
        out.skin = d["skin"].lower() if isinstance(d.get("skin"), str) and re.fullmatch(r"[0-9a-fA-F]{64}:[0-9a-fA-F]{64}", d["skin"]) else ""
        out.inside = d.get("inside") if d.get("inside") in ("auto", "yes", "no") else "auto"
        out.weights = d.get("weights") if d.get("weights") in ("file", "body") else "auto"
        return out


@dataclass
class Prepared:
    name: str
    slot: str | None
    positions: np.ndarray  # (n, 3) on the body, glTF axes
    uvs: np.ndarray
    faces: np.ndarray
    vertex_tex: np.ndarray  # (n,) texture of each vertex
    face_tex: np.ndarray
    bones: list[str]
    bone_index: np.ndarray  # (n, 8)
    bone_weight: np.ndarray
    textures: list
    texture_names: list[str]
    looks: list
    two_sided: np.ndarray  # (m,) faces whose inside shows
    info: dict = field(default_factory=dict)
    solid: np.ndarray | None = None  # (m,) faces that nothing shows through

    def pictures(self) -> list[str]:
        """What its pictures are, for the help report."""
        out = []
        for t in np.unique(self.face_tex):
            img, look = self.textures[t], self.looks[t] if t < len(self.looks) else None
            out.append(f"{img.shape[1]}x{img.shape[0]}" + (f", bumps {look.normal.shape[1]}x{look.normal.shape[0]}" if look and look.normal is not None else ", no bumps") + (", holes" if look and look.see_through else "")
                       + (", one colour" if max(img.shape[:2]) <= 8 else ""))
        return out[:24]


class FitError(ValueError):
    pass


# --- helpers ---------------------------------------------------------------------------------------------------------

def _areas(p, f):
    return np.linalg.norm(np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]), axis=1) / 2


class Surface:
    """Closest points on the body, with the side they are on."""

    def __init__(self, pos: np.ndarray, faces: np.ndarray, k: int = 10, normals: np.ndarray | None = None):
        self.p, self.f = np.asarray(pos, np.float64), np.asarray(faces, np.int64)
        if normals is None:
            self.f = self.f[_areas(self.p, self.f) > 1e-12]
        self.n = part.vertex_normals(self.p, self.f) if normals is None else normals
        self.a, self.b, self.c = (self.p[self.f[:, i]] for i in range(3))
        self.tree = cKDTree((self.a + self.b + self.c) / 3)
        self.k = min(k, len(self.f))

    def closest(self, q: np.ndarray):
        """(point, outward normal, signed distance, triangle, barycentric) for each row."""
        out = [np.empty((len(q), 3)), np.empty((len(q), 3)), np.empty(len(q)), np.empty(len(q), np.int64),
               np.empty((len(q), 3))]
        for s in range(0, len(q), 20000):
            x = q[s:s + 20000]
            cand = self.tree.query(x, k=self.k)[1].reshape(len(x), -1)
            best = np.full(len(x), np.inf)
            tri, bary = np.zeros(len(x), np.int64), np.zeros((len(x), 3))
            for j in range(cand.shape[1]):
                t = cand[:, j]
                w = closest_on_triangles(x, self.a[t], self.b[t], self.c[t])
                d = np.linalg.norm(w[:, :1] * self.a[t] + w[:, 1:2] * self.b[t] + w[:, 2:] * self.c[t] - x, axis=1)
                m = d < best
                best[m], tri[m], bary[m] = d[m], t[m], w[m]
            pt = bary[:, :1] * self.a[tri] + bary[:, 1:2] * self.b[tri] + bary[:, 2:] * self.c[tri]
            nn = (bary[:, :, None] * self.n[self.f[tri]]).sum(1)
            nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-12)
            sign = np.where(((x - pt) * nn).sum(1) < 0, -1.0, 1.0)
            for o, v in zip(out, (pt, nn, best * sign, tri, bary)):
                o[s:s + 20000] = v
        return out


_surfaces: dict[int, tuple] = {}


def surface_of(body: Body) -> Surface | None:
    if body.positions is None or body.faces is None:
        return None
    got = _surfaces.get(id(body.positions))
    if got is None or got[0] is not body.positions:
        while len(_surfaces) > 12:
            _surfaces.pop(next(iter(_surfaces)))
        got = _surfaces[id(body.positions)] = (body.positions, Surface(body.positions, body.faces))
    return got[1]


REGIONS = (("arm", "L"), ("arm", "R"), ("leg", "L"), ("leg", "R"))  # and the trunk, with the head


def _shares(bones, table: dict | None = None) -> dict:
    """Bone name -> the place in REGIONS of the limb it belongs to, 4 for the trunk."""
    out = {b.name: 4 for b in bones}
    for i, (kind, s) in enumerate(REGIONS):
        for top in skeleton.find(bones, "upperarm" if kind == "arm" else "upperleg", s)[:1]:
            out.update(dict.fromkeys(skeleton.subtree(bones, top.name), i))
    return out


class Regions:
    """The body cut into arms, legs and trunk, so a sleeve is only compared with its own arm and never with the hip beside it.
    of: (n, 5) how much each vertex of the piece belongs to each part."""

    def __init__(self, body: Body, whole: Surface, of: np.ndarray):
        self.whole, self.of = whole, of
        self.main = of.argmax(1)
        self.parts = _parts_of(body, whole)

    def closest(self, q: np.ndarray, region: np.ndarray | None = None):
        """As Surface.closest, each vertex on its own part. Triangles are the whole body's."""
        out = None
        region = self.main if region is None else region
        for r in np.unique(region):
            m = region == r
            surf, tris = self.parts[r]
            got = list(surf.closest(q[m]))
            got[3] = tris[got[3]]
            out = out or [np.empty((len(q), *g.shape[1:]), g.dtype) for g in got]
            for o, g in zip(out, got):
                o[m] = g
        return out


_cut: dict[int, tuple] = {}


def _parts_of(body: Body, whole: Surface) -> list:
    """(surface, its triangles' numbers in the whole) for each part; a part that isn't there is the whole."""
    got = _cut.get(id(body.positions))
    if got is not None and got[0] is body.positions:
        return got[1]
    if body.bone_index is not None:
        names, idx, w = body.bone_names, body.bone_index, body.bone_weight
    else:  # by the closest joint
        names, cols = _bones_near(body.positions, body)
        idx, w = _strongest(cols)
    of = _shares(body.bones)
    region = np.array([of.get(n, 4) for n in names])
    share = np.zeros((len(body.positions), 5))
    for k in range(idx.shape[1]):
        np.add.at(share, (np.arange(len(share)), region[idx[:, k]]), w[:, k])
    # with a little of its neighbours, so that a shoulder or a hip has no open edge in the middle of the cloth
    parts = []
    for r in range(5):
        tris = np.nonzero((share[whole.f, r] > 0.12).any(1))[0]
        if len(tris) < 50:
            tris = np.arange(len(whole.f))
        parts.append((Surface(whole.p, whole.f[tris], normals=whole.n), tris))
    while len(_cut) > 12:
        _cut.pop(next(iter(_cut)))
    _cut[id(body.positions)] = (body.positions, parts, share)
    return parts


HANGS = {"Top", "Shirt", "Sweater or hoodie", "Jacket", "Gilet", "Full body", "Trousers, shorts or skirt", "Swimsuit"}


def _with_the_legs(of: np.ndarray, p: np.ndarray, body: Body, whole: Surface) -> np.ndarray:
    """What hangs from the hips over the thighs goes with them: an avatar hangs a hoodie's hem and a skirt on the hips alone, so its thighs
    would come out through the cloth as soon as she sits in a car. On the skin the skin's own share tells how much, farther out the depth
    below the hip joints does; between the legs the cloth takes half of each."""
    legs = [body.landmarks.limbs.get(("leg", s)) for s in "LR"]
    if not all(legs):
        return of
    joint = np.mean([x[0][1] for x in legs], 0)
    apart = max(abs(legs[0][0][1][0] - joint[0]), 0.05)
    m = np.nonzero((of[:, 4] > 0.02) & (p[:, 1] < joint[1] + 0.08))[0]
    if not len(m):
        return of
    _parts_of(body, whole)
    share = _cut[id(body.positions)][2]
    _, _, d, tri, bary = whole.closest(p[m])
    skin = (bary[:, :, None] * share[whole.f[tri]][:, :, 2:4]).sum(1).sum(1)
    out = np.clip((d - 0.03) / 0.04, 0, 1)
    deep = np.clip((joint[1] + 0.06 - p[m, 1]) / 0.08, 0, 1)
    go = (skin * (1 - out) + deep * deep * (3 - 2 * deep) * out) * np.clip((0.45 - d) / 0.1, 0, 1)
    left = np.clip(0.5 + (p[m, 0] - joint[0]) / (1.4 * apart), 0, 1)
    of = of.copy()
    moved = of[m, 4] * go
    of[m, 4] -= moved
    of[m, 2] += moved * left
    of[m, 3] += moved * (1 - left)
    return of


def _small_parts(p: np.ndarray, f: np.ndarray, inv: np.ndarray, most: float = 0.045):
    """(which stiff little thing each vertex is part of or -1, how many): zip teeth, buttons, rings and links of a chain."""
    n = int(inv.max()) + 1
    e = inv[np.concatenate([f[:, [0, 1]], f[:, [1, 2]]])]
    count, label = csgraph.connected_components(sparse.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (n, n)), directed=False)
    label = label[inv]
    lo, hi = np.full((count, 3), np.inf), np.full((count, 3), -np.inf)
    np.minimum.at(lo, label, p)
    np.maximum.at(hi, label, p)
    small = (hi - lo).max(1) < most
    number = np.where(small, np.cumsum(small) - 1, -1)
    return number[label], int(small.sum())


def _together(values: np.ndarray, part: np.ndarray, count: int) -> np.ndarray:
    """Every small part's vertices get their average."""
    if not count:
        return values
    m = part >= 0
    total = np.zeros((count, values.shape[1]), np.float64)
    np.add.at(total, part[m], values[m])
    out = values.copy()
    out[m] = (total / np.bincount(part[m], minlength=count)[:, None])[part[m]]
    return out


def _smoother(p: np.ndarray, f: np.ndarray):
    """Averaging over neighbours; vertices at one place (texture seams) count as one."""
    _, inv = np.unique(np.round(p, 5), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    n = inv.max() + 1
    g = inv[f]
    e = np.concatenate([g[:, [0, 1]], g[:, [1, 2]], g[:, [2, 0]]])
    e = np.concatenate([e, e[:, ::-1], np.stack([np.arange(n)] * 2, 1)])
    a = sparse.csr_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    a.data[:] = 1
    a = sparse.diags(1 / np.maximum(np.asarray(a.sum(1)).ravel(), 1)) @ a
    first = np.zeros(n, np.int64)
    first[inv] = np.arange(len(inv))
    return a, inv, first


# --- where the head and the feet are ---------------------------------------------------------------------------------

def head_of(body: Body) -> dict:
    """The head's size and place: from the body's surface where it has a head, else by ordinary proportions."""
    joint = next((b.head for b in skeleton.find(body.bones, "head")[:1]), None)
    if joint is None:
        raise FitError("the skeleton has no head")
    male = body.who == "jason"
    d = {"joint": np.asarray(joint, float), "top": joint[1] + (0.19 if male else 0.18), "width": 0.158 if male else 0.150,
         "front": joint[2] + (0.105 if male else 0.098), "eyes": joint[1] + 0.068, "hair": 0.028 if male else 0.034}
    if body.positions is not None:
        p = body.positions
        up = p[(p[:, 1] > joint[1] + 0.02) & (np.abs(p[:, 0]) < 0.14)]
        if len(up) > 100 and up[:, 1].max() > joint[1] + 0.12:
            top = float(up[:, 1].max())
            band = up[(up[:, 1] > top - 0.13) & (up[:, 1] < top - 0.06)]
            eye = joint[1] + (top - joint[1]) * 0.40
            face = up[np.abs(up[:, 1] - eye) < 0.02]
            if len(band) > 20 and len(face) > 10:
                d.update(top=top, width=float(np.ptp(np.percentile(band[:, 0], [1, 99]))), front=float(face[:, 2].max()),
                         eyes=float(eye))
    return d


def _share(o: Outfit, key: str) -> float:
    """How much of the piece's weight is on a joint and the bones under it (both sides together)."""
    if not o.skin:
        return 0.0
    names: set[str] = set()
    for b in skeleton.find(o.bones, key):
        names |= skeleton.subtree(o.bones, b.name)
    total = sum(float(w.sum()) for w in o.skin.values())
    return sum(float(w.sum()) for n, w in o.skin.items() if n in names) / max(total, 1e-9)


def _skull(p: np.ndarray, joint: np.ndarray, own: bool = False):
    """(middle, radius) of the round of a skull: of the hair that lies on it (its innermost points), or of the head itself (own: its outermost)."""
    q = p[p[:, 1] > joint[1]]
    if len(q) < 30:
        return None
    # the head bone sits at the bottom of the skull; how high the skull is above it, the strands' inside says best
    top = float(np.percentile(q[:, 1], 97 if not own else 100))
    r = max((top - joint[1]) * 0.45, 1e-3)
    c = np.array([joint[0], top - r, joint[2]])
    k = np.arange(400) + 0.5
    phi, th = np.arccos(1 - 2 * k / 400), np.pi * (1 + 5 ** 0.5) * k
    way = np.stack([np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)], 1)
    way = way[(way[:, 1] > -0.15) & ((way[:, 2] < 0.35) | (way[:, 1] > 0.75))]  # sides, back and top: no face and no fringe
    for _ in range(12):
        v = q - c
        d = np.linalg.norm(v, axis=1)
        u = v / np.maximum(d, 1e-9)[:, None]
        near = u @ way.T > 0.97
        at = np.where(near, d[:, None], np.nan)
        ok = near.sum(0) >= 2
        if ok.sum() < 12:
            return None
        with np.errstate(all="ignore"):
            far = np.nanpercentile(at[:, ok], 95 if own else 12, axis=0)
        pts = c + way[ok] * far[:, None]
        # a sphere through them, trusting the middle ones most
        w = 1 / (1 + ((far - np.median(far)) / (0.08 * np.median(far) + 1e-9)) ** 2)
        m = np.concatenate([2 * pts, np.ones((len(pts), 1))], 1)
        x = np.linalg.lstsq(m * w[:, None], (pts ** 2).sum(1) * w, rcond=None)[0]
        new = np.array([joint[0], x[1], x[2]])
        r2 = float(np.median(np.linalg.norm(pts - new, axis=1)))
        if not np.isfinite(new).all() or np.linalg.norm(new - c) > 1.5 * max(r2, 1e-6):
            break
        step = np.linalg.norm(new - c)
        c, r = c + (new - c) * 0.7, r2
        if step < 1e-4 * r2:
            break
    return c, r


def _hair_bones(p: np.ndarray, body: Body) -> tuple[list[str], np.ndarray]:
    """Hair turns with the head; where it hangs below the neck, more and more with the chest that it lies on."""
    at = {b.name: np.asarray(b.head, float) for b in body.bones}
    head, neck = (next((x.name for x in skeleton.find(body.bones, k)[:1]), None) for k in ("head", "neck"))
    under = [n for n in at if re.fullmatch(r"SKEL_Spine\d", n) and neck and at[n][1] < at[neck][1] - 0.02]
    chest = max(under, key=lambda n: at[n][1], default=None)
    use = [n for n in dict.fromkeys((head, neck, chest)) if n]
    cols = np.zeros((len(p), len(use)), np.float32)
    if chest is None or neck is None:
        cols[:, use.index(head)] = 1
        return use, cols
    y0 = at[neck][1] + 0.03
    down = np.clip((y0 - p[:, 1]) / 0.30, 0, 1)
    low = 0.75 * down * down * (3 - 2 * down)
    mid = 0.35 * np.clip(down / 0.35, 0, 1) * (1 - down)
    cols[:, use.index(chest)] += low
    cols[:, use.index(neck)] += mid
    cols[:, use.index(head)] += np.clip(1 - low - mid, 0, 1)
    return use, cols


def _fit_head(p: np.ndarray, o: Outfit, body: Body, slot: str | None):
    src = next((b.head for b in skeleton.find(o.bones, "head")[:1]), None)
    if src is None:
        return None
    src, h = np.asarray(src, float), head_of(body)
    lo, hi = p.min(0), p.max(0)
    if slot == "Hair":  # an avatar's head is another size and shape: skull on skull
        a = _skull(p, src)
        b = _skull(body.positions, h["joint"], own=True) if body.positions is not None else None
        if a is None:
            return None
        to, r = b if b is not None else (h["joint"] + [0, (h["top"] - h["joint"][1]) - h["width"] / 2, -0.01], h["width"] / 2)
        s = (r + 0.004) / a[1]
        return (p - a[0]) * s + to, s, "the skull's size"
    if slot == "Glasses":
        s = (h["width"] + 0.004) / max(hi[0] - lo[0], 1e-3)
        out = (p - [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, hi[2]]) * s + [h["joint"][0], h["eyes"], h["front"] + 0.012]
        return out, s, "the face's width"
    if slot == "Hat":
        # the crown: the upper part, without a brim
        top = p[p[:, 1] > lo[1] + (hi[1] - lo[1]) * 0.55]
        crown = max(float(np.ptp(np.percentile(top[:, 0], [1, 99]))), 1e-3)
        s = (h["width"] + 2 * h["hair"]) * 1.12 / crown
        out = (p - [np.median(top[:, 0]), hi[1], np.median(top[:, 2])]) * s
        return out + [h["joint"][0], h["top"] + h["hair"] * 0.6, h["joint"][2] + 0.005], s, "the head's width"
    if slot == "Mask":
        s = (h["width"] + 0.012) / max(hi[0] - lo[0], 1e-3)
        out = (p - [(lo[0] + hi[0]) / 2, src[1], hi[2]]) * s + [h["joint"][0], h["joint"][1], h["front"] + 0.012]
        return out, s, "the face's width"
    if slot == "Earrings":
        s = h["width"] / max(hi[0] - lo[0], 1e-3) if hi[0] - lo[0] > 0.08 else 1.0
        out = (p - [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2]) * s
        return out + [h["joint"][0], h["eyes"] - 0.045, h["joint"][2] + 0.005], s, "the head's width"
    return None


def _fit_feet(p: np.ndarray, o: Outfit, body: Body):
    """Each shoe about its own ankle, sized by the foot's length, standing on the ground."""
    out, scales = p.copy(), []
    male = body.who == "jason"
    length = 0.275 if male else 0.245
    for s, sign in (("L", 1), ("R", -1)):
        a, b = skeleton.find(o.bones, "foot", s), skeleton.find(body.bones, "foot", s)
        m = p[:, 0] * sign >= 0
        if not a or not b or not m.any():
            return None
        q, src, dst = p[m], np.asarray(a[0].head, float), np.asarray(b[0].head, float)
        low = q[q[:, 1] < q[:, 1].min() + 0.25 * max(np.ptp(q[:, 1]), 1e-3)]  # the sole
        k = length / max(float(np.ptp(low[:, 2])), 1e-3)
        ground = body.positions[:, 1].min() if body.positions is not None else -1.0
        mid = (low.min(0) + low.max(0)) / 2
        heel = dst[2] - 0.055 * length / 0.245  # the heel lies behind the ankle
        out[m] = (q - [mid[0], q[:, 1].min(), low[:, 2].min()]) * k + [dst[0] + sign * 0.006, ground - 0.004, heel]
        scales.append(k)
    return out, float(np.mean(scales)), "the foot's length"


# --- one piece on the body -------------------------------------------------------------------------------------------

def _weld(o: Outfit):
    """One vertex for each (place, texture place, texture); an FBX gives one for each corner. A plain colour has no
    texture place: metal parts often have one spot for each triangle, which would keep every corner apart."""
    f = np.asarray(o.faces, np.int64)
    corners = f.reshape(-1)
    tex = np.repeat(np.asarray(o.face_tex, np.int64), 3)
    plain = np.array([max(t.shape[:2]) <= 8 for t in o.textures])
    uv = np.where(plain[tex][:, None], 0.5, np.round(o.uvs[corners], 6))
    key = np.concatenate([np.round(o.positions[corners], 6), uv, tex[:, None]], 1)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    src = corners[first]
    faces = inv.reshape(-1, 3)
    good = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    vt = tex[first]
    return src, vt, faces[good], np.asarray(o.face_tex, np.int64)[good], uv[first]


def _strongest(cols: np.ndarray, k: int = 8):
    """(n, bones) weights -> the k strongest of each vertex, adding up to 1, strongest first."""
    k = min(k, cols.shape[1])
    idx = np.argsort(-cols, axis=1, kind="stable")[:, :k]
    w = np.take_along_axis(cols, idx, 1)
    w = np.where(w < 0.004, 0, w)
    w[:, 0] = np.where(w.sum(1) <= 0, 1.0, w[:, 0])
    w = w / w.sum(1, keepdims=True)
    if k < 8:
        idx, w = np.pad(idx, ((0, 0), (0, 8 - k))), np.pad(w, ((0, 0), (0, 8 - k)))
    return np.where(w > 0, idx, idx[:, :1]), w


def _bones_near(p: np.ndarray, body: Body) -> tuple[list[str], np.ndarray]:
    """Weights by distance to the main bones, for a piece without any."""
    main = [b for b in body.bones if b.name.startswith("SKEL_") and "Toe" not in b.name and "Finger" not in b.name
            and "ROOT" not in b.name]
    heads = {b.name: np.asarray(b.head, float) for b in main}
    kids: dict[str, list] = {}
    for b in main:
        kids.setdefault(b.parent, []).append(b.name)
    names = [b.name for b in main]
    d = np.empty((len(p), len(names)))
    for i, n in enumerate(names):
        a = heads[n]
        ends = [heads[c] for c in kids.get(n, [])] or [a + [0, 0.1 if "Head" in n else -0.05, 0]]
        best = np.full(len(p), np.inf)
        for e in ends:
            v = e - a
            t = np.clip(((p - a) @ v) / max(float(v @ v), 1e-9), 0, 1)
            best = np.minimum(best, np.linalg.norm(p - a - t[:, None] * v, axis=1))
        d[:, i] = best
    w = 1 / np.maximum(d, 0.01) ** 4
    return names, w / w.sum(1, keepdims=True)


def _body_weights(p: np.ndarray, body: Body, surf, region: np.ndarray | None = None):
    """The skin's own weights at the closest point of the body, or of a part of it."""
    _, _, d, tri, bary = surf.closest(p) if region is None else surf.closest(p, region)
    surf = getattr(surf, "whole", surf)
    names = sorted(set(body.bone_names))
    col = np.array([names.index(n) for n in body.bone_names])
    out = np.zeros((len(p), len(names)), np.float32)
    row = np.arange(len(p))
    for c in range(3):
        v = surf.f[tri, c]
        for k in range(body.bone_index.shape[1]):
            np.add.at(out, (row, col[body.bone_index[v, k]]), bary[:, c] * body.bone_weight[v, k])
    return names, out, np.abs(d)


def made_on(o: Outfit) -> tuple[str, bool] | None:
    """(the lead, whether it was their real body) that a piece was modelled on in ViceTools."""
    m = re.fullmatch(r"gta:(lucia|jason)(:stand-in)?", o.made_for or "")
    return (m.group(1), not m.group(2)) if m and o.skin else None


def _plain(bone: str) -> str:
    """Blender's name for a second one of the same: SKEL_Head.001."""
    return re.sub(r"\.\d{3}$", "", bone)


def on_game_bones(o: Outfit, body: Body) -> bool:
    """Somebody hung this piece on GTA VI's own skeleton already, say by hand in Blender."""
    have, total, ours = {b.name for b in body.bones}, 0.0, 0.0
    for n, w in o.skin.items():
        total += float(w.sum())
        ours += float(w.sum()) if _plain(n) in have or _plain(n).startswith("SKEL_") else 0.0
    return total > 0 and ours > 0.9 * total and any(_plain(n).startswith("SKEL_") for n in o.skin)


def lies_on(o: Outfit, body: Body) -> bool:
    """That skeleton stands where this lead's does, so the piece is where its maker wants it."""
    at = {b.name: np.asarray(b.head, float) for b in body.bones}
    d = [np.linalg.norm(np.asarray(b.head, float) - at[_plain(b.name)]) for b in o.bones if _plain(b.name) in at]
    return len(d) > 5 and float(np.median(d)) < 0.02 and on_game_bones(o, body)


def _own_bones(o: Outfit, body: Body) -> dict[str, str]:
    """The file's bones, named as the game's: a bone that this body lacks gives its weight to the nearest one above it that it has."""
    have, up, out = {b.name for b in body.bones}, {b.name: b.parent for b in o.bones}, {}
    for n in o.skin:
        at, seen = n, set()
        while at and _plain(at) not in have and at not in seen:
            seen.add(at)
            at = up.get(at)
        out[n] = _plain(at) if at and _plain(at) in have else "SKEL_Pelvis"
    return out


def prepare(o: Outfit, body: Body, slot: str | None = None, adjust: Adjust | None = None, mates: list | None = None, under: list | None = None, cut_on: Body | None = None) -> Prepared:
    """cut_on: the other lead's body, for a piece that was modelled on it. mates: every piece of the outfit, this one too: together they tell more of the body they were cut for.
    under: pieces that are worn under this one, as prepared for the same body."""
    adj = adjust or Adjust()
    src_lm, dst_lm = o.landmarks(), body.landmarks
    if dst_lm is None:
        raise FitError("the body's skeleton is missing its main bones")
    info: dict = {"notes": [n for n in o.notes]}
    p0 = np.asarray(o.positions, np.float64)
    placed, home = None, made_on(o)
    rigged = home is None and on_game_bones(o, body)
    if rigged and lies_on(o, body):
        home = (body.who, body.real)
    elif rigged and cut_on is not None and lies_on(o, cut_on):
        home = (cut_on.who, cut_on.real)
    own = bool(o.skin) and (adj.weights == "file" or adj.weights == "auto" and rigged)  # its own weights stay as they are
    as_made = home == (body.who, body.real)  # it lies as its maker wants it
    if home and not as_made:
        cut_on = bodies.stand_in(home[0]) if not home[1] else cut_on if cut_on is not None and cut_on.who == home[0] and cut_on.real else None
    head_piece = slot in HEAD_SLOTS or (slot is None and _share(o, "head") > 0.8)
    if as_made:
        pass
    elif o.bones and head_piece:
        placed = _fit_head(p0, o, body, slot)
    elif o.bones and slot == "Shoes" and _share(o, "foot") + _share(o, "lowerleg") > 0.8 and (
            src_lm is None or np.percentile(p0[:, 1], 98) < src_lm.heights.get("knee", 0.45) * 0.55):
        placed = _fit_feet(p0, o, body)  # boots that reach up the calf follow the leg instead
    height_of = None
    if src_lm is not None:
        keys = [k for k in align.LANDMARK_ORDER if k in src_lm.heights and k in dst_lm.heights]
        xs, ys = np.array([src_lm.heights[k] for k in keys]), np.array([dst_lm.heights[k] for k in keys])
        order = np.argsort(xs)
        height_of = lambda y: np.interp(y, xs[order], ys[order])  # noqa: E731
    high = None
    if placed is not None:
        pos, s, by = placed
        info["fit"] = {"how": f"kept its shape, sized by {by}", "scale": round(float(s), 3)}
    elif as_made:
        pos = p0.copy()
        info["fit"] = {"how": f"made on {body.who.title()}'s body"}
    elif src_lm is not None:
        b = align.fit_bones(p0, o.bones, o.skin, src_lm, dst_lm, 0)
        pos = b.positions.astype(np.float64)
        info["fit"] = {"how": "lined up by the avatar's bones", "height_scale": b.info["height_scale"],
                       "width_scale": b.info["width_scale"], "arms": b.info.get("arms", {})}
        if o.skin and body.positions is not None and adj.follow_body:
            pos, info["body"], high = _to_the_lead(pos, o, body, src_lm, dst_lm, mates or [o], cut_on)
    else:
        lo, hi = p0.min(0), p0.max(0)
        tall = float(hi[1] - lo[1])
        pos = p0 - [(lo[0] + hi[0]) / 2, 0, (lo[2] + hi[2]) / 2]
        if tall > 5:  # centimetres
            pos, tall = pos / 100, tall / 100
        pos[:, 1] += -1.0 - min(pos[:, 1].min(), 0)
        info["fit"] = {"how": "no bones in the file: stood on the ground, place it by hand"}
        info["notes"].append("This file has no avatar bones, so the piece needs placing by hand.")
    # by hand, about the piece's middle
    mid = (pos.min(0) + pos.max(0)) / 2
    scale = np.array([adj.width, adj.length, adj.depth]) * adj.size
    q = (pos - mid) * scale
    if adj.turn:
        t = np.radians(adj.turn)
        q = q @ np.array([[np.cos(t), 0, np.sin(t)], [0, 1, 0], [-np.sin(t), 0, np.cos(t)]]).T
    pos = q + mid + [adj.side, adj.up, adj.forward]

    src, vt, faces, face_tex, uvs = _weld(o)
    pos = pos[src]
    # holes: triangles that a cut-out or transparent texture leaves empty
    looks = list(o.look) if o.look else [None] * len(o.textures)
    keep, solid = np.ones(len(faces), bool), np.ones(len(faces), bool)
    for t, img in enumerate(o.textures):
        m = face_tex == t
        if not m.any() or looks[t] is None or not looks[t].see_through or img[..., 3].min() > 215:
            continue
        a, b_, c = (uvs[faces[m][:, k]] for k in range(3))
        most, least = np.zeros(int(m.sum())), np.full(int(m.sum()), 255.0)
        for w in ((1 / 3, 1 / 3, 1 / 3), (.7, .15, .15), (.15, .7, .15), (.15, .15, .7), (.5, .5, 0), (0, .5, .5), (.5, 0, .5)):
            alpha = atlas.alpha_at(img, a * w[0] + b_ * w[1] + c * w[2])
            most, least = np.maximum(most, alpha), np.minimum(least, alpha)
        keep[np.nonzero(m)[0][most < 60]] = False
        solid[np.nonzero(m)[0][least < 215]] = False
    if not keep.any():
        raise FitError("the piece is entirely see-through")
    if (~keep).any():
        info["see_through_removed"] = int((~keep).sum())
    faces, face_tex, solid = faces[keep], face_tex[keep], solid[keep]

    # out of the skin, and swimwear and socks close to it; out of what is worn under it as well
    thicker = False
    if under and placed is None:
        bare, body = body, clothed(body, under)
        thicker = body is not bare
        info["over"] = [u.name for u in under]
    surf = surface_of(body)
    if surf is not None and o.bones and o.skin and placed is None:
        limb = _shares(o.bones)
        of = np.zeros((len(src), 5))
        for n, w_ in o.skin.items():
            of[:, limb.get(n, 4)] += w_[src]
        of[of.sum(1) <= 0, 4] = 1
        of /= of.sum(1, keepdims=True)
        hung = _with_the_legs(of, pos, body, surf) if slot in HANGS else of
        hangs = np.clip(hung - of, 0, 1) / np.maximum(hung, 1e-9)
        surf = Regions(body, surf, hung)
    if as_made and not adj.loosen and not thicker:
        pass
    elif surf is not None and adj.follow_body and not (placed is not None and slot in HEAD_SLOTS):
        snug = max(1.0 if slot in TIGHT_SLOTS else 0.0, info.get("body", {}).get("tight", 0.0)) if placed is None else 0.0
        pos, facts = _follow_skin(pos, faces, surf, snug, adj.loosen, placed is not None, LAYER.get(slot, 0.0035),
                                 most=0.0025 if o.made_for == "sims4" else None, high=None if high is None else high[src])
        info["skin"] = facts
    elif slot == "Hair" and surf is not None and adj.follow_body:  # it lies on the scalp, the back and the shoulders, not in them
        low = dst_lm.heights.get("neck", pos[:, 1].max()) + 0.02
        roots = np.clip((surf.closest(pos)[2] + 0.024) / 0.008, 0, 1)  # deeper in the head than 1.6 cm they are roots, and stay
        soft = np.maximum(np.clip((low - pos[:, 1]) / 0.05, 0, 1), roots)
        out, facts = _follow_skin(pos, faces, surf, False, max(adj.loosen, 0) + 0.003, False)
        pos = pos + (out - pos) * soft[:, None]
        info["skin"] = facts
    elif adj.loosen:
        pos = pos + part.vertex_normals(pos, faces) * adj.loosen

    # bone weights
    if slot == "Hair" and placed is not None:
        game, cols = _hair_bones(pos, body)
    elif o.skin and not (adj.weights == "body" and (home or rigged) and surf is not None and body.bone_index is not None):
        names = list(o.skin)
        table = bone_map(o.bones, body, height_of or (lambda y: y))
        if home or rigged:  # the game's own bones
            table = _own_bones(o, body)
        game = sorted({table.get(n, "SKEL_Pelvis") for n in names})
        cols = np.zeros((len(src), len(game)), np.float32)
        for n in names:
            cols[:, game.index(table.get(n, "SKEL_Pelvis"))] += o.skin[n][src]
        info["bones"] = {n: table.get(n) for n in names}
        none = cols.sum(1) < 0.02
        if own and none.any() and surf is not None and body.bone_index is not None:  # points that nobody gave a weight: as the skin under them
            bn, bw, _ = _body_weights(pos, body, surf)
            every = sorted(set(game) | set(bn))
            both = np.zeros((len(pos), len(every)), np.float32)
            both[:, [every.index(n) for n in game]] = np.where(none[:, None], 0, cols)
            at = [every.index(n) for n in bn]
            both[:, at] += np.where(none[:, None], bw, 0)
            game, cols = every, both
            info["weights_added"] = int(none.sum())
    elif surf is not None and body.bone_index is not None:
        game, cols, _ = _body_weights(pos, body, surf)
    else:
        game, cols = _bones_near(pos, body)
    info["weights"] = "file" if own or as_made and o.skin and adj.weights != "body" else "body"
    if o.skin and surf is not None and body.bone_index is not None and placed is None and not as_made and not own:
        game, cols, facts = with_the_skin(pos, faces, surf, body, slot, game, cols, hangs)
        info.update(facts)
    idx, w = _strongest(cols)
    if o.skin and isinstance(surf, Regions) and body.bone_index is not None and adj.follow_body and not as_made:
        pos, info["posed"] = _clear_in_poses(pos, faces, game, idx, w, body, surf, max(LAYER.get(slot, 0.0035) + adj.loosen, 0.001) * 0.6)

    two = np.array([bool(l is not None and l.double_sided) for l in looks] or [False])[face_tex]
    two = np.full(len(faces), adj.inside == "yes") if adj.inside != "auto" else two
    info.update(triangles=int(len(faces)), vertices=int(len(pos)), adjust=asdict(adj))
    return Prepared(o.name.split(": ")[-1], slot, pos, uvs, faces, vt, face_tex, game, idx, w, o.textures,
                    o.texture_names, looks, two, info, solid)


def with_the_skin(pos: np.ndarray, faces: np.ndarray, surf: "Regions", body: Body, slot: str | None, game: list[str], cols: np.ndarray, hangs: np.ndarray) -> tuple[list[str], np.ndarray, dict]:
    """(bones, weights, facts): the piece moves as the skin under it does. game, cols: the weights it came with, for what is far from any
    skin. hangs: (n, 5) how much of it only goes with that part of the body because it hangs over it."""
    facts: dict = {}
    # move as the skin under it does: the body has twist and muscle bones, and a spine of many joints, that the avatar lacks. Each
    # vertex asks the parts of the body that the avatar's own weights name; cloth far from any skin keeps those weights
    allb = sorted(set(game) | set(body.bone_names))
    mix = np.zeros((len(pos), len(allb)), np.float32)
    own, gap = np.zeros(len(pos), np.float32), np.full(len(pos), np.inf)
    for r in range(5):
        m = np.nonzero(surf.of[:, r] > 0.02)[0]
        if not len(m):
            continue
        bn, bw, d = _body_weights(pos[m], body, surf, np.full(len(m), r))
        share = surf.of[m, r] * np.maximum(np.clip((0.16 - d) / 0.08, 0, 1), hangs[m, r] * np.clip((0.45 - d) / 0.1, 0, 1))
        at = np.zeros((len(m), len(allb)), np.float32)
        at[:, [allb.index(n) for n in bn]] = bw
        mix[m] += at * share[:, None].astype(np.float32)
        own[m] += share.astype(np.float32)
        gap[m] = np.minimum(gap[m], d)
    mix[:, [allb.index(n) for n in game]] += cols * np.clip(1 - own, 0, 1)[:, None]
    facts["follows_skin"] = round(float((own > 0.5).mean()), 3)
    # loose cloth bends smoothly, whatever is under it; tight cloth stays exactly with the skin
    a, inv, first = _smoother(pos, faces)
    loose = np.clip((gap - 0.006) / 0.03, 0.1, 1)[first][:, None].astype(np.float32)
    soft = firm = mix[first]
    for _ in range(16):
        soft = soft + loose * (a @ soft - soft)
    if slot in HANGS:  # but a hem goes no less with the thighs than the skin under it: smoothed with the cloth above, it would stay behind
        limb = _shares(body.bones)
        legs = np.array([limb.get(n, 4) in (2, 3) for n in allb])
        soft = np.where((firm[:, legs].sum(1) > soft[:, legs].sum(1))[:, None], firm, soft)
    # a lining and the outside, or a pocket and what it is sewn on, move as one: else one comes out through the other
    q, main = pos[first], surf.main[first]
    near = cKDTree(q).query_pairs(0.007, output_type="ndarray")
    near = near[main[near[:, 0]] == main[near[:, 1]]]
    if len(near):
        n = len(q)
        both = sparse.coo_matrix((np.ones(2 * len(near), np.float32), (near.T.reshape(-1), near[:, ::-1].T.reshape(-1))), (n, n)).tocsr() + sparse.eye(n, dtype=np.float32, format="csr")
        both = sparse.diags(1 / np.asarray(both.sum(1)).reshape(-1)).astype(np.float32) @ both
        for _ in range(4):
            soft = both @ soft
    # and stiff little things don't bend at all
    stiff, many = _small_parts(pos, faces, inv)
    game, cols = allb, _together(soft[inv], stiff, many)
    facts["stiff_parts"] = many
    return game, cols, facts


def clothed(body: Body, under: list) -> Body:
    """The body as thick as it is with those pieces on it: what is worn over them is kept off this instead of off the skin."""
    if body.positions is None:
        return body
    n = part.vertex_normals(body.positions, body.faces)
    tree, high = cKDTree(body.positions), np.zeros(len(n))
    for u in under:
        x = np.concatenate([u.positions, u.positions[u.faces].mean(1)])
        d, j = tree.query(x, k=4, distance_upper_bound=0.045)
        for k in range(4):
            m = np.isfinite(d[:, k])
            v = x[m] - body.positions[j[m, k]]
            h = (v * n[j[m, k]]).sum(1)
            by = np.sqrt(np.maximum(d[m, k] ** 2 - h * h, 0))
            ok = (h > 0) & (h < 0.035) & (by < 0.016)
            np.maximum.at(high, j[m, k][ok], h[ok])
    if not high.any():
        return body
    a, inv, first = _smoother(body.positions, body.faces)
    h = np.zeros(len(first))
    np.maximum.at(h, inv, high)
    least = h.copy()
    for _ in range(5):  # down to the skin again gently past a hem
        h = np.maximum(a @ h, least)
    return dataclasses.replace(body, positions=body.positions + n * h[inv][:, None])


def _to_the_lead(pos: np.ndarray, o: Outfit, body: Body, src_lm, dst_lm, mates: list, cut_on: Body | None = None) -> tuple[np.ndarray, dict, np.ndarray]:
    """(the piece, lined up by the bones, carried on from the avatar's body to the lead's; facts; how high each point was on the avatar)."""
    if cut_on is not None:  # that body is known
        form, f, skin, facts = deform.known(cut_on, o)
    else:
        form, f, skin, facts = deform.avatar_of(mates, src_lm, o.bones, usual=not o.made_for)
    high = Surface(form, f).closest(np.asarray(o.positions, np.float64))[2]
    there = align.fit_bones(form, o.bones, skin, src_lm, dst_lm, 0).positions.astype(np.float64)
    way = deform.wrapped(body) - there
    way = deform.spread(there, f, way, np.ones(len(way)), 0.5)
    facts["tight"] = next((t for m, t in zip(mates, facts["tight"]) if m is o), 0.0)
    move, d = deform.carry(pos, deform._shares_of(o.bones, o.skin, len(pos)), there, deform._shares_of(o.bones, skin, len(there)), way)
    # cloth that hangs away from the body goes as the cloth it hangs from
    _, inv = np.unique(np.round(np.asarray(o.positions, np.float64), 5), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    first = np.zeros(inv.max() + 1, np.int64)
    first[inv] = np.arange(len(inv))
    faces = inv[np.asarray(o.faces, np.int64)]
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
    if len(faces):
        near = np.clip((0.10 - d[first]) / 0.08, 0.0, 1)
        move = deform.spread(pos[first], faces, move[first], near ** 2 * 4 + 0.01, 0.5)[inv]
    facts["carried_mm"] = [round(float(x) * 1000, 1) for x in np.percentile(np.linalg.norm(move, axis=1), [50, 95])]
    return pos + move, facts, high


def _follow_skin(p, f, surf, tight: float, loosen: float, rigid: bool, layer: float = 0.0035, most: float | None = None, high: np.ndarray | None = None):
    """Move points that are in the skin out of it, spreading the move over the cloth around them so it stays smooth.
    most: how much farther than needed the smoothing may push cloth that lies on the skin. Sims clothes are all cut from one
    body, so without it a top's hem and the waist under it, smoothed apart, would swap places."""
    gap = max(layer + loosen, 0.001)
    _, n, d, _, _ = surf.closest(p)
    if not rigid and layer > 0.0035:  # two pieces cut for one body lie at one place where they overlap: the outer goes over
        over = min(layer - 0.0035, 0.003) * np.clip((0.045 - d) / 0.02, 0, 1) * (d > -0.08)
        p, d = p + n * over[:, None], d + over
    near = d < 0.08  # deeper or farther points belong to something else (a hood, a sleeve by the waist)
    inside = float(((d < 0) & (d > -0.08)).mean())
    if rigid:
        return (p + part.vertex_normals(p, f) * loosen if loosen else p), {"inside_before": round(inside, 3), "moved": False}
    a, inv, first = _smoother(p, f)
    move = np.where((d < gap) & (d > -0.08), gap - d, 0.0)
    if tight > 0:  # onto the skin as a whole: by how far off the innermost cloth about each point is, so knots and frills keep their shape
        x = p[first]
        look = d[first] < 0.05
        if look.sum() > 8:
            dist, j = cKDTree(x[look]).query(x, k=min(48, int(look.sum())), distance_upper_bound=0.035)
            dd = np.append(d[first][look], np.inf)[j]
            off = np.sort(dd, axis=1)
            off = off[np.arange(len(x)), np.maximum(np.isfinite(off).sum(1) // 10, 0)]
            off = np.where(np.isfinite(off), np.maximum(off - gap, 0), 0)
            for _ in range(6):
                off = a @ off
            pull = off[inv] * tight * np.clip((0.09 - d) / 0.03, 0, 1)
            move = np.where(move > 0, move, -np.minimum(pull, np.maximum(d - gap, 0)))
    want = move[first]
    vec = (n * move[:, None])[first]
    need = np.where(want > 0, want, 0)
    limit = need + (most or 0) + 3 * np.maximum(d[first] - 0.004, 0)  # cloth that hangs free may move as it likes
    for _ in range(12):  # smooth the moves, but never less than what gets a point out of the skin
        vec = a @ vec
        along = (vec * n[first]).sum(1)
        short = along < need
        vec[short] += ((need - along)[:, None] * n[first])[short]
        if most is not None:
            along = (vec * n[first]).sum(1)
            much = along > limit
            vec[much] += ((limit - along)[:, None] * n[first])[much]
    out = p + vec[inv]
    if most is not None:  # a long way out, the skin's direction has changed: settle on it once more
        for _ in range(2):
            _, n2, d2, _, _ = surf.closest(out)
            lies = np.clip((0.008 - d) / 0.006, 0, 1)
            put = (n2 * ((np.clip(d2, gap, gap + most) - d2) * lies * (np.abs(d2) < 0.06))[:, None])[first]
            for _ in range(3):
                put = a @ put
            out = out + put[inv]
    if tight > 0 and high is not None:  # nor may it stand off farther than it did on the avatar: at a shoulder that came out squarer than hers
        most_off = gap + 1.15 * np.maximum(high, 0) + 0.001
        for _ in range(8):
            _, n2, d2, _, _ = surf.closest(out)
            put = (n2 * -(np.maximum(d2 - most_off, 0) * tight * np.clip((0.06 - d2) / 0.02, 0, 1))[:, None])[first]
            for _ in range(2):
                put = a @ put
            out = out + put[inv]
    # smoothing can carry a neighbour in: one exact pass at the end
    _, n2, d2, _, _ = surf.closest(out)
    fix = (d2 < gap * 0.6) & (d2 > -0.05)
    out[fix] += n2[fix] * (gap * 0.6 - d2[fix])[:, None]
    out = p + _together(out - p, *_small_parts(p, f, inv))  # a button or a chain's link moves whole
    after = float(((d2 < 0) & (d2 > -0.05)).mean())
    return out, {"inside_before": round(inside, 3), "inside_after": 0.0 if fix.any() or after == 0 else round(after, 3),
                 "moved_mm": round(float(np.percentile(np.linalg.norm(out - p, axis=1), 95)) * 1000, 1)}


def _clear_in_poses(p, f, bones, idx, w, body: Body, surf: "Regions", gap: float) -> tuple[np.ndarray, dict]:
    """Cloth that is clear of the skin in the resting pose can still go into it when she stands, bends an arm or sits: look at the piece
    in those poses and give it the room it lacks there, a little at a time and shared with the cloth around."""
    from . import poses

    a, inv, first = _smoother(p, f)
    of_f = surf.of[f].mean(1).argmax(1)
    out, before, most = p.copy(), {}, 0.015
    stands = {}
    for pose in ("relaxed", "hip", "bent", "sit"):
        t = poses.turns(body, pose)
        posed = Body(body.who, body.bones, body.real, poses.of_body(body, pose), body.faces, body.bone_index, body.bone_weight, body.bone_names)
        r = np.stack([t[n][0] if n in t else np.eye(3) for n in bones])
        back = np.einsum("nk,nkij->nij", w, r[idx])  # a vertex's own turn; its transpose takes a push back to the resting pose
        stands[pose] = t, Regions(posed, Surface(posed.positions, posed.faces), surf.of), back
    for step in range(3):
        push = np.zeros_like(p)
        size = np.zeros(len(p))
        for pose, (t, s, back) in stands.items():
            q = poses.bend(out, bones, idx, w, t)
            _, n, d, _, _ = s.closest(q)
            _, nf, df, _, _ = s.closest(q[f].mean(1), of_f)
            short = np.where((d < gap) & (d > -0.03), gap - d, 0.0)
            vec = n * short[:, None]
            deep = np.where((df < gap * 0.5) & (df > -0.03), gap * 0.5 - df, 0.0)  # the middle of a triangle counts too
            for k in range(3):
                m = deep > short[f[:, k]]
                vec[f[m, k]] = nf[m] * deep[m, None]
            if not step:
                before[pose] = round(float(((d < 0) & (d > -0.03)).mean()), 3)
            vec = np.einsum("nji,nj->ni", back, vec)
            ln = np.linalg.norm(vec, axis=1)
            m = ln > size
            push[m], size[m] = vec[m], ln[m]
        if size.max() < 1e-4:
            break
        v, need = push[first], size[first]
        way = v / np.maximum(need, 1e-9)[:, None]
        for _ in range(6):
            v = a @ v
            less = need - (v * way).sum(1)
            m = (need > 0) & (less > 0)
            v[m] += (less[:, None] * way)[m]
        out = out + _together(v[inv], *_small_parts(p, f, inv))
        off = out - p
        ln = np.linalg.norm(off, axis=1, keepdims=True)
        out = p + off * np.minimum(1, most / np.maximum(ln, 1e-9))
    # and no nearer to the skin at rest than it was
    _, _, d0, _, _ = surf.closest(p)
    _, n, d, _, _ = surf.closest(out)
    less = np.where(np.abs(d0) < 0.05, np.minimum(d0, gap / 0.6) - d, 0)
    out = out + _together(n * np.clip(less, 0, most)[:, None], *_small_parts(p, f, inv))
    return out, {"inside_before": before, "moved_mm": round(float(np.percentile(np.linalg.norm(out - p, axis=1), 99)) * 1000, 1)}


# --- every piece's picture and meshes --------------------------------------------------------------------------------

@dataclass
class Finished:
    prepared: Prepared
    levels: dict  # "+hi", "", "+lo" -> part.Mesh, in the game's axes
    info: dict


def _with_inside(pos, nrm, uv, bi, bw, f, two) -> tuple:
    if not two.any():
        return pos, nrm, uv, bi, bw, f
    used, inv = np.unique(f[two], return_inverse=True)
    back = inv.reshape(-1, 3)[:, ::-1] + len(pos)
    return (np.concatenate([pos, pos[used] - nrm[used] * BACK_GAP]), np.concatenate([nrm, -nrm[used]]),
            np.concatenate([uv, uv[used]]), np.concatenate([bi, bi[used]]), np.concatenate([bw, bw[used]]),
            np.concatenate([f, back]))


def finish(pieces: list[Prepared], side: int = atlas.SIZE, triangles: dict | None = None):
    """(colour picture, surface picture, [Finished]): the pieces' textures share one picture."""
    parts, where = [], []
    for i, pr in enumerate(pieces):
        ar = _areas(pr.positions, pr.faces)
        for t in np.unique(pr.face_tex):
            m = pr.face_tex == t
            vs = np.nonzero(pr.vertex_tex == t)[0]
            inv = np.full(len(pr.positions), -1)
            inv[vs] = np.arange(len(vs))
            look = pr.looks[t]
            parts.append(atlas.Part(pr.textures[t], look.normal if look else None, look.normal_scale if look else 1.0,
                                    pr.uvs[vs], inv[pr.faces[m]], float(ar[m].sum()), bool(look and look.see_through)))
            where.append((i, vs))
    colour, normal, moved, facts = atlas.build(parts, side)
    uvs = [np.zeros_like(pr.uvs) for pr in pieces]
    for (i, vs), uv in zip(where, moved):
        uvs[i][vs] = uv
    out = []
    budget = triangles or TRIANGLES
    for pr, uv in zip(pieces, uvs):
        gp = part.to_game(pr.positions)
        nrm = part.vertex_normals(gp, pr.faces)
        share = 1.0 + float(pr.two_sided.mean())  # the inside counts as well
        span = max(float(np.ptp(gp, axis=0).max()), 1e-6)
        levels, counts = {}, {}
        code = (pr.two_sided * 1).astype(int)
        for level, most in budget.items():
            aim = int(most / share)
            for _ in range(5):
                att = np.concatenate([uv, nrm * 0.02], 1)
                faces, two = [], []
                for side_code in (0, 1):  # two-sided and one-sided cloth apart, so each keeps its kind
                    sub = pr.faces[code == side_code]
                    if not len(sub):
                        continue
                    got = meshopt.simplify(gp, sub, att, [span * 1.5, span * 1.5, span, span, span],
                                           max(int(aim * len(sub) / len(pr.faces)), 24), 0.12, prune=True)
                    faces.append(got)
                    two.append(np.full(len(got), bool(side_code)))
                f, tw = np.concatenate(faces), np.concatenate(two)
                pos2, n2, uv2, bi, bw, f = _with_inside(gp, nrm, uv, pr.bone_index, pr.bone_weight, f, tw)
                m = part.Mesh(pos2, n2, uv2, bi, bw, pr.bones, f).compact()
                if len(m.positions) <= part.MAX_VERTICES and len(m.faces) <= part.MAX_TRIANGLES:
                    break
                aim = int(aim * 0.75)
            m.normals = _turned(m, tw, pr)
            levels[level] = m
            counts[level or "base"] = {"triangles": int(len(m.faces)), "points": int(len(m.positions)), "bones": len(m.bones)}
        out.append(Finished(pr, levels, {**pr.info, "levels": counts}))
    return colour, normal, out, facts


def _turned(m: part.Mesh, two, pr) -> np.ndarray:
    """Unit normals; the simplifier keeps the original vertices, so they stay those of the full mesh."""
    return m.normals / np.maximum(np.linalg.norm(m.normals, axis=1, keepdims=True), 1e-12)
