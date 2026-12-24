"""An avatar's hair, made up: a big anime head's worth of tapered strands with a fringe, a long back and two tails, on Hips ... Head bones
with a few hair bones, as a skinned .glb."""
import os

import numpy as np

from junkyard import gltf

SKULL, MIDDLE = 0.118, np.array([0, 1.32, 0.0])  # the avatar's skull under the hair
BONES = [("Hips", (0, 0.78, 0), None), ("Spine", (0, 0.88, 0), "Hips"), ("Chest", (0, 0.98, 0), "Spine"), ("Neck", (0, 1.16, -0.01), "Chest"), ("Head", (0, 1.22, 0), "Neck"),
         ("Hair_Back", (0, 1.30, -0.10), "Head"), ("Hair_Back.001", (0, 1.05, -0.12), "Hair_Back"),
         *((f"{n}.{s}", (x * k, y, z), up and f"{up}.{s}" if up != "Chest" else "Chest") for s, k in (("L", 1), ("R", -1)) for n, (x, y, z), up in
           (("Shoulder", (0.03, 1.12, 0), "Chest"), ("UpperArm", (0.10, 1.11, 0), "Shoulder"), ("LowerArm", (0.30, 1.11, 0), "UpperArm"), ("Hand", (0.49, 1.11, 0), "LowerArm"))),
         *((f"{n}.{s}", (0.07 * k, y, z), f"{up}.{s}" if up != "Hips" else "Hips") for s, k in (("L", 1), ("R", -1)) for n, y, z, up in
           (("UpperLeg", 0.73, 0, "Hips"), ("LowerLeg", 0.40, 0, "UpperLeg"), ("Foot", 0.06, -0.01, "LowerLeg")))]


def strand(path, width, flat=0.35, sides=6):
    """A closed tapered tube along `path`, flattened towards the skull."""
    path = np.asarray(path, float)
    n = len(path)
    t = np.gradient(path, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    out = path - MIDDLE
    out -= t * (out * t).sum(1, keepdims=True)
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
    side = np.cross(t, out)
    w = width * np.sin(np.linspace(0.25 * np.pi, np.pi * 0.985, n))
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    p = np.concatenate([path[i] + w[i] * (np.cos(a)[:, None] * side[i] + flat * np.sin(a)[:, None] * out[i]) for i in range(n)])
    f = [(i * sides + k, i * sides + (k + 1) % sides, (i + 1) * sides + (k + 1) % sides, (i + 1) * sides + k) for i in range(n - 1) for k in range(sides)]
    f = [x for q in f for x in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))] + [(0, k + 1, k) for k in range(1, sides - 1)] + [((n - 1) * sides, (n - 1) * sides + k, (n - 1) * sides + k + 1) for k in range(1, sides - 1)]
    uv = np.array([[k / sides, i / (n - 1)] for i in range(n) for k in range(sides)])
    return p, np.array(f), uv


def mesh(seed=4):
    rng, parts = np.random.default_rng(seed), []
    on = lambda th, ph, r: MIDDLE + r[:, None] * np.stack([np.sin(ph) * np.sin(th), np.cos(ph), np.sin(ph) * np.cos(th)], -1)  # noqa: E731  th: 0 front, pi back
    for layer in range(2):
        r = SKULL + 0.006 + 0.011 * layer
        for th in np.linspace(-np.pi, np.pi, 34, endpoint=False) + rng.normal(0, 0.02, 34):
            front = abs(th) < 0.95
            ph = np.linspace(0.06, 1.35 if front else 1.75, 12)
            p = on(np.full(12, th), ph, np.full(12, r) + np.linspace(0, 0.012, 12))
            if not front:  # hangs down from there
                fall = np.linspace(0.02, (0.52 if abs(th) > 2.0 else 0.20) + rng.uniform(-0.04, 0.04), 12)
                p = np.concatenate([p, p[-1] + np.stack([0.02 * np.sin(th) * fall / 0.3, -fall, -0.03 * fall / 0.5], 1)])
            parts.append(strand(p, 0.017))
    for s in (1, -1):  # tails
        for k in range(5):
            u = np.linspace(0, 1, 18)
            p = MIDDLE + np.stack([s * (0.115 + 0.13 * np.sin(u * 2.2) + 0.01 * k), 0.06 - 0.62 * u ** 1.4 + 0.02 * np.sin(k), -0.04 - 0.03 * np.cos(k * 1.3) - 0.03 * u], 1)
            parts.append(strand(p, 0.024))
    p, f, uv, n = [], [], [], 0
    for a, b, c in parts:
        p.append(a), f.append(b + n), uv.append(c)
        n += len(a)
    return np.concatenate(p), np.concatenate(f), np.concatenate(uv)


def write(path, name="Hair_Twintail"):
    p, f, uv = mesh()
    names = [b[0] for b in BONES]
    heads = np.array([b[1] for b in BONES], float)
    w = gltf.Writer()
    y = np.linspace(0, 1, 64)[:, None, None]
    pic = np.clip(np.array([250, 170, 205]) * (1 - 0.35 * y) + np.array([40, 30, 90]) * 0.35 * y + 14 * np.sin(np.arange(64) * 0.8)[None, :, None], 0, 255).astype(np.uint8)
    pic = np.broadcast_to(pic, (64, 64, 3))
    from fixtures import png
    w.add_mesh(name, p, f, uvs=[uv], png=png(pic), alpha="OPAQUE")
    first = len(w.doc["nodes"])
    for i, (n, at, up) in enumerate(BONES):
        w.doc["nodes"].append({"name": n, "translation": (heads[i] - (heads[names.index(up)] if up else 0)).tolist()})
        if up:
            w.doc["nodes"][first + names.index(up)].setdefault("children", []).append(first + i)
    inv = np.tile(np.eye(4, dtype=np.float32), (len(names), 1, 1))
    inv[:, 3, :3] = -heads
    w.doc["skins"] = [{"joints": list(range(first, first + len(names))), "inverseBindMatrices": w._acc(inv.reshape(-1, 16), "MAT4", 5126, None)}]
    j = np.zeros((len(p), 4), np.uint16)
    j[:, 0] = np.where((p[:, 2] < -0.05) & (p[:, 1] < 1.2), names.index("Hair_Back.001"), np.where(p[:, 2] < -0.05, names.index("Hair_Back"), names.index("Head")))
    wt = np.zeros((len(p), 4), np.float32)
    wt[:, 0] = 1
    at = w.doc["meshes"][0]["primitives"][0]["attributes"]
    at["JOINTS_0"], at["WEIGHTS_0"] = w._acc(j, "VEC4", 5123, None), w._acc(wt, "VEC4", 5126, None)
    node = next(n for n in w.doc["nodes"] if "mesh" in n)
    node["skin"] = 0
    w.doc["scenes"][0]["nodes"].append(first)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    w.save(path)
    return path


if __name__ == "__main__":
    import sys
    write(sys.argv[1])
