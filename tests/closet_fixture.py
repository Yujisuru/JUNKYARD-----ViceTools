"""A closet of clothes cut for a made-up anime avatar: small, narrow in the shoulders, thin arms and waist, long legs, a big head, in a
T-pose, on a humanoid skeleton. Nothing like the leads' build, and the avatar's own skin is known here, so a test can tell how close
to the skin a piece was made and how close it ends up."""
from functools import lru_cache

import numpy as np

from junkyard import body, part, skeleton
from junkyard.skeleton import Bone
from junkyard.source import Outfit

J = {"Hips": (0, .82, 0, None), "Spine": (0, .90, 0, "Hips"), "Chest": (0, 1.00, -.005, "Spine"), "Neck": (0, 1.155, -.01, "Chest"), "Head": (0, 1.215, 0, "Neck")}
for _s, _k in (("L", 1), ("R", -1)):
    J |= {f"Shoulder.{_s}": (_k * .025, 1.12, 0, "Chest"), f"UpperArm.{_s}": (_k * .098, 1.115, -.005, f"Shoulder.{_s}"), f"LowerArm.{_s}": (_k * .300, 1.115, -.01, f"UpperArm.{_s}"),
          f"Hand.{_s}": (_k * .492, 1.115, -.005, f"LowerArm.{_s}"), f"UpperLeg.{_s}": (_k * .068, .775, 0, "Hips"), f"LowerLeg.{_s}": (_k * .072, .43, .005, f"UpperLeg.{_s}"),
          f"Foot.{_s}": (_k * .076, .07, -.015, f"LowerLeg.{_s}"), f"Toes.{_s}": (_k * .082, .015, .075, f"Foot.{_s}")}
# the stand-in's joint -> the avatar's, and how thick the avatar is there compared with its own length of limb
SAME = {"SKEL_Pelvis": ("Hips", .98), "SKEL_Spine0": ("Spine", .86), "SKEL_Spine1": ("Spine", .74), "SKEL_Spine2": ("Chest", .80), "SKEL_Spine3": ("Chest", .78), "SKEL_Neck1": ("Neck", .72), "SKEL_Head": ("Head", 1.3)}
for _s in "LR":
    SAME |= {f"SKEL_{_s}_Clavicle": (f"Shoulder.{_s}", .72), f"SKEL_{_s}_UpperArm": (f"UpperArm.{_s}", .62), f"SKEL_{_s}_Forearm": (f"LowerArm.{_s}", .60), f"SKEL_{_s}_Hand": (f"Hand.{_s}", .70),
             f"SKEL_{_s}_Thigh": (f"UpperLeg.{_s}", .88), f"SKEL_{_s}_Calf": (f"LowerLeg.{_s}", .72), f"SKEL_{_s}_Foot": (f"Foot.{_s}", .74), f"SKEL_{_s}_Toe0": (f"Toes.{_s}", .74)}


