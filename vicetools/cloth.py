"""Pictures for clothes: fabrics drawn at their real size, seams, relief from a picture, and colours spread past a panel's edge."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy import ndimage

from junkyard import outfits

from . import mesh as M

FABRICS = [  # id, name, first colour, second colour, does it use the second
    ("plain", "Plain", "#d8d4cc", "#000000", False), ("jersey", "Jersey", "#e6e2da", "#000000", False), ("rib", "Ribbed", "#7d8a6a", "#000000", False), ("denim", "Denim", "#3b5a86", "#c9d6e6", True),
    ("canvas", "Canvas", "#b59a6d", "#000000", False), ("knit", "Knitted", "#a8443f", "#000000", False), ("leather", "Leather", "#2b2422", "#000000", False), ("satin", "Satin", "#8c2f56", "#000000", False),
    ("stripes", "Stripes", "#f3efe6", "#27406e", True), ("pinstripe", "Pinstripe", "#262b36", "#aeb6c6", True), ("plaid", "Plaid", "#9c2b2b", "#1c1c22", True), ("checks", "Checks", "#f1eee7", "#1d1d22", True),
    ("dots", "Dots", "#20242f", "#f4ecdf", True), ("camo", "Camouflage", "#6b6b45", "#2f3423", True), ("leopard", "Leopard", "#c8965a", "#2a1a10", True), ("tiedye", "Tie-dye", "#f26ca7", "#3fb7d6", True),
    ("palms", "Palm leaves", "#f7d6c4", "#1f7a63", True)]
# no nets and no lace: a garment of the game has no holes smaller than its triangles, so they would come out as plain cloth


def rgb(c: str) -> np.ndarray:
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


def _noise(size: int, px: float, seed: int, soft: float = 1.0) -> np.ndarray:
    """Soft noise, -1..1, with spots about `px` pixels wide; it repeats at the picture's edges."""
    n = max(int(round(size / max(px, 1))), 2)
    a = np.random.default_rng(seed).normal(size=(n, n)).astype(np.float32)
    a = np.pad(a, 2, mode="wrap")
    big = np.asarray(Image.fromarray(a).resize((int(size * (n + 4) / n),) * 2, Image.BICUBIC))
    o = int(size * 2 / n)
    a = big[o:o + size, o:o + size]
    return a * soft / max(float(a.std()) * 2, 1e-6)


