"""A made-up game folder for the stand-in vicerpf: three garments, both leads' mould garments, kit files, bodies."""
import json
import os

import kits_fixture as kf
import numpy as np
import part_fixture as pf

from junkyard import body, game, gltf, kits
from junkyard.vicemod import name64


def lead_glb(who, path):
    """The stand-in lead as vicerpf writes one: joints under the game's names and a skinned mesh."""
    b = body.stand_in(who)
    w = gltf.Writer()
    idx = {x.name: i for i, x in enumerate(b.bones)}
    d = np.linalg.norm(b.positions[:, None] - np.array([x.head for x in b.bones])[None], axis=2)
    near = np.argsort(d, 1)[:, :4]
    wt = 1 / (np.take_along_axis(d, near, 1) + 0.02) ** 2
    wt = (wt / wt.sum(1, keepdims=True)).astype(np.float32)
    w.add_mesh("skin", b.positions, b.faces, normals=np.zeros_like(b.positions) + [0, 0, 1])
    at = w.doc["meshes"][0]["primitives"][0]["attributes"]
    at["JOINTS_0"] = w._acc(near.astype(np.uint16), "VEC4", 5123, 34962)
    at["WEIGHTS_0"] = w._acc(wt, "VEC4", 5126, 34962)
    first = len(w.doc["nodes"])
    for x in b.bones:
        p = b.bones[idx[x.parent]].head if x.parent in idx else np.zeros(3)
        w.doc["nodes"].append({"name": x.name, "translation": [float(v) for v in x.head - p], "children": []})
    for i, x in enumerate(b.bones):
        if x.parent in idx:
            w.doc["nodes"][first + idx[x.parent]]["children"].append(first + i)
        else:
            w.doc["scenes"][0]["nodes"].append(first + i)
    for n in w.doc["nodes"][first:]:
        if not n["children"]:
            del n["children"]
    inv = np.repeat(np.eye(4, dtype=np.float32)[None], len(b.bones), 0)
    for i, x in enumerate(b.bones):
        inv[i, 3, :3] = -np.asarray(x.head)
    w.doc["skins"] = [{"joints": list(range(first, first + len(b.bones))), "inverseBindMatrices": w._acc(inv.reshape(-1, 16), "MAT4", 5126, None)}]
    w.doc["nodes"][0]["skin"] = 0
    w.save(path)


def looks(folder):
    """The base colour of two garments' texture sets: plain red cloth, and a print of two colours."""
    from PIL import Image
    plain, two = np.full((64, 64, 3), (190, 40, 40), np.uint8), np.zeros((64, 64, 3), np.uint8)
    plain[::8] = (150, 30, 30)
    two[:, :32], two[:, 32:] = (230, 40, 40), (40, 60, 230)
    out = {}
    skin, hair = np.full((64, 64, 3), (120, 78, 58), np.uint8), np.zeros((64, 64, 4), np.uint8)
    hair[:, 16:40] = (70, 40, 20, 255)  # a card with holes
    for n, img in ((kf.HOODIE, plain), (kf.SHIRT, two), (kf.HEAD, skin), (kf.HAIR, hair), ("hand", np.full((64, 64, 3), (225, 190, 170), np.uint8))):
        out[n.split("_")[0]] = f"files/{n}.png"
        Image.fromarray(img).save(os.path.join(folder, "files", f"{n}.png"))
    return out


def skin_of(who, regions):
    """The stand-in lead's skin as the game has it: the body in one part, the legs in another, each point with its region's number."""
    b = body.stand_in(who)
    out = {}
    for n in game.BODY_PARTS[who][:2]:
        i = 0 if n.startswith("hand") else 1
        f = b.faces[(regions[b.faces] // 256 == i).all(1)]
        use, inv = np.unique(f, return_inverse=True)
        p, r = b.positions[use], regions[use] % 256
        p = np.stack([p[:, 0], -p[:, 2], p[:, 1]], 1)
        out[n] = ((p, np.tile([0.0, 0, 1], (len(p), 1)), np.zeros((len(p), 2)), inv.reshape(-1, 3)), r)
    return out


def make(folder, who=("lucia", "jason"), regions=None, more=()):
    """regions: lead -> the region of each point of the skin; more: records for the main kit file."""
    os.makedirs(os.path.join(folder, "files"))
    parts, archives = [], []

    def add(archive, stem, ends=("+hi", "", "+lo"), skin=None):
        if archive not in archives:
            archives.append(archive)
        for end in ends:
            d, v = pf.make(stem, 2 if end == "" else 1, end != "+lo", 0xEA8D09D0 if end == "+lo" else 0xD5ED50F4, **(dict(mesh=skin[0], regions=skin[1]) if skin else {}))
            f = f"files/{len(parts)}.bin"
            with open(os.path.join(folder, f), "wb") as o:
                o.write(d)
            parts.append({"archive": f"packs.rpf/{archive}.rpf", "name": stem + end, "hash": f"{name64(stem + end):016x}", "virtual": v, "file": f})

    M = "packs/base/models/metapeds_"
    for w in who:
        add(M + "player", game.TEMPLATES[w])
        skins = skin_of(w, regions[w]) if regions else {}
        for n in game.BODY_PARTS[w]:
            add(M + ("player" if n.startswith("player") else "hand"), n, ("",), skins.get(n))
        lead_glb(w, os.path.join(folder, "files", f"{w}.glb"))
    for n in (kf.HOODIE, kf.HOODIE_ALT, kf.SHIRT, kf.TANK, kf.TANK_ALT, kf.SHORTS, kf.MASK):
        add(M + n[0], n)
    for n in (kf.HEAD, kf.HAIR):
        add(M + ("head_fr" if n == kf.HEAD else "hair"), n, ("+hi", ""))
    with open(os.path.join(folder, "files", "vicki.xml"), "w", newline="") as f:
        f.write(kf.vicki())
    with open(os.path.join(folder, "files", "kits.xml"), "w", newline="") as f:
        f.write(kf.sample(more=more))
    with open(os.path.join(folder, "files", "own.xml"), "w", newline="") as f:
        f.write(kf.xml([kf.record("aa000001", variants=[kf.variant("Base", kf.nm(kf.HOODIE))]), kf.record("98a3197b", "aa000001", "c0c0c0c0")]))
    xml = {kits.KITS_ENTRY: "files/kits.xml", **{f"{kits.OUTFITS}/{kits.OWN_OUTFIT[w]}": "files/own.xml" for w in who}, f"{kits.OUTFITS}/cs_vicki.zkit": "files/vicki.xml"}
    with open(os.path.join(folder, "fake.json"), "w") as f:
        json.dump({"looks": looks(folder), "archives": archives, "parts": parts, "xml": xml, "bodies": {"female": "files/lucia.glb", "male": "files/jason.glb"}}, f)
    with open(os.path.join(folder, "packs.rpf"), "wb") as f:
        f.write(b"stand-in")
    return folder
