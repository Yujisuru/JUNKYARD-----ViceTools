"""Cyberpunk 2077 mods made up for the tests: the files' own format written from scratch, with simple shapes. Nothing in them is from the game or
from anybody's mod."""
from __future__ import annotations

import io
import os
import struct

import numpy as np
from PIL import Image

from junkyard import red


def kraken(d: bytes) -> bytes:
    """Kraken's own way to keep blocks as they are."""
    return b"".join(b"\xcc\x06" + d[i:i + 0x40000] for i in range(0, len(d), 0x40000))


def kark(d: bytes) -> bytes:
    return b"KARK" + struct.pack("<I", len(d)) + kraken(d)


class Ref(str):
    pass


def many(n: int) -> bytes:
    """A number in as few bytes as it needs."""
    out = [n & 0x3F | (0x40 if n > 0x3F else 0)]
    n >>= 6
    while n:
        out.append(n & 0x7F | (0x80 if n > 0x7F else 0))
        n >>= 7
    return bytes(out)


def text(s: str) -> bytes:
    d = s.encode()
    n = many(len(d))
    return bytes([n[0] | 0x80]) + n[1:] + d


class Cr2w:
    """Objects are (class, [(name, type, value), ...]); a handle is a number of `objects`, a buffer a number of `buffers`."""

    def __init__(self):
        self.names, self.imports, self.objects, self.after = [""], [], [], {}  # after: bytes that follow an object's fields

    def n(self, s: str) -> int:
        if s not in self.names:
            self.names.append(s)
        return self.names.index(s)

    def ref(self, p: str) -> int:
        if not p:
            return 0
        if p not in self.imports:
            self.imports.append(p)
        return self.imports.index(p) + 1

    def fields(self, rows) -> bytes:
        out = b"\0"
        for name, kind, v in rows:
            d = self.value(kind, v)
            out += struct.pack("<HHI", self.n(name), self.n(kind), len(d) + 4) + d
        return out + b"\0\0"

    def value(self, kind: str, v) -> bytes:
        if kind in red.NUMBERS:
            return struct.pack("<" + red.NUMBERS[kind], v)
        if kind == "CName":
            return struct.pack("<H", self.n(v))
        if kind.startswith(("rRef:", "raRef:")):
            return struct.pack("<H", self.ref(v))
        if kind.startswith("handle:"):
            return struct.pack("<i", v + 1)
        if kind.startswith("array:"):
            return struct.pack("<I", len(v)) + b"".join(self.value(kind[6:], x) for x in v)
        if kind.startswith("static:"):
            return struct.pack("<I", len(v)) + b"".join(self.value(kind.split(",", 1)[1], x) for x in v)
        if kind == "[3]Float":
            return struct.pack("<I3f", 3, *v)
        if kind == "String":
            return text(v)
        if kind == "DataBuffer":
            return struct.pack("<I", (v + 1) ^ 0x80000000)
        if kind == "serializationDeferredDataBuffer":
            return struct.pack("<H", v + 1)
        if isinstance(v, str):  # one of an enumeration
            return struct.pack("<H", self.n(v))
        return self.fields(v)

    def add(self, cls: str, rows, values=None) -> int:
        self.n(cls)
        self.objects.append((cls, rows, values))
        return len(self.objects) - 1

    def bytes(self) -> bytes:
        body = []
        for i, (cls, rows, values) in enumerate(self.objects):
            d = self.fields(rows) + self.after.get(i, b"")
            if values is not None:
                d += struct.pack("<I", len(values))
                for name, kind, v in values:
                    x = struct.pack("<HH", self.n(name), self.n(kind)) + self.value(kind, v)
                    d += struct.pack("<i", len(x) + 4) + x
            body.append(d)
        text, spots = b"", {}
        for s in self.names + self.imports:
            spots.setdefault(s, len(text))
            if spots[s] == len(text):
                text += s.encode() + b"\0"
        at = 160
        tables = [(at, len(text), 0)]
        at += len(text)
        names = b"".join(struct.pack("<II", spots[s], 0) for s in self.names)
        tables.append((at, len(self.names), 0))
        at += len(names)
        imports = b"".join(struct.pack("<IHH", spots[s], 0, 0) for s in self.imports)
        tables.append((at, len(self.imports), 0))
        at += len(imports)
        tables.append((at, 0, 0))
        tables.append((at, len(body), 0))
        at += 24 * len(body)
        exports = b""
        for (cls, _r, _v), d in zip(self.objects, body):
            exports += struct.pack("<HHIIIII", self.n(cls), 0, 0, len(d), at, 0, 0)
            at += len(d)
        tables += [(at, 0, 0)] * 5
        return b"CR2W" + struct.pack("<IIQIIIII", 195, 0, 0, 0, at, at, 0, 1) + b"".join(struct.pack("<III", *t) for t in tables) + text + names + imports + exports + b"".join(body)


