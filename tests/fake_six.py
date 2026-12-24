"""A stand-in for sixng.exe: the commands the app runs, answering in its forms. It draws a character out of the app's own
mannequin, with pictures beside the file, a skeleton, facial shape keys and hair, as SixNG writes them."""
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from junkyard import body, gltf, part  # noqa: E402

args = sys.argv[1:]
opt = {}
for k in ("--game", "--work", "--look", "--out", "--bake-res", "--hair-mesh", "--hair-max", "--hair-points", "--shop-item", "--lod", "--limit"):
    if k in args:
        i = args.index(k)
        opt[k] = args[i + 1]
        del args[i:i + 2]
if args[:1] == ["shops"] and "--build" in args:
    args.remove("--build")


def answer(d, code=0):
    print(json.dumps(d))
    sys.exit(code)


def fail(text):
    answer({"ok": False, "error": text}, 1)


with open("asked.txt", "a", encoding="utf-8") as f:
    f.write(" ".join(args) + "\n")
if any(a.startswith("--") for a in args) or os.environ.get("FAKE_SIX_OLD"):
    sys.stderr.write("error: unexpected argument '--hair-mesh' found\n")
    sys.exit(2)
if not os.path.isfile(os.path.join(opt["--game"], "packs.rpf")):
    fail("no packs.rpf")
index = os.path.join(opt["--work"], "index")
has = lambda n: os.path.isfile(os.path.join(index, n))  # noqa: E731
# (slot, file, item code, hair) of two outfits: what tests/kits_fixture.py and the app's list say Vicki wears, and another
SKIN = [("head", "cs_vicki_head_fr1_cau_004_m_full", "ce4dee0e", False), ("eyes", "cs_vicki_eyes_fr1_000", "e76ee9cc", False), ("body upper", "hand_fr1_000_nude_full", "d7ecebfc", False),
        ("body lower", "feet_fr1_000_nude_full", "322b75c7", False), ("hair", "hairlong_fr1_003", "49ac91c5", True)]
VICKI = [SKIN + [("outer", "jackettrack_fr1_001_regular_full", "9bf9244d", False), ("bottom", "pantsjeans_fr1_001_slim_full", "11111111", False)],
         SKIN + [("top", "tanktopcropped_fr1_004_slim_cc_full", "0505c0fb", False), ("bottom", "shortsjeans_fr1_018_slim_lw_short_full", "c679fde8", False), ("feet", "shoesflipflops_fr1_002_full", "2bef8f94", False),
                 ("necklace", "necklacechain_fr1_007_full", "22222222", False)]]


def region(name, p, tall):
    y, ax, t = (p[:, 1] + 1) / tall, np.abs(p[:, 0]), name.replace("cs_vicki_", "").split("_")[0]
    arm = (ax > .19) & (y < .84) & (y > .38) | (ax > .24) & (y > .38)
    return {"head": (y > .84) & ~arm, "hand": (y > .46) & (y < .86) | arm, "feet": y < .5, "eyes": (y > .925) & (y < .945) & (p[:, 2] > .07) & (ax > .015) & (ax < .05), "tanktopcropped": (y > .62) & (y < .83) & ~arm & (ax < .17),
            "shortsjeans": (y > .4) & (y < .56) & ~arm, "shoesflipflops": y < .05, "necklacechain": (y > .8) & (y < .835) & (ax < .09), "jackettrack": (y > .5) & (y < .85) & ((~arm) | (ax < .34) & (y > .6)), "pantsjeans": (y > .05) & (y < .57) & ~arm}[t]


def picture(folder, name, rgb, other=None, size=2048):
    im = np.zeros((64, 64, 3), np.uint8)
    im[:] = rgb
    if other:
        im[::8] = other
    os.makedirs(os.path.join(folder, "textures"), exist_ok=True)
    Image.fromarray(im).resize((size, size), 0).save(os.path.join(folder, "textures", name))
    return "textures/" + name


