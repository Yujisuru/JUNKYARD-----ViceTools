"""Which skin a piece covers, so that the game leaves that skin out, as it does under its own clothes.

The game cuts the leads' skin into up to 255 regions a layer (the first byte of vertex slot 26), and each garment lists, for each layer, the
regions it hides: a triangle goes when all its corners are in hidden regions (read by VicePeds and by SixNG, and seen in the game by
VicePeds). Skin that isn't drawn can't poke through the cloth. FFXIV's gear does the same with its body-hiding settings (EQP) and attributes.

A region is only hidden when no point of it could be seen from anywhere, in any of a number of poses: a hole in the body is worse than a
little skin in the cloth.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from . import poses
from .body import Body

LAYERS = ("0xB4D9D470", "0xE0622B84", "0xC31870ED")  # body with arms and hands; legs and feet; head
LOOKED_AT = ("", "relaxed", "bent", "up", "sit", "walk", "lean")
PIXEL = 0.006  # metres
SINK = 0.014  # skin that comes this far out of the cloth when she moves still counts as covered: that is the skin to hide
EDGE = 0.022  # skin this near to skin that shows stays


_pool: list = []


def _team() -> ThreadPoolExecutor:
    if not _pool:
        _pool.append(ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) - 1 or 1)), "cover"))
    return _pool[0]


def _dirs(n: int = 60) -> np.ndarray:
    k = np.arange(n) + 0.5
    phi, th = np.arccos(1 - 2 * k / n), np.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)], 1)


def _points(p: np.ndarray, f: np.ndarray, gap: float = PIXEL * 0.8):
    """(triangle, barycentric) of points all over the cloth, no farther than `gap` apart, for rows of any pose."""
    a, b, c = p[f[:, 0]], p[f[:, 1]], p[f[:, 2]]
    size = np.maximum(np.maximum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1)), np.linalg.norm(a - c, axis=1))
    steps = np.clip(np.ceil(size / gap), 1, 24).astype(int)
    tri, bary = [], []
    for s in np.unique(steps):
        t = np.nonzero(steps == s)[0]
        i, j = np.meshgrid(np.arange(s + 1), np.arange(s + 1), indexing="ij")
        m = i + j <= s
        w = np.stack([i[m], j[m], s - i[m] - j[m]], 1) / s
        tri.append(np.repeat(t, len(w)))
        bary.append(np.tile(w, (len(t), 1)))
    tri, bary = np.concatenate(tri), np.concatenate(bary)
    # small triangles share most of theirs: one point a spot is enough
    spot = np.floor((bary[:, :, None] * p[f[tri]]).sum(1) / (gap * 0.5)).astype(np.int64)
    spot -= spot.min(0)
    top = spot.max(0) + 1
    _, one = np.unique((spot[:, 0] * top[1] + spot[:, 1]) * top[2] + spot[:, 2], return_index=True)
    return tri[one], bary[one]


def _about(points: np.ndarray, some: np.ndarray, size: float = 0.05, reach: int = 8) -> np.ndarray:
    """(n,) True for the points within some 40 cm of any of `some`: what is farther off isn't needed to cover those."""
    lo = some.min(0) - (reach + 1) * size
    shape = np.ceil((some.max(0) + (reach + 1) * size - lo) / size).astype(int) + 1
    grid = np.zeros(shape, bool)
    grid[tuple(((some - lo) / size).astype(int).T)] = True
    grid = ndimage.maximum_filter(grid, 2 * reach + 1)
    c = np.floor((points - lo) / size).astype(int)
    ok = ((c >= 0) & (c < shape)).all(1)
    ok[ok] = grid[tuple(c[ok].T)]
    return ok


