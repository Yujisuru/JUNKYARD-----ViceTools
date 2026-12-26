"""All the pieces' textures in one picture, because the game's files have one spare 2048 x 2048 pair (colour and
surface) that no garment uses (kits.py). Each texture gets a rectangle sized by how much cloth it covers, holding only
the part of the texture the piece uses, repeats included; the texture coordinates move to match."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from . import dress

SIZE = 2048
MOST = 1 << 26  # pixels of a repeating texture that are laid out side by side; more repeats are looked up one by one
PAD = 6  # pixels round each rectangle that repeat its edge, so smaller sizes of the picture don't mix neighbours
SMALLEST = 16


@dataclass
class Part:
    """One texture of one piece, as it is used."""
    colour: np.ndarray  # RGBA
    normal: np.ndarray | None  # RGB, green up
    normal_scale: float
    uvs: np.ndarray  # (n, 2) of the vertices that use it, top-down
    faces: np.ndarray  # (m, 3) into uvs
    area: float  # m² of cloth it covers
    see_through: bool = False
    # worked out here
    low: np.ndarray | None = None
    high: np.ndarray | None = None
    moved: np.ndarray | None = None  # uvs with each island shifted by whole textures


def _islands(n: int, faces: np.ndarray) -> np.ndarray:
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]]])
    g = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    return connected_components(g, directed=False)[1]


def _measure(p: Part) -> None:
    """Shift every island by whole textures into 0..1 where it fits, and find the rectangle in use."""
    uv = np.nan_to_num(np.asarray(p.uvs, np.float64), nan=0.0, posinf=0.0, neginf=0.0)
    lab = _islands(len(uv), p.faces)
    k = lab.max() + 1 if len(lab) else 0
    lo = np.full((k, 2), np.inf)
    hi = np.full((k, 2), -np.inf)
    np.minimum.at(lo, lab, uv)
    np.maximum.at(hi, lab, uv)
    shift = np.where(np.isfinite(lo), np.floor(lo + 1e-6), 0)
    p.moved = uv - shift[lab]
    if k > 1:  # a few stray faces with coordinates all over the place would take the room of all the others: bring them back to size
        reach = np.where(np.isfinite(lo), hi - lo, 0).max(1)
        of = np.sort(reach[lab[p.faces[:, 0]]])
        most = max(float(of[int(0.9 * (len(of) - 1))]), 1.0)
        stray = reach > max(16.0, 8 * most)
        if stray.any():
            start, by = np.where(np.isfinite(lo), lo - shift, 0), np.where(stray, most / np.maximum(reach, 1e-9), 1.0)
            p.moved = start[lab] + (p.moved - start[lab]) * by[lab][:, None]
    used = np.unique(p.faces)
    p.low, p.high = p.moved[used].min(0), p.moved[used].max(0)
    # a texel round it, so the edge samples have neighbours
    texel = 1.0 / np.array([p.colour.shape[1], p.colour.shape[0]])
    p.low, p.high = p.low - texel, p.high + texel


def _uv_area(p: Part) -> float:
    a, b, c = (p.moved[p.faces[:, k]] for k in range(3))
    u, v = b - a, c - a
    return float(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() / 2)


def _shelves(sizes: list[tuple[int, int]], side: int) -> list[tuple[int, int]] | None:
    """Corner of each rectangle, placed on shelves from the tallest down, or None when they don't fit."""
    out: list = [None] * len(sizes)
    x = y = shelf = 0
    for i in sorted(range(len(sizes)), key=lambda i: (-sizes[i][1], -sizes[i][0])):
        w, h = sizes[i]
        if w > side:
            return None
        if x + w > side:
            x, y, shelf = 0, y + shelf, 0
        if y + h > side:
            return None
        out[i] = (x, y)
        x, shelf = x + w, max(shelf, h)
    return out


def _sizes(parts: list[Part], density: float, side: int) -> list[tuple[int, int]]:
    """Pixels of each rectangle (padding included) for `density` pixels a metre of cloth, never more than its texture
    has, and never more than a quarter of what a flat colour needs."""
    out = []
    for p in parts:
        span = p.high - p.low
        bump = p.normal.shape if p.normal is not None else (1, 1)
        src = np.array([max(p.colour.shape[1], bump[1]), max(p.colour.shape[0], bump[0])]) * span  # the texture's own pixels in it
        covered = max(_uv_area(p) / max(float(span.prod()), 1e-12), 0.02)
        want = np.sqrt(density ** 2 * p.area / covered / max(float(src.prod()), 1e-9))  # scale on the texture's pixels
        px = np.maximum(np.minimum(src * min(want, 1.0), side - 2 * PAD), 1)
        flat = p.colour.shape[0] <= 8 and p.colour.shape[1] <= 8 and bump[0] <= 8 and bump[1] <= 8
        px = np.array([SMALLEST, SMALLEST]) if flat else np.maximum(px, SMALLEST)
        out.append((int(np.ceil(px[0])) + 2 * PAD, int(np.ceil(px[1])) + 2 * PAD))
    return out


