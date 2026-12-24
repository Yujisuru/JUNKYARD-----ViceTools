"""Reshape a GTA VI garment into another garment's shape, keeping its vertices and triangles.

vicerpf takes a model back only with the same triangles, so a VRChat piece can't replace a GTA VI garment's mesh;
instead the GTA VI garment (the donor) is moved onto the piece's surface. Non-rigid fitting in the usual way
(Laplacian-regularised, as in optimal-step non-rigid ICP, Amberg et al. 2007, and Sorkine's Laplacian editing):

    minimise  a^2 |L (V - V0)|^2  +  sum_i w_i |V_i - C_i|^2

V0 the donor's rest shape, L its graph Laplacian (so the donor keeps its own surface detail and moves smoothly),
C_i a target point for vertex i: the closest point of the piece (forward), averaged with the piece's surface
samples whose closest donor vertex is i (backward, so the donor also stretches to cover the piece: a longer hem,
a wider sleeve). Solved per axis, stiffness a lowered step by step. Donor parts with no piece near them (a
T-shirt's shoulders under an off-the-shoulder top) get no target and follow their neighbours smoothly.

The donor was made to sit outside the ped's body, so no vertex moves more than `max_inward` inward of where it was
(along its normal): a piece made for a slimmer avatar doesn't sink into the ped. Bone weights stay the donor's
(vicerpf keeps them), so the reshaped garment still follows the ped's bones.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import cg
from scipy.spatial import cKDTree

from .bake import closest_on_triangles


@dataclass
class ReshapeResult:
    positions: np.ndarray  # (n, 3) welded
    info: dict = field(default_factory=dict)


def laplacian(n: int, faces: np.ndarray) -> sparse.csr_matrix:
    """Uniform graph Laplacian (rows: v - mean of neighbours)."""
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    e = np.unique(np.sort(e, axis=1), axis=0)
    i = np.concatenate([e[:, 0], e[:, 1]])
    j = np.concatenate([e[:, 1], e[:, 0]])
    a = sparse.csr_matrix((np.ones(len(i)), (i, j)), shape=(n, n))
    deg = np.asarray(a.sum(1)).ravel()
    inv = np.where(deg > 0, 1.0 / np.maximum(deg, 1), 0.0)
    return (sparse.identity(n, format="csr") - sparse.diags(inv) @ a).tocsr()


def vertex_normals(pos: np.ndarray, faces: np.ndarray) -> np.ndarray:
    fn = np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]])
    vn = np.zeros_like(pos)
    for k in range(3):
        np.add.at(vn, faces[:, k], fn)
    return vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)


def _face_normals(pos, faces):
    fn = np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]])
    return fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)


class _Surface:
    """Closest points on a triangle mesh: candidate triangles by centroid, exact point per candidate."""

    def __init__(self, pos: np.ndarray, faces: np.ndarray, k: int = 12):
        self.a, self.b, self.c = pos[faces[:, 0]], pos[faces[:, 1]], pos[faces[:, 2]]
        self.normals = _face_normals(pos, faces)
        cen = (self.a + self.b + self.c) / 3
        self.tree = cKDTree(cen)
        self.k = min(k, len(faces))
        rad = np.maximum.reduce([np.linalg.norm(x - cen, axis=1) for x in (self.a, self.b, self.c)])
        self.max_rad = float(rad.max()) if len(rad) else 0.0

    def closest(self, p: np.ndarray, chunk: int = 20000) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(points, distances, triangle index) for each row of p."""
        out_p = np.empty_like(p)
        out_d = np.empty(len(p))
        out_t = np.empty(len(p), np.int64)
        for s in range(0, len(p), chunk):
            q = p[s:s + chunk]
            _, cand = self.tree.query(q, k=self.k)
            cand = cand.reshape(len(q), -1)
            best_d = np.full(len(q), np.inf)
            best_p = np.zeros_like(q)
            best_t = np.zeros(len(q), np.int64)
            for j in range(cand.shape[1]):
                t = cand[:, j]
                bc = closest_on_triangles(q, self.a[t], self.b[t], self.c[t])
                pt = bc[:, :1] * self.a[t] + bc[:, 1:2] * self.b[t] + bc[:, 2:3] * self.c[t]
                d = np.linalg.norm(pt - q, axis=1)
                m = d < best_d
                best_d[m], best_p[m], best_t[m] = d[m], pt[m], t[m]
            out_p[s:s + chunk], out_d[s:s + chunk], out_t[s:s + chunk] = best_p, best_d, best_t
        return out_p, out_d, out_t


def sample_surface(pos: np.ndarray, faces: np.ndarray, n: int, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    a = np.linalg.norm(np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]]), axis=1)
    if a.sum() <= 0:
        return np.zeros((0, 3)), np.zeros((0, 3))
    rng = np.random.default_rng(seed)
    fi = rng.choice(len(faces), n, p=a / a.sum())
    r = rng.random((n, 2))
    m = r.sum(1) > 1
    r[m] = 1 - r[m]
    w = np.stack([1 - r.sum(1), r[:, 0], r[:, 1]], 1)
    pts = (pos[faces[fi]] * w[:, :, None]).sum(1)
    return pts, _face_normals(pos, faces)[fi]