def covered(body: Body, piece, looks=LOOKED_AT) -> np.ndarray:
    """(n,) True for each point of the skin that the piece hides from every side in every pose. Points in regions that can't go anyway are
    left out as soon as that is known, unless they lie by one that still can."""
    from .part import vertex_normals
    skin = body.positions
    faces = piece.faces if piece.solid is None else piece.faces[piece.solid]  # lace and nets hide nothing
    if not len(faces):
        return np.zeros(len(skin), bool)
    tri, bary = _points(piece.positions, faces)
    corner = faces[tri]
    btri, bbary = _points(skin, body.faces, PIXEL)
    bcorner = body.faces[btri]
    bary, bbary = bary.astype(np.float32)[:, :, None], bbary.astype(np.float32)[:, :, None]
    away = cKDTree((bary * piece.positions[corner]).sum(1)).query(skin, distance_upper_bound=0.16)[0]
    left = np.isfinite(away)  # the rest has no cloth anywhere about
    region = np.arange(len(skin)) if body.region is None else body.region
    whole = np.bincount(region)

    def still(left):
        """The points that are worth looking at."""
        go = (np.bincount(region[left], minlength=len(whole)) == whole)[region] & left
        if go.any() and body.region is not None:
            go = left & (cKDTree(skin[go]).query(skin, distance_upper_bound=EDGE * 1.2)[0] < np.inf)
        return go

    ways, before = _dirs().astype(np.float32), []
    team = _team()
    for pose in looks:
        if pose and (pose not in poses.POSES or body.bone_index is None):
            continue
        look = still(left)
        if not look.any():
            return look
        q = poses.of_body(body, pose)
        now = np.concatenate([q[look], poses.of_piece(piece, body, pose)])
        if any(len(b) == len(now) and np.abs(b - now).max() < 1e-4 for b in before):
            continue  # nothing of it moves in this one
        before.append(now)
        n = vertex_normals(q, body.faces).astype(np.float32)
        cloth = (bary * poses.of_piece(piece, body, pose).astype(np.float32)[corner]).sum(1)
        q = q.astype(np.float32)
        flesh = (bbary * q[bcorner]).sum(1)
        cloth, flesh = cloth[_about(cloth, q[look])], flesh[_about(flesh, q[look])]

        def seen_from(w):
            """The points that show, looked at from there."""
            at = np.nonzero(left & look)[0]
            at = at[n[at] @ w > 0.12]  # what faces that way
            if not len(at):
                return at
            u = np.cross(w, [0.0, 1.0, 0.0] if abs(w[1]) < 0.9 else [1.0, 0.0, 0.0])
            u /= np.linalg.norm(u)
            v = np.cross(w, u)
            flat = np.stack([u, v], 1).astype(np.float32)
            sunk = q[at] - n[at] * SINK
            x = sunk @ flat
            lo = x.min(0) - 3 * PIXEL
            wide, high = np.ceil((x.max(0) + 3 * PIXEL - lo) / PIXEL).astype(int) + 1
            k = np.floor((x - lo) / PIXEL).astype(int)
            over = []
            for pts in (cloth, flesh):
                c = np.floor((pts @ flat - lo) / PIXEL).astype(np.int32)
                m = np.nonzero((c[:, 0] >= 0) & (c[:, 1] >= 0) & (c[:, 0] < wide) & (c[:, 1] < high))[0]
                depth = np.full(wide * high, -np.inf, np.float32)
                np.maximum.at(depth, c[m, 0] * int(high) + c[m, 1], pts[m] @ w)
                over.append(depth.reshape(wide, high))
            # no pinholes in the cloth; what that adds at an edge, EDGE takes back
            shown = ndimage.maximum_filter(over[0], 3)[k[:, 0], k[:, 1]] < sunk @ w
            # nor is it seen through another part of the body: where that part is covered itself, so is what lies behind it
            shown &= over[1][k[:, 0], k[:, 1]] < q[at] @ w + 0.025
            return at[shown]

        for some in (ways[::4], np.delete(ways, slice(None, None, 4), 0)):  # most of what shows is seen in the first few
            look = still(left)
            if not look.any():
                return look
            for at in team.map(seen_from, some):
                left[at] = False
    seen = ~left
    left &= still(left)
    if left.any() and seen.any():
        left &= cKDTree(skin[seen]).query(skin)[0] > np.maximum(EDGE, 1.8 * away)  # one looks farther in where the cloth stands off
    return left