def fabric(kind: str, size: int, wide: float, a: str, b: str, scale: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """(RGBA picture, height -1..1) of a fabric over a picture that is `wide` metres across. scale: how large its pattern is."""
    ca, cb = rgb(a), rgb(b)
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) * (wide / size)  # metres
    px = size / wide
    fine = _noise(size, 2.2, 1) * 0.5 + _noise(size, 9, 2) * 0.35
    tau = 2 * np.pi
    mix = np.zeros((size, size), np.float32)  # how much of the second colour
    light = fine * 0.035
    h = fine * 0.25
    s = max(scale, 0.15)
    wave = lambda v, step: np.sin(v * tau / max(step, 2.6 / px))  # noqa: E731  never finer than the picture can show
    if kind == "jersey":
        h = 0.6 * wave(x + 0.0004 * wave(y, 0.0022 * s), 0.0017 * s) + 0.2 * fine
        light += 0.03 * h
    elif kind == "rib":
        r = wave(x, 0.0065 * s)
        h = np.clip(r * 1.4, -1, 1)
        light += 0.075 * h
    elif kind == "denim":
        t = wave(x + y * 0.9, 0.0024 * s)
        worn = np.clip(_noise(size, 0.10 * px, 5) * 0.35 + _noise(size, 0.02 * px, 6) * 0.2, -0.6, 0.6)
        mix = np.clip(0.13 + 0.10 * t + 0.14 * worn + 0.10 * _noise(size, 2.4, 7), 0, 0.6)
        h = 0.7 * t + 0.3 * fine
    elif kind == "canvas":
        h = wave(x, 0.0026 * s) * wave(y, 0.0026 * s)
        light += 0.05 * h
    elif kind == "knit":
        c = 0.0085 * s
        v = np.abs(((x / c) % 1) - 0.5) * 2
        h = np.cos(((y / (c * 0.72)) + v * 0.85) * tau) * 0.6 + (0.5 - np.abs(v - 0.5)) * 1.2 - 0.3
        light += 0.10 * np.clip(h, -1, 1)
    elif kind == "leather":
        rng = np.random.default_rng(3)
        n = max(int(wide / (0.0042 * s)), 8)
        gx, gy = np.meshgrid(np.arange(n), np.arange(n))
        pts = (np.stack([gx, gy], 2).reshape(-1, 2) + rng.uniform(0, 1, (n * n, 2))) * (size / n)
        seeds = np.ones((size, size), bool)
        q = pts.astype(int) % size
        seeds[q[:, 1], q[:, 0]] = False
        d = ndimage.distance_transform_edt(seeds).astype(np.float32) / (size / n)
        h = np.clip(1 - d * 1.9, -1, 1) * 0.8 + fine * 0.15
        light += 0.05 * h + 0.05 * _noise(size, 0.05 * px, 8)
    elif kind == "satin":
        light = _noise(size, 0.12 * px, 9) * 0.05 + 0.02 * wave(x, 0.0012)
        h = light * 0.5
    elif kind == "stripes":
        mix = np.clip(np.sin(y * tau / (0.05 * s)) * 0.05 * s * px / 3 + 0.5, 0, 1)
        h = 0.3 * wave(x, 0.0018) + 0.2 * fine
    elif kind == "pinstripe":
        d = np.abs(((x / (0.022 * s)) + 0.5) % 1 - 0.5) * 0.022 * s
        mix = np.clip(1.2 - d * px / 1.1, 0, 1) * 0.75
    elif kind == "plaid":
        def bands(v):
            u = (v / (0.085 * s)) % 1
            return np.where(u < 0.36, 1.0, 0) + np.where((u > 0.62) & (u < 0.68), 0.9, 0) + np.where((u > 0.80) & (u < 0.83), 0.6, 0)
        twill = 0.5 + 0.5 * np.sign(wave(x + y, 0.003))
        mix = np.clip(0.5 * bands(x) * (0.75 + 0.5 * twill) + 0.5 * bands(y) * (1.25 - 0.5 * twill), 0, 1) * 0.92
        h = 0.4 * wave(x + y, 0.003)
    elif kind == "checks":
        mix = ((np.floor(x / (0.03 * s)) + np.floor(y / (0.03 * s))) % 2).astype(np.float32)
    elif kind == "dots":
        c = 0.034 * s
        row = np.floor(y / (c * 0.5))
        dx = ((x / c + 0.5 * (row % 2)) % 1 - 0.5) * c
        dy = ((y / (c * 0.5)) % 1 - 0.5) * c * 0.5
        mix = np.clip((c * 0.17 - np.hypot(dx, dy)) * px + 0.5, 0, 1)
    elif kind == "camo":
        n1, n2, n3 = (_noise(size, k * s * px, 20 + i) for i, k in enumerate((0.055, 0.045, 0.035)))
        mix = np.where(n1 > 0.22, 0.95, np.where(n2 > 0.30, 0.45, 0)).astype(np.float32)
        light += np.where(n3 > 0.38, 0.16, 0)
    elif kind == "leopard":
        rng = np.random.default_rng(12)
        c = 0.026 * s
        n = max(int(wide / c), 4)
        big = Image.new("L", (size, size), 0)
        mid = Image.new("L", (size, size), 0)
        d1, d2 = ImageDraw.Draw(big), ImageDraw.Draw(mid)
        k = size / n
        for i in range(n):
            for j in range(n):
                cx, cy = (i + 0.5 * (j % 2) + rng.uniform(-0.22, 0.22)) * k, (j + rng.uniform(-0.22, 0.22)) * k
                r = k * rng.uniform(0.24, 0.36)
                d2.ellipse([cx - r * 0.8, cy - r * 0.7, cx + r * 0.8, cy + r * 0.7], fill=255)
                at = rng.uniform(0, 360)
                for g in range(3):
                    d1.arc([cx - r, cy - r * 0.9, cx + r, cy + r * 0.9], at + g * 120, at + g * 120 + rng.uniform(60, 95), fill=255, width=max(int(k * 0.15), 1))
        soft = lambda im: np.asarray(im, np.float32) / 255  # noqa: E731
        mix = np.clip(np.maximum(soft(big), soft(mid) * 0.38), 0, 1)
    elif kind == "tiedye":
        cx, cy = wide * 0.38, wide * 0.30
        r, t = np.hypot(x - cx, y - cy), np.arctan2(y - cy, x - cx)
        v = np.sin(t * 5 + r * 46 / s + _noise(size, 0.03 * px, 31) * 0.7)
        mix = np.clip(v * 0.9 + 0.5, 0, 1)
        light += np.clip(_noise(size, 0.02 * px, 32), -1, 1) * 0.05 + (np.abs(v) < 0.18) * 0.12
    elif kind == "palms":
        rng = np.random.default_rng(4)
        im = Image.new("L", (size, size), 0)
        dr = ImageDraw.Draw(im)
        c = 0.17 * s
        n = max(int(np.ceil(wide / c)), 2)
        for i in range(-1, n + 1):
            for j in range(-1, n + 1):
                ox, oy = (i + 0.5 * (j % 2) + rng.uniform(-0.12, 0.12)) * c * px, (j + rng.uniform(-0.12, 0.12)) * c * px
                turn, shade = rng.uniform(0, tau), int(rng.integers(110, 256))
                for leaf in np.linspace(-1.15, 1.15, 9):
                    a0, size_l = turn + leaf, c * px * rng.uniform(0.42, 0.55) * (1 - 0.25 * abs(leaf))
                    tip = (ox + np.cos(a0) * size_l, oy + np.sin(a0) * size_l)
                    w = size_l * 0.085
                    half = (ox + np.cos(a0) * size_l * 0.45, oy + np.sin(a0) * size_l * 0.45)
                    nx, ny = -np.sin(a0) * w, np.cos(a0) * w
                    dr.polygon([(ox, oy), (half[0] + nx, half[1] + ny), tip, (half[0] - nx, half[1] - ny)], fill=shade)
        mix = np.asarray(im, np.float32) / 255
    out = ca * (1 - mix[..., None]) + cb * mix[..., None]
    out = out * (1 + light[..., None]) + np.maximum(light, 0)[..., None] * 30
    return np.dstack([np.clip(out, 0, 255).astype(np.uint8), np.full((size, size), 255, np.uint8)]), np.clip(h, -1, 1)