def fill_holes(rgba: np.ndarray) -> np.ndarray:
    """RGB without see-through pixels: they take the colour of the solid ones around them (their mean where none are
    near), so a cut-out's edge doesn't show a white or black rim."""
    a = rgba[..., 3]
    if a.min() >= 250:
        return rgba[..., :3]
    solid = a > 127
    if not solid.any():
        return rgba[..., :3]
    im = Image.fromarray(np.where(solid[..., None], rgba[..., :3], 0).astype(np.uint8))
    w = Image.fromarray((solid * 255).astype(np.uint8))
    out = rgba[..., :3].astype(np.float32)
    out[~solid] = rgba[..., :3][solid].mean(0)
    done = solid.copy()
    for k in (2, 4, 8, 16, 32):  # colours spread outward, a coarser copy at a time
        size = (max(im.width // k, 1), max(im.height // k, 1))
        c = np.asarray(im.resize(size, Image.BOX).resize(im.size, Image.BILINEAR), np.float32)
        ww = np.asarray(w.resize(size, Image.BOX).resize(im.size, Image.BILINEAR), np.float32) / 255
        now = ~done & (ww > 0.02)
        out[now] = c[now] / ww[now][:, None]
        done |= now
    return out.clip(0, 255).astype(np.uint8)


def _crop(img: np.ndarray, low, high, w: int, h: int) -> np.ndarray:
    """The rectangle low..high of a repeating texture, resampled to w x h."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = low[0] * W, low[1] * H, high[0] * W, high[1] * H
    ix0, iy0, ix1, iy1 = (int(np.floor(x0)) - 1, int(np.floor(y0)) - 1, int(np.ceil(x1)) + 1, int(np.ceil(y1)) + 1)
    if (ix1 - ix0) * (iy1 - iy0) > MOST:  # a small pattern repeated hundreds of times
        return dress._spread(img, np.array([[1.0, 0, 0], [0, 1.0, 0]]), np.asarray(low, np.float64), np.asarray(high, np.float64), w, h)
    tile = img[np.arange(iy0, iy1) % H][:, np.arange(ix0, ix1) % W]
    box = (x0 - ix0, y0 - iy0, x1 - ix0, y1 - iy0)
    return np.asarray(Image.fromarray(tile).resize((w, h), Image.LANCZOS if w * h < tile.size / 3 else Image.BICUBIC,
                                                   box=box))


def _pad(img: np.ndarray, n: int) -> np.ndarray:
    return np.pad(img, ((n, n), (n, n), (0, 0)), mode="edge")


def build(parts: list[Part], side: int = SIZE) -> tuple[np.ndarray, np.ndarray, list[np.ndarray], dict]:
    """(colour RGB, surface RGB, the new texture coordinates of each part, facts)."""
    for p in parts:
        _measure(p)
    low, high, best = 1.0, 60000.0, None
    for _ in range(26):  # the most pixels a metre that fit
        mid = (low * high) ** 0.5
        sizes = _sizes(parts, mid, side)
        at = _shelves(sizes, side)
        if at is None:
            high = mid
        else:
            low, best = mid, (mid, sizes, at)
    if best is None:
        raise ValueError("too many textures for one picture")
    density, sizes, at = best
    colour = np.full((side, side, 3), 128, np.uint8)
    normal = np.full((side, side, 3), (128, 128, 255), np.uint8)
    out = []
    for p, (w, h), (x, y) in zip(parts, sizes, at):
        iw, ih = w - 2 * PAD, h - 2 * PAD
        rgb = fill_holes(p.colour) if p.see_through else p.colour[..., :3]
        colour[y:y + h, x:x + w] = _pad(_crop(rgb, p.low, p.high, iw, ih), PAD)
        if p.normal is not None:
            n = _crop(p.normal, p.low, p.high, iw, ih).astype(np.float32) / 127.5 - 1
            n[..., :2] *= p.normal_scale
            n[..., 1] *= -1  # Unity's green points up, the game's down
            n[..., 2] = np.maximum(n[..., 2], 0.05)
            n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)
            normal[y:y + h, x:x + w] = _pad(np.rint((n + 1) * 127.5).clip(0, 255).astype(np.uint8), PAD)
        uv = (p.moved - p.low) / (p.high - p.low) * [iw, ih] + [x + PAD, y + PAD]
        out.append((uv / side).astype(np.float64))
    fill = sum(w * h for w, h in sizes) / side ** 2
    return colour, normal, out, {"pixels_per_metre": round(density, 1), "filled": round(fill, 3),
                                 "rectangles": [[x, y, w, h] for (x, y), (w, h) in zip(at, sizes)]}


def alpha_at(img: np.ndarray, uv: np.ndarray) -> np.ndarray:
    H, W = img.shape[:2]
    x = np.floor((uv[:, 0] % 1.0) * W).astype(int) % W
    y = np.floor((uv[:, 1] % 1.0) * H).astype(int) % H
    return img[y, x, 3]