@lru_cache
def avatar():
    """(positions, faces, weights by the avatar's bones, bones) of the avatar's skin: the stand-in's, reshaped."""
    from junkyard.align import _rotation_between
    b = body.stand_in("lucia")
    at = {x.name: np.asarray(x.head, float) for x in b.bones}
    kid = {f"SKEL_{s}_{a}": f"SKEL_{s}_{c}" for s in "LR" for a, c in (("UpperArm", "Forearm"), ("Forearm", "Hand"), ("Thigh", "Calf"), ("Calf", "Foot"), ("Foot", "Toe0"))}
    w = np.zeros((len(b.positions), len(b.bone_names)))
    for k in range(b.bone_index.shape[1]):
        np.add.at(w, (np.arange(len(w)), b.bone_index[:, k]), b.bone_weight[:, k])
    # the trunk by height, so that it is one smooth form
    trunk = ["SKEL_Pelvis", "SKEL_Spine0", "SKEL_Spine1", "SKEL_Spine2", "SKEL_Spine3", "SKEL_Neck1", "SKEL_Head"]
    ys, yt = np.array([at[n][1] for n in trunk]), np.array([.82, .858, .912, .977, 1.047, 1.155, 1.215])
    g = np.array([SAME[n][1] for n in trunk])
    y = b.positions[:, 1]
    t = b.positions * np.interp(y, ys, g)[:, None]
    t[:, 1] = np.where(y < ys[0], yt[0] + (y - ys[0]) * .8, np.where(y > ys[-1], yt[-1] + (y - ys[-1]) * 1.25, np.interp(y, ys, yt)))
    out, used = np.zeros_like(t), np.zeros(len(t))
    for i, n in enumerate(b.bone_names):
        if n not in SAME or n in trunk or "Clavicle" in n or not w[:, i].any():
            continue
        to, girth = SAME[n]
        a, a2 = at[n], np.array(J[to][:3], float)
        end = kid.get(n)
        up = next(p for p, c in kid.items() if c == n) if end is None else n
        u, u2 = at[kid[up]] - at[up], np.array(J[SAME[kid[up]][0]][:3], float) - np.array(J[SAME[up][0]][:3], float)
        size, size2 = np.linalg.norm(u), np.linalg.norm(u2)
        r = _rotation_between(u / size, u2 / size2)
        d = b.positions - a
        along = d @ (u / size)
        side = d - along[:, None] * u / size
        out += w[:, i:i + 1] * (a2 + (along * (size2 / size if end else girth))[:, None] * u2 / size2 + side @ r.T * girth)
        used += w[:, i]
    p = out + (1 - used)[:, None] * t
    from junkyard.deform import spread
    p = spread(p, b.faces, p, np.ones(len(p)), 1.5)
    names = list(J)
    mine = np.zeros((len(p), len(names)))
    for i, n in enumerate(b.bone_names):
        if n in SAME:
            mine[:, names.index(SAME[n][0])] += w[:, i]
    mine /= mine.sum(1, keepdims=True)
    return p, b.faces, mine, [Bone(n, np.array(v[:3], float), v[3]) for n, v in J.items()]


def _outfit(name, p, f, w):
    names = list(J)
    pic = np.full((64, 64, 4), 255, np.uint8)
    pic[..., :3] = (90, 110, 170)
    uv = np.stack([np.arctan2(p[:, 0], p[:, 2]) / 6.3 + .5, p[:, 1] / 1.5], 1)
    return Outfit(name, p.astype(np.float32), f.astype(np.int64), uv.astype(np.float32), np.zeros(len(f), np.int64), [pic], ["cloth"], bones=avatar()[3],
                  skin={n: w[:, i].astype(np.float32) for i, n in enumerate(names) if (w[:, i] > 0).any()})


def _shell(name, inside, gap, ruffle=0.0):
    """The avatar's skin where inside(p) holds, moved out by gap (a number or by point) and smoothed when it is loose."""
    p, f, w, _ = avatar()
    keep = inside(p)
    f = f[keep[f].all(1)]
    n = part.vertex_normals(p, avatar()[1])
    g = np.broadcast_to(np.asarray(gap(p) if callable(gap) else gap, float), len(p))
    q = p + n * g[:, None]
    if ruffle:
        from junkyard.fitting import _smoother
        a, inv, first = _smoother(p, avatar()[1])
        s = q[first]
        for _ in range(int(ruffle)):
            s = a @ s
        q = s[inv] + n * (g * .35)[:, None]
    u, i = np.unique(f, return_inverse=True)
    return _outfit(name, q[u], i.reshape(-1, 3), w[u])