def write(path, groups, materials, images, bones):
    """groups: [(node name, positions, faces, uv, material, colours, shape keys)]"""
    data, views, acc = bytearray(), [], []

    def add(arr, kind, ct, target=None, lim=False, norm=False):
        while len(data) % 4:
            data.append(0)
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": arr.nbytes, **({"target": target} if target else {})})
        data.extend(arr.tobytes())
        a = {"bufferView": len(views) - 1, "componentType": ct, "count": len(arr), "type": kind}
        if lim:
            a.update(min=arr.min(0).tolist(), max=arr.max(0).tolist())
        if norm:
            a["normalized"] = True
        acc.append(a)
        return len(acc) - 1

    n = len(bones)
    nodes = [{"name": b, "translation": [0, 0, 0], **({"children": list(range(1, n))} if i == 0 and n > 1 else {})} for i, b in enumerate(bones)]
    ibm = add(np.repeat(np.eye(4, dtype=np.float32)[None], n, 0).reshape(-1, 16), "MAT4", 5126)
    meshes, tops = [], []
    for name, p, f, uv, mat, col, keys in groups:
        used, inv = np.unique(f, return_inverse=True)
        q, nr = p[used].astype(np.float32), part.vertex_normals(p, f)[used].astype(np.float32)
        at = {"POSITION": add(q, "VEC3", 5126, 34962, True), "NORMAL": add(nr, "VEC3", 5126, 34962), "TEXCOORD_0": add(np.zeros((len(q), 2), np.float32), "VEC2", 5126, 34962), "TEXCOORD_1": add(uv[used].astype(np.float32), "VEC2", 5126, 34962),
              "_REGION": add(np.zeros((len(q), 4), np.uint8), "VEC4", 5121, 34962, norm=True), "JOINTS_0": add(np.zeros((len(q), 4), np.uint8), "VEC4", 5121, 34962),
              "WEIGHTS_0": add(np.tile(np.array([255, 0, 0, 0], np.uint8), (len(q), 1)), "VEC4", 5121, 34962, norm=True)}
        if col is not None:
            at["COLOR_0"] = add(np.tile(np.array(col, np.uint8), (len(q), 1)), "VEC4", 5121, 34962, norm=True)
        prim = {"attributes": at, "indices": add(inv.reshape(-1, 1).astype(np.uint32), "SCALAR", 5125, 34963), "mode": 4, "material": mat}
        me = {"name": f"{name}/{len(meshes)}", "primitives": [prim]}
        if keys:
            idx, val = add(np.arange(min(9, len(q)), dtype=np.uint16).reshape(-1, 1), "SCALAR", 5123), add(np.ones((min(9, len(q)), 3), np.float32), "VEC3", 5126)
            i, v = acc.pop(idx), acc.pop(val - 1)
            acc.append({"componentType": 5126, "count": len(q), "type": "VEC3", "sparse": {"count": i["count"], "indices": {"bufferView": i["bufferView"], "componentType": 5123}, "values": {"bufferView": v["bufferView"]}}})
            prim["targets"] = [{"POSITION": len(acc) - 1}] * keys
            me["weights"] = [0] * keys
            me["extras"] = {"targetNames": [f"face_{k:03d}" for k in range(keys)]}
        meshes.append(me)
        nodes.append({"name": me["name"], "mesh": len(meshes) - 1, "skin": 0})
        nodes.append({"name": name, "children": [len(nodes) - 1]})
        tops.append(len(nodes) - 1)
    nodes.append({"name": "root", "children": [0, *tops]})
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [len(nodes) - 1]}], "nodes": nodes, "meshes": meshes, "materials": materials, "skins": [{"joints": list(range(n)), "inverseBindMatrices": ibm, "skeleton": 0}],
           "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": len(data)}]}
    if images:
        doc.update(images=[{"uri": u} for u in images], textures=[{"source": i} for i in range(len(images))])
    j = json.dumps(doc).encode()
    j += b" " * (-len(j) % 4)
    data += b"\0" * (-len(data) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(j) + len(data)) + struct.pack("<II", len(j), 0x4E4F534A) + j + struct.pack("<II", len(data), 0x004E4942) + data)


if args[0] == "index":
    os.makedirs(index, exist_ok=True)
    for i in range(3):
        sys.stderr.write(json.dumps({"event": "progress", "stage": f"{args[1]}:scan", "done": i, "total": 2, "pct": i * 50.0}) + "\n")
    open(os.path.join(index, args[1] + ".json"), "w").close()
    answer({"ok": True, "indexed": []})
if args[0] == "texture-users":
    if not has("packs.json"):
        fail("packs.rpf is not indexed yet, or the index is from an older version (run `sixng index packs.rpf`)")
    open(os.path.join(index, "texture_users.jsonl.gz"), "w").close()
    answer({"ok": True})
if not has("texture_users.jsonl.gz"):
    fail("texture-users index (x): not found; build it with `sixng texture-users` (Textures tab, Build index)")
COLOURS = {"head": (196, 138, 110), "hand": (190, 132, 104), "feet": (190, 132, 104), "eyes": (70, 110, 60), "tanktopcropped": (240, 120, 170), "shortsjeans": (60, 80, 130), "shoesflipflops": (240, 220, 90), "necklacechain": (230, 190, 90), "jackettrack": (40, 130, 80), "pantsjeans": (50, 60, 90)}
ITEMS = {c: n for o in VICKI for s, n, c, h in o if not h and s not in ("head", "eyes", "body upper", "body lower")}
if args[0] == "shops":
    open(os.path.join(index, "shops_v1.json"), "w").close()
    answer({"ok": True, "items": []})
