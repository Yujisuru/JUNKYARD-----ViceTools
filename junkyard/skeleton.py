"""Skeletons on both sides, and the body landmarks found from bone names.

VRChat avatars use humanoid names in many spellings (Hips, Spine, Chest, Neck, Head, UpperLeg_L,
LeftUpLeg, Thigh.L, J_Bip_L_UpperArm, mixamorig:LeftArm ...). GTA VI peds use the RAGE names
(SKEL_Pelvis, SKEL_L_Thigh, SKEL_L_Calf, SKEL_L_UpperArm, SKEL_L_Forearm, SKEL_Neck1, SKEL_Head).
Positions are in glTF axes (Y up), metres.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np


@dataclass
class Bone:
    name: str
    head: np.ndarray  # (3,) bind position
    parent: str | None


def norm(name: str) -> str:
    n = name.split(":")[-1].split("|")[-1]  # mixamorig:Hips, Armature|Hips
    return re.sub(r"[^a-z0-9左右]", "", n.lower())


def side(name: str) -> str:
    raw = name.split(":")[-1]
    n = raw.lower()
    if "左" in raw or re.search(r"(^|[._\s-])(l|left)([._\s-]|$)", n) or n.startswith("left") or n.endswith((".l", "_l")):
        return "L"
    if "右" in raw or re.search(r"(^|[._\s-])(r|right)([._\s-]|$)", n) or n.startswith("right") or n.endswith((".r", "_r")):
        return "R"
    if "left" in n:
        return "L"
    if "right" in n:
        return "R"
    return ""


def _strip_side(nn: str) -> str:
    for w in ("left", "right"):
        nn = nn.replace(w, "")
    return nn


# key -> (words that must appear in the side-stripped name, words that must not)
RULES = {
    "hips": (["pelvis", "hips", "hip"], ["thigh", "upleg", "upperleg", "side"]),
    "upperleg": (["upperleg", "upleg", "thigh"], ["roll", "twist", "side"]),
    "lowerleg": (["lowerleg", "calf", "knee", "shin"], ["roll", "twist"]),
    "foot": (["foot", "ankle"], ["toe", "roll"]),
    "upperarm": (["upperarm", "uparm"], ["roll", "twist"]),
    "forearm": (["forearm", "lowerarm", "elbow"], ["roll", "twist"]),
    "neck": (["neck"], ["twist"]),
    "head": (["head"], ["end", "top"]),
    "hand": (["hand", "wrist"], ["twist", "roll", "thumb", "index", "middle", "ring", "little", "pinky", "finger", "volume"]),
    "toe": (["toe"], ["end", "roll"]),
}
# RAGE helper bones (roll, muscle, attachment, IK, garment) are never landmarks
HELPER_PREFIXES = ("rb_", "mh_", "ph_", "ik_", "gm_", "fb_", "fx_", "bm_", "hh_", "sm_")
# Outfit and physics bones that borrow a body word ("Necklace", "Hair_Neck", "Skirt_Hips", "Foot_end").
ACCESSORY_WORDS = ("necklace", "end", "hair", "ribbon", "acc", "breast", "bust", "skirt", "hood", "phys",
                   "tail", "string", "strap", "collar", "jiggle", "cloth", "tag", "chain", "hat", "bow")


def is_accessory(normed: str) -> bool:
    """Whether a bone's (normed) name is an outfit or physics bone's. "Elbow" holds "bow", "collarbone" "collar"."""
    n = re.sub(r"elbow|collarbone|chest", "", normed)
    return any(w in n for w in ACCESSORY_WORDS)


def plain(name: str) -> str:
    """A bone's name without its side, rig prefix and separators: "J_Bip_L_Hand" -> "hand", "Left ring finger 2" ->
    "ringfinger2", "mixamorig:LeftHandThumb1" -> "handthumb1"."""
    raw = name.split(":")[-1].split("|")[-1]
    raw = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", raw)
    drop = {"l", "r", "left", "right", "bip", "bip01", "bip001", "j", "def", "org", "mch", "skel", "bone", "bn", "左", "右"}
    words = [w for w in re.split(r"[^A-Za-z0-9左右]+", raw) if w and w.lower() not in drop]
    return "".join(words).lower().replace("左", "").replace("右", "")


def _match(b: Bone, key: str) -> bool:
    if b.name.split(":")[-1].lower().startswith(HELPER_PREFIXES):
        return False
    nn = _strip_side(norm(b.name))
    if is_accessory(nn):
        return False
    yes, no = RULES[key]
    if not any(w in nn for w in yes):
        # mixamo: LeftArm = upper arm, LeftLeg = lower leg
        mix = norm(b.name)
        if key == "upperarm" and mix in ("leftarm", "rightarm", "larm", "rarm", "arml", "armr"):
            return True
        if key == "lowerleg" and mix in ("leftleg", "rightleg", "lleg", "rleg", "legl", "legr"):
            return True
        return False
    return not any(w in nn for w in no) or (key == "hips" and nn in ("skelpelvis", "pelvis", "hips"))


BARE_LEG = ("leftleg", "rightleg", "lleg", "rleg", "legl", "legr")


def find(bones: list[Bone], key: str, want_side: str = "") -> list[Bone]:
    hits = [b for b in bones if _match(b, key) and (not want_side or side(b.name) == want_side)]
    if key in ("upperleg", "lowerleg"):
        # "LeftLeg" is the lower leg beside "LeftUpLeg" (Mixamo), the upper leg beside "Left knee" (VRChat, MMD)
        bare = [b for b in bones if norm(b.name) in BARE_LEG and (not want_side or side(b.name) == want_side)]
        lower = any(_match(b, "lowerleg") for b in bones if norm(b.name) not in BARE_LEG)
        hits = [b for b in hits if b not in bare] + (bare if (key == "upperleg") == lower else [])
    # a RAGE skeleton has muscle bones beside its joints (BM_L_Forearm lies halfway down the forearm): only SKEL_ ones are joints
    joints = [b for b in hits if b.name.upper().startswith("SKEL_")]
    hits = joints or hits
    # prefer the shortest names (SKEL_L_Thigh over SKEL_L_Thigh_twist), then the highest in the tree
    hits.sort(key=lambda b: (len(norm(b.name)), b.name))
    return hits


@dataclass
class Landmarks:
    heights: dict  # name -> y (feet, knee, hips, shoulders, neck, head)
    centre: np.ndarray  # (x, z) of the hips
    shoulder_width: float | None
    hip_width: float | None
    arms: dict  # side -> (shoulder joint (3,), elbow joint (3,))
    found: dict  # name -> bone names used
    limbs: dict = None  # ("arm" | "leg", side) -> [(bone name, joint (3,)), ...] from the shoulder or hip outwards
    points: dict = None  # hips, shoulders, neck, head -> the joint, or the middle of the two (3,)

    def angle(self, s: str) -> float | None:
        """Upper arm angle below horizontal, degrees (front view)."""
        if s not in self.arms:
            return None
        a, b = self.arms[s]
        d = b - a
        return math.degrees(math.atan2(-d[1], abs(d[0]) + 1e-12))


LIMBS = {"arm": ("upperarm", "forearm", "hand"), "leg": ("upperleg", "lowerleg", "foot", "toe")}


def landmarks(bones: list[Bone]) -> Landmarks | None:
    if not bones:
        return None
    h, found = {}, {}

    def pair(key):
        out = {}
        for s in ("L", "R"):
            f = find(bones, key, s)
            if f:
                out[s] = f[0]
        return out

    legs = pair("upperleg")
    knees = pair("lowerleg")
    feet = pair("foot")
    uarms = pair("upperarm")
    farms = pair("forearm")
    if len(legs) == 2:
        h["hips"] = float(np.mean([b.head[1] for b in legs.values()]))
        found["hips"] = [b.name for b in legs.values()]
    else:
        hb = find(bones, "hips")
        if hb:
            h["hips"] = float(hb[0].head[1])
            found["hips"] = [hb[0].name]
    if knees:
        h["knee"] = float(np.mean([b.head[1] for b in knees.values()]))
        found["knee"] = [b.name for b in knees.values()]
    if feet:
        h["feet"] = float(np.mean([b.head[1] for b in feet.values()]))
        found["feet"] = [b.name for b in feet.values()]
    if uarms:
        h["shoulders"] = float(np.mean([b.head[1] for b in uarms.values()]))
        found["shoulders"] = [b.name for b in uarms.values()]
    hd = find(bones, "head")
    nk = find(bones, "neck")
    if nk:
        # the neck bone on the way up to the head (the lowest, where there are Neck1 and Neck2)
        up = ancestors(bones, hd[0].name) if hd else set()
        nk.sort(key=lambda b: (b.name not in up, b.head[1]))
        h["neck"] = float(nk[0].head[1])
        found["neck"] = [nk[0].name]
    if hd:
        h["head"] = float(hd[0].head[1])
        found["head"] = [hd[0].name]
    if len(h) < 2:
        return None
    hips_bones = list(legs.values()) or find(bones, "hips")[:1]
    centre = np.mean([b.head for b in hips_bones], 0)[[0, 2]] if hips_bones else np.zeros(2)
    sw = float(abs(uarms["L"].head[0] - uarms["R"].head[0])) if len(uarms) == 2 else None
    hw = float(abs(legs["L"].head[0] - legs["R"].head[0])) if len(legs) == 2 else None
    arms = {s: (uarms[s].head, farms[s].head) for s in ("L", "R") if s in uarms and s in farms}
    limbs = {}
    for kind, keys in LIMBS.items():
        for s in ("L", "R"):
            chain = []
            for key in keys:
                got = find(bones, key, s)
                if not got or (chain and np.linalg.norm(got[0].head - chain[-1][1]) < 1e-3):
                    break
                chain.append((got[0].name, np.asarray(got[0].head, float)))
            if len(chain) >= 2:
                limbs[kind, s] = chain
    points = {"hips": np.mean([b.head for b in hips_bones], 0)} if hips_bones else {}
    if len(uarms) == 2:
        points["shoulders"] = np.mean([b.head for b in uarms.values()], 0)
    for key, b in (("neck", nk), ("head", hd)):
        if b:
            points[key] = np.asarray(b[0].head, float)
    return Landmarks(h, centre, sw, hw, arms, found, limbs, points)


def ancestors(bones: list[Bone], name: str) -> set[str]:
    parent = {b.name: b.parent for b in bones}
    out, n = set(), parent.get(name)
    while n and n not in out:
        out.add(n)
        n = parent.get(n)
    return out


def subtree(bones: list[Bone], root: str) -> set[str]:
    kids: dict[str, list[str]] = {}
    for b in bones:
        if b.parent:
            kids.setdefault(b.parent, []).append(b.name)
    out, stack = set(), [root]
    while stack:
        n = stack.pop()
        if n in out:
            continue
        out.add(n)
        stack += kids.get(n, [])
    return out


def sims_landmarks() -> Landmarks:
    """The adult Sim's, from its measured skeleton (a CC package holds no bones of its own)."""
    from . import simsrig
    return landmarks(simsrig.bones())