def reshape(donor_pos: np.ndarray, donor_faces: np.ndarray, target_pos: np.ndarray, target_faces: np.ndarray,
            reach: float = 0.08, max_inward: float = 0.01, stiffness=(6.0, 3.0, 1.5, 0.8, 0.4),
            inner_steps: int = 2, samples: int = 40000, use_normals: bool = True) -> ReshapeResult:
    """Move the donor's (welded) vertices onto the target surface. reach: farthest a vertex looks for the target,
    metres; max_inward: farthest a vertex may move inward of where it was, metres."""
    V0 = np.asarray(donor_pos, np.float64)
    F = np.asarray(donor_faces, np.int64)
    n = len(V0)
    L = laplacian(n, F)
    LtL = (L.T @ L).tocsr()
    rhs0 = LtL @ V0
    N0 = vertex_normals(V0, F)
    surf = _Surface(np.asarray(target_pos, np.float64), np.asarray(target_faces, np.int64))
    tgt_pts, tgt_nrm = sample_surface(np.asarray(target_pos, np.float64), np.asarray(target_faces, np.int64),
                                      samples)
    V = V0.copy()
    hist = []
    for a in stiffness:
        for _ in range(inner_steps):
            Nc = vertex_normals(V, F)
            # forward: each donor vertex to the closest point of the piece
            cp, d, tri = surf.closest(V)
            wf = np.clip(1.5 - d / reach, 0, 1)  # full weight within half the reach, none past it
            if use_normals:
                facing = (surf.normals[tri] * Nc).sum(1)
                ok = facing > -0.2
                if ok.mean() < 0.3:  # the piece's triangles face the other way (winding): ignore facing
                    ok = np.abs(facing) > -1
                wf = wf * ok
            # backward: each sample of the piece pulls its closest donor vertex
            tree = cKDTree(V)
            dd, vi = tree.query(tgt_pts)
            okb = dd < reach
            if use_normals:
                fb = (tgt_nrm * Nc[vi]).sum(1)
                if (fb > -0.2).mean() >= 0.3:  # else the piece's triangles face the other way: ignore facing
                    okb &= fb > -0.2
            bsum = np.zeros((n, 3))
            bcnt = np.zeros(n)
            np.add.at(bsum, vi[okb], tgt_pts[okb])
            np.add.at(bcnt, vi[okb], 1)
            wb = (bcnt > 0).astype(float)
            bmean = bsum / np.maximum(bcnt, 1)[:, None]
            wsum = wf + wb
            C = np.where(wsum[:, None] > 0,
                         (wf[:, None] * cp + wb[:, None] * bmean) / np.maximum(wsum, 1e-12)[:, None], V)
            W = np.minimum(wsum, 1.0) / (a * a)
            # (L'L + W/a^2) V = L'L V0 + W/a^2 C, per axis, from the current shape
            A = (LtL + sparse.diags(W)).tocsr()
            Vn = np.empty_like(V)
            for ax in range(3):
                b = rhs0[:, ax] + W * C[:, ax]
                Vn[:, ax] = _cg(A, b, V[:, ax])
            # never tighter than the donor by more than max_inward
            dn = ((Vn - V0) * N0).sum(1)
            over = dn < -max_inward
            Vn[over] += (-max_inward - dn[over])[:, None] * N0[over]
            V = Vn
        hist.append(a)
    # how well the result follows the piece
    cp, d, _ = surf.closest(V)
    dd, _ = cKDTree(V).query(tgt_pts)
    covered = float((dd < 0.02).mean()) if len(dd) else 0.0
    moved = np.linalg.norm(V - V0, axis=1)
    info = {
        "vertices": int(n), "triangles": int(len(F)),
        "on_piece": round(float((d < 0.01).mean()), 4),  # donor vertices within 1 cm of the piece
        "piece_covered": round(covered, 4),  # piece samples within 2 cm of the reshaped donor
        "gap_p50_cm": round(float(np.median(d)) * 100, 2), "gap_p95_cm": round(float(np.percentile(d, 95)) * 100, 2),
        "moved_p95_cm": round(float(np.percentile(moved, 95)) * 100, 2), "moved_max_cm": round(float(moved.max()) * 100, 2),
        "reach_m": reach, "max_inward_m": max_inward, "stiffness": list(stiffness),
    }
    return ReshapeResult(V, info)


def _cg(A, b, x0):
    import inspect
    kw = "rtol" if "rtol" in inspect.signature(cg).parameters else "tol"
    x, _info = cg(A, b, x0=x0, maxiter=1000, **{kw: 1e-8})
    return x


def carry_normals(orig_normals: np.ndarray, weld_index: np.ndarray, welded_before: np.ndarray,
                  welded_after: np.ndarray, welded_faces: np.ndarray) -> np.ndarray:
    """New normals for the donor's own vertices: each turned by the turn of its smooth (welded) normal, so the
    donor's hard edges and split normals stay as they were, only turned with the surface."""
    a = vertex_normals(welded_before, welded_faces)[weld_index]
    b = vertex_normals(welded_after, welded_faces)[weld_index]
    n = np.asarray(orig_normals, np.float64)
    have = np.linalg.norm(n, axis=1) > 1e-6
    n = np.where(have[:, None], n, a)
    v = np.cross(a, b)
    c = (a * b).sum(1)
    # Rodrigues: R n = n c + (v x n) + v (v.n) / (1 + c)
    denom = np.where(c > -0.999, 1 + c, np.inf)[:, None]
    out = n * c[:, None] + np.cross(v, n) + v * (v * n).sum(1, keepdims=True) / denom
    flip = c <= -0.999
    out[flip] = b[flip]
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