# --- files ---------------------------------------------------------------------------------------------------------------

BONES = {"Hips": (0, 0.95, -0.01), "Spine": (0, 1.05, -0.03), "Spine1": (0, 1.12, -0.03), "Spine2": (0, 1.22, -0.04), "Spine3": (0, 1.34, -0.05), "Neck": (0, 1.49, -0.07), "Head": (0, 1.63, -0.04)}
for _s, _x in (("Left", 1), ("Right", -1)):
    BONES |= {f"{_s}Shoulder": (_x * 0.03, 1.45, -0.05), f"{_s}Arm": (_x * 0.17, 1.45, -0.05), f"{_s}ForeArm": (_x * 0.35, 1.23, -0.02), f"{_s}Hand": (_x * 0.46, 1.08, 0.15), f"{_s}UpLeg": (_x * 0.09, 0.95, -0.01),
              f"{_s}Leg": (_x * 0.12, 0.51, -0.04), f"{_s}Foot": (_x * 0.16, 0.09, -0.1), f"{_s}ToeBase": (_x * 0.18, 0.02, 0.05)}
BONES |= {"l_elbow_back_mscl_JNT": (0.36, 1.22, -0.04), "r_elbow_back_mscl_JNT": (-0.36, 1.22, -0.04), "l_J_jaw_rowB_0_JNT": (0.04, 1.6, 0.02)}


def back(v) -> np.ndarray:
    """glTF's axes -> the game's."""
    v = np.asarray(v, float)
    return np.stack([-v[:, 0], v[:, 2], v[:, 1]], 1)


def tube(p, q, r0, r1, rings=10, sides=20, flat=0.7):
    """A sleeve of cloth from p to q -> points, triangles that face out, texture places."""
    p, q = np.asarray(p, float), np.asarray(q, float)
    d = (q - p) / np.linalg.norm(q - p)
    a = np.cross(d, [0, 0, 1.0])
    a = a / np.linalg.norm(a)
    b = np.cross(d, a)
    t, u = np.repeat(np.linspace(0, 1, rings), sides + 1), np.tile(np.linspace(0, 1, sides + 1), rings)
    r = r0 + (r1 - r0) * t
    pts = p + (q - p) * t[:, None] + (a * np.cos(u * 2 * np.pi)[:, None] + b * np.sin(u * 2 * np.pi)[:, None] * flat) * r[:, None]
    i = (np.arange(rings - 1)[:, None] * (sides + 1) + np.arange(sides)).reshape(-1)
    f = np.concatenate([np.stack([i, i + 1, i + sides + 1], 1), np.stack([i + 1, i + sides + 2, i + sides + 1], 1)])
    n = np.cross(pts[f[:, 1]] - pts[f[:, 0]], pts[f[:, 2]] - pts[f[:, 0]])
    mid = pts[f].mean(1)
    axis = p + ((mid - p) @ d)[:, None] * d
    if (n * (mid - axis)).sum() < 0:
        f = f[:, ::-1]
    return pts, f, np.stack([u, t], 1)


def instance(base: str, values, mask=False) -> bytes:
    c = Cr2w()
    c.add("CMaterialInstance", [("baseMaterial", "rRef:IMaterial", base)] + ([("enableMask", "Bool", True)] if mask else []), values)
    return c.bytes()


def layered(setup: str, mask: str, normal: str = "") -> bytes:
    return instance("engine\\materials\\multilayered.mt", [("MultilayerSetup", "rRef:Multilayer_Setup", setup), ("MultilayerMask", "rRef:Multilayer_Mask", mask)] + ([("GlobalNormal", "rRef:ITexture", normal)] if normal else []))


