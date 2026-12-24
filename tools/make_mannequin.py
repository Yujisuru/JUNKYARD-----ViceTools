"""Make the app's mannequins (data/mannequin_*.npz): a plain dress form built from the stand-in joints in body.py, by
joining round shapes and taking the surface. Drawn from scratch: no game model or scan is used. Needs scikit-image.

    python tools/make_mannequin.py
"""
import os
import sys

import numpy as np
from skimage.measure import marching_cubes

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from junkyard import body, meshopt  # noqa: E402


def capsule(p, a, b, ra, rb, squash=(1, 1, 1)):
    """Distance to a tapered limb from a to b; squash > 1 on an axis makes it flatter there."""
    s = np.array(squash, float)
    q, a, b = p * s, np.asarray(a, float) * s, np.asarray(b, float) * s
    d = b - a
    t = np.clip(((q - a) @ d) / max(d @ d, 1e-9), 0, 1)
    return np.linalg.norm(q - a - t[..., None] * d, axis=-1) - (ra + (rb - ra) * t)


def ellipsoid(p, c, r):
    r = np.asarray(r, float)
    q = (p - c) / r
    k = np.linalg.norm(q, axis=-1)
    return (k - 1) * np.linalg.norm(q * r, axis=-1) / np.maximum(k, 1e-6)


def join(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)


