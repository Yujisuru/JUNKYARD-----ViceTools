"""Pictures of 3D models without a graphics card or a browser: for the batches (render.py), which run for hours on their own.

A small renderer in numpy. Triangles are cut into the pixels they cover, the nearest one at a pixel stays, and the light is worked out
once for each pixel that is left. Everything is drawn larger and made smaller, which smooths edges and turns the thin, half see-through
cards that hair is made of into hair.
"""
from __future__ import annotations

import io
import sys
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from . import gltf

BACK = ((38, 34, 54), (12, 10, 19))  # the middle and the edge of the background


@dataclass
class Mesh:
    name: str
    points: np.ndarray  # (n, 3), +Y up
    faces: np.ndarray
    normals: np.ndarray
    uv: np.ndarray | None = None
    tint: np.ndarray | None = None  # (n, 3) light, not screen values
    picture: list | None = None  # RGBA float32, each half the size of the one before
    bumps: list | None = None
    bump_uv: np.ndarray | None = None
    cutoff: float = 0.0  # 0: solid; else what of the picture's alpha is there
    soft: bool = False  # alpha says how much of a pixel is covered
    gloss: float = 0.12
    part: str = ""
    extra: dict = field(default_factory=dict)


def _light(v):
    v = np.asarray(v, np.float32)
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _screen(v):
    v = np.clip(v, 0, 1)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4, where=v > 0, out=np.zeros_like(v)) - 0.055)