def mesh(chunks, bones, looks, materials, outside=(), far=True) -> tuple[bytes, list[bytes]]:
    """chunks: (points, triangles, uvs, {bone: weights}); looks: {appearance: [material of each chunk]}, [] for one made after the first;
    materials: {name: a material's file}; outside: names of materials that are files of their own -> their path."""
    c, names = Cr2w(), list(bones)
    pts = np.concatenate([back(x[0]) for x in chunks])
    lo, hi = pts.min(0), pts.max(0)
    scale, move = np.maximum((hi - lo) / 2, 1e-4), (hi + lo) / 2
    data, infos, index = b"", [], b""
    levels = [(x, 1) for x in chunks] + ([(chunks[0], 2)] if far else [])  # the last one is for a distance
    for (p, f, uv, skin), lod in levels:
        q = np.round((back(p) - move) / scale * 32767).astype("<i2")
        w = np.stack([np.asarray(skin.get(n, np.zeros(len(p)))) for n in names], 1)
        top = np.argsort(-w, axis=1)[:, :4]
        ww = np.take_along_axis(w, top, 1)
        ww = np.round(ww / np.maximum(ww.sum(1, keepdims=True), 1e-9) * 255).astype(np.uint8)
        row = np.concatenate([q.view(np.uint8).reshape(len(p), 6), np.zeros((len(p), 2), np.uint8), top.astype(np.uint8), ww], 1)
        at0 = len(data)
        data += row.tobytes()
        at1 = len(data)
        data += np.asarray(uv, "<f2").tobytes()
        el = [[("usage", "GpuWrapApiVertexPackingEStreamType", "PS_SkinIndices")], [("usage", "x", "PS_SkinWeights")], [("usage", "x", "PS_TexCoord"), ("streamIndex", "Uint8", 1)]]
        infos.append([("chunkVertices", "rendVertexBufferChunk", [("vertexLayout", "GpuWrapApiVertexLayoutDesc", [("elements", "static:32,GpuWrapApiVertexPackingPackingElement", [[]] + el), ("slotStrides", "static:8,Uint8", [16, 4])]),
                                                                  ("byteOffsets", "static:5,Uint32", [at0, at1])]),
                      ("chunkIndices", "rendIndexBufferChunk", [("teOffset", "Uint32", len(index))]), ("numIndices", "Uint32", f.size), ("numVertices", "Uint16", len(p)), ("lodMask", "Uint8", lod)])
        index += np.asarray(f)[:, [1, 0, 2]].astype("<u2").tobytes()
    start = len(data)
    vec = lambda v, w=0.0: [("X", "Float", float(v[0])), ("Y", "Float", float(v[1])), ("Z", "Float", float(v[2])), ("W", "Float", w)]  # noqa: E731
    rig = []
    for n in names:
        at = back([bones[n]])[0]
        m = np.eye(4)
        m[3, :3] = -at  # rows, as the game keeps them, of the way from the mesh to the bone
        rig.append([(k, "Vector4", [(a, "Float", float(x)) for a, x in zip("XYZW", m[i])]) for i, k in enumerate("XYZW")])
    entries, raw, heads, others = [], b"", [], []
    for n, d in materials.items():
        entries.append([("name", "CName", n), ("index", "Uint16", len(heads)), ("isLocalInstance", "Bool", True)])
        heads.append([("offset", "Uint32", len(raw)), ("size", "Uint32", len(d))])
        raw += d
    for n, p in dict(outside).items():
        entries.append([("name", "CName", n), ("index", "Uint16", len(others))])
        others.append(p)
    count = len(infos)
    c.add("CMesh", [("appearances", "array:handle:meshMeshAppearance", [2 + i for i in range(len(looks))]), ("boneNames", "array:CName", names), ("boneRigMatrices", "array:Matrix", rig),
                    ("externalMaterials", "array:raRef:IMaterial", others), ("localMaterialBuffer", "meshMeshMaterialBuffer", [("rawData", "DataBuffer", 1), ("rawDataHeaders", "array:meshLocalMaterialHeader", heads)]),
                    ("materialEntries", "array:CMeshMaterialEntry", entries), ("renderResourceBlob", "handle:IRenderResourceBlob", 1)])
    c.add("rendRenderMeshBlob", [("header", "rendRenderMeshBlobHeader", [("indexBufferOffset", "Uint32", start), ("quantizationOffset", "Vector4", vec(move)), ("quantizationScale", "Vector4", vec(scale)), ("renderChunkInfos", "array:rendChunk", infos)]),
                                 ("renderBuffer", "DataBuffer", 0)])
    for n, mats in looks.items():
        c.add("meshMeshAppearance", ([("name", "CName", n)] if n != "default" else []) + ([("chunkMaterials", "array:CName", mats + mats[:1] * (count - len(mats)) if far else mats)] if mats else []))
    return c.bytes(), [kark(data + index), raw or b"\0"]


