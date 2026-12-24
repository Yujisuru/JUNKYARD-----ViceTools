"""Minimal glTF 2.0 binary (.glb) reading and writing: triangle meshes, UV sets, node transforms, and
a base-colour texture. Enough for SixNG's exports (model.glb) and for the previews this tool writes."""
from __future__ import annotations

import io
import json
import os
import re
import struct
from dataclasses import dataclass, field
from urllib.parse import unquote

import numpy as np

_CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


class GltfError(Exception):
    pass


@dataclass
class Primitive:
    mesh_name: str
    mesh_index: int
    material: int | None
    material_name: str | None
    positions: np.ndarray  # world space (n, 3)
    faces: np.ndarray  # (m, 3)
    uvs: dict[int, np.ndarray] = field(default_factory=dict)  # TEXCOORD_n -> (n, 2)
    normals: np.ndarray | None = None
    extras: dict = field(default_factory=dict)
    material_extras: dict = field(default_factory=dict)
    skin: dict = field(default_factory=dict)  # joint name -> (n,) weight of each vertex
    shapes: dict = field(default_factory=dict)  # shape key -> (vertices, (k, 3) moves at 100 %)
    shape_start: dict = field(default_factory=dict)


def _read_glb(data: bytes) -> tuple[dict, bytes]:
    if data[:4] != b"glTF":
        raise GltfError("not a .glb file")
    _magic, version, length = struct.unpack_from("<III", data, 0)
    if version != 2:
        raise GltfError(f"glTF version {version}")
    p = 12
    doc, bin_ = None, b""
    while p < min(length, len(data)):
        clen, ctype = struct.unpack_from("<II", data, p)
        chunk = data[p + 8:p + 8 + clen]
        if ctype == 0x4E4F534A:
            doc = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_ = chunk
        p += 8 + clen
    if doc is None:
        raise GltfError("glb has no JSON chunk")
    return doc, bin_


def _accessor(doc: dict, bin_: bytes, i: int) -> np.ndarray:
    a = doc["accessors"][i]
    ct = _CT[a["componentType"]]
    nc = _NC[a["type"]]
    count = a["count"]
    item = np.dtype(ct).itemsize * nc
    if "bufferView" in a:
        bv = doc["bufferViews"][a["bufferView"]]
        if bv.get("buffer", 0) != 0:
            raise GltfError("only the glb's own buffer is read")
        base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride") or item
        if stride == item:
            arr = np.frombuffer(bin_, ct, count=count * nc, offset=base).reshape(count, nc)
        else:
            raw = np.frombuffer(bin_, np.uint8, count=stride * (count - 1) + item, offset=base)
            rows = np.lib.stride_tricks.as_strided(raw, (count, item), (stride, 1))
            arr = np.ascontiguousarray(rows).view(ct).reshape(count, nc)
        arr = arr.copy()
    else:
        arr = np.zeros((count, nc), ct)
    sp = a.get("sparse")
    if sp:
        n = sp["count"]
        ib = doc["bufferViews"][sp["indices"]["bufferView"]]
        idx = np.frombuffer(bin_, _CT[sp["indices"]["componentType"]], count=n,
                            offset=ib.get("byteOffset", 0) + sp["indices"].get("byteOffset", 0))
        vb = doc["bufferViews"][sp["values"]["bufferView"]]
        vals = np.frombuffer(bin_, ct, count=n * nc, offset=vb.get("byteOffset", 0) + sp["values"].get("byteOffset", 0))
        arr[idx.astype(np.int64)] = vals.reshape(n, nc)
    if a.get("normalized") and ct != np.float32:
        info = np.iinfo(ct)
        arr = np.maximum(arr.astype(np.float32) / info.max, -1.0)
    return arr


def _node_matrix(n: dict) -> np.ndarray:
    if "matrix" in n:
        return np.array(n["matrix"], np.float64).reshape(4, 4).T
    t = np.array(n.get("translation", [0, 0, 0]), np.float64)
    q = np.array(n.get("rotation", [0, 0, 0, 1]), np.float64)
    s = np.array(n.get("scale", [1, 1, 1]), np.float64)
    x, y, z, w = q
    r = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    m = np.eye(4)
    m[:3, :3] = r * s
    m[:3, 3] = t
    return m