def hidden(body: Body, cover: np.ndarray) -> dict[str, set[int]]:
    """Layer -> the regions (as the bit's number in a garment's list) whose every point is covered. Of the body and the legs only: those parts
    are shared, but each head has regions of its own, and a garment can be worn by others."""
    out: dict[str, set[int]] = {}
    if body.region is None:
        return out
    total = np.bincount(body.region, minlength=len(LAYERS) * 256)
    under = np.bincount(body.region[cover], minlength=len(LAYERS) * 256)
    for i, layer in enumerate(LAYERS[:2]):
        rows = np.nonzero((total > 0) & (total == under))[0]
        out[layer] = {int(r) % 256 - 1 for r in rows if r // 256 == i and r % 256}
    return out


def gone(body: Body, hides: list[dict[str, set[int]]]) -> np.ndarray:
    """(m,) the skin's triangles that the game leaves out while those lists are worn."""
    off = np.zeros(len(LAYERS) * 256, bool)
    for h in hides:
        for i, layer in enumerate(LAYERS):
            for bit in h.get(layer, ()):
                off[i * 256 + bit + 1] = True
    if body.region is None or not off.any():
        return np.zeros(len(body.faces), bool)
    return off[body.region][body.faces].all(1)


# --- a list as the game's file writes it -----------------------------------------------------------------------------

ORDERS = ("low", "high", "low, bits turned", "high, bits turned")


def bits_of(text: str, order: str) -> np.ndarray:
    raw = np.frombuffer(bytes.fromhex(text), np.uint8)
    raw = raw[::-1] if order.startswith("high") else raw
    return np.unpackbits(raw, bitorder="big" if order.endswith("turned") else "little").astype(bool)


def text_of(bits: set[int], order: str) -> str:
    b = np.zeros(256, np.uint8)
    b[[i for i in bits if 0 <= i < 256]] = 1
    raw = np.packbits(b, bitorder="big" if order.endswith("turned") else "little")
    return (raw[::-1] if order.startswith("high") else raw).tobytes().hex()


def by_hand(text: str) -> dict[str, set[int]]:
    """A choice made in ViceTools ("64 hex digits:64 hex digits", the body's and the legs' regions) as `hidden` gives it."""
    return {layer: {int(i) for i in np.nonzero(bits_of(t, "low"))[0]} for layer, t in zip(LAYERS, text.split(":"))}


def order_of(lists: list[tuple[str, str]], body: Body) -> tuple[str | None, dict]:
    """How the file writes its lists: told by the game's own garments. Read the right way, what a garment hides lies together on the body and
    names no region that isn't there; read wrongly, it is scattered. None when they don't tell: then nothing is hidden."""
    score = dict.fromkeys(ORDERS, 0.0)
    count = 0
    if body.region is None:
        return None, score
    e = np.concatenate([body.faces[:, [0, 1]], body.faces[:, [1, 2]], body.faces[:, [2, 0]]])
    pair = np.unique(np.sort(body.region[e], axis=1), axis=0)
    pair = pair[(pair[:, 0] != pair[:, 1]) & (pair[:, 0] // 256 == pair[:, 1] // 256) & (pair % 256 > 0).all(1)]
    for i, layer in enumerate(LAYERS[:2]):
        here = np.unique(body.region[body.region // 256 == i]) % 256
        here = here[here > 0] - 1
        q = pair[pair[:, 0] // 256 == i] % 256 - 1
        if len(here) < 12 or len(q) < 20:
            continue
        real = np.zeros(256, bool)
        real[here] = True
        for text in dict.fromkeys(t for k, t in lists if k == layer):
            some = np.unpackbits(np.frombuffer(bytes.fromhex(text), np.uint8)).sum()
            if not 6 <= some <= 250:
                continue
            count += 1
            for o in ORDERS:
                b = bits_of(text, o)
                share = b[here].mean()
                if not 0.03 < share < 0.97:
                    continue
                chance = 2 * share * (1 - share)
                score[o] += 1 - (b[q[:, 0]] != b[q[:, 1]]).mean() / chance - 0.5 * (b & ~real).sum() / max(b.sum(), 1)
            if count >= 600:
                break
    if count < 5:
        return None, {"lists": count}
    score = {o: round(s / count, 3) for o, s in score.items()}
    best, second = sorted(score.values(), reverse=True)[:2]
    return (max(score, key=score.get) if best > 0.25 and best - second > 0.1 else None), {"lists": count, **score}
