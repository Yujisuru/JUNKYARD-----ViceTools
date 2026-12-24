"""The lead in a few poses, with the clothes that are fitted: how a piece moves, before it goes into the game.

Each pose says where the arms and legs point, whatever the resting pose is. Everything that hangs from a joint turns with it, the game's
twist and muscle bones too, which in the game move a little more finely than this.
"""
from __future__ import annotations

import re

import numpy as np

from . import skeleton
from .align import _rotation_between
from .body import Body

# (upper arm, forearm) and (thigh, calf): directions for the left side, x outwards, y up, z to the front
DOWN, HANG = (0.17, -1, 0.0), (0.10, -1, 0.20)
POSES = {
    "relaxed": {"arm": (DOWN, HANG)},
    "bent": {"arm": ((0.22, -1, 0.05), (0.22, 0.08, 1))},
    "hip": {"arm": (DOWN, HANG), "armR": ((0.75, -0.85, -0.25), (-0.62, -0.78, 0.35))},
    "up": {"arm": ((0.55, 0.85, 0.05), (0.12, 1, 0.12))},
    "walk": {"armL": ((0.17, -1, 0.42), (0.10, -1, 0.75)), "armR": ((0.17, -1, -0.45), (0.10, -1, -0.10)), "legL": ((0.02, -1, -0.45), (0.02, -1, -0.85)), "legR": ((0.02, -1, 0.55), (0.02, -1, 0.10))},
    "lean": {"arm": ((0.15, -1, 0.15), (0.05, -1, 0.25)), "spine": 65},
    "sit": {"arm": ((0.18, -1, 0.15), (0.0, -0.45, 1)), "leg": ((0.14, -0.06, 1), (0.02, -1, 0.02))},
}


def turns(body: Body, pose: str) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Bone name -> (rotation, shift): where it takes a point that hangs on it."""
    want, out = POSES[pose], {}
    limbs = body.landmarks.limbs or {}
    if want.get("spine"):  # forward from the hips, a little at each joint; the arms and the head go with it, then the arms take their own ways
        at = {b.name: np.asarray(b.head, float) for b in body.bones}
        cord = sorted((n for n in at if re.fullmatch(r"SKEL_Spine\d", n)), key=lambda n: at[n][1])
        r, t = np.eye(3), np.zeros(3)
        for n in cord:
            a = np.radians(want["spine"] / len(cord))
            step = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
            joint = r @ at[n] + t
            r = step @ r
            t = joint - r @ at[n]
            for m in skeleton.subtree(body.bones, n):
                out[m] = (r, t)
    for (kind, s), chain in limbs.items():
        aims = want.get(kind + s) or want.get(kind)
        if not aims:
            continue
        r, t0 = out.get(chain[0][0], (np.eye(3), np.zeros(3)))
        joint = r @ chain[0][1] + t0
        for k, aim in enumerate(aims):
            if k + 1 >= len(chain):
                break
            a, b = chain[k][1], chain[k + 1][1]
            aim = np.array(aim, float) * [1 if s == "L" else -1, 1, 1]
            u = r @ (b - a) / np.linalg.norm(b - a)
            r = _rotation_between(u, aim / np.linalg.norm(aim)) @ r
            shift = joint - r @ a
            for n in skeleton.subtree(body.bones, chain[k][0]):
                out[n] = (r, shift)
            joint = r @ b + shift
    return out


def bend(p: np.ndarray, names: list[str], index: np.ndarray, weight: np.ndarray, moved: dict) -> np.ndarray:
    """Points with the bones they hang on, moved with them."""
    r = np.stack([moved[n][0] if n in moved else np.eye(3) for n in names])
    t = np.stack([moved[n][1] if n in moved else np.zeros(3) for n in names])
    out = np.zeros((len(p), 3))
    for k in range(index.shape[1]):
        i, w = index[:, k], weight[:, k]
        m = w > 0
        out[m] += w[m, None] * (np.einsum("nij,nj->ni", r[i[m]], p[m]) + t[i[m]])
    return out


def of_body(body: Body, pose: str) -> np.ndarray:
    if pose not in POSES or body.bone_index is None:
        return body.positions
    return bend(body.positions, body.bone_names, body.bone_index, body.bone_weight, turns(body, pose))


def of_piece(piece, body: Body, pose: str) -> np.ndarray:
    """piece: a fitting.Prepared."""
    if pose not in POSES or not body.landmarks:
        return piece.positions
    return bend(piece.positions, piece.bones, piece.bone_index, piece.bone_weight, turns(body, pose))