def about(path: str) -> dict:
    """What the program that wrote the file says of it (asset.extras)."""
    try:
        with open(path, "rb") as f:
            x = _read_glb(f.read())[0].get("asset", {}).get("extras")
        return x if isinstance(x, dict) else {}
    except (OSError, GltfError, ValueError, KeyError, struct.error):
        return {}


def read(path: str) -> list[Primitive]:
    with open(path, "rb") as f:
        doc, bin_ = _read_glb(f.read())
    meshes = doc.get("meshes", [])
    mats = doc.get("materials", [])
    nodes = doc.get("nodes", [])
    out: list[Primitive] = []
    placed = set()

    def visit(ni: int, parent: np.ndarray) -> None:
        n = nodes[ni]
        m = parent @ _node_matrix(n)
        if "mesh" in n:
            placed.add(n["mesh"])
            # a skinned mesh stands where its joints put it, wherever its node is
            skinned = "skin" in n and any("JOINTS_0" in x.get("attributes", {}) for x in meshes[n["mesh"]].get("primitives", []))
            _add_mesh(n["mesh"], np.eye(4) if skinned else m, n.get("skin") if skinned else None)
        for c in n.get("children", []):
            visit(c, m)

    def _weights(at: dict, skin: int, n: int) -> dict:
        joints = [nodes[j].get("name", f"joint{j}") for j in doc["skins"][skin]["joints"]]
        out_ = {}
        for k in range(4):
            if f"JOINTS_{k}" not in at or f"WEIGHTS_{k}" not in at:
                break
            js = _accessor(doc, bin_, at[f"JOINTS_{k}"]).astype(np.int64)
            w = _accessor(doc, bin_, at[f"WEIGHTS_{k}"]).astype(np.float64)
            w = w / {5121: 255.0, 5123: 65535.0}.get(doc["accessors"][at[f"WEIGHTS_{k}"]]["componentType"], 1.0) if w.max(initial=0) > 1.0 else w
            for c in range(4):
                for j in np.unique(js[:, c][w[:, c] > 0]):
                    if j < len(joints):
                        hit = (js[:, c] == j) & (w[:, c] > 0)
                        out_.setdefault(joints[j], np.zeros(n, np.float32))[hit] += w[hit, c].astype(np.float32)
        return out_

    def _add_mesh(mi: int, m: np.ndarray, skin: int | None = None) -> None:
        me = meshes[mi]
        for prim in me.get("primitives", []):
            if prim.get("mode", 4) != 4:
                continue
            at = prim["attributes"]
            if "POSITION" not in at:
                continue
            pos = _accessor(doc, bin_, at["POSITION"]).astype(np.float64)
            pos = (pos @ m[:3, :3].T + m[:3, 3]).astype(np.float32)
            if "indices" in prim:
                idx = _accessor(doc, bin_, prim["indices"]).reshape(-1).astype(np.uint32)
            else:
                idx = np.arange(len(pos), dtype=np.uint32)
            nrm = None
            if "NORMAL" in at:
                nrm = _accessor(doc, bin_, at["NORMAL"]).astype(np.float64) @ np.linalg.inv(m[:3, :3]).T
                nrm = (nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)).astype(np.float32)
            uvs = {}
            for k, v in at.items():
                if k.startswith("TEXCOORD_"):
                    uvs[int(k.split("_")[1])] = _accessor(doc, bin_, v).astype(np.float32)
            mat = prim.get("material")
            mx = mats[mat].get("extras", {}) if mat is not None and mat < len(mats) else {}
            ex = me.get("extras") if isinstance(me.get("extras"), dict) else {}
            names = ex.get("targetNames") if isinstance(ex.get("targetNames"), list) else []
            shapes, start = {}, {}
            for ti, tg in enumerate(prim.get("targets", [])):
                if "POSITION" not in tg:
                    continue
                dv = _accessor(doc, bin_, tg["POSITION"]).astype(np.float64) @ m[:3, :3].T
                far = np.nonzero(np.abs(dv).max(1) > 1e-6)[0]
                if len(far):
                    nm = str(names[ti]) if ti < len(names) else f"Shape {ti + 1}"
                    shapes[nm] = (far, dv[far].astype(np.float32))
                    start[nm] = float((me.get("weights") or [0] * (ti + 1))[ti]) if ti < len(me.get("weights") or [0] * (ti + 1)) else 0.0
            out.append(Primitive(me.get("name", f"mesh{mi}"), mi, mat,
                                 mats[mat].get("name") if mat is not None and mat < len(mats) else None,
                                 pos, idx.reshape(-1, 3), uvs, nrm, ex, mx if isinstance(mx, dict) else {},
                                 _weights(at, skin, len(pos)) if skin is not None else {}, shapes, start))

    scenes = doc.get("scenes", [])
    roots = scenes[doc.get("scene", 0)]["nodes"] if scenes else [i for i in range(len(nodes))]
    for r in roots:
        visit(r, np.eye(4))
    for mi in range(len(meshes)):  # meshes no node places
        if mi not in placed:
            _add_mesh(mi, np.eye(4))
    return out


