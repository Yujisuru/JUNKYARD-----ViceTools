"""Put the Sims outfit where the GTA VI garment is.

Both are Y-up (Sims 4 GEOM and glTF). Sims face +Z; SixNG writes RAGE's +Y forward as glTF -Z, so by
default the Sims mesh is turned 180 degrees about Y. Then its bounding box is fitted to the garment's
(per axis, or uniformly), and an optional ICP pass refines the fit. Both facings can be tried and the
closer one kept.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree


@dataclass
class Fit:
    matrix: np.ndarray  # 4x4, Sims space -> garment space
    turn: int  # degrees about Y before the fit
    residual: float  # mean distance from garment vertices to the moved Sims mesh (metres)
    method: str


def _rot_y(deg: float) -> np.ndarray:
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    m = np.eye(4)
    m[0, 0], m[0, 2], m[2, 0], m[2, 2] = c, s, -s, c
    return m


def apply(m: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return (pts @ m[:3, :3].T + m[:3, 3]).astype(np.float32)


def _box(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    # robust box: ignore the outermost 0.5 % of points on each side
    lo = np.percentile(p, 0.5, axis=0)
    hi = np.percentile(p, 99.5, axis=0)
    return lo, hi


def _box_fit(src: np.ndarray, dst: np.ndarray, uniform: bool) -> np.ndarray:
    slo, shi = _box(src)
    dlo, dhi = _box(dst)
    ssz = np.maximum(shi - slo, 1e-6)
    dsz = np.maximum(dhi - dlo, 1e-6)
    s = dsz / ssz
    if uniform:
        s = np.full(3, s[1])  # by height
    m = np.eye(4)
    m[:3, :3] = np.diag(s)
    m[:3, 3] = (dlo + dhi) / 2 - s * (slo + shi) / 2
    return m


def _icp(src: np.ndarray, dst: np.ndarray, m: np.ndarray, iters: int = 30) -> np.ndarray:
    """Similarity ICP (rotation, uniform scale, translation) moving src onto dst, starting at m."""
    tree = cKDTree(dst)
    cur = m.copy()
    rng = np.random.default_rng(0)
    sample = src if len(src) <= 20000 else src[rng.choice(len(src), 20000, replace=False)]
    for _ in range(iters):
        p = apply(cur, sample)
        d, j = tree.query(p)
        keep = d < np.percentile(d, 90)  # drop the worst 10 %
        a, b = p[keep], dst[j[keep]]
        ca, cb = a.mean(0), b.mean(0)
        aa, bb = a - ca, b - cb
        u, sv, vt = np.linalg.svd(aa.T @ bb)
        r = (u @ vt).T
        if np.linalg.det(r) < 0:
            vt[-1] *= -1
            r = (u @ vt).T
        sc = sv.sum() / max((aa ** 2).sum(), 1e-12)
        step = np.eye(4)
        step[:3, :3] = sc * r
        step[:3, 3] = cb - sc * r @ ca
        cur = step @ cur
        if np.abs(step - np.eye(4)).max() < 1e-5:
            break
    return cur


def residual(m: np.ndarray, src: np.ndarray, dst: np.ndarray) -> float:
    tree = cKDTree(apply(m, src))
    d, _ = tree.query(dst)
    return float(np.mean(d))


def fit(sims_pos: np.ndarray, garment_pos: np.ndarray, turn: str = "auto", fit_mode: str = "box",
        icp: bool = False, scale: float | None = None, offset=(0.0, 0.0, 0.0)) -> Fit:
    """turn: 'auto' (try 180 and 0), or a number of degrees. fit_mode: 'box' (per axis), 'uniform'
    (by height), 'none' (only turn, scale and offset)."""
    turns = [180, 0] if turn == "auto" else [int(turn)]
    fits = []
    for t in turns:
        r = _rot_y(t)
        p = apply(r, sims_pos)
        if fit_mode == "none":
            m = np.eye(4)
            if scale:
                m[:3, :3] *= scale
        else:
            m = _box_fit(p, garment_pos, uniform=(fit_mode == "uniform"))
            if scale:  # an extra factor on top of the fit, kept centred on the garment
                m[:3, :3] *= scale
                lo, hi = _box(apply(m, p))
                dlo, dhi = _box(garment_pos)
                m[:3, 3] += (dlo + dhi) / 2 - (lo + hi) / 2
        if icp:
            m = _icp(p, garment_pos, m)
        m = m.copy()
        m[:3, 3] += np.asarray(offset, float)
        full = m @ r
        fits.append(Fit(full, t, residual(full, sims_pos, garment_pos), fit_mode + (" + ICP" if icp else "")))
    # Front and back of most clothes have nearly the same shape, so the shape alone can't tell which way
    # the outfit faces: keep the 180-degree turn the two games' conventions give, unless the other way
    # fits clearly better (a garment open at the front, say).
    best = fits[0]
    for f in fits[1:]:
        if f.residual < 0.8 * best.residual:
            best = f
    return best


# --- by bones ---------------------------------------------------------------------------------------
LANDMARK_ORDER = ["feet", "knee", "hips", "shoulders", "neck", "head"]


@dataclass
class BoneFit:
    positions: np.ndarray
    info: dict


def _turn_y(p: np.ndarray, deg: int) -> np.ndarray:
    if deg % 360 == 0:
        return p.copy()
    q = p.copy()
    q[..., 0] *= -1
    q[..., 2] *= -1
    return q


MAX_STRETCH = 1.6  # widest the body may be scaled sideways, relative to its height scale (and the narrowest)


def _rotation_between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The smallest rotation taking unit vector a to unit vector b."""
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -0.999999:
        axis = np.cross(a, [0.0, 0.0, 1.0])
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, [0.0, 1.0, 0.0])
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def _limb_shares(bones: list, skin: dict, chain: list, n: int) -> np.ndarray:
    """(n, parts) how much each vertex follows each part of a limb, with everything that hangs from it: twist and sleeve bones
    of the upper arm go with the upper arm."""
    from . import skeleton as sk
    under = [sk.subtree(bones, name) for name, _ in chain]
    out = np.zeros((n, len(chain)))
    for bone, w in skin.items():
        k = max((i for i, u in enumerate(under) if bone in u), default=None)
        if k is not None:
            out[:, k] += w
    return out


