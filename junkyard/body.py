"""The bodies pieces are fitted to: Lucia's and Jason's skeletons, and which of their bones a VRChat bone becomes.

The real skeleton and body come from the player's own game (gamefiles.py asks vicerpf for them). Until a game is
connected the app shows a stand-in: joints placed by ordinary body proportions at each lead's height, made up here.
A piece is always fitted again to the real skeleton before it is written into the game.

Axes here are glTF's: x to the body's left, y up, the front at +z. The ground is near y = -1, as in the game's parts.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import numpy as np

from . import gltf, skeleton
from .part import joaat
from .skeleton import Bone, norm


@dataclass
class Body:
    who: str  # lucia, jason
    bones: list[Bone]
    real: bool  # from the game, not the stand-in
    positions: np.ndarray | None = None  # the body's surface, where it is known
    faces: np.ndarray | None = None
    bone_index: np.ndarray | None = None  # (n, k) into bone_names
    bone_weight: np.ndarray | None = None
    bone_names: list[str] = field(default_factory=list)
    region: np.ndarray | None = None  # (n,) the region of the skin each point is in: the layer's number in cover.LAYERS * 256 + the game's byte

    @property
    def landmarks(self):
        return skeleton.landmarks(self.bones)

    def spare(self) -> list[Bone]:
        """Bones that no skin of the body hangs on, nor on one below them: what swinging hair and strings could borrow."""
        if self.bone_index is None:
            return []
        used = {self.bone_names[i] for i in np.unique(self.bone_index[self.bone_weight > 0])}
        up = {b.name: b.parent for b in self.bones}
        for n in list(used):
            while n := up.get(n):
                used.add(n)
        return [b for b in self.bones if b.name not in used]


def _stand_in(height: float, shoulder: float, hip: float, arm: float) -> list[Bone]:
    """Joints of a person `height` tall in a relaxed A-pose. shoulder, hip: half the distance between the joints."""
    g, h = -1.0, height
    y = lambda share: g + share * h  # noqa: E731
    pts = {"SKEL_ROOT": (0, y(0.53), 0, None), "SKEL_Pelvis": (0, y(0.53), 0, "SKEL_ROOT"),
           "SKEL_Spine0": (0, y(0.565), 0.0, "SKEL_Pelvis"), "SKEL_Spine1": (0, y(0.615), -0.005, "SKEL_Spine0"),
           "SKEL_Spine2": (0, y(0.675), -0.01, "SKEL_Spine1"), "SKEL_Spine3": (0, y(0.74), -0.015, "SKEL_Spine2"),
           "SKEL_Neck1": (0, y(0.845), -0.015, "SKEL_Spine3"), "SKEL_Head": (0, y(0.895), 0.0, "SKEL_Neck1")}
    for side, s in (("L", 1), ("R", -1)):
        a = np.radians(50)  # the upper arm's angle below the horizontal
        up, fo = 0.158 * h * arm, 0.138 * h * arm
        sx, sy = s * shoulder, y(0.812)
        ex, ey = sx + s * up * np.cos(a), sy - up * np.sin(a)
        wx, wy = ex + s * fo * np.cos(a), ey - fo * np.sin(a)
        pts.update({
            f"SKEL_{side}_Clavicle": (s * 0.02, y(0.818), 0.0, "SKEL_Spine3"),
            f"SKEL_{side}_UpperArm": (sx, sy, -0.01, f"SKEL_{side}_Clavicle"),
            f"SKEL_{side}_Forearm": (ex, ey, -0.015, f"SKEL_{side}_UpperArm"),
            f"SKEL_{side}_Hand": (wx, wy, 0.0, f"SKEL_{side}_Forearm"),
            f"SKEL_{side}_Thigh": (s * hip, y(0.515), 0.0, "SKEL_Pelvis"),
            f"SKEL_{side}_Calf": (s * hip * 1.05, y(0.28), 0.0, f"SKEL_{side}_Thigh"),
            f"SKEL_{side}_Foot": (s * hip * 1.1, y(0.045), -0.02, f"SKEL_{side}_Calf"),
            f"SKEL_{side}_Toe0": (s * hip * 1.2, y(0.012), 0.11, f"SKEL_{side}_Foot")})
    return [Bone(n, np.array(p[:3], float), p[3]) for n, p in pts.items()]


STAND_IN = {"lucia": dict(height=1.71, shoulder=0.165, hip=0.092, arm=0.98),
            "jason": dict(height=1.83, shoulder=0.195, hip=0.095, arm=1.02)}


def _stand_in_weights(p: np.ndarray, bones: list[Bone]) -> tuple[list[str], np.ndarray, np.ndarray]:
    """What each point of the dress form hangs on: the parts of an arm or a leg by how far along it lies, the trunk by height."""
    at = {b.name: np.asarray(b.head, float) for b in bones}
    names = [b.name for b in bones]
    col, ease = names.index, lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))
    w = np.zeros((len(p), len(names)))
    left = np.ones(len(p))
    for s, sign in (("L", 1), ("R", -1)):
        for tails, blend in ((("UpperArm", "Forearm", "Hand"), 0.03), (("Thigh", "Calf", "Foot", "Toe0"), 0.04)):
            pts = [at[f"SKEL_{s}_{t}"] for t in tails]
            along, far, best, start = np.zeros(len(p)), np.full(len(p), np.inf), np.zeros(len(p)), 0.0
            steps = []
            for i, a in enumerate(pts):  # the last part goes on in its own direction
                b = pts[i + 1] if i + 1 < len(pts) else a + (a - pts[i - 1]) / np.linalg.norm(a - pts[i - 1]) * 0.25
                v, size = b - a, float(np.linalg.norm(b - a))
                t = (p - a) @ v / size
                d = np.linalg.norm(p - a - np.clip(t, 0, size)[:, None] * v / size, axis=1)
                m = d < far
                along[m], far[m] = (start + (t if i == 0 else np.clip(t, 0, None)))[m], d[m]
                steps.append(start)
                start += size
            if tails[0] == "UpperArm":
                mine = ease((along + 0.02) / 0.07) * ease((0.085 - far) / 0.03) * (p[:, 0] * sign > 0.08)
            else:
                mine = ease((pts[0][1] + 0.05 - p[:, 1]) / 0.13) * ease((p[:, 0] * sign + 0.012) / 0.024)
            mine = np.minimum(mine, left)
            left = left - mine
            for i, t in enumerate(tails):
                up = ease((along - steps[i]) / blend / 2 + 0.5) if i else 1.0
                on = ease((along - steps[i + 1]) / blend / 2 + 0.5) if i + 1 < len(tails) else 0.0
                w[:, col(f"SKEL_{s}_{t}")] += mine * np.clip(up - on, 0, 1)
    cord = sorted((at[n][1], n) for n in names if re.fullmatch(r"SKEL_(Pelvis|Spine\d|Neck1|Head)", n))
    hs = np.array([h for h, _ in cord])
    k = np.clip(np.searchsorted(hs, p[:, 1], side="right") - 1, 0, len(cord) - 2)
    f = ease((p[:, 1] - hs[k]) / (hs[k + 1] - hs[k]))
    row, c = np.arange(len(p)), np.array([col(n) for _, n in cord])
    np.add.at(w, (row, c[k]), left * (1 - f))
    np.add.at(w, (row, c[k + 1]), left * f)
    idx = np.argsort(-w, axis=1, kind="stable")[:, :8]
    top = np.take_along_axis(w, idx, 1)
    return names, idx, top / np.maximum(top.sum(1, keepdims=True), 1e-9)


_forms: dict[str, tuple] = {}


def stand_in(who: str) -> Body:
    """The stand-in joints with the mannequin made for them (tools/make_mannequin.py)."""
    if who not in _forms:
        with np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", f"mannequin_{who}.npz")) as z:
            p = z["positions"].astype(np.float64)
            _forms[who] = (p, z["faces"].astype(np.int64), *_stand_in_weights(p, _stand_in(**STAND_IN[who])))
    p, f, names, idx, w = _forms[who]
    return Body(who, _stand_in(**STAND_IN[who]), False, p, f, idx, w, list(names))


def from_glb(who: str, path: str) -> Body:
    """The lead's skeleton and body from a .glb vicerpf wrote (`convert --join ... --skeleton ...`)."""
    bones = gltf.read_skeleton(path)
    if not skeleton.landmarks(bones) or len(bones) < 20:
        raise ValueError("the skeleton read from the game is missing the body's main bones")
    pos, faces, bi, bw, names, off = [], [], [], [], [], 0
    for m in gltf.read_skinned(path):
        pos.append(m["positions"])
        faces.append(m["faces"] + off)
        base = len(names)
        names += m["joints"]
        bi.append(m["bone_index"] + base)
        bw.append(m["bone_weight"])
        off += len(m["positions"])
    if not pos:
        return Body(who, bones, True)
    k = max(b.shape[1] for b in bi)
    pad = lambda a: np.pad(a, ((0, 0), (0, k - a.shape[1])))  # noqa: E731
    return Body(who, bones, True, np.concatenate(pos), np.concatenate(faces), np.concatenate([pad(b) for b in bi]),
                np.concatenate([pad(w) for w in bw]), names)