def _levels(img: np.ndarray) -> list:
    out = [img]
    while min(out[-1].shape[:2]) > 4:
        a = out[-1]
        a = a[:a.shape[0] // 2 * 2, :a.shape[1] // 2 * 2]
        out.append((a[::2, ::2] + a[1::2, ::2] + a[::2, 1::2] + a[1::2, 1::2]) / 4)
    return out


def _smooth(p: np.ndarray, f: np.ndarray) -> np.ndarray:
    n = np.zeros_like(p)
    c = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    for k in range(3):
        for a in range(3):
            n[:, a] += np.bincount(f[:, k], c[:, a], len(p)).astype(p.dtype)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def load(data: bytes) -> list[Mesh]:
    """The meshes of a light .glb (gltf.slim): pictures inside, nothing deformed."""
    doc, blob = gltf._read_glb(data)
    had: dict = {}

    def pixels(ref, colour: bool):
        if not isinstance(ref, dict) or "index" not in ref:
            return None
        k = (doc["textures"][ref["index"]].get("source"), colour)
        if k not in had:
            x = doc["images"][k[0]]
            v = doc["bufferViews"][x["bufferView"]]
            o = v.get("byteOffset", 0)
            a = np.asarray(Image.open(io.BytesIO(blob[o:o + v["byteLength"]])).convert("RGBA" if colour else "RGB")).astype(np.float32) / 255
            if colour:
                a = np.concatenate([_light(a[..., :3]), a[..., 3:]], -1)
            had[k] = _levels(a)
        return had[k]

    out, parents = [], {c: i for i, n in enumerate(doc.get("nodes", [])) for c in n.get("children", ())}

    def place(i):
        m = np.eye(4)
        while i is not None:
            m = gltf._node_matrix(doc["nodes"][i]) @ m
            i = parents.get(i)
        return m

    worlds: dict = {}

    def world(i):
        if i not in worlds:
            up = parents.get(i)
            worlds[i] = (world(up) if up is not None else np.eye(4)) @ gltf._node_matrix(doc["nodes"][i])
        return worlds[i]

    sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))
    bones: dict = {}

    def moves(s):
        """How far each bone of a skin is from where its points were made for: a watch is made at the feet, and its bones are on the wrist."""
        if s not in bones:
            k = doc["skins"][s]
            back = gltf._accessor(doc, blob, k["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1) if "inverseBindMatrices" in k else np.repeat(np.eye(4)[None], len(k["joints"]), 0)
            bones[s] = np.stack([world(j) for j in k["joints"]]) @ back
        return bones[s]

    for i, node in enumerate(doc.get("nodes", [])):
        if "mesh" not in node:
            continue
        m = place(i) if "skin" not in node else np.eye(4)
        for p in doc["meshes"][node["mesh"]]["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            at = p["attributes"]
            pos = gltf._accessor(doc, blob, at["POSITION"]).astype(np.float32)
            pos = (pos @ m[:3, :3].T + m[:3, 3]).astype(np.float32)
            f = gltf._accessor(doc, blob, p["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in p else np.arange(len(pos) // 3 * 3).reshape(-1, 3)
            f = f[(f < len(pos)).all(1)]
            if not len(f) or not np.isfinite(pos).all():
                continue
            n = gltf._accessor(doc, blob, at["NORMAL"]).astype(np.float32) @ np.linalg.inv(m[:3, :3]).astype(np.float32) if "NORMAL" in at else _smooth(pos, f)
            if "skin" in node and "JOINTS_0" in at and "WEIGHTS_0" in at:
                w, j = gltf._accessor(doc, blob, at["WEIGHTS_0"]).astype(np.float64), gltf._accessor(doc, blob, at["JOINTS_0"]).astype(np.int64)
                all_ = moves(node["skin"])
                used = np.unique(j[w > 0])
                if len(used) and used.max() < len(all_) and np.isfinite(all_[used]).all() and np.abs(all_[used] - np.eye(4)).max() > 1e-4:
                    b = (all_[np.minimum(j, len(all_) - 1)] * (w / np.maximum(w.sum(1, keepdims=True), 1e-9))[..., None, None]).sum(1)
                    pos = (np.einsum("nij,nj->ni", b[:, :3, :3], pos) + b[:, :3, 3]).astype(np.float32)
                    n = np.einsum("nij,nj->ni", b[:, :3, :3], n).astype(np.float32)
            mat = doc["materials"][p["material"]] if "material" in p else {}
            pbr = mat.get("pbrMetallicRoughness", {})
            base, bump = pbr.get("baseColorTexture"), mat.get("normalTexture")
            uv = lambda ref: gltf._accessor(doc, blob, at[k]).astype(np.float32)[:, :2] if ref and (k := f"TEXCOORD_{ref.get('texCoord', 0)}") in at else None  # noqa: E731
            colour = np.array(pbr.get("baseColorFactor", [1, 1, 1, 1]), np.float32)
            tint = np.tile(colour[:3], (len(pos), 1))
            if "COLOR_0" in at:
                c = gltf._accessor(doc, blob, at["COLOR_0"]).astype(np.float32)[:, :3]
                tint = tint * (c / 255 if c.max(initial=0) > 1.001 else c)
            mode = mat.get("alphaMode", "OPAQUE")
            if mode == "BLEND" and base is None and colour[3] < 0.3:
                continue  # the wet layer of an eye
            pic, bu = pixels(base, True) if uv(base) is not None else None, uv(bump)
            out.append(Mesh(node.get("name", ""), pos, f, n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9), uv(base) if pic else None, tint, pic, pixels(bump, False) if bu is not None else None, bu,
                            0.0 if mode == "OPAQUE" or pic is None else float(mat.get("alphaCutoff", 0.5)) if mode == "MASK" else 0.5, mode != "OPAQUE",
                            0.22 * (1 - float(pbr.get("roughnessFactor", 0.8))) + 0.03, str(node.get("extras", {}).get("part", ""))))
    return out


def _sample(levels: list, uv: np.ndarray, level: np.ndarray) -> np.ndarray:
    """The picture at these coordinates, each from the level that fits how small it is seen."""
    out = np.empty((len(uv), levels[0].shape[2]), np.float32)
    level = np.clip(level, 0, len(levels) - 1).astype(np.int8)
    for k in np.unique(level):
        m, a = np.flatnonzero(level == k), levels[k]
        h, w = a.shape[:2]
        x, y = (uv[m, 0] % 1) * w - 0.5, (uv[m, 1] % 1) * h - 0.5
        i, j = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
        fx, fy = (x - i)[:, None].astype(np.float32), (y - j)[:, None].astype(np.float32)
        i1, j1, i, j = (i + 1) % w, (j + 1) % h, i % w, j % h
        out[m] = (a[j, i] * (1 - fx) + a[j, i1] * fx) * (1 - fy) + (a[j1, i] * (1 - fx) + a[j1, i1] * fx) * fy
    return out


def _covered(xy: np.ndarray, w: int, h: int):
    """Triangles on the screen -> which pixel each covers, in handfuls: (triangle, x, y, its weights of the first two corners)."""
    lo, hi = np.floor(xy.min(1) - 0.5).astype(np.int32) + 1, np.floor(xy.max(1) - 0.5).astype(np.int32)
    lo, hi = np.maximum(lo, 0), np.minimum(hi, [w - 1, h - 1])
    size = hi - lo + 1
    a, b, c = xy[:, 0], xy[:, 1], xy[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    seen = np.flatnonzero((size > 0).all(1) & (np.abs(area) > 1e-9))
    order, at = seen, 0
    area_ = np.where(np.abs(area) > 1e-9, area, 1.0)
    a, b, c = a.astype(np.float32), b.astype(np.float32), c.astype(np.float32)
    # u and v go up evenly along x and y: their step for each, and what they are at the first pixel
    ux, uy, vx, vy = ((b[:, 1] - c[:, 1]) / area_, (c[:, 0] - b[:, 0]) / area_, (c[:, 1] - a[:, 1]) / area_, (a[:, 0] - c[:, 0]) / area_)
    fx, fy = lo[:, 0] + 0.5, lo[:, 1] + 0.5
    u0, v0 = (fx - c[:, 0]) * ux + (fy - c[:, 1]) * uy, (fx - c[:, 0]) * vx + (fy - c[:, 1]) * vy
    boxes = size[order].astype(np.int64).prod(1)
    ends = np.cumsum(boxes)
    while at < len(order):
        n = max(at + 1, int(np.searchsorted(ends, (ends[at - 1] if at else 0) + 3_000_000, "right")))
        t, many = order[at:n], boxes[at:n]
        i = np.repeat(np.arange(len(t), dtype=np.int32), many)
        k = (np.arange(len(i)) - np.repeat(np.cumsum(many) - many, many)).astype(np.int32)
        at = n
        wide = size[t, 0].astype(np.int32)[i]
        gy = k // wide
        gx = k - gy * wide
        u = (u0[t][i] + gx * ux[t][i] + gy * uy[t][i]).astype(np.float32)
        v = (v0[t][i] + gx * vx[t][i] + gy * vy[t][i]).astype(np.float32)
        j = np.flatnonzero((u >= 0) & (v >= 0) & (u + v <= 1))
        i = i[j]
        yield t[i], lo[t, 0][i] + gx[j], lo[t, 1][i] + gy[j], u[j], v[j]


def backdrop(w: int, h: int) -> np.ndarray:
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.clip(np.hypot((x / w - 0.5) * 1.5, (y / h - 0.42) * 1.2) * 1.35, 0, 1)[..., None] ** 1.4
    return (np.array(BACK[0], np.float32) * (1 - d) + np.array(BACK[1], np.float32) * d) / 255


def picture(meshes: list[Mesh], size: tuple[int, int], middle, tall: float, turn: float = 0.0, up: float = 0.0, finer: int = 2, floor: float | None = None) -> Image.Image:
    """The meshes from the front (they face -Z, as the game's people do). middle: the point in the middle of the picture; tall: how much is
    in it from top to bottom, in metres; turn, up: where the camera stands, in degrees; floor: height of the ground, for a shadow."""
    W, H = size[0] * finer, size[1] * finer
    t, e = np.radians(turn), np.radians(up)
    look = np.array([[-np.cos(t), 0, np.sin(t)], [0, 1, 0], [-np.sin(t), 0, -np.cos(t)]])  # x to the right of the picture, z towards the camera
    look = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]]) @ look
    middle, far, scale = np.asarray(middle, np.float64), tall * 3.2, H / tall
    depth = np.full(W * H, -np.inf, np.float32)
    who, tri = np.full(W * H, -1, np.int32), np.zeros(W * H, np.int32)
    bu, bv = np.zeros(W * H, np.float32), np.zeros(W * H, np.float32)
    noise = np.random.default_rng(7).random(W * H).astype(np.float32)
    kept = []
    for k, m in enumerate(meshes):
        q = (m.points - middle) @ look.T
        z = np.minimum(q[:, 2], far * 0.9)
        s = far / (far - z)  # a long lens
        xy = np.stack([W / 2 + q[:, 0] * s * scale, H / 2 - q[:, 1] * s * scale], 1)
        f = m.faces
        level = None
        if m.picture is not None:
            d1, d2, e1, e2 = m.uv[f[:, 1]] - m.uv[f[:, 0]], m.uv[f[:, 2]] - m.uv[f[:, 0]], xy[f[:, 1]] - xy[f[:, 0]], xy[f[:, 2]] - xy[f[:, 0]]
            texels = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) * m.picture[0].shape[0] * m.picture[0].shape[1]
            level = 0.5 * np.log2(np.maximum(texels, 1e-9) / np.maximum(np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]), 1e-3))
            level = np.clip(np.rint(level - 0.25), 0, 14)
        kept.append((q, level))
        for i, x, y, u, v in _covered(xy[f], W, H):
            w = 1 - u - v
            c = f[i]
            zz = (z[c[:, 0]] * u + z[c[:, 1]] * v + z[c[:, 2]] * w).astype(np.float32)
            at = y.astype(np.int64) * W + x
            ok = zz > depth[at]
            if m.cutoff and ok.any():
                j = np.flatnonzero(ok)
                cj = c[j]
                a = _sample(m.picture, m.uv[cj[:, 0]] * u[j, None] + m.uv[cj[:, 1]] * v[j, None] + m.uv[cj[:, 2]] * w[j, None], level[i[j]])[:, 3]
                ok[j[a < (0.12 + 0.76 * noise[at[j]] if m.soft else m.cutoff)]] = False
            j = np.flatnonzero(ok)
            j = j[np.argsort(zz[j], kind="stable")]  # the nearest is written last
            depth[at[j]], who[at[j]], tri[at[j]], bu[at[j]], bv[at[j]] = zz[j], k, i[j], u[j], v[j]
    img = np.repeat(np.repeat(backdrop(*size), finer, 0), finer, 1).reshape(-1, 3)
    if floor is not None:
        img = _shadow(img, meshes, middle, look, scale, far, floor, W, H)
    light = _screen_to_light(img)
    # how much of the sky a pixel sees, from what stands before it round about
    near = depth.reshape(H, W)
    small = np.where(np.isfinite(near), near, -1.0).astype(np.float32)[::finer, ::finer]
    shade = np.zeros_like(small)
    for r in (0.012, 0.045):
        shade += np.clip((_blur(small, max(1, round(r / tall * size[1]))) - small) / (r * 1.6), 0, 1) * 0.5
    shade = np.repeat(np.repeat(1 - 0.62 * shade, finer, 0), finer, 1).reshape(-1)
    suns = [(np.array(d, np.float32) / np.linalg.norm(d), np.array(c, np.float32)) for d, c in (((-0.55, 0.62, 0.9), (2.05, 1.92, 1.8)), ((0.95, 0.15, 0.55), (0.42, 0.4, 0.62)), ((0.7, 0.55, -0.9), (1.1, 0.7, 1.3)))]
    for k, m in enumerate(meshes):
        at = np.flatnonzero(who == k)
        if not len(at):
            continue
        q, level = kept[k]
        c, u, v = m.faces[tri[at]], bu[at][:, None], bv[at][:, None]
        w = 1 - u - v
        mix = lambda a: a[c[:, 0]] * u + a[c[:, 1]] * v + a[c[:, 2]] * w  # noqa: E731
        colour = mix(m.tint)
        if m.picture is not None:
            colour = colour * _sample(m.picture, mix(m.uv), level[tri[at]])[:, :3]
        n = (mix(m.normals) @ look.T.astype(np.float32)).astype(np.float32)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        if m.bumps is not None:
            n = _bumped(m, q, c, mix(m.bump_uv), n, tri[at])
        n = np.where(n[:, 2:3] < -0.02, n * [1, 1, -1], n)  # seen from inside
        sky = 0.36 + 0.24 * n[:, 1:2]
        out = colour * (sky * np.array([0.92, 0.9, 1.05], np.float32)) * shade[at][:, None]
        for d, c_ in suns:
            wrap = np.clip((n @ d + 0.18) / 1.18, 0, 1)[:, None]
            h = d + np.array([0, 0, 1], np.float32)
            shine = np.clip(n @ (h / np.linalg.norm(h)), 0, 1)[:, None] ** 28 * m.gloss
            out += (colour * wrap * 0.5 + shine * wrap) * c_ * (0.35 + 0.65 * shade[at][:, None])
        light[at] = out
    light = light.reshape(H, W, 3)
    light = light.reshape(size[1], finer, size[0], finer, 3).mean((1, 3))
    light = light * (1 + light / 3.2) / (1 + light)  # bright things don't burn out
    return Image.fromarray((_screen(light * 1.42) * 255 + 0.5).astype(np.uint8))