def fit_bones(src_pos: np.ndarray, src_bones: list, src_skin: dict, src_lm, dst_lm, turn: int = 180,
              match_arms: bool = True, scale: float | None = None, offset=(0.0, 0.0, 0.0)) -> BoneFit:
    """Move an outfit from its body onto the GTA VI ped. The trunk: heights through matching landmarks (hips, shoulders, neck, head),
    widths by the shoulders at their height and by the hips at theirs. Arms and legs: each part (upper arm, forearm, hand ...) from its
    own joint to the ped's, turned and lengthened as the ped's is, with the outfit's own skin weights."""
    from . import skeleton as sk
    info: dict = {"method": "bones", "turn_degrees": turn}
    pos = _turn_y(src_pos.astype(np.float64), turn)
    if src_bones:
        bones = [sk.Bone(b.name, _turn_y(np.asarray(b.head, float), turn), b.parent) for b in src_bones]
        src_lm = sk.landmarks(bones) or src_lm
    else:
        bones = []
        if turn % 360:
            src_lm = sk.Landmarks(dict(src_lm.heights), -src_lm.centre, src_lm.shoulder_width, src_lm.hip_width,
                                  {}, src_lm.found)
    arm_info = {}
    if match_arms and not (bones and src_skin):
        arm_info["note"] = "the outfit has no skeleton and skin, so its arms were not re-posed"
    # heights
    keys = [k for k in LANDMARK_ORDER if k in src_lm.heights and k in dst_lm.heights]
    if len(keys) < 2:
        raise ValueError("fewer than two body landmarks found on both sides")
    xs = np.array([src_lm.heights[k] for k in keys])
    ys = np.array([dst_lm.heights[k] for k in keys])
    order = np.argsort(xs)
    xs, ys = xs[order], np.maximum.accumulate(ys[order])
    keep = np.concatenate([[True], np.diff(xs) > 1e-4])
    xs, ys = xs[keep], ys[keep]
    s_v = (ys[-1] - ys[0]) / max(xs[-1] - xs[0], 1e-6)

    def height(y):
        yn = np.interp(y, xs, ys)
        yn = np.where(y < xs[0], ys[0] + (y - xs[0]) * s_v, yn)
        return np.where(y > xs[-1], ys[-1] + (y - xs[-1]) * s_v, yn)

    # widths: an avatar's shoulders may be half as wide as the ped's while its hips are not
    wide = {}
    for key, a, b in (("hips", src_lm.hip_width, dst_lm.hip_width), ("shoulders", src_lm.shoulder_width, dst_lm.shoulder_width)):
        if a and b and a > 1e-3 and key in src_lm.heights:
            wide[key] = (src_lm.heights[key], float(np.clip(b / a * (scale or 1), s_v / MAX_STRETCH, s_v * MAX_STRETCH)))
    if len(wide) == 2 and wide["hips"][1] > wide["shoulders"][1]:  # hip joints sit deep in the body, in some rigs deeper than in others (a Sim's)
        wide["hips"] = (wide["hips"][0], wide["shoulders"][1])
    by = " and ".join(sorted(wide, reverse=True)) or "height"
    at = np.array(sorted(wide.values())) if wide else np.array([[0.0, s_v * (scale or 1)]])
    width = lambda y: np.interp(y, at[:, 0], at[:, 1])  # noqa: E731
    s_h = float(at[-1, 1])

    # depth: the shoulders and the neck may stand farther forward or back over the hips than the outfit's do
    lean = {}
    if src_lm.points and dst_lm.points and "hips" in src_lm.points:
        for k in ("hips", "shoulders", "neck", "head"):
            if k in src_lm.points and k in dst_lm.points:
                z = dst_lm.centre[1] + (src_lm.points[k][2] - src_lm.centre[1]) * np.sqrt(s_v * width(src_lm.points[k][1]))
                lean[float(src_lm.points[k][1])] = float(np.clip(dst_lm.points[k][2] - z, -0.08, 0.08))
    lx = np.array(sorted(lean)) if lean else np.array([0.0])
    lz = np.array([lean[k] for k in lx]) if lean else np.array([0.0])

    def body(p):
        o, w = np.empty_like(p), width(p[:, 1])
        o[:, 0] = dst_lm.centre[0] + (p[:, 0] - src_lm.centre[0]) * w
        o[:, 2] = dst_lm.centre[1] + (p[:, 2] - src_lm.centre[1]) * np.sqrt(s_v * w) + np.interp(p[:, 1], lx, lz)
        o[:, 1] = height(p[:, 1])
        return o

    out = body(pos)
    if match_arms and bones and src_skin:
        trunk = out.copy()
        for (kind, s_), chain in (src_lm.limbs or {}).items():
            theirs = (dst_lm.limbs or {}).get((kind, s_))
            if not theirs:
                continue
            m = min(len(chain), len(theirs))
            w = np.clip(_limb_shares(bones, src_skin, chain[:m], len(pos)), 0, 1)
            if not w.any():
                continue
            turned, to = np.eye(3), [j for _, j in theirs]
            if kind == "leg":  # for the same reason: from where the trunk has the hip
                to[0] = body(chain[0][1][None])[0]
            for k in range(m):
                a, a2 = chain[k][1], to[k]
                last = k + 1 == m
                if not last:
                    u, u2 = chain[k + 1][1] - a, to[k + 1] - a2
                    ls, ld = float(np.linalg.norm(u)), float(np.linalg.norm(u2))
                    u, u2, k_len = u / ls, u2 / ld, ld / ls
                    turned = _rotation_between(turned @ u, u2) @ turned
                else:  # a hand or a foot goes on as the part before it; so does a forearm without a hand, along the ped's
                    if k + 1 < len(to):
                        u2 = to[k + 1] - a2
                        turned = _rotation_between(turned @ u, u2 / np.linalg.norm(u2)) @ turned
                    k_len = float(np.sqrt(s_v * k_len))
                k_girth = float(np.sqrt(s_v * k_len))
                d = pos - a
                along = d @ u
                part = a2 + (along[:, None] * k_len) * (turned @ u) + ((d - along[:, None] * u) @ turned.T) * k_girth
                out = out + w[:, k:k + 1] * (part - trunk)
                if kind == "arm" and k == 0:
                    a_src, a_dst = src_lm.angle(s_), dst_lm.angle(s_)
                    arm_info[s_] = {"outfit_angle": round(a_src, 1), "ped_angle": round(a_dst, 1), "turned": round(a_dst - a_src, 1),
                                    "length_scale": round(k_len, 3), "vertices": int((w.sum(1) > 0.01).sum())}
                elif kind == "arm" and k == 1 and not last:
                    arm_info[s_]["forearm_length_scale"] = round(k_len, 3)
    info["arms"] = arm_info
    out += np.asarray(offset, float)
    info.update({"landmarks": keys, "height_scale": round(float(s_v), 4), "width_scale": round(float(s_h), 4),
                 "hip_width_scale": round(float(at[0, 1]), 4), "width_by": by, "outfit_landmarks": src_lm.found, "ped_landmarks": dst_lm.found})
    return BoneFit(out.astype(np.float32), info)