def picture(img: np.ndarray, gamma=True) -> tuple[bytes, list[bytes]]:
    """(h, w, 4) -> a texture, block-compressed by Pillow, with a smaller copy."""
    def dxt(a):
        b = io.BytesIO()
        Image.fromarray(a).save(b, "DDS", pixel_format="DXT5")
        return b.getvalue()[128:]
    h, w = img.shape[:2]
    big, small = dxt(img), dxt(np.asarray(Image.fromarray(img).resize((w // 2, h // 2))))
    c = Cr2w()
    c.add("CBitmapTexture", [("width", "Uint32", w), ("height", "Uint32", h), ("setup", "STextureGroupSetup", [("compression", "ETextureCompression", "TCM_DXTAlpha"), ("isGamma", "Bool", gamma)]),
                             ("renderTextureResource", "rendRenderTextureResource", [("renderResourceBlobPC", "handle:IRenderResourceBlob", 1)])])
    mip = lambda at, n, wide: [("layout", "x", [("rowPitch", "Uint32", wide)]), ("placement", "x", [("offset", "Uint32", at), ("size", "Uint32", n)])]  # noqa: E731
    c.add("rendRenderTextureBlobPC", [("header", "rendRenderTextureBlobHeader", [("sizeInfo", "x", [("width", "Uint16", w), ("height", "Uint16", h)]), ("mipMapInfo", "array:x", [mip(0, len(big), w * 4), mip(len(big), len(small), w * 2)])]),
                                      ("textureData", "serializationDeferredDataBuffer", 0)])
    return c.bytes(), [kark(big + small)]


def setup(layers) -> tuple[bytes, list[bytes]]:
    """layers: (paint's file, colour's name, opacity)"""
    c = Cr2w()
    c.add("Multilayer_Setup", [("layers", "array:Multilayer_Layer", [[("material", "rRef:Multilayer_LayerTemplate", p), ("colorScale", "CName", s), ("opacity", "Float", o)] for p, s, o in layers])])
    return c.bytes(), []


def template(colours) -> tuple[bytes, list[bytes]]:
    c = Cr2w()
    c.add("Multilayer_LayerTemplate", [("overrides", "Multilayer_LayerTemplateOverrides", [("colorScale", "array:Multilayer_LayerTemplateOverridesColor", [[("n", "CName", n), ("v", "[3]Float", v)] for n, v in colours.items()])])])
    return c.bytes(), []


def masks(layers: np.ndarray, tile=16) -> tuple[bytes, list[bytes]]:
    """(k, h, w) of 0 or 255 -> a layered mask: the tiles that aren't empty in one atlas of BC4 blocks."""
    k, h, w = layers.shape
    wide, tall, pad = w // tile, h // tile, tile + 2
    per = 512 // pad
    tiles, params = [], []
    table = np.zeros((wide * tall + wide // 2 * (tall // 2), 2), np.uint32)  # and the coarser map after it, with nothing in it
    for y in range(tall):
        for x in range(wide):
            here = layers[:, y * tile:(y + 1) * tile, x * tile:(x + 1) * tile]
            bits, first = 0, len(params)
            for i in range(k):
                if here[i].any():
                    bits |= 1 << i
                    n = len(tiles)
                    tiles.append(np.pad(here[i], 1, mode="edge"))
                    params.append(n % per | n // per << 10)
            table[y * wide + x] = first, bits
    atlas = np.zeros(((len(tiles) + per - 1) // per * pad + 3 & ~3, 512), np.uint8)
    for n, t in enumerate(tiles):
        atlas[n // per * pad:n // per * pad + pad, n % per * pad:n % per * pad + pad] = t
    start = table.size
    table[:, 0] += start
    bc4 = b""
    for y in range(0, atlas.shape[0], 4):
        for x in range(0, 512, 4):
            b, code = atlas[y:y + 4, x:x + 4].reshape(-1), 0
            for i, v in enumerate(b):
                code |= int(v < 128) << (3 * i)
            bc4 += struct.pack("<BB", 255, 0) + code.to_bytes(6, "little")
    c = Cr2w()
    c.add("Multilayer_Mask", [("renderResourceBlob", "rendRenderMultilayerMaskResource", [("renderResourceBlobPC", "handle:IRenderResourceBlob", 1)])])
    num = lambda **kw: [(a, "Uint32", int(b)) for a, b in kw.items()]  # noqa: E731
    c.add("rendRenderMultilayerMaskBlobPC", [("header", "rendRenderMultilayerMaskBlobHeader", num(atlasWidth=512, atlasHeight=atlas.shape[0], numLayers=k, maskWidth=w, maskHeight=h, maskWidthLow=w // 2, maskHeightLow=h // 2, maskTileSize=tile)),
                                             ("atlasData", "serializationDeferredDataBuffer", 0), ("tilesData", "serializationDeferredDataBuffer", 1)])
    return c.bytes(), [kark(bc4), np.concatenate([table.reshape(-1), np.array(params, np.uint32)]).astype("<u4").tobytes()]


def archive(path: str, files: dict, named: bool | str = True) -> str:
    """files: {path: bytes or (bytes, [buffers])}. named: with the list of paths that WolvenKit adds ("packed": compressed)."""
    names = b"".join(p.encode() + b"\0" for p in files)
    foot = b""
    if named:
        d, size = names, len(names)
        if named == "packed":  # the names in a block that is kept as it is, then two stretches of zeros in four bytes each
            d, size = kraken(names.ljust(0x40000, b"\0")) + b"\x8c\x06" + b"\x07\xff\xff\0" * 2, 0x80000
        packed = len(d)
        foot = struct.pack("<4sIIII", b"SRXL", 1, size, packed, len(files)) + d
    out, segs, rows = bytearray(red.HEADER), [], []
    out += foot
    for p, d in files.items():
        d, bufs = d if isinstance(d, tuple) else (d, [])
        first = len(segs)
        for i, x in enumerate([d, *bufs]):
            z = kark(x) if i == 0 else x
            segs.append((len(out), len(z), len(x)))
            out += z
        rows.append((red.path_hash(p), 0, len(bufs), first, len(segs), 0, 0))
    at = len(out)
    index = struct.pack("<IIQIII", 8, 0, 0, len(rows), len(segs), 0) + b"".join(struct.pack("<QqIIIII", *r) + bytes(20) for r in rows) + b"".join(struct.pack("<QII", *s) for s in segs)
    out += index
    out[:44] = struct.pack("<4sIQIQIQI", b"RDAR", 12, at, len(index), 0, 0, len(out), len(foot))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(out)
    return path


# --- a mod ---------------------------------------------------------------------------------------------------------------

HOME = "someone\\neon_set\\"
CLOTH = "base\\surfaces\\materials\\fabric\\nylon\\nylon_01_30.mltemplate"
STEEL = "base\\surfaces\\materials\\metal\\steel\\steel_01.mltemplate"
MINE = HOME + "paints\\satin.mltemplate"


def _skin(p, names):
    """Weights by the nearest of some bones."""
    d = np.stack([np.linalg.norm(p - BONES[n], axis=1) for n in names], 1)
    w = 1 / np.maximum(d, 0.02) ** 4
    w /= w.sum(1, keepdims=True)
    return {n: w[:, i] for i, n in enumerate(names)}


def _join(parts, names):
    pts, fs, uv, off = [], [], [], 0
    for p, f, u in parts:
        pts.append(p)
        fs.append(f + off)
        uv.append(u)
        off += len(p)
    p = np.concatenate(pts)
    return p, np.concatenate(fs), np.concatenate(uv), _skin(p, names)


def jacket(wider=1.0):
    B = BONES
    arms = [tube(B[f"{s}Arm"], B[f"{s}Hand"], 0.075, 0.05, 14) for s in ("Left", "Right")]
    return _join([tube((0, 1.5, -0.04), (0, 0.98, -0.01), 0.17 * wider, 0.19 * wider, 24, 28)] + arms,
                 ["Hips", "Spine", "Spine1", "Spine2", "Spine3", "LeftShoulder", "RightShoulder", "LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand", "RightHand", "l_elbow_back_mscl_JNT", "r_elbow_back_mscl_JNT"])


def trousers():
    return _join([tube((s * 0.09, 1.0, -0.01), (s * 0.15, 0.12, -0.08), 0.12, 0.07, 20, 20, 1.0) for s in (1, -1)], ["Hips", "LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg", "LeftFoot", "RightFoot"])


def boots():
    return _join([tube((s * 0.16, 0.3, -0.1), (s * 0.17, 0.01, -0.02), 0.06, 0.09, 8, 16, 1.4) for s in (1, -1)], ["LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase"])


def zones(h=128, w=128) -> np.ndarray:
    m = np.zeros((3, h, w), np.uint8)
    m[0] = 255
    m[1, :h // 4] = 255
    m[2, :, w // 2:w // 2 + 16] = 255
    return m


def table(rows: list[list[str]], cooked: bool) -> tuple[bytes, list[bytes]]:
    """A .csv: as a mod's maker saves it, or as the game keeps it (the rows after the object's fields)."""
    c = Cr2w()
    c.add("C2dArray", [("headers", "array:String", ["name", "path", "preload"]), ("data", "array:array:String", [] if cooked else rows)])
    if cooked:
        c.after[0] = many(3) + b"".join(text(x) for x in ("name", "path", "preload")) + many(len(rows)) + b"".join(many(len(r)) + b"".join(text(x) for x in r) for r in rows)
    return c.bytes(), []


def words(rows: dict[str, str]) -> tuple[bytes, list[bytes]]:
    """A mod's texts: key -> text."""
    c = Cr2w()
    c.add("JsonResource", [("root", "handle:ISerializable", 1)])
    c.add("localizationPersistenceOnScreenEntries", [("entries", "array:localizationPersistenceOnScreenEntry", [[("primaryKey", "Uint64", 0), ("secondaryKey", "String", k), ("femaleVariant", "String", v), ("maleVariant", "String", "")] for k, v in rows.items()])])
    return c.bytes(), []


def atlas(picture_: str, parts: dict[str, tuple]) -> tuple[bytes, list[bytes]]:
    """parts: name -> (left, top, right, bottom), 0 to 1"""
    c = Cr2w()
    rows = [[("partName", "CName", n), ("clippingRectInUVCoords", "RectF", [(k, "Float", v) for k, v in zip(("Left", "Top", "Right", "Bottom"), r)])] for n, r in parts.items()]
    c.add("inkTextureAtlas", [("activeTexture", "inkTextureType", "StaticTexture"), ("slots", "static:3,inkTextureSlot", [[("texture", "raRef:CBitmapTexture", picture_), ("parts", "array:inkTextureAtlasMapper", rows)], [], []])])
    return c.bytes(), []


def package(names: list[str], paths: list[str], hashed: bool) -> bytes:
    """The game's other way to keep objects, as far as names and paths go: (.ent and .app have their components in it)."""
    refs, texts = [struct.pack("<Q", red.path_hash(p)) if hashed else p.encode() for p in paths], [n.encode() + b"\0" for n in names]
    at, ref_rows, name_rows, pool = 4 * len(refs), [], [], b""
    for r in refs:
        ref_rows.append(at + len(pool) | len(r) << 23)
        pool += r
    names_at = at + len(pool)
    at, more = names_at + 4 * len(texts), b""
    for t in texts:
        name_rows.append(at + len(more) | min(len(t), 255) << 24)
        more += t
    end = at + len(more)
    head = struct.pack("<BBHIIIIIII", 4, 0, 7, 1, 0, 4 * len(refs), names_at, at, end, end) + struct.pack("<hH", -1, 0)
    return head + struct.pack(f"<{len(ref_rows)}I", *ref_rows) + pool + struct.pack(f"<{len(name_rows)}I", *name_rows) + more


def entity(looks: list[tuple], names=(), meshes=(), hashed=True, app="") -> tuple[bytes, list[bytes]]:
    """An .ent. looks: (name, appearance's name) in the file `app`."""
    c = Cr2w()
    c.add("entEntityTemplate", [("appearances", "array:entTemplateAppearance", [[("name", "CName", n), ("appearanceResource", "raRef:appearanceAppearanceResource", app), ("appearanceName", "CName", a)] for n, a in looks]), ("compiledData", "DataBuffer", 0)])
    return c.bytes(), [kark(package(list(names) or ["entEntity"], list(meshes), hashed))]


def appearance(looks: dict[str, tuple]) -> tuple[bytes, list[bytes]]:
    """An .app. looks: name -> (the entities it is made of, {a component: the mesh's appearance})"""
    c = Cr2w()
    c.add("appearanceAppearanceResource", [("appearances", "array:handle:appearanceAppearanceDefinition", list(range(1, len(looks) + 1)))])
    for n, (parts, over) in looks.items():
        c.add("appearanceAppearanceDefinition", [("name", "CName", n), ("partsValues", "array:appearanceAppearancePart", [[("resource", "raRef:entEntityTemplate", p)] for p in parts]),
                                                 ("partsOverrides", "array:appearanceAppearancePartOverrides", [[("partResource", "raRef:entEntityTemplate", ""), ("componentsOverrides", "array:appearancePartComponentOverrides",
                                                                                                                [[("componentName", "CName", k), ("meshAppearance", "CName", v)] for k, v in over.items()])]] if over else [])])
    return c.bytes(), []


TWEAKS = """
# the jacket: one item for each colour, with the names in the mod's texts
Items.neon_jacket_black_red:
  $base: Items.GenericOuterChestClothing
  entityName: neon_jacket
  appearanceName: neon_jacket_black_red
  displayName: neon_jacket_name_black_red
  appearanceSuffixes: [ itemsFactoryAppearanceSuffix.Gender ]
  icon:
    atlasResourcePath: someone\\neon_set\\icons\\icons.inkatlas
    atlasPartName: slot_01
  statModifiers:
  - !append Quality.IconicItem

Items.neon_jacket_white:
  $base: Items.neon_jacket_black_red
  appearanceName: neon_jacket_white
  displayName: LocKey#neon_jacket_name_white
  icon:
    atlasResourcePath: someone\\neon_set\\icons\\icons.inkatlas
    atlasPartName: slot_02

# the trousers: ArchiveXL's dynamic way, one entry for many
Items.neon_cargo_$(color):
  $base: Items.GenericLegClothing
  $instances: &colours
    - { color: grey, part: slot_03 }
    - { color: khaki, part: not_there }
  entityName: neon_cargo
  appearanceName: neon_cargo_!$(color)
  displayName: LocKey#neon_cargo_$(color)
  icon: { atlasResourcePath: 'someone\\neon_set\\icons\\icons.inkatlas', atlasPartName: $(part) }

Items.neon_boot:
  entityName: neon_boot
  appearanceName: ''
  displayName: "Moon Walkers"
"""
LISTS = """
factories:
  - someone\\neon_set\\factory.csv
  - someone\\neon_set\\factory2.csv
localization:
  onscreens:
    de-de: someone\\neon_set\\lang\\de-de.json
    en-us: someone\\neon_set\\lang\\en-us.json
"""


def neon_with_names() -> dict:
    """neon_set with what ArchiveXL and TweakXL need to give its garments names and icons in the game (TWEAKS and LISTS go beside the archive)."""
    files, tex = neon_set(), np.full((64, 128, 4), 255, np.uint8)
    tex[:, :32, :3], tex[:, 32:64, :3], tex[:, 64:, :3] = (220, 40, 40), (240, 240, 240), (120, 120, 125)
    m = HOME + "meshes\\"
    files[HOME + "factory.csv"] = table([["neon_jacket", HOME + "jacket_root.ent", "true"]], False)
    files[HOME + "factory2.csv"] = table([["neon_cargo", HOME + "cargo_root.ent", "true"], ["neon_boot", HOME + "boot.ent", "true"]], True)
    files[HOME + "lang\\de-de.json"] = words({"neon_jacket_name_black_red": "Neonjacke (Rot)", "neon_jacket_name_white": "Neonjacke (Weiss)", "neon_cargo_grey": "Graue Hose", "neon_cargo_khaki": "Khakihose"})
    files[HOME + "lang\\en-us.json"] = words({"neon_jacket_name_black_red": "Night City Bomber (Red)", "neon_jacket_name_white": "Night City Bomber (White)", "neon_cargo_grey": "Grey Street Cargos", "neon_cargo_khaki": "Khaki Street Cargos"})
    files[HOME + "icons\\icons.inkatlas"] = atlas(HOME + "icons\\icons.xbm", {"slot_01": (0, 0, 0.25, 1), "slot_02": (0.25, 0, 0.5, 1), "slot_03": (0.5, 0, 1, 1)})
    files[HOME + "icons\\icons.xbm"] = picture(tex)
    sexes = (("Female", "pwa"), ("Male", "pma"))
    files[HOME + "jacket_root.ent"] = entity([(f"neon_jacket_{c}&{s}", f"{c}_{w}") for c in ("black_red", "white") for s, w in sexes], app=HOME + "jacket.app")
    files[HOME + "jacket.app"] = appearance({f"{c}_{w}": ([HOME + f"jacket_{w}.ent"], {"t2_jacket": c, "t2_zip": "default"}) for c in ("black_red", "white") for _s, w in sexes})
    for _s, w in sexes:
        files[HOME + f"jacket_{w}.ent"] = entity([], ["entGarmentSkinnedMeshComponent", "t2_jacket"], [m + f"t2_031_{w}_jacket__neon.mesh", m + f"t2_031_{w}_jacket__neon_zip.mesh"])
    files[HOME + "cargo_root.ent"] = entity([("neon_cargo_", "neon_cargo_")], app=HOME + "cargo.app")
    files[HOME + "cargo.app"] = appearance({"neon_cargo_": ([HOME + "cargo_mesh.ent"], {})})
    files[HOME + "cargo_mesh.ent"] = entity([], ["l1_cargo", "*{variant}"], ["*" + m + "l1_012_p{gender}a_pants__cargo.mesh"], hashed=False)
    files[HOME + "boot.ent"] = entity([], ["s1_boot"], [m + "s1_077_pwa_boot__moon.mesh"])
    return files


def neon_set() -> dict:
    """A made-up mod: a layered jacket for both bodies in three colours with its zip in a file of its own, textured trousers, plain boots, and
    things that must stay out."""
    rgb = np.zeros((64, 64, 4), np.uint8)
    rgb[..., 3], rgb[:, :32, 0], rgb[:, 32:, 2] = 255, 200, 200
    holes = rgb.copy()
    holes[:16, :, 3] = 0
    files = {}
    mats = {"black_red": layered(HOME + "tex\\black_red.mlsetup", HOME + "tex\\jacket.mlmask"), "white": layered(HOME + "tex\\white.mlsetup", HOME + "tex\\jacket.mlmask"), "satin": layered(HOME + "tex\\satin.mlsetup", HOME + "tex\\jacket.mlmask")}
    looks = {"black_red": ["black_red"], "white": ["white"], "satin": ["satin"]}
    for who, wide in (("pwa", 1.0), ("pma", 1.1)):
        files[HOME + f"meshes\\t2_031_{who}_jacket__neon.mesh"] = mesh([jacket(wide)], BONES, looks, mats)
        files[HOME + f"meshes\\t2_031_{who}_jacket__neon_zip.mesh"] = mesh([(lambda p, f, u: (p, f, u, _skin(p, ["Spine1", "Spine2", "Spine3"])))(*tube((0, 1.4, 0.1), (0, 1.0, 0.11), 0.01, 0.01, 6, 8))], BONES, {"default": ["zip"]},
                                                                           {"zip": instance("engine\\materials\\metal_base.remt", [("BaseColor", "rRef:ITexture", "base\\materials\\placeholder\\white.xbm"), ("BaseColorScale", "Vector4", [("X", "Float", 0.5), ("Y", "Float", 0.4), ("Z", "Float", 0.1), ("W", "Float", 1.0)])])}, far=False)
        files[HOME + f"meshes\\t2_031_{who}_jacket__neon_shadow.mesh"] = mesh([jacket(wide)], BONES, looks, mats)
    files[HOME + "tex\\black_red.mlsetup"] = setup([(CLOTH, "aa_null", 1.0), (CLOTH, "bb_null", 1.0), (STEEL, "cc_null", 1.0)])
    files[HOME + "tex\\white.mlsetup"] = setup([(CLOTH, "dd_null", 1.0), (CLOTH, "dd_null", 1.0), (STEEL, "cc_null", 0.0)])
    files[HOME + "tex\\satin.mlsetup"] = setup([(MINE, "teal", 1.0), (MINE, "sun", 1.0), (STEEL, "cc_null", 1.0)])
    files[HOME + "tex\\jacket.mlmask"] = masks(zones())
    files[MINE] = template({"teal": (0.0, 0.2, 0.2), "sun": (0.8, 0.5, 0.0)})
    p, f, u, s = trousers()
    cut = len(f) // 2
    files[HOME + "meshes\\l1_012_pwa_pants__cargo.mesh"] = mesh([(p, f[:cut], u, s), (p, f[cut:], u, s)], BONES, {"grey": ["grey@cloth", "own"], "khaki": [], "camo": []},
                                                                {"@cloth": instance("*" + HOME + "tex\\{material}.mi", []), "own": instance("engine\\materials\\metal_base.remt", [("BaseColor", "rRef:ITexture", HOME + "tex\\holes.xbm"), ("AlphaThreshold", "Float", 0.5)], True)})
    files[HOME + "tex\\grey.mi"] = instance("engine\\materials\\metal_base.remt", [("BaseColor", "rRef:ITexture", HOME + "tex\\halves.xbm")])
    files[HOME + "tex\\khaki.mi"] = instance(HOME + "tex\\grey.mi", [("BaseColorScale", "Vector4", [("X", "Float", 0.25), ("Y", "Float", 0.25), ("Z", "Float", 0.25), ("W", "Float", 1.0)])])
    files[HOME + "tex\\camo.mi"] = instance("engine\\materials\\metal_base.remt", [("BaseColor", "rRef:ITexture", "base\\only\\in_the_game_d01.xbm")])
    files[HOME + "tex\\halves.xbm"] = picture(rgb)
    files[HOME + "tex\\holes.xbm"] = picture(holes)
    files[HOME + "meshes\\s1_077_pwa_boot__moon.mesh"] = mesh([boots()], {k: v for k, v in BONES.items() if k in ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase")}, {"default": ["m"]},
                                                              {"m": instance("engine\\materials\\metal_base.remt", [("BaseColor", "rRef:ITexture", HOME + "tex\\halves.xbm")])})
    files[HOME + "meshes\\t1_004_mc_shirt__small.mesh"] = mesh([jacket(0.6)], BONES, looks, mats)
    files[HOME + "meshes\\t0_000_pwa_base__full.mesh"] = mesh([jacket()], BONES, looks, mats)
    return files