def _blur(a: np.ndarray, r: int) -> np.ndarray:
    for axis in (0, 1):
        p = np.pad(a, [(r + 1, r) if k == axis else (0, 0) for k in (0, 1)], mode="edge").astype(np.float64)
        s = np.cumsum(p, axis)
        n = a.shape[axis]
        a = ((s.take(range(2 * r + 1, 2 * r + 1 + n), axis) - s.take(range(n), axis)) / (2 * r + 1)).astype(np.float32)
    return a


def _screen_to_light(img: np.ndarray) -> np.ndarray:
    """The background so that it comes out as it is after the last step."""
    v = _light(img) / 1.42
    b = 1 - v
    return ((-b + np.sqrt(b * b + 4 * v / 3.2)) / (2 / 3.2)).astype(np.float32)


def _bumped(m: Mesh, q, c, uv, n, tri):
    e1, e2 = q[c[:, 1]] - q[c[:, 0]], q[c[:, 2]] - q[c[:, 0]]
    d1, d2 = m.bump_uv[c[:, 1]] - m.bump_uv[c[:, 0]], m.bump_uv[c[:, 2]] - m.bump_uv[c[:, 0]]
    det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    sign = np.where(det < 0, -1.0, 1.0)[:, None]
    across, down = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * sign, (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * sign
    unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)  # noqa: E731
    across, down = unit(across - n * (across * n).sum(1, keepdims=True)), unit(down - n * (down * n).sum(1, keepdims=True))
    b = _sample(m.bumps, uv, np.zeros(len(uv))) * 2 - 1
    return unit(across * b[:, 0:1] - down * b[:, 1:2] + n * np.maximum(b[:, 2:3], 0.2)).astype(np.float32)


