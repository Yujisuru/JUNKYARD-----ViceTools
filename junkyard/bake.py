"""Bake the Sims outfit's texture onto a GTA VI garment's UV layout.

For every texel of the garment's chosen UV set, the garment surface point it maps to is found, then the
closest point of the (aligned) Sims mesh, then the Sims texture colour there. Texels whose closest Sims
surface is farther than `max_distance` get alpha 0, so the garment's own look stays there.

The result covers the UV set's bounding box. The game's pattern layer samples
`uv * scale + translation` (rotation 0), so scale = 1 / box size and translation = -box min * scale put
the box on the image.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree


@dataclass
class BakeResult:
    image: np.ndarray  # RGBA uint8, H x W
    uv_min: tuple[float, float]
    uv_max: tuple[float, float]
    scale: tuple[float, float]
    translation: tuple[float, float]
    covered: float  # share of the garment's texels that got a Sims colour
    overlap: float  # share of UV area drawn more than once (mirrored or stacked islands)
    texels: int
    distance_p95: float
    points: np.ndarray | None = None  # garment surface point of each drawn texel (for previews)
    point_rgba: np.ndarray | None = None
    point_normals: np.ndarray | None = None


def _rasterize_ids(uvpx: np.ndarray, faces: np.ndarray, w: int, h: int) -> np.ndarray:
    """Triangle id + 1 per pixel (0 = none). Pixel (x, y) covers [x, x+1) x [y, y+1)."""
    img = Image.new("I", (w, h), 0)
    dr = ImageDraw.Draw(img)
    tri = uvpx[faces]  # (m, 3, 2)
    for i in range(len(faces)):
        t = tri[i]
        dr.polygon([(float(t[0, 0]) - 0.5, float(t[0, 1]) - 0.5), (float(t[1, 0]) - 0.5, float(t[1, 1]) - 0.5),
                    (float(t[2, 0]) - 0.5, float(t[2, 1]) - 0.5)], fill=i + 1)
    return np.asarray(img, dtype=np.int64)


def _bary(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    v0, v1, v2 = b - a, c - a, p - a
    d00 = (v0 * v0).sum(-1)
    d01 = (v0 * v1).sum(-1)
    d11 = (v1 * v1).sum(-1)
    d20 = (v2 * v0).sum(-1)
    d21 = (v2 * v1).sum(-1)
    den = d00 * d11 - d01 * d01
    den = np.where(np.abs(den) < 1e-20, 1e-20, den)
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    return np.stack([1 - v - w, v, w], -1)


def closest_on_triangles(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Barycentric coordinates of the closest point of triangle (a, b, c) to p, row by row
    (Ericson, Real-Time Collision Detection 5.1.5), vectorised."""
    ab, ac, ap = b - a, c - a, p - a
    d1 = (ab * ap).sum(-1)
    d2 = (ac * ap).sum(-1)
    bp = p - b
    d3 = (ab * bp).sum(-1)
    d4 = (ac * bp).sum(-1)
    cp = p - c
    d5 = (ab * cp).sum(-1)
    d6 = (ac * cp).sum(-1)
    n = len(p)
    out = np.zeros((n, 3))
    done = np.zeros(n, bool)

    def put(mask, u, v, w):
        m = mask & ~done
        out[m, 0], out[m, 1], out[m, 2] = u[m] if np.ndim(u) else u, v[m] if np.ndim(v) else v, w[m] if np.ndim(w) else w
        done[m] = True

    one, zero = np.ones(n), np.zeros(n)
    put((d1 <= 0) & (d2 <= 0), one, zero, zero)
    put((d3 >= 0) & (d4 <= d3), zero, one, zero)
    vc = d1 * d4 - d3 * d2
    with np.errstate(divide="ignore", invalid="ignore"):
        t = d1 / (d1 - d3)
        put((vc <= 0) & (d1 >= 0) & (d3 <= 0), 1 - t, t, zero)
        put((d6 >= 0) & (d5 <= d6), zero, zero, one)
        vb = d5 * d2 - d1 * d6
        t = d2 / (d2 - d6)
        put((vb <= 0) & (d2 >= 0) & (d6 <= 0), 1 - t, zero, t)
        va = d3 * d6 - d5 * d4
        t = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), zero, 1 - t, t)
        den = va + vb + vc
        den = np.where(np.abs(den) < 1e-30, 1e-30, den)
        v = vb / den
        w = vc / den
        put(np.ones(n, bool), 1 - v - w, v, w)
    return out