def read_skinned(path: str) -> list[dict]:
    """The skinned meshes in their bind space (glTF: a skinned mesh ignores its node's place): positions, faces,
    joint names, and each vertex's joints and weights."""
    with open(path, "rb") as f:
        doc, bin_ = _read_glb(f.read())
    nodes, out = doc.get("nodes", []), []
    for n in nodes:
        if "mesh" not in n or "skin" not in n:
            continue
        joints = [nodes[j].get("name", f"joint{j}") for j in doc["skins"][n["skin"]]["joints"]]
        for prim in doc["meshes"][n["mesh"]].get("primitives", []):
            at = prim["attributes"]
            if prim.get("mode", 4) != 4 or "JOINTS_0" not in at or "WEIGHTS_0" not in at or "indices" not in prim:
                continue
            js, ws = [], []
            for k in range(4):
                if f"JOINTS_{k}" in at and f"WEIGHTS_{k}" in at:
                    js.append(_accessor(doc, bin_, at[f"JOINTS_{k}"]).astype(np.int64))
                    w = _accessor(doc, bin_, at[f"WEIGHTS_{k}"]).astype(np.float64)
                    ct = doc["accessors"][at[f"WEIGHTS_{k}"]]["componentType"]
                    ws.append(w / {5121: 255.0, 5123: 65535.0}.get(ct, 1.0) if w.max(initial=0) > 1.0 else w)
            w = np.concatenate(ws, 1)
            out.append({"positions": _accessor(doc, bin_, at["POSITION"]).astype(np.float64),
                        "faces": _accessor(doc, bin_, prim["indices"]).reshape(-1, 3).astype(np.int64),
                        "joints": joints, "bone_index": np.concatenate(js, 1),
                        "bone_weight": w / np.maximum(w.sum(1, keepdims=True), 1e-12)})
    return out


def read_skeleton(path: str) -> list:
    """The joints of the file's skins: (name, world position in the rest pose, parent joint name)."""
    from .skeleton import Bone
    with open(path, "rb") as f:
        raw = f.read()
    doc, _bin = _read_glb(raw) if raw[:4] == b"glTF" else (json.loads(raw.decode("utf-8")), b"")
    nodes = doc.get("nodes", [])
    joints = set()
    for sk in doc.get("skins", []):
        joints.update(sk.get("joints", []))
    if not joints:
        return []
    parent_of = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent_of[c] = i
    world: dict[int, np.ndarray] = {}

    def w(i: int) -> np.ndarray:
        if i not in world:
            p = parent_of.get(i)
            world[i] = (w(p) if p is not None else np.eye(4)) @ _node_matrix(nodes[i])
        return world[i]

    out = []
    for j in sorted(joints):
        p = parent_of.get(j)
        while p is not None and p not in joints:
            p = parent_of.get(p)
        out.append(Bone(nodes[j].get("name", f"joint{j}"), w(j)[:3, 3].copy(),
                        nodes[p].get("name", f"joint{p}") if p is not None else None))
    return out


