"""Cut a mesh along the edge that its picture's transparency draws.

The Sims 4 paints clothes on meshes that hold bare skin too: a tank top's mesh has the whole torso and both arms, and the
picture is see-through where the skin shows. GTA VI's garments are solid, so the skin has to go. Triangles on the edge are
split until they are small, then clipped where the picture crosses from cloth to nothing, so a neckline stays a smooth line.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter
from scipy import sparse
from scipy.sparse.csgraph import connected_components

STEP = 0.007  # metres: how small a triangle on the edge gets
MOST = 120000  # triangles, where the picture is lace or a net
GRID = np.array([(i, j, 8 - i - j) for i in range(9) for j in range(9 - i)], np.float64) / 8


def _sample(img: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Between the pixels, repeating at the picture's edges."""
    h, w = img.shape
    x, y = (uv[..., 0] % 1.0) * w - 0.5, (uv[..., 1] % 1.0) * h - 0.5
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0
    at = lambda i, j: img[j % h, i % w].astype(np.float32)  # noqa: E731
    return (at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy) + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy


def _areas(p, f):
    return np.linalg.norm(np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]), axis=1) / 2


def _split(faces: np.ndarray, mark: np.ndarray, mids: np.ndarray) -> np.ndarray:
    """faces with some edges halved. mark, mids: (m, 3) for the edges 01, 12, 20. Neighbours split a shared edge at the
    same point, so no gaps open."""
    out = [faces[mark.sum(1) == 0]]
    for k in range(3):  # turned so that the pattern is always the same
        r = [k, (k + 1) % 3, (k + 2) % 3]
        f, m, e = faces[:, r], mids[:, r], mark[:, r]
        one = e[:, 0] & ~e[:, 1] & ~e[:, 2]
        out += [np.stack([f[one, 0], m[one, 0], f[one, 2]], 1), np.stack([m[one, 0], f[one, 1], f[one, 2]], 1)]
        two = e[:, 0] & e[:, 1] & ~e[:, 2]
        out += [np.stack([m[two, 0], f[two, 1], m[two, 1]], 1), np.stack([f[two, 0], m[two, 0], m[two, 1]], 1), np.stack([f[two, 0], m[two, 1], f[two, 2]], 1)]
    a = mark.all(1)
    f, m = faces[a], mids[a]
    out += [np.stack([f[:, 0], m[:, 0], m[:, 2]], 1), np.stack([m[:, 0], f[:, 1], m[:, 1]], 1), np.stack([m[:, 2], m[:, 1], f[:, 2]], 1), m]
    return np.concatenate(out)


def _halves(n: int, a: np.ndarray, b: np.ndarray, mark: np.ndarray):
    """(weights of the corners and the new ones half way along the marked edges, the new corner of each edge, its ends)"""
    pair = np.sort(np.stack([a[mark], b[mark]], 1), 1)
    pairs, inv = np.unique(pair, axis=0, return_inverse=True)
    mids = np.zeros(a.shape, np.int64)
    mids[mark] = inv.reshape(-1) + n
    many = len(pairs)
    new = sparse.csr_matrix((np.full(2 * many, 0.5), (np.repeat(np.arange(many), 2), pairs.reshape(-1))), shape=(many, n))
    return sparse.vstack([sparse.identity(n, format="csr"), new], format="csr"), mids, pairs