def _shadow(img, meshes, middle, look, scale, far, floor, W, H):
    """A soft shadow under them, on the ground."""
    pts = np.concatenate([m.points for m in meshes])
    low = pts[pts[:, 1] < floor + 0.25]
    if not len(low):
        return img
    c, r = low.mean(0), np.maximum(np.ptp(low, 0)[[0, 2]] * 0.75, 0.12)
    y, x = np.mgrid[0:H:8, 0:W:8].astype(np.float32)
    mid = (np.array([c[0], floor, c[2]]) - middle) @ look.T
    s = far / (far - mid[2])
    d = np.hypot((x - (W / 2 + mid[0] * s * scale)) / (r.max() * scale * 1.25), (y - (H / 2 - mid[1] * s * scale)) / (r.max() * scale * 0.3))
    dark = np.asarray(Image.fromarray(np.clip(1 - d, 0, 1) ** 1.5).resize((W, H), Image.BILINEAR)).reshape(-1, 1)
    return img * (1 - 0.75 * dark)


def softer(strands: list[Mesh], skull: list[Mesh]) -> None:
    """Hair as one body in the light: each strand is a flat band that is turned its own way, so it is lit mostly by where it lies round the head."""
    if not strands or not skull:
        return
    p = np.concatenate([m.points for m in skull])
    mid = (np.quantile(p, 0.02, axis=0) + np.quantile(p, 0.98, axis=0)) / 2
    for m in strands:
        m.gloss = min(m.gloss, 0.03)
        if "brows" in m.part or "lashes" in m.part:
            continue
        out = (m.points - mid) * [1, 0.55, 1]
        out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)
        n = m.normals * np.where((m.normals * out).sum(1, keepdims=True) < 0, -1, 1)
        n = out * 0.7 + n * 0.45
        m.normals = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)).astype(np.float32)
    _scalp([m for m in strands if m.part.startswith("hair")], skull)  # not beards: the skin under them has its own shade already