class Writer:
    """Builds a .glb: add meshes, optionally with a PNG texture each, then save()."""

    def __init__(self):
        self.doc = {"asset": {"version": "2.0", "generator": "junkyard"}, "scene": 0, "scenes": [{"nodes": []}],
                    "nodes": [], "meshes": [], "accessors": [], "bufferViews": [], "buffers": [],
                    "materials": [], "textures": [], "images": [], "samplers": [{"magFilter": 9729, "minFilter": 9987}]}
        self.bin = io.BytesIO()

    def _view(self, data: bytes, target: int | None = None) -> int:
        while self.bin.tell() % 4:
            self.bin.write(b"\0")
        off = self.bin.tell()
        self.bin.write(data)
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            bv["target"] = target
        self.doc["bufferViews"].append(bv)
        return len(self.doc["bufferViews"]) - 1

    def _acc(self, arr: np.ndarray, typ: str, ct: int, target: int | None, minmax: bool = False) -> int:
        bv = self._view(np.ascontiguousarray(arr).tobytes(), target)
        a = {"bufferView": bv, "componentType": ct, "count": int(arr.shape[0]), "type": typ}
        if minmax:
            a["min"] = arr.min(axis=0).tolist()
            a["max"] = arr.max(axis=0).tolist()
        self.doc["accessors"].append(a)
        return len(self.doc["accessors"]) - 1

    def _image(self, data: bytes) -> int:
        """The texture that shows this PNG or JPEG; the same bytes are stored once."""
        seen = self.__dict__.setdefault("_images", {})
        key = hash(data)
        if key not in seen:
            iv = self._view(data)
            self.doc["images"].append({"bufferView": iv, "mimeType": "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png"})
            self.doc["textures"].append({"source": len(self.doc["images"]) - 1, "sampler": 0})
            seen[key] = len(self.doc["textures"]) - 1
        return seen[key]

    def add_mesh(self, name: str, positions, faces, uvs: list | None = None, normals=None,
                 png: bytes | None = None, color: tuple | None = None, colors=None, double_sided=True,
                 alpha: str | None = None, normal_png: bytes | None = None, extras: dict | None = None) -> None:
        pos = np.asarray(positions, np.float32)
        at = {"POSITION": self._acc(pos, "VEC3", 5126, 34962, True)}
        if normals is not None:
            at["NORMAL"] = self._acc(np.asarray(normals, np.float32), "VEC3", 5126, 34962)
        for i, uv in enumerate(uvs or []):
            at[f"TEXCOORD_{i}"] = self._acc(np.asarray(uv, np.float32), "VEC2", 5126, 34962)
        if colors is not None:
            at["COLOR_0"] = self._acc(np.asarray(colors, np.float32), "VEC4", 5126, 34962)
        idx = self._acc(np.asarray(faces, np.uint32).reshape(-1, 1), "SCALAR", 5125, 34963)
        mat = {"name": name, "doubleSided": double_sided,
               "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.9}}
        if color is not None:
            mat["pbrMetallicRoughness"]["baseColorFactor"] = list(color)
        if png is not None:
            mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": self._image(png)}
            mat["alphaMode"] = alpha or "MASK"
        if normal_png is not None:
            mat["normalTexture"] = {"index": self._image(normal_png)}
        if extras:
            mat["extras"] = extras
        self.doc["materials"].append(mat)
        self.doc["meshes"].append({"name": name, "primitives": [
            {"attributes": at, "indices": idx, "material": len(self.doc["materials"]) - 1}]})
        self.doc["nodes"].append({"name": name, "mesh": len(self.doc["meshes"]) - 1})
        self.doc["scenes"][0]["nodes"].append(len(self.doc["nodes"]) - 1)

    def save(self, path: str) -> None:
        with open(path, "wb") as f:
            f.write(self.bytes())

    def bytes(self) -> bytes:
        while self.bin.tell() % 4:
            self.bin.write(b"\0")
        b = self.bin.getvalue()
        self.doc["buffers"] = [{"byteLength": len(b)}]
        for k in ("textures", "images", "samplers"):
            if not self.doc[k]:
                del self.doc[k]
        j = json.dumps(self.doc, separators=(",", ":")).encode()
        j += b" " * (-len(j) % 4)
        total = 12 + 8 + len(j) + 8 + len(b)
        return (struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(j), 0x4E4F534A) + j
                + struct.pack("<II", len(b), 0x004E4942) + b)