# --- VRChat bones to the game's --------------------------------------------------------------------------------------

FINGERS = {"thumb": 0, "index": 1, "middle": 2, "ring": 3, "little": 4, "pinky": 4, "pinkie": 4}
CORD = ("spine", "chest", "upperchest", "waist", "torso")


def _side(name: str) -> str | None:
    s = skeleton.side(name)
    return s if s in ("L", "R") else None


def bone_map(bones: list[Bone], body: Body, height_of) -> dict[str, str]:
    """VRChat bone name -> the game bone that carries its weights. Humanoid bones by name; the spine by where it ends
    up on the body (`height_of`: an outfit height as the body's); any other bone (skirts, ribbons, hoods, twist and
    physics bones) goes with the humanoid bone it hangs from."""
    have = {b.name for b in body.bones}
    parent = {b.name: b.parent for b in bones}
    cord = sorted(((b.head[1], b.name) for b in body.bones
                   if re.fullmatch(r"SKEL_(Spine\d|Pelvis)", b.name)), key=lambda x: x[0])
    neck = next((n for n in ("SKEL_Neck1", "SKEL_Neck0", "SKEL_Neck_1") if n in have), None)
    out: dict[str, str] = {}
    main = {}
    for key, target in (("hips", "SKEL_Pelvis"), ("neck", neck), ("head", "SKEL_Head")):
        got = skeleton.find(bones, key)
        if got and target in have:
            main[got[0].name] = target
    for s in ("L", "R"):
        for key, tail in (("upperleg", "Thigh"), ("lowerleg", "Calf"), ("foot", "Foot"), ("upperarm", "UpperArm"),
                          ("forearm", "Forearm")):
            got = skeleton.find(bones, key, s)
            if got and f"SKEL_{s}_{tail}" in have:
                main[got[0].name] = f"SKEL_{s}_{tail}"
    for b in bones:
        if b.name in main:
            continue
        s, plain = _side(b.name), skeleton.plain(b.name)
        if skeleton.is_accessory(norm(b.name)):
            continue
        if s and f"SKEL_{s}_Hand" in have:
            f = next((k for w, k in FINGERS.items() if w in plain), None)
            if f is not None:
                joint = re.search(r"(\d)\D*$", plain)
                step = {"proximal": 0, "intermediate": 1, "distal": 2}
                j = next((v for w, v in step.items() if w in plain), None)
                j = min(max(int(joint.group(1)) - 1, 0), 2) if j is None and joint else (j or 0)
                target = f"SKEL_{s}_Finger{f}{j}"
                main[b.name] = target if target in have else f"SKEL_{s}_Hand"
                continue
            if plain in ("hand", "wrist"):
                main[b.name] = f"SKEL_{s}_Hand"
                continue
        if s and plain in ("shoulder", "clavicle", "collarbone") and f"SKEL_{s}_Clavicle" in have:
            main[b.name] = f"SKEL_{s}_Clavicle"
            continue
        if s and re.match(r"toes?\d*(base)?$", plain) and f"SKEL_{s}_Toe0" in have:
            main[b.name] = f"SKEL_{s}_Toe0"
            continue
        if cord and not s and re.sub(r"\d+$", "", plain) in CORD:
            y = float(height_of(b.head[1]))
            below = [name for h, name in cord if h <= y + 0.015]
            main[b.name] = below[-1] if below else cord[0][1]
    root = "SKEL_Pelvis" if "SKEL_Pelvis" in have else body.bones[0].name
    for b in bones:
        n, seen = b.name, set()
        while n and n not in main and n not in seen:
            seen.add(n)
            n = parent.get(n)
        out[b.name] = main.get(n, root)
    return out