def _roots(m: Mesh) -> np.ndarray:
    """Where the strands of a piece of hair grow: the end of each that lies higher and nearer to its own beginning in the picture."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    f = m.faces
    a, b = np.concatenate([f[:, 0], f[:, 1]]), np.concatenate([f[:, 1], f[:, 2]])
    _, who = connected_components(coo_matrix((np.ones(len(a), np.int8), (a, b)), (len(m.points), len(m.points))), directed=False)
    used = np.unique(f)
    order = used[np.lexsort((used, who[used]))]  # a strand's points are written from its root to its tip
    first = np.concatenate([[True], np.diff(who[order]) != 0])
    return order[first]


def _scalp(strands: list[Mesh], skull: list[Mesh]) -> None:
    """The skin that hair grows from takes the hair's colour: flat pieces leave gaps that the game's hundred thousand strands don't.
    What it did is kept in extra["scalp"], for the model that is saved."""
    from scipy.spatial import cKDTree
    strands = [m for m in strands if len(m.faces)]
    if not strands:
        return
    at = [_roots(m) for m in strands]
    roots = np.concatenate([m.points[i] for m, i in zip(strands, at)])
    hair = np.concatenate([_strand(m, i) for m, i in zip(strands, at)]).mean(0)  # as dark as it is where it grows
    points = np.concatenate([m.points for m in skull])
    eyes = [m.points for m in skull if "eyes" in m.part]
    eye = np.concatenate(eyes).mean(0) if eyes else np.array([0, points[:, 1].max() - 0.105, 0.09])
    front = 1 if eye[2] >= np.median(points[:, 2]) else -1
    tree = cKDTree(roots)
    for m in skull:
        if "eyes" in m.part:
            continue
        away = tree.query(m.points, k=min(2, len(roots)))[0].reshape(len(m.points), -1).mean(1)
        high, back = m.points[:, 1] - eye[1], (eye[2] - m.points[:, 2]) * front
        # only where a head of hair can be: above the brows, and behind the ears down to the neck. A stray hair on a cheek colours nothing
        at = np.maximum(np.clip((high - 0.03) / 0.015, 0, 1), np.clip((back - 0.105) / 0.02, 0, 1) * np.clip((high + 0.095) / 0.02, 0, 1))
        w = _even(m.faces, np.clip((0.019 - away) / 0.012, 0, 1) * at)[:, None]
        if not (w > 0.5).any():
            continue
        skin = np.maximum(_look(m)[w[:, 0] > 0.5].mean(0), 0.02)
        paint = (1 + (np.clip(hair * 0.8 / skin, 0, 1) - 1) * w).astype(np.float32)
        m.tint = (paint if m.tint is None else m.tint * paint).astype(np.float32)
        m.extra["scalp"] = paint


def _even(faces: np.ndarray, w: np.ndarray, times: int = 6) -> np.ndarray:
    """Values at the points of a mesh, each brought towards its neighbours'."""
    a, b = faces[:, [0, 1, 2]].ravel(), faces[:, [1, 2, 0]].ravel()
    n = np.maximum(np.bincount(a, minlength=len(w)) + np.bincount(b, minlength=len(w)), 1)
    for _ in range(times):
        w = (w + (np.bincount(a, w[b], len(w)) + np.bincount(b, w[a], len(w))) / n) / 2
    return w