def refine(pos: np.ndarray, faces: np.ndarray, most: int = 18000, fine: float = 0.013):
    """(weights, places, faces, which old face): a mesh of few big triangles made of more small ones, rounded between its
    corners (Phong tessellation). A Sim's body has corners 3 cm apart: laid on another body, flat triangles would cut
    through its curves."""
    pos, faces = np.asarray(pos, np.float64), np.asarray(faces, np.int64)
    W, src = sparse.identity(len(pos), format="csr"), np.arange(len(faces))
    for _ in range(4):
        a, b = faces[:, [0, 1, 2]], faces[:, [1, 2, 0]]
        size = np.linalg.norm(pos[a] - pos[b], axis=2)
        step = next((t for t in (fine, fine * 1.4, fine * 2, fine * 3) if len(faces) + (size > t).sum() <= most), None)
        if step is None or not (size > step).any():
            break
        _, spot = np.unique(np.round(pos, 5), axis=0, return_inverse=True)
        spot = spot.reshape(-1)
        fn = np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]])
        n = np.stack([np.bincount(spot[faces].reshape(-1), np.repeat(fn[:, k], 3), spot.max() + 1) for k in range(3)], 1)[spot]
        whole = np.bincount(spot[faces].reshape(-1), np.repeat(np.linalg.norm(fn, axis=1), 3), spot.max() + 1)[spot]
        even = np.linalg.norm(n, axis=1) / np.maximum(whole, 1e-12)  # 1 where the faces round a corner agree, 0.7 on a right angle
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        key = np.minimum(spot[a], spot[b]) * (spot.max() + 1) + np.maximum(spot[a], spot[b])
        mark = np.isin(key, np.unique(key[size > step]))
        w, mids, ends = _halves(len(pos), a, b, mark)
        i, j = ends[:, 0], ends[:, 1]
        half = (pos[i] + pos[j]) / 2
        flat = lambda k: half - ((half - pos[k]) * n[k]).sum(1, keepdims=True) * n[k]  # noqa: E731  (on the plane that touches corner k)
        turn = (n[i] * n[j]).sum(1, keepdims=True)
        bend = 0.65 * np.clip((turn - 0.35) / 0.35, 0, 1) * np.clip((np.minimum(even[i], even[j]) - 0.8) / 0.1, 0, 1)[:, None]  # sharp edges stay
        half = half + ((flat(i) + flat(j)) / 2 - half) * bend
        W, pos = w @ W, np.concatenate([pos, half])
        order = np.repeat(np.arange(len(faces))[:, None], 3, 1)
        src = src[_split(order, mark, order)[:, 0]]
        faces = _split(faces, mark, mids)
    return W, pos, faces, src


def level_for(alpha: np.ndarray, uv: np.ndarray, faces: np.ndarray, pos: np.ndarray) -> tuple[int, dict]:
    """The transparency at which cloth ends: half, or less for a sheer cloth that is see-through all over."""
    v = _sample(alpha, np.einsum("gk,mkc->mgc", GRID, uv[faces]))
    w = _areas(pos, faces)
    w = w / max(w.sum(), 1e-12)
    share = lambda lo: float(((v >= lo).mean(1) * w).sum())  # noqa: E731
    solid, some = share(128), share(40)
    sheer = some > 0.02 and solid < 0.35 * some
    return (40 if sheer else 128), {"solid": round(solid, 3), "some": round(some, 3), "sheer": sheer}