def _sample(tex: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Bilinear, wrapping, uv in [0,1) with v down (D3D / glTF / Sims 4)."""
    h, w = tex.shape[:2]
    x = (uv[:, 0] % 1.0) * w - 0.5
    y = (uv[:, 1] % 1.0) * h - 0.5
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = (x - x0)[:, None]
    fy = (y - y0)[:, None]
    x0 %= w
    y0 %= h
    x1 = (x0 + 1) % w
    y1 = (y0 + 1) % h
    t = tex.astype(np.float32)
    c = (t[y0, x0] * (1 - fx) * (1 - fy) + t[y0, x1] * fx * (1 - fy)
         + t[y1, x0] * (1 - fx) * fy + t[y1, x1] * fx * fy)
    return c


def _dilate(rgb: np.ndarray, have: np.ndarray, steps: int) -> np.ndarray:
    """Spread colours into empty texels around the islands, so filtering at their edges stays clean."""
    out = rgb.copy()
    filled = have.copy()
    for _ in range(steps):
        acc = np.zeros_like(out)
        cnt = np.zeros(filled.shape, np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            sf = np.roll(np.roll(filled, dy, 0), dx, 1)
            sc = np.roll(np.roll(out, dy, 0), dx, 1)
            acc += sc * sf[..., None]
            cnt += sf
        grow = (~filled) & (cnt > 0)
        if not grow.any():
            break
        out[grow] = acc[grow] / cnt[grow][:, None]
        filled = filled | grow
    return out


def bake(g_pos: np.ndarray, g_faces: np.ndarray, g_uv: np.ndarray, s_pos: np.ndarray, s_faces: np.ndarray,
         s_uv: np.ndarray, s_tex, size: tuple[int, int] = (1024, 1024), max_distance: float = 0.04,
         k: int = 12, pad: int = 8, uv_box: tuple | None = None, s_face_tex: np.ndarray | None = None) -> BakeResult:
    """s_tex: one RGBA image, or a list of them with s_face_tex giving each Sims triangle's image."""
    texs = s_tex if isinstance(s_tex, (list, tuple)) else [s_tex]
    if s_face_tex is None:
        s_face_tex = np.zeros(len(s_faces), np.int64)
    w, h = size
    used = np.unique(g_faces)
    if uv_box is None:
        umin, vmin = g_uv[used].min(0)
        umax, vmax = g_uv[used].max(0)
    else:
        umin, vmin, umax, vmax = uv_box
    du = max(float(umax - umin), 1e-9)
    dv = max(float(vmax - vmin), 1e-9)
    uvpx = np.empty_like(g_uv, dtype=np.float64)
    uvpx[:, 0] = (g_uv[:, 0] - umin) / du * w
    uvpx[:, 1] = (g_uv[:, 1] - vmin) / dv * h
    ids = _rasterize_ids(uvpx, g_faces, w, h)
    ys, xs = np.nonzero(ids)
    tri = ids[ys, xs] - 1
    # overlap: summed triangle area in pixels against the pixels drawn
    t = uvpx[g_faces]
    area = 0.5 * np.abs((t[:, 1, 0] - t[:, 0, 0]) * (t[:, 2, 1] - t[:, 0, 1])
                        - (t[:, 2, 0] - t[:, 0, 0]) * (t[:, 1, 1] - t[:, 0, 1])).sum()
    overlap = float(max(0.0, 1.0 - len(xs) / area)) if area > 0 else 0.0
    # garment surface point of each texel
    centres = np.stack([xs + 0.5, ys + 0.5], -1).astype(np.float64)
    bc = _bary(centres, uvpx[g_faces[tri, 0]], uvpx[g_faces[tri, 1]], uvpx[g_faces[tri, 2]])
    bc = np.clip(bc, 0, None)
    bc /= np.maximum(bc.sum(-1, keepdims=True), 1e-12)
    gp = (g_pos[g_faces[tri, 0]] * bc[:, :1] + g_pos[g_faces[tri, 1]] * bc[:, 1:2]
          + g_pos[g_faces[tri, 2]] * bc[:, 2:3]).astype(np.float64)
    # closest Sims surface point: candidates by triangle centroid, then exact
    sa, sb, sc_ = (s_pos[s_faces[:, i]].astype(np.float64) for i in range(3))
    cent = (sa + sb + sc_) / 3
    tree = cKDTree(cent)
    kk = min(k, len(cent))
    best_d = np.full(len(gp), np.inf)
    best_t = np.zeros(len(gp), np.int64)
    best_b = np.zeros((len(gp), 3))
    chunk = 200_000
    for s in range(0, len(gp), chunk):
        q = gp[s:s + chunk]
        _, cand = tree.query(q, kk)
        cand = cand.reshape(len(q), -1)
        for j in range(cand.shape[1]):
            ti = cand[:, j]
            b = closest_on_triangles(q, sa[ti], sb[ti], sc_[ti])
            pt = sa[ti] * b[:, :1] + sb[ti] * b[:, 1:2] + sc_[ti] * b[:, 2:3]
            d = np.linalg.norm(pt - q, axis=1)
            better = d < best_d[s:s + chunk]
            idx = np.nonzero(better)[0] + s
            best_d[idx] = d[better]
            best_t[idx] = ti[better]
            best_b[idx] = b[better]
    st = s_faces[best_t]
    suv = s_uv[st[:, 0]] * best_b[:, :1] + s_uv[st[:, 1]] * best_b[:, 1:2] + s_uv[st[:, 2]] * best_b[:, 2:3]
    col = np.zeros((len(suv), 4), np.float32)
    which = np.asarray(s_face_tex)[best_t]
    for ti, tex in enumerate(texs):
        m = which == ti
        if m.any():
            col[m] = _sample(tex, suv[m])
    hit = best_d <= max_distance
    rgb = np.zeros((h, w, 3), np.float32)
    alpha = np.zeros((h, w), np.float32)
    rgb[ys, xs] = col[:, :3]
    alpha[ys[hit], xs[hit]] = col[hit, 3]
    have = np.zeros((h, w), bool)
    have[ys, xs] = True
    rgb = _dilate(rgb, have, pad)
    img = np.dstack([np.clip(rgb, 0, 255), np.clip(alpha, 0, 255)]).astype(np.uint8)
    sx, sy = 1.0 / du, 1.0 / dv
    prgba = np.concatenate([col[:, :3], (col[:, 3:4] * hit[:, None])], 1).clip(0, 255).astype(np.uint8)
    return BakeResult(img, (float(umin), float(vmin)), (float(umax), float(vmax)), (sx, sy),
                      (-float(umin) * sx, -float(vmin) * sy), float(hit.mean()) if len(hit) else 0.0, overlap,
                      int(len(xs)), float(np.percentile(best_d, 95)) if len(best_d) else 0.0,
                      gp.astype(np.float32), prgba, _face_normals(g_pos, g_faces)[tri])


def _face_normals(pos: np.ndarray, faces: np.ndarray) -> np.ndarray:
    a, b, c = (pos[faces[:, i]].astype(np.float64) for i in range(3))
    n = np.cross(b - a, c - a)
    return (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-20)).astype(np.float32)