def _look(m: Mesh) -> np.ndarray:
    """The colour at each point, without light."""
    c = np.ones((len(m.points), 3), np.float32) if m.tint is None else m.tint
    return c * _sample(m.picture, m.uv, np.full(len(m.uv), min(2, len(m.picture) - 1)))[:, :3] if m.picture and m.uv is not None else c


def _strand(m: Mesh, at: np.ndarray) -> np.ndarray:
    """The colour of hair at these points. Its picture is the same for all of it, and mostly holes."""
    c = np.ones((len(at), 3), np.float32) if m.tint is None else m.tint[at]
    if m.picture:
        p = m.picture[0]
        c = c * ((p[..., :3] * p[..., 3:]).sum((0, 1)) / max(float(p[..., 3].sum()), 1e-6))
    return c


# --- the two pictures ----------------------------------------------------------------------------------------------------

def whole(meshes: list[Mesh], size=(640, 960), finer: int = 2) -> Image.Image:
    """From head to feet."""
    p = np.concatenate([m.points[np.unique(m.faces)] for m in meshes])
    lo, hi = np.quantile(p, 0.0005, axis=0), np.quantile(p, 0.9995, axis=0)
    wide, tall = max(hi[0] - lo[0], hi[2] - lo[2]), hi[1] - lo[1]
    tall = max(tall * 1.12, wide * 1.12 * size[1] / size[0], 0.2)
    return picture(meshes, size, (lo + hi) / 2, tall, 18, 4, finer, float(lo[1]))


def face(meshes: list[Mesh], size=(480, 480), finer: int = 2, on: list[Mesh] | None = None, turn: float = 22) -> Image.Image:
    """The head. on: the meshes that say where it is (the head without its hair)."""
    p = np.concatenate([m.points for m in on or meshes])
    top = np.quantile(p[:, 1], 0.9995)
    if on is None:
        p = p[p[:, 1] > top - 0.3]
    lo, hi = np.quantile(p, 0.002, axis=0), np.quantile(p, 0.998, axis=0)
    mid = (lo + hi) / 2
    mid[1] = top - 0.135
    return picture(meshes, size, mid, 0.42, turn, 3, finer)


def around(meshes: list[Mesh], size=(480, 480), turn: float = 22, finer: int = 2) -> Image.Image:
    """All of it, however large it is: a hairstyle down to its tips."""
    p = np.concatenate([m.points[np.unique(m.faces)] for m in meshes])
    lo, hi = np.quantile(p, 0.001, axis=0), np.quantile(p, 0.999, axis=0)
    return picture(meshes, size, (lo + hi) / 2, max(float((hi - lo).max()) * 1.18, 0.36), turn, 5, finer)