def _skirt(name, top, bottom, flare, pleats=0, rows=26, seg=120):
    """A ring of cloth from the waist down, hung on the hips and, farther down, on the leg of its side, as avatars' skirts are."""
    p, _, _, _ = avatar()
    th = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    ring = p[np.abs(p[:, 1] - top) < .012]
    ring = ring[np.abs(ring[:, 0]) < .16]
    hips = p[(np.abs(p[:, 1] - .80) < .015) & (np.abs(p[:, 0]) < .2)]
    pos = []
    for k in range(rows):
        t = k / (rows - 1)
        y = top + (bottom - top) * t
        r = []
        for a in th:
            d = np.array([np.sin(a), np.cos(a)])
            r0 = (ring[:, [0, 2]] @ d).max() + .004
            r1 = (hips[:, [0, 2]] @ d).max() + .008
            ease = min(1, (top - y) / max(top - .80, 1e-3))
            r.append(r0 + (r1 - r0) * ease ** .7 + flare * t ** 1.2 + (pleats and .010 * t * np.sin(a * pleats)))
        r = np.array(r)
        pos.append(np.stack([np.sin(th) * r, np.full(seg, y), np.cos(th) * r], 1))
    pos = np.concatenate(pos)
    f = [(k * seg + i, (k + 1) * seg + i, k * seg + (i + 1) % seg) for k in range(rows - 1) for i in range(seg)] + [(k * seg + (i + 1) % seg, (k + 1) * seg + i, (k + 1) * seg + (i + 1) % seg) for k in range(rows - 1) for i in range(seg)]
    w = np.zeros((len(pos), len(J)))
    low = np.clip((.80 - pos[:, 1]) / .25, 0, .75)
    side = np.clip(pos[:, 0] / .05 * .5 + .5, 0, 1)
    names = list(J)
    w[:, names.index("UpperLeg.L")], w[:, names.index("UpperLeg.R")] = low * side, low * (1 - side)
    w[:, names.index("Hips")] = 1 - low
    return _outfit(name, pos, np.array(f), w)


arm = lambda p: np.abs(p[:, 0]) > .115  # noqa: E731
sleeve = lambda p, end: (np.abs(p[:, 0]) < end) & (p[:, 1] > .9) & (p[:, 1] < 1.165)  # noqa: E731
trunk = lambda p, lo, hi=1.15: (p[:, 1] > lo) & (p[:, 1] < hi) & (np.abs(p[:, 0]) < .16)  # noqa: E731
CLOSET = {  # name -> (how it is made, the slot, how far from the avatar's skin it lies: tight pieces only)
    "tight top": (lambda: _shell("tight top", lambda p: trunk(p, .84) | sleeve(p, .47), .003), "Top", .003),
    "turtleneck": (lambda: _shell("turtleneck", lambda p: trunk(p, .80, 1.20) & (np.abs(p[:, 0]) < .115), .003), "Top", .003),
    "tee": (lambda: _shell("tee", lambda p: trunk(p, .80) | sleeve(p, .22), lambda p: np.where(arm(p), .022, .016), 6), "Top", None),
    "leggings": (lambda: _shell("leggings", lambda p: (p[:, 1] < .90) & (p[:, 1] > .10), .002), "Trousers, shorts or skirt", .002),
    "loose trousers": (lambda: _shell("loose trousers", lambda p: (p[:, 1] < .90) & (p[:, 1] > .06), lambda p: np.clip(.004 + (.86 - p[:, 1]) * .07, .004, .035), 4), "Trousers, shorts or skirt", None),
    "stockings": (lambda: _shell("stockings", lambda p: (p[:, 1] < .62), .0015), "Socks", .0015),
    "boots": (lambda: _shell("boots", lambda p: (p[:, 1] < .36), .009), "Shoes", None),
    "skirt": (lambda: _skirt("skirt", .90, .60, .10, 24), "Trousers, shorts or skirt", None),
    "long skirt": (lambda: _skirt("long skirt", .90, .16, .16), "Trousers, shorts or skirt", None),
    "coat": (lambda: _shell("coat", lambda p: ((trunk(p, .56, 1.17) | sleeve(p, .48)) & ~((np.abs(p[:, 0]) < .03) & (p[:, 2] > .02))) | ((p[:, 1] < .80) & (p[:, 1] > .45)), lambda p: np.where(arm(p), .018, .026), 8), "Jacket", None),
    "swimsuit": (lambda: _shell("swimsuit", lambda p: (p[:, 1] > .76) & (p[:, 1] < 1.06) & (np.abs(p[:, 0]) < .15), .0015), "Swimsuit", .0015),
}


def piece(name):
    return CLOSET[name][0]()