def woven(m: M.Mesh, f: dict, wide: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(the picture, its height) of a part made of this fabric."""
    wide = wide or scale_of(m)
    pic, high = fabric(f["kind"], f["side"], wide, f["a"], f["b"], f["scale"])
    return (seams(pic, m, wide) if f["seams"] else pic), high


def relief(height: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """A normal map (green up) of a height -1..1."""
    k = strength * 0.9
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * k
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(dx)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return np.rint((n + 1) * 127.5).astype(np.uint8)


def relief_of(rgba: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """A relief guessed from a picture: light is high, dark is low, as folds and seams are painted."""
    g = rgba[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    g = ndimage.gaussian_filter(g, 0.8, mode="nearest")
    return relief((g - ndimage.gaussian_filter(g, max(g.shape) / 60, mode="nearest")) * 6, strength)


def _shape(m: M.Mesh, size: int) -> Image.Image:
    im = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(im)
    for a, b, c in (m.uv[m.f] * size).tolist():
        d.polygon([tuple(a), tuple(b), tuple(c)], fill=255)
    return im


def seams(rgba: np.ndarray, m: M.Mesh, wide: float, colour: str | None = None, at: float = 0.011) -> np.ndarray:
    """Two rows of stitches along the open edges, and the seams between panels a little darker."""
    size = rgba.shape[0]
    px = size / wide
    # the turned-in edge has no place of its own on the picture: leave it out
    u, v = m.uv[m.f[:, 1]] - m.uv[m.f[:, 0]], m.uv[m.f[:, 2]] - m.uv[m.f[:, 0]]
    flat = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) > 1e-10
    if not flat.any():  # a model that came without a layout has no edges to stitch
        return rgba
    m = M.pick(m, flat)
    k = 2 if size <= 1024 else 1
    im = Image.fromarray(rgba[..., :3]).resize((size * k, size * k), Image.BICUBIC) if k > 1 else Image.fromarray(rgba[..., :3])
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    lum = float(np.median(rgba[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114])))
    thread = tuple(int(v) for v in rgb(colour)) if colour else (235, 228, 214) if lum < 110 else (70, 66, 62)
    inv, _ = M.weld(m.p)
    whole = np.arange(len(m.p))
    o = M.borders(m.f, inv)[:, :2]
    group = connected_components(coo_matrix((np.ones(len(o)), (inv[o[:, 0]], inv[o[:, 1]])), (inv.max() + 1,) * 2), False)[1][inv[o[:, 0]]] if len(o) else np.zeros(0, int)
    around = np.bincount(group, np.linalg.norm(m.p[o[:, 0]] - m.p[o[:, 1]], axis=1)) if len(o) else np.zeros(1)
    open3 = {tuple(sorted((inv[a], inv[b]))) for (a, b), g in zip(o.tolist(), group.tolist()) if around[g] > 0.12}  # nobody hems a pinhole
    e = M.borders(m.f, whole)
    q = m.uv * size * k
    way = q[e[:, 1]] - q[e[:, 0]]
    long = np.linalg.norm(way, axis=1)
    mid = q[m.f[e[:, 2]]].mean(1)
    unit = way / np.maximum(long, 1e-6)[:, None]
    into = np.stack([-unit[:, 1], unit[:, 0]], 1)
    into *= np.sign(((mid - q[e[:, 0]]) * into).sum(1))[:, None]
    # walk each edge line so that the stitches go on from one bit to the next
    nxt = {a: i for i, (a, _, _) in enumerate(e.tolist())}
    step, seen = 0.0034 * px * k, np.zeros(len(e), bool)
    heads = [i for i in range(len(e)) if e[i, 0] not in set(e[:, 1].tolist())] + list(range(len(e)))
    for i0 in heads:
        i, far = i0, 0.0
        while i is not None and not seen[i]:
            seen[i] = True
            a, b = q[e[i, 0]], q[e[i, 1]]
            is_open = tuple(sorted((inv[e[i, 0]], inv[e[i, 1]]))) in open3
            if not is_open:
                d.line([tuple(a), tuple(b)], fill=(0, 0, 0, 70), width=max(int(0.0016 * px * k), 1))
            else:
                n = max(int(long[i] / (step * 0.25)), 1)
                for j in range(n):
                    s0, s1 = far + long[i] * j / n, far + long[i] * (j + 1) / n
                    if (s0 / step) % 1 < 0.62:
                        for off in (at, at + 0.004):
                            p0, p1 = a + unit[i] * (s0 - far) + into[i] * off * px * k, a + unit[i] * (s1 - far) + into[i] * off * px * k
                            d.line([tuple(p0), tuple(p1)], fill=(*thread, 215), width=max(int(round(0.0010 * px * k)), 1))
                far += long[i]
            i = nxt.get(int(e[i, 1]))
    im = Image.alpha_composite(im.convert("RGBA"), over).convert("RGB")
    if k > 1:
        im = im.resize((size, size), Image.LANCZOS)
    return np.dstack([np.asarray(im), rgba[..., 3]])


def past_the_edges(rgba: np.ndarray, m: M.Mesh, px: int = 10) -> np.ndarray:
    """Colour painted on a panel goes on a little outside it, so that no other colour shows along its seams."""
    size = rgba.shape[0]
    if rgba.shape[1] != size:
        return rgba
    on = np.asarray(_shape(m, size)) > 0
    d, (iy, ix) = ndimage.distance_transform_edt(~on, return_indices=True)
    near = (d > 0) & (d <= px)
    out = rgba.copy()
    out[near] = rgba[iy[near], ix[near]]
    return out


def shown(rgba: np.ndarray, look: dict) -> np.ndarray:
    """A part's picture with its dye and brightness."""
    return outfits.dyed(rgba, look.get("dye") or None, look.get("amount", 1.0), look.get("light", 0.0))


def png(rgba: np.ndarray, level: int = 2) -> bytes:
    b = io.BytesIO()
    im = Image.fromarray(rgba)
    if rgba.shape[2] == 4 and rgba[..., 3].min() == 255:
        im = im.convert("RGB")
    im.save(b, "PNG", compress_level=level)
    return b.getvalue()


def scale_of(m: M.Mesh) -> float:
    """How many metres of cloth the picture is wide, on the whole."""
    f = m.f
    a = np.linalg.norm(np.cross(m.p[f[:, 1]] - m.p[f[:, 0]], m.p[f[:, 2]] - m.p[f[:, 0]]), axis=1).sum()
    u, v = m.uv[f[:, 1]] - m.uv[f[:, 0]], m.uv[f[:, 2]] - m.uv[f[:, 0]]
    b = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum()
    return float(np.clip(np.sqrt(a / max(b, 1e-9)), 0.05, 20))