def material_images(path: str, what: str = "baseColorTexture") -> dict[int, bytes]:
    """Material index -> the bytes of its base-colour image (embedded, data URI, or a file beside it). what: or "normalTexture"."""
    import base64
    import os
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] == b"glTF":
        doc, bin_ = _read_glb(raw)
    else:
        doc, bin_ = json.loads(raw.decode("utf-8")), b""
    out: dict[int, bytes] = {}
    for i, m in enumerate(doc.get("materials", [])):
        t = m.get("normalTexture") if what == "normalTexture" else m.get("pbrMetallicRoughness", {}).get(what)
        if t is None:
            continue
        try:
            img = doc["images"][doc["textures"][t["index"]]["source"]]
        except (KeyError, IndexError):
            continue
        data = None
        if "bufferView" in img:
            bv = doc["bufferViews"][img["bufferView"]]
            o = bv.get("byteOffset", 0)
            data = bin_[o:o + bv["byteLength"]]
        elif "uri" in img:
            uri = img["uri"]
            if uri.startswith("data:"):
                data = base64.b64decode(uri.split(",", 1)[1])
            else:
                p = os.path.join(os.path.dirname(path), uri)
                if os.path.exists(p):
                    with open(p, "rb") as f:
                        data = f.read()
        if data:
            out[i] = data
    return out


KEPT = re.compile(r"POSITION|NORMAL|TANGENT|TEXCOORD_\d|COLOR_0|JOINTS_0|WEIGHTS_0")