def cut(pos: np.ndarray, uv: np.ndarray, faces: np.ndarray, alpha: np.ndarray, level: int = 128, step: float = STEP):
    """(weights, faces, which old face each comes from): weights is a sparse matrix, new corners by old corners; multiply
    anything a corner has with it. alpha: (h, w) uint8."""
    n0 = len(pos)
    pos, uv, faces = np.asarray(pos, np.float64), np.asarray(uv, np.float64), np.asarray(faces, np.int64)
    src = np.arange(len(faces))
    W = sparse.identity(n0, format="csr")
    e, g = uv[faces[:, 1]] - uv[faces[:, 0]], uv[faces[:, 2]] - uv[faces[:, 0]]
    span = np.abs(e[:, 0] * g[:, 1] - e[:, 1] * g[:, 0]) / 2 * alpha.size  # pixels each triangle covers
    good = span > 1e-6
    metre = float(np.median(np.sqrt(_areas(pos, faces)[good] / span[good]))) if good.any() else 0.001  # metres a pixel
    soft = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(float(np.clip(0.2 * step / max(metre, 1e-6), 0.5, 6))))
    img = np.asarray(soft)

    def state(f):
        v = _sample(img, np.einsum("gk,mkc->mgc", GRID, uv[f]))
        return v.min(1), v.max(1)

    lo, hi = state(faces)
    keep = hi >= level  # skin all over: gone at once
    faces, src, lo, hi = faces[keep], src[keep], lo[keep], hi[keep]
    for _ in range(7):
        edge = (lo < level) & (hi >= level)
        if not edge.any() or len(faces) > MOST:
            break
        _, spot = np.unique(np.round(pos, 5), axis=0, return_inverse=True)
        spot = spot.reshape(-1)
        a, b = faces[:, [0, 1, 2]], faces[:, [1, 2, 0]]
        long = np.linalg.norm(pos[a] - pos[b], axis=2) > step
        key = np.minimum(spot[a], spot[b]) * (spot.max() + 1) + np.maximum(spot[a], spot[b])  # by place: seams split alike
        mark = np.isin(key, np.unique(key[edge[:, None] & long]))
        if not mark.any():
            break
        step_w, mids, _ = _halves(len(pos), a, b, mark)
        W, pos, uv = step_w @ W, step_w @ pos, step_w @ uv
        touched = mark.any(1)
        order = np.repeat(np.arange(len(faces))[:, None], 3, 1)
        whose = _split(order, mark, order)[:, 0]
        new = _split(faces, mark, mids)
        fresh = touched[whose]
        nlo, nhi = lo[whose], hi[whose]
        nlo[fresh], nhi[fresh] = state(new[fresh])
        ok = nhi >= level
        faces, src, lo, hi = new[ok], src[whose][ok], nlo[ok], nhi[ok]
    # clip what is left on the edge
    v = _sample(img, uv) - level
    s = v[faces] >= 0
    count = s.sum(1)
    parts, whose = [faces[count == 3]], [src[count == 3]]
    ends = []

    def cross(i, o):
        """New corners between an inside and an outside corner."""
        ends.append(np.stack([i, o], 1))
        return np.arange(len(i)) + len(pos) + sum(len(e) for e in ends[:-1])

    for k in range(3):
        r = [k, (k + 1) % 3, (k + 2) % 3]
        f, t = faces[:, r], s[:, r]
        one = t[:, 0] & ~t[:, 1] & ~t[:, 2]
        g = f[one]
        parts.append(np.stack([g[:, 0], cross(g[:, 0], g[:, 1]), cross(g[:, 0], g[:, 2])], 1))
        whose.append(src[one])
        two = t[:, 0] & t[:, 1] & ~t[:, 2]
        g = f[two]
        x, y = cross(g[:, 1], g[:, 2]), cross(g[:, 0], g[:, 2])
        parts += [np.stack([g[:, 0], g[:, 1], x], 1), np.stack([g[:, 0], x, y], 1)]
        whose += [src[two], src[two]]
    ends = np.concatenate(ends) if ends else np.zeros((0, 2), np.int64)
    if len(ends):
        a, b = v[ends[:, 0]], v[ends[:, 1]]
        t = np.clip(a / np.maximum(a - b, 1e-6), 0.02, 0.98)
        rows = np.arange(len(ends))
        more = sparse.csr_matrix((np.concatenate([1 - t, t]), (np.concatenate([rows, rows]), np.concatenate([ends[:, 0], ends[:, 1]]))), shape=(len(ends), len(pos)))
        full = sparse.vstack([sparse.identity(len(pos), format="csr"), more], format="csr")
        W, pos = full @ W, full @ pos
    faces, src = np.concatenate(parts), np.concatenate(whose)
    # specks: single dots of a pattern, or dirt in the picture
    if len(faces):
        _, spot = np.unique(np.round(pos, 5), axis=0, return_inverse=True)
        g = spot.reshape(-1)[faces]
        e = np.concatenate([g[:, [0, 1]], g[:, [1, 2]]])
        lab = connected_components(sparse.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(spot.max() + 1,) * 2), directed=False)[1][g[:, 0]]
        ar = _areas(pos, faces)
        size = np.bincount(lab, ar)
        big = (size > 5e-5) | (size > 0.003 * ar.sum())
        faces, src = faces[big[lab] & (ar > 1e-12)], src[big[lab] & (ar > 1e-12)]
    used, inv = np.unique(faces, return_inverse=True)
    return W.tocsr()[used], inv.reshape(-1, 3), src
