"""The Sims 4's adult skeleton: a .package holds a garment's weights but not the bones, only a hash of each bone's name."""
from __future__ import annotations

import functools
import json
import os
import re

import numpy as np

from .skeleton import Bone

FINGER = {"Mid": "Middle"}


def fnv32(name: str) -> int:
    h = 0x811C9DC5
    for b in name.lower().encode("ascii", "replace"):
        h = (h * 0x01000193) & 0xFFFFFFFF ^ b
    return h


def friendly(name: str) -> str:
    """'b__L_Mid0__' -> 'L_Middle1', the way other avatars number their fingers."""
    s = re.sub(r"^b__|__$", "", name).replace("CAS_", "")
    m = re.fullmatch(r"([LR])_(Thumb|Index|Mid|Ring|Pinky)(\d)", s)
    return f"{m[1]}_{FINGER.get(m[2], m[2])}{int(m[3]) + 1}" if m else s


@functools.lru_cache(maxsize=1)
def _rig():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sims_adult_rig.json"), encoding="utf-8") as f:
        d = json.load(f)
    joints = [Bone(friendly(n), np.array([x, y, z], float), friendly(p) if p else None) for n, p, x, y, z in d["joints"]]
    by_hash = {fnv32(n): friendly(n) for n, *_ in d["joints"]}
    by_hash.update({fnv32(n): friendly(p) if p else joints[0].name for n, p in d["others"]})
    return joints, by_hash


def bones() -> list[Bone]:
    return [Bone(b.name, b.head.copy(), b.parent) for b in _rig()[0]]


def skin(bone_index, bone_weight, hashes: list[int]) -> tuple[dict, int]:
    """A mesh's weights by joint name, and how many of its bones aren't the adult skeleton's (another creature's, say)."""
    by_hash, out, strange = _rig()[1], {}, 0
    names = []
    for h in hashes:
        names.append(by_hash.get(h))
        strange += h not in by_hash
    w = np.asarray(bone_weight, np.float64)
    w = w / np.maximum(w.sum(1, keepdims=True), 1e-9)
    n = len(w)
    for i, name in enumerate(names):
        v = np.where(bone_index == i, w, 0).sum(1)
        if v.any():
            name = name or "Pelvis"
            out[name] = out.get(name, np.zeros(n)) + v
    return {k: v.astype(np.float32) for k, v in out.items()}, strange