if args[0] == "extract":  # one garment; its pictures are in a folder that all exports share, as SixNG's are
    code, out = opt["--shop-item"], opt["--out"]
    if os.environ.get("FAKE_SIX_WAIT"):
        import time
        time.sleep(float(os.environ["FAKE_SIX_WAIT"]))
    if code == "00000bad":
        fail(f'--shop-item "{code}" ("Gone") has no standalone mesh drawable')
    if code not in ITEMS:
        fail(f'--shop-item "{code}": no catalog item found in shops catalog')
    if os.environ.get("FAKE_SIX_SLOW") == code:
        import time
        time.sleep(30)
    name = ITEMS[code]
    b, kind = body.stand_in("lucia"), name.split("_")[0]
    at = os.path.join(out, "models", "packs", name)
    os.makedirs(at)
    q = b.positions + part.vertex_normals(b.positions, b.faces) * .006
    m = region(name, b.positions, 1.71)
    img = "../../../" + picture(out, f"{kind}.png", COLOURS[kind], (250, 250, 250))
    write(os.path.join(at, "model.glb"), [(name, q, b.faces[m[b.faces].all(1)], np.c_[b.positions[:, 0] * 2, b.positions[:, 1] * 2], 0, None, 0)],
          [{"name": f"{name}/0", "doubleSided": True, "pbrMetallicRoughness": {"baseColorTexture": {"index": 0, "texCoord": 1}, "metallicFactor": 0.0, "roughnessFactor": 0.6}}], [img], ["SKEL_ROOT", "SKEL_Head"])
    answer({"ok": True, "result": {"exported": 1}})
model = args[1]
if model not in ("cs_vicki", "cs_mandy", "cs_kid", "0x1154cd7a", "player_story000_00"):
    fail(f"{model} is not in the game's outfit list, and no wardrobe names its head")
looks = VICKI if model != "cs_kid" else [[("head", "head_fk1_000", "0", False)]]
if args[0] == "ped-look":
    answer({"ok": True, "look": {"model": model, "resource": "x", "outfits": [{"id": "0", "label": "x", "parts": [{"slot": a, "drawable": b, "item": c, "strands": d} for a, b, c, d in o]} for o in looks]}})
if args[0] == "outfit":
    if os.environ.get("FAKE_SIX_SLOW") == model:
        import time
        time.sleep(30)
    b = body.stand_in("lucia")
    p, f = b.positions, b.faces
    nr = part.vertex_normals(p, f)
    out, folder = opt["--out"], os.path.dirname(opt["--out"])
    colours = COLOURS
    mats, imgs, groups = [], [], []
    for slot, name, _c, hair in looks[int(opt["--look"])]:
        if hair:
            continue
        kind = name.replace("cs_vicki_", "").split("_")[0]
        skin = kind in ("head", "hand", "feet")
        q = p + nr * (0 if skin else .003 if kind == "eyes" else .006)
        imgs += [picture(folder, f"{kind}.png", colours[kind], None if skin or kind == "eyes" else tuple(int(v * .8) for v in colours[kind])), picture(folder, f"{kind}_n.png", (128, 128, 255), size=256)]
        mats.append({"name": f"{name}/0", "doubleSided": True, "pbrMetallicRoughness": {"baseColorTexture": {"index": len(imgs) - 2, "texCoord": 1}, "metallicFactor": 0.0, "roughnessFactor": 0.6}, "normalTexture": {"index": len(imgs) - 1, "texCoord": 1}})
        m = region(name, p, 1.71)
        twin = name.replace("_full", "_undertshirt") if kind == "tanktopcropped" else name
        groups.append((twin, q, f[m[f].all(1)], np.c_[p[:, 0] * 2, p[:, 1] * 2], len(mats) - 1, None, 3 if kind == "head" else 0))
    write(out, groups, mats, imgs, ["SKEL_ROOT", "SKEL_Head"])
    m = region("head", p, 1.71) & ((p[:, 1] + 1) / 1.71 > .9) & ((p[:, 2] < .04) | ((p[:, 1] + 1) / 1.71 > .965))
    write(re.sub(r"\.glb$", ".hair.glb", out), [("hair_1a2b", p + nr * .02 * (1 + .3 * np.sin(p[:, [0]] * 300)), f[m[f].all(1)], np.zeros((len(p), 2)), 0, (52, 24, 12, 255), 0)], [{"name": "hair_crossed", "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0, "roughnessFactor": .55}}], [], ["SKEL_ROOT", "SKEL_Head"])
    answer({"ok": True, "result": {"name": model}})
fail("unknown")