def make(who):
    j = {b.name[5:]: b.head for b in body.stand_in(who).bones}
    f = who == "lucia"
    y = lambda n: j[n][1]  # noqa: E731
    lo, hi = np.array([-0.70, -1.02, -0.24]), np.array([0.70, 0.86, 0.26])
    step = 0.0085
    n = ((hi - lo) / step).astype(int) + 1
    ax = [lo[i] + np.arange(n[i]) * step for i in range(3)]
    P = np.stack(np.meshgrid(*ax, indexing="ij"), -1).astype(np.float64)
    e = lambda c, r: ellipsoid(P, np.array(c, float), r)  # noqa: E731
    if f:
        d = e((0, y("Pelvis") - 0.035, -0.012), (0.168, 0.115, 0.108))                       # hips
        d = join(d, e((0, y("Spine0") + 0.085, 0.0), (0.112, 0.13, 0.082)), 0.07)            # waist
        d = join(d, e((0, y("Spine3") - 0.005, -0.010), (0.133, 0.135, 0.092)), 0.07)        # ribs
        d = join(d, capsule(P, [-0.150, y("L_UpperArm") - 0.012, -0.014], [0.150, y("L_UpperArm") - 0.012, -0.014], 0.043, 0.043), 0.06)
        d = join(d, e((0, y("L_UpperArm") + 0.015, -0.022), (0.085, 0.040, 0.045)), 0.05)     # shoulders
        for s in (1, -1):
            d = join(d, e((s * 0.066, y("Spine3") - 0.012, 0.062), (0.060, 0.060, 0.052)), 0.035)  # bust
            d = join(d, e((s * 0.072, y("Pelvis") - 0.055, -0.062), (0.078, 0.085, 0.066)), 0.04)
    else:
        d = e((0, y("Pelvis") - 0.03, -0.01), (0.158, 0.11, 0.108))
        d = join(d, e((0, y("Spine0") + 0.09, 0.002), (0.138, 0.14, 0.098)), 0.07)
        d = join(d, e((0, y("Spine3") + 0.005, -0.006), (0.172, 0.15, 0.115)), 0.07)
        d = join(d, capsule(P, [-0.180, y("L_UpperArm") - 0.015, -0.014], [0.180, y("L_UpperArm") - 0.015, -0.014], 0.054, 0.054), 0.06)
        d = join(d, e((0, y("L_UpperArm") + 0.020, -0.024), (0.105, 0.050, 0.055)), 0.05)
        for s in (1, -1):
            d = join(d, e((s * 0.075, y("Spine3") + 0.03, 0.060), (0.082, 0.062, 0.048)), 0.04)
            d = join(d, e((s * 0.070, y("Pelvis") - 0.055, -0.060), (0.074, 0.08, 0.062)), 0.04)
    g = 1.0 if f else 1.16
    neck, head = j["Neck1"], j["Head"]
    d = join(d, capsule(P, neck + [0, -0.05, -0.004], head + [0, 0.0, 0.0], 0.045 * g, 0.041 * g), 0.04)
    d = join(d, e(head + [0, 0.098, 0.012], (0.073 * (1 if f else 1.05), 0.098, 0.092)), 0.02)  # skull
    d = join(d, e(head + [0, 0.028, 0.034], (0.050 * (1 if f else 1.1), 0.050, 0.054)), 0.02)   # jaw
    d = join(d, e(head + [0, 0.050, 0.092], (0.011, 0.020, 0.013)), 0.02)                       # nose
    for s in ("L", "R"):
        sx = 1 if s == "L" else -1
        th, ca, fo, to = (j[f"{s}_{k}"] for k in ("Thigh", "Calf", "Foot", "Toe0"))
        leg = capsule(P, th + [sx * 0.006, -0.03, 0], ca + [0, 0.03, 0.004], 0.086 * (1 if f else 0.98), 0.051 * g)
        leg = join(leg, capsule(P, ca + [0, 0.03, 0.0], fo + [0, 0.05, -0.002], 0.050 * g, 0.033 * g), 0.035)
        leg = join(leg, e(ca + [0, -0.105, -0.022], (0.048 * g, 0.105, 0.052 * g)), 0.03)       # calf
        foot = capsule(P, fo + [0, -0.035, -0.012], np.array([to[0], -0.978, to[2] - 0.005]), 0.036 * g, 0.026 * g, (0.86, 1, 1))
        foot = join(foot, e((to[0], -0.984, to[2] + 0.018), (0.040 * g, 0.017, 0.045 * g)), 0.02)
        foot = np.maximum(foot, -1.0 - P[..., 1])
        leg = join(leg, capsule(P, fo + [0, 0.07, 0.004], fo + [0, -0.045, -0.006], 0.031 * g, 0.034 * g), 0.02)  # ankle and heel
        d = join(d, join(leg, foot, 0.03), 0.03)
        ua, fa, ha = (j[f"{s}_{k}"] for k in ("UpperArm", "Forearm", "Hand"))
        arm = capsule(P, ua + [0, -0.004, 0], fa, 0.041 * g * (1 if f else 1.08), 0.033 * g)
        arm = join(arm, capsule(P, fa, ha, 0.036 * g, 0.024 * g), 0.025)
        u = (ha - fa) / np.linalg.norm(ha - fa)
        arm = join(arm, capsule(P, ha + u * 0.01, ha + u * 0.075, 0.032 * g, 0.034 * g, (1.9, 1.0, 0.95)), 0.018)
        arm = join(arm, capsule(P, ha + u * 0.075, ha + u * 0.150, 0.027 * g, 0.015 * g, (1.9, 1.0, 0.95)), 0.018)
        arm = join(arm, capsule(P, ha + u * 0.02 + [0, 0, 0.018], ha + u * 0.075 + [0, 0, 0.05], 0.013 * g, 0.010 * g), 0.012)
        d = join(d, arm, 0.030)
    v, faces, *_ = marching_cubes(d, 0.0, spacing=(step,) * 3)
    v = v + lo
    faces = faces[:, ::-1].astype(np.int64)
    c = v.mean(0)
    vol = (np.cross(v[faces[:, 0]] - c, v[faces[:, 1]] - c) * (v[faces[:, 2]] - c)).sum()
    if vol < 0:
        faces = faces[:, ::-1]
    faces = meshopt.simplify(v, faces, None, None, 14000, 0.01)
    used, inv = np.unique(faces, return_inverse=True)
    return v[used].astype(np.float32), inv.reshape(-1, 3).astype(np.int32)


if __name__ == "__main__":
    for who in ("lucia", "jason"):
        v, f = make(who)
        out = os.path.join(ROOT, "junkyard", "data", f"mannequin_{who}.npz")
        np.savez_compressed(out, positions=v, faces=f)
        print(who, v.shape, f.shape, v.min(0).round(3), v.max(0).round(3), os.path.getsize(out))