def slim(path: str, side: int = 1024, root: str | None = None) -> bytes:
    """A .glb with pictures beside it as one light file for the window: pictures inside and at most `side` wide, no facial
    shape keys, animations or extra vertex data. Each mesh's node says which part it is (extras.part: what its name has
    before the "/", as SixNG names a character's parts). root: the folder its pictures may be in, when that isn't its own."""
    from PIL import Image
    with open(path, "rb") as f:
        doc, blob = _read_glb(f.read())
    folder = os.path.realpath(os.path.dirname(os.path.abspath(path)))
    inside = os.path.realpath(root) if root else folder
    out, accessors, views, data = {"asset": {"version": "2.0", "generator": "JUNKYARD"}}, [], [], bytearray()

    def view(raw: bytes, target: int | None = None) -> int:
        while len(data) % 4:
            data.append(0)
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw), **({"target": target} if target else {})})
        data.extend(raw)
        return len(views) - 1

    seen: dict = {}

    def accessor(i: int, target: int | None = None) -> int:
        if i not in seen:
            a = doc["accessors"][i]
            plain = {k: a[k] for k in ("componentType", "type", "count", "normalized", "min", "max") if k in a}
            rows = np.ascontiguousarray(_raw(doc, blob, i))
            width = rows.dtype.itemsize * rows.shape[1]
            if target == 34962 and width % 4:  # each vertex starts on four bytes
                rows = np.pad(rows.view(np.uint8).reshape(len(rows), -1), ((0, 0), (0, 4 - width % 4)))
                accessors.append({**plain, "bufferView": view(rows.tobytes(), target)})
                views[-1]["byteStride"] = rows.shape[1]
            else:
                accessors.append({**plain, "bufferView": view(rows.tobytes(), target)})
            seen[i] = len(accessors) - 1
        return seen[i]

    # pictures: only those the plain material uses
    images, textures, had = [], [], {}

    def texture(ref, clear: bool, flat=(200, 200, 200)):
        if not isinstance(ref, dict) or "index" not in ref:
            return None
        src = doc["textures"][ref["index"]].get("source")
        key = (src, clear)
        if key not in had:
            im = None
            try:
                x = doc["images"][src]
                if "bufferView" in x:
                    bv = doc["bufferViews"][x["bufferView"]]
                    im = Image.open(io.BytesIO(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]))
                elif not str(x.get("uri", "data:")).startswith("data:"):
                    at = os.path.realpath(os.path.join(folder, unquote(x["uri"])))
                    if at.startswith(inside + os.sep):
                        im = Image.open(at)
                if im is not None:
                    im.load()
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                im = None
            if im is None:
                im = Image.new("RGB", (4, 4), flat)
            clear_ = clear and im.mode in ("RGBA", "LA", "PA", "P") and im.convert("RGBA").getchannel("A").getextrema()[0] < 250
            im = im.convert("RGBA" if clear_ else "RGB")
            if max(im.size) > side:
                im.thumbnail((side, side), Image.LANCZOS)
            b = io.BytesIO()
            im.save(b, "PNG", compress_level=3) if clear_ else im.save(b, "JPEG", quality=91, subsampling=0)
            images.append({"mimeType": "image/png" if clear_ else "image/jpeg", "bufferView": view(b.getvalue())})
            textures.append({"source": len(images) - 1})
            had[key] = len(textures) - 1
        return {"index": had[key], **({"texCoord": ref["texCoord"]} if ref.get("texCoord") else {}), **({"scale": ref["scale"]} if "scale" in ref else {})}

    materials = []
    for m in doc.get("materials", []):
        pbr, mode = m.get("pbrMetallicRoughness", {}), m.get("alphaMode", "OPAQUE")
        glass = (m.get("extensions") or {}).get("KHR_materials_transmission", {}).get("transmissionFactor", 0)
        n = {"name": str(m.get("name", "")), "doubleSided": bool(m.get("doubleSided", True)),
             "pbrMetallicRoughness": {k: pbr[k] for k in ("baseColorFactor", "metallicFactor", "roughnessFactor") if k in pbr}}
        if glass > 0.3:  # the wet layer over an eye: a hint of it, not a white shell
            n["alphaMode"], n["pbrMetallicRoughness"] = "BLEND", {"baseColorFactor": [1, 1, 1, 0.08], "metallicFactor": 0, "roughnessFactor": 0.05}
        else:
            if mode != "OPAQUE":
                n["alphaMode"] = mode
                if "alphaCutoff" in m:
                    n["alphaCutoff"] = m["alphaCutoff"]
            for k, clear, flat in (("baseColorTexture", mode != "OPAQUE", (150, 150, 150)), ("metallicRoughnessTexture", False, (0, 200, 0))):
                t = texture(pbr.get(k), clear, flat)
                if t:
                    n["pbrMetallicRoughness"][k] = t
            t = texture(m.get("normalTexture"), False, (128, 128, 255))
            if t:
                n["normalTexture"] = t
            if m.get("emissiveTexture") is None and "emissiveFactor" in m:
                n["emissiveFactor"] = m["emissiveFactor"]
        materials.append(n)

    meshes = []
    for me in doc.get("meshes", []):
        prims = []
        for q in me.get("primitives", []):
            if q.get("mode", 4) != 4 or "POSITION" not in q["attributes"]:
                continue
            p = {"attributes": {k: accessor(v, 34962) for k, v in q["attributes"].items() if KEPT.fullmatch(k)}}
            if "indices" in q:
                p["indices"] = accessor(q["indices"], 34963)
            if "material" in q:
                p["material"] = q["material"]
            prims.append(p)
        meshes.append({"name": str(me.get("name", "")), "primitives": prims})
    nodes = []
    for n in doc.get("nodes", []):
        x = {k: n[k] for k in ("name", "children", "matrix", "translation", "rotation", "scale", "mesh", "skin") if k in n}
        if "mesh" in x:
            if meshes[x["mesh"]]["primitives"]:
                x["extras"] = {"part": (meshes[x["mesh"]]["name"] or str(n.get("name", ""))).split("/")[0].lower()}
            else:
                del x["mesh"]
                x.pop("skin", None)
        nodes.append(x)
    out.update(nodes=nodes, scenes=[{"nodes": s.get("nodes", [])} for s in doc.get("scenes", [])] or [{"nodes": list(range(len(nodes)))}], scene=doc.get("scene", 0))
    if doc.get("skins"):
        out["skins"] = [{"joints": s["joints"], **({"inverseBindMatrices": accessor(s["inverseBindMatrices"])} if "inverseBindMatrices" in s else {})} for s in doc["skins"]]
    used = [i for i, m in enumerate(meshes) if m["primitives"]]
    new = {i: k for k, i in enumerate(used)}
    out["meshes"] = [meshes[i] for i in used]
    for n in nodes:
        if "mesh" in n:
            n["mesh"] = new[n["mesh"]]
    out.update({k: v for k, v in (("materials", materials), ("textures", textures), ("images", images)) if v})
    if not out["meshes"]:
        raise GltfError("there is nothing to show in it")
    out["accessors"], out["bufferViews"], out["buffers"] = accessors, views, [{"byteLength": len(data)}]
    return _pack(out, bytes(data))


def _raw(doc: dict, bin_: bytes, i: int) -> np.ndarray:
    """An accessor's numbers as they are stored."""
    a = dict(doc["accessors"][i])
    a.pop("normalized", None)
    return _accessor({**doc, "accessors": {i: a}}, bin_, i)


def _pack(doc: dict, data: bytes) -> bytes:
    j = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    j += b" " * (-len(j) % 4)
    data += b"\0" * (-len(data) % 4)
    return struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(j) + 8 + len(data)) + struct.pack("<II", len(j), 0x4E4F534A) + j + struct.pack("<II", len(data), 0x004E4942) + data
