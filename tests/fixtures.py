"""Test files built the way the reference tools write them (s4pi GEOM.UnParse / RLEResource,
TS4SimRipper CASP.Write, SixNG's model.json, vicerpf's PSO XML), so the readers have something to read."""
from __future__ import annotations

import io
import json
import math
import os
import struct
import zlib

import numpy as np
from PIL import Image

from junkyard import dbpf, gltf, vicemod


# --- Sims 4 ---------------------------------------------------------------------------------------
def package(entries: list[tuple[dbpf.Key, bytes]], compress: bool = True) -> bytes:
    body = io.BytesIO()
    body.write(bytes(96))
    index = []
    for key, data in entries:
        off = body.tell()
        stored = zlib.compress(data) if compress else data
        body.write(stored)
        index.append((key, off, len(stored), len(data), 0x5A42 if compress else 0))
    ipos = body.tell()
    body.write(struct.pack("<I", 0))  # no shared fields
    for key, off, fs, ms, comp in index:
        body.write(struct.pack("<IIIIIIIHH", key.type, key.group, key.instance >> 32, key.instance & 0xFFFFFFFF,
                               off, fs | 0x80000000, ms, comp, 1))
    out = bytearray(body.getvalue())
    out[0:4] = b"DBPF"
    struct.pack_into("<II", out, 4, 2, 1)
    struct.pack_into("<i", out, 36, len(entries))
    struct.pack_into("<i", out, 44, len(out) - ipos)
    struct.pack_into("<i", out, 64, ipos)
    struct.pack_into("<i", out, 60, 3)
    return bytes(out)


def geom_resource(pos, nrm, uv, faces, version=0x0C, instance=0x1111, bones=None, weights=None, normal_map=None, shader=0x548394B9) -> bytes:
    """bones: the names of the joints; weights: (n, len(bones)), up to four a corner. normal_map: the picture's key."""
    if bones is not None:
        from junkyard.simsrig import fnv32
        w = np.asarray(weights, float)
        top = np.argsort(-w, 1, kind="stable")[:, :4]
        top = np.pad(top, ((0, 0), (0, 4 - top.shape[1])))
        val = np.rint(np.take_along_axis(w, top, 1) / np.maximum(w.sum(1, keepdims=True), 1e-9) * 255).astype(np.uint8)
        val[:, w.shape[1]:] = 0
        hashes = [fnv32(b) for b in bones]
    else:
        top, val, hashes = np.tile([0, 1, 2, 3], (len(pos), 1)), np.tile([255, 0, 0, 0], (len(pos), 1)), [0xAAAA, 0xBBBB]
    n = len(pos)
    fmts = [(1, 1, 12), (2, 1, 12), (3, 1, 8), (4, 2, 4), (5, 2, 4), (6, 1, 12)]
    g = io.BytesIO()
    g.write(b"GEOM")
    g.write(struct.pack("<I", version))
    tgi_off_pos = g.tell()
    g.write(struct.pack("<II", 0, 0))
    g.write(struct.pack("<I", shader))  # with a number and the normal map's place in the key list
    mtnf = b"MTNF" + struct.pack("<3I", 0, 8, 2) + struct.pack("<4I", 0x04A5DAA3, 1, 1, 0) + struct.pack("<4I", 0x6E56548A, 4, 1, 4) + struct.pack("<fI", 0.5, 1 if normal_map else 9)
    g.write(struct.pack("<I", len(mtnf)) + mtnf)
    g.write(struct.pack("<III", 0, 0, n))
    g.write(struct.pack("<I", len(fmts)))
    for u, t, s in fmts:
        g.write(struct.pack("<II", u, t) + bytes([s]))
    for i in range(n):
        g.write(struct.pack("<3f", *pos[i]))
        g.write(struct.pack("<3f", *nrm[i]))
        g.write(struct.pack("<2f", *uv[i]))
        g.write(bytes(top[i].astype(np.uint8)))
        g.write(bytes(val[i].astype(np.uint8)))
        g.write(struct.pack("<3f", 1, 0, 0))
    g.write(struct.pack("<I", 1))
    g.write(bytes([2]))
    g.write(struct.pack("<I", faces.size))
    g.write(np.asarray(faces, "<u2").tobytes())
    g.write(struct.pack("<I", 1) + struct.pack("<II4f", 3, 2, .1, .2, .3, .4))  # uv stitches: one, with two places
    if version >= 0x0D:
        g.write(struct.pack("<I", 2) + bytes(12))  # seam stitches
    g.write(struct.pack("<I", 1) + bytes(66 if version >= 0x0E else 63))  # slot ray intersections
    g.write(struct.pack("<I", len(hashes)) + struct.pack(f"<{len(hashes)}I", *hashes))
    if version >= 0x0F:
        g.write(struct.pack("<I", 1) + bytes(20))
    keys = [(0x00B2D882, 0, 0x1234)] + ([(normal_map.type, normal_map.group, normal_map.instance)] if normal_map else [])
    tgi_pos = g.tell()
    g.write(struct.pack("<I", len(keys)) + b"".join(struct.pack("<IIQ", *k) for k in keys))
    chunk = bytearray(g.getvalue())
    struct.pack_into("<II", chunk, tgi_off_pos, tgi_pos - (tgi_off_pos + 4), 4 + 16 * len(keys))
    # RCOL around it
    r = io.BytesIO()
    r.write(struct.pack("<5I", 3, 1, 0, 0, 1))
    r.write(struct.pack("<QII", instance, dbpf.GEOM, 0))
    head = r.tell() + 8
    r.write(struct.pack("<II", head, len(chunk)))
    r.write(chunk)
    return r.getvalue()


def _be16_string(s: str) -> bytes:
    b = s.encode("utf-16-be")
    n = len(b)
    out = bytearray()
    while True:
        c = n & 0x7F
        n >>= 7
        out.append(c | (0x80 if n else 0))
        if not n:
            break
    return bytes(out) + b


def casp_resource(version: int, name: str, keys: list[dbpf.Key], lods: list[tuple[int, list[int]]],
                  diffuse: int, shadow: int = 255, normal: int = 255, specular: int = 255,
                  body_type: int = 6, age_gender: int = 0x2078, colour: int = 0xFF112233, species: int = 1, order: int = 3) -> bytes:
    v = version
    b = io.BytesIO()
    w = lambda f, *x: b.write(struct.pack("<" + f, *x))  # noqa: E731
    w("I", v)
    w("I", 0)
    w("i", 1)
    b.write(_be16_string(name))
    w("f", 1.0)
    w("H", order)
    w("I", 77)
    w("I", 88)
    w("B", 0)
    if v >= 39:
        w("B", 0)
    if v >= 50:
        w("H", 0)
    if v >= 51:
        w("i", 2)
        w("QQ", 1, 2)
    else:
        w("Q", 0)
        if v >= 41:
            w("Q", 0)
    w("Q" if v > 36 else "I", 0)
    w("i", 2)
    for cat, val in ((65, 1234), (66, 5678)):
        w("H", cat)
        w("I" if v >= 37 else "H", val)
    w("III", 100, 0xDEAD, 0xBEEF)
    if v >= 0x2B:
        w("I", 0)
    w("B", 0)
    w("I", body_type)
    w("I", 0)
    w("I", age_gender)
    if v >= 32:
        w("I", species)
    if v >= 34:
        w("H", 0)
        w("B", 0)
        b.write(bytes(9))
    else:
        w("B", 0)
    w("B", 2)
    w("II", colour, 0xFF445566)
    w("B", 255)
    w("B", 255)
    if v >= 28:
        w("Q", 0)
    if v >= 30:
        w("B", 1)
        w("III", 1, 2, 3)
    if v >= 31:
        w("I", 0)
    if v >= 0x2E:
        w("Q", 0)
    if v >= 38:
        w("Q", 0)
    if v >= 39:
        w("Q", 0)
    if v >= 44:
        b.write(bytes(44))
    if v >= 0x2E:
        w("B", 3)
        b.write(b"abc")
    w("B", 255)
    w("B", 255)
    w("i", 1000)
    w("B", len(lods))
    for lod, idx in lods:
        w("B", lod)
        w("I", 0)
        w("B", 1)
        w("iii", 0, 0, 0)
        w("B", len(idx))
        b.write(bytes(idx))
    w("B", 0)
    w("B", diffuse)
    w("B", shadow)
    w("B", 0)
    w("B", 255)
    w("B", 1)
    w("B", 3)
    w("f", 0.5)
    w("B", normal)
    w("B", specular)
    if v >= 27:
        w("I", 0)
    if v >= 29:
        w("B", 255)
    if v >= 42:
        w("B", 0)
    if v >= 49:
        w("B", 0)
    if v >= 52:
        w("B", 0)
    table = b.tell()
    w("B", len(keys))
    for k in keys:
        w("QII", k.instance, k.group, k.type)
    out = bytearray(b.getvalue())
    struct.pack_into("<I", out, 4, table - 8)
    return bytes(out)


def dxt5_blocks(rgba: np.ndarray) -> bytes:
    bio = io.BytesIO()
    Image.fromarray(rgba).save(bio, "DDS", pixel_format="DXT5")
    d = bio.getvalue()
    w, h = rgba.shape[1], rgba.shape[0]
    return d[128:128 + (w // 4) * (h // 4) * 16]


def rle2(rgba: np.ndarray) -> bytes:
    """RLE2, one mip: transparent blocks as op 0, opaque ones as op 2, the rest stored (op 1)."""
    h, w = rgba.shape[:2]
    blocks = dxt5_blocks(rgba)
    nb = len(blocks) // 16
    alpha = rgba[..., 3].reshape(h // 4, 4, w // 4, 4).transpose(0, 2, 1, 3).reshape(nb, 16)
    kinds = np.where(alpha.max(1) == 0, 0, np.where(alpha.min(1) == 255, 2, 1))
    cmds = []
    s0, s1, s2, s3 = bytearray(), bytearray(), bytearray(), bytearray()
    i = 0
    while i < nb:
        k = int(kinds[i])
        j = i
        while j < nb and kinds[j] == k and j - i < 0x3FFF:
            j += 1
        cmds.append((j - i) << 2 | k)
        for q in range(i, j):
            blk = blocks[16 * q:16 * q + 16]
            if k == 1:
                s0 += blk[0:2]
                s1 += blk[2:8]
            if k in (1, 2):
                s2 += blk[8:12]
                s3 += blk[12:16]
        i = j
    head = struct.pack("<4sIHHHH", b"DXT5", 0x32454C52, w, h, 1, 0)
    base = 16 + 20
    c = struct.pack(f"<{len(cmds)}H", *cmds)
    o_cmd = base
    o2 = o_cmd + len(c)
    o3 = o2 + len(s2)
    o0 = o3 + len(s3)
    o1 = o0 + len(s0)
    return head + struct.pack("<5i", o_cmd, o2, o3, o0, o1) + c + bytes(s2) + bytes(s3) + bytes(s0) + bytes(s1)


def _len_bytes(count: int, first_bits: int, flag_low: int) -> bytes:
    """LRLE run length: the first byte holds (count's low bits << shift) | flags, 7 more bits a byte."""
    shift = 8 - 1 - first_bits  # value bits in the first byte below the continuation bit
    first_val = count & ((1 << first_bits) - 1)
    rest = count >> first_bits
    out = bytearray([(first_val << (7 - first_bits)) | flag_low | (0x80 if rest else 0)])
    while rest:
        v = rest & 0x7F
        rest >>= 7
        out.append(v | (0x80 if rest else 0))
    _ = shift
    return bytes(out)


def lrle_v2(rgba: np.ndarray) -> bytes:
    """LRLE 'V002', one mip, tiles of 4x4, with stored and repeated-pixel runs (no palette use)."""
    h, w = rgba.shape[:2]
    bgra = rgba[..., [2, 1, 0, 3]]
    tiles = bgra.reshape(h // 4, 4, w // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 4)
    px = [bytes(t) for t in tiles]
    out = bytearray()
    i = 0
    n = len(px)
    while i < n:
        j = i
        while j < n and px[j] == px[i]:
            j += 1
        if j - i >= 3:  # repeat run: bits 2 and 4 set; count in bits 3-6 then 7 a byte
            out += _len_bytes(j - i, 4, 0x06)
            out += px[i]
            i = j
            continue
        j = i + 1
        while j < n and not (j + 2 < n and px[j] == px[j + 1] == px[j + 2]):
            j += 1
        out += _len_bytes(j - i, 5, 0x03)  # stored run: bits 1 and 2; count in bits 2-6
        for q in range(i, j):
            out += px[q]
        i = j
    head = struct.pack("<IIHHI", 0x454C524C, 0x32303056, w, h, 1)
    pal = struct.pack("<I", 0)
    off = struct.pack("<i", 0)
    return head + off + pal + bytes(out)


def sims_top(seg: int = 48, rings: int = 24):
    """A tube like a Sims 4 top: facing +Z, about 1.1 m to 1.6 m high, UVs in the top half of a
    1024 x 2048 body atlas (front on the left half, back on the right)."""
    pos, uv, nrm = [], [], []
    for r in range(rings + 1):
        y = 1.05 + 0.55 * r / rings
        rad = 0.16 + 0.02 * math.sin(r / rings * math.pi)
        for s in range(seg + 1):
            a = 2 * math.pi * s / seg
            x, z = rad * math.sin(a), rad * math.cos(a)  # a=0 is the front (+Z)
            pos.append((x, y, z))
            nrm.append((math.sin(a), 0, math.cos(a)))
            uv.append((s / seg + 0.5, 0.5 * (1 - r / rings)))  # 0.5..1.5: the seam is at the back, wrapping
    faces = []
    for r in range(rings):
        for s in range(seg):
            a = r * (seg + 1) + s
            b = a + seg + 1
            faces += [(a, b, a + 1), (a + 1, b, b + 1)]
    return np.array(pos, np.float32), np.array(nrm, np.float32), np.array(uv, np.float32), np.array(faces, np.uint32)


def sims_texture(w: int = 256, h: int = 512) -> np.ndarray:
    """Blue stripes; a red disc in the middle of the front half; a green square on the back."""
    img = np.zeros((h, w, 4), np.uint8)
    img[..., 3] = 255
    yy, xx = np.mgrid[0:h, 0:w]
    stripe = (yy // 16) % 2 == 0
    img[..., 0] = np.where(stripe, 30, 240)
    img[..., 1] = np.where(stripe, 60, 240)
    img[..., 2] = np.where(stripe, 200, 240)
    # torso occupies v 0..0.5; front around u 0.5, back around u 0.0 / 1.0
    disc = (xx - w * 0.5) ** 2 + (yy - h * 0.25) ** 2 < (w * 0.12) ** 2
    img[disc] = (220, 20, 20, 255)
    sq = (np.abs(xx - w * 0.03) < w * 0.06) & (np.abs(yy - h * 0.25) < h * 0.05)
    sq |= (np.abs(xx - w * 0.97) < w * 0.06) & (np.abs(yy - h * 0.25) < h * 0.05)
    img[sq] = (20, 200, 40, 255)
    img[h // 2:, :, 3] = 0  # the rest of the atlas is empty
    return img


def sims_package(path: str, casp_version: int = 46, image_kind: str = "lrle") -> dict:
    pos, nrm, uv, faces = sims_top()
    tex = sims_texture()
    gkey = dbpf.Key(dbpf.GEOM, 0, 0xA1)
    gkey_lod1 = dbpf.Key(dbpf.GEOM, 0, 0xA2)
    if image_kind == "lrle":
        tkey, tdata = dbpf.Key(dbpf.LRLE, 0, 0xB1), lrle_v2(tex)
    elif image_kind == "rle2":
        tkey, tdata = dbpf.Key(dbpf.RLE2, 0, 0xB1), rle2(tex)
    else:
        bio = io.BytesIO()
        Image.fromarray(tex).save(bio, "DDS", pixel_format="DXT5")
        tkey, tdata = dbpf.Key(dbpf.DST, 0, 0xB1), bio.getvalue()
    shadow = dbpf.Key(dbpf.DST, 0, 0xB2)
    keys = [shadow, gkey, gkey_lod1, tkey]
    casp = casp_resource(casp_version, "Test Stripy Top", keys, [(0, [1]), (1, [2])], diffuse=3, shadow=0)
    small = (pos[::1], nrm, uv, faces[: len(faces) // 4])
    entries = [
        (dbpf.Key(dbpf.CASP, 0x80000000, 0xC1), casp),
        (gkey, geom_resource(pos, nrm, uv, faces)),
        (gkey_lod1, geom_resource(*small, version=0x0D)),
        (tkey, tdata),
    ]
    with open(path, "wb") as f:
        f.write(package(entries))
    return {"texture": tex, "pos": pos, "faces": faces, "uv": uv}


# --- GTA VI garment (SixNG export) ---------------------------------------------------------------
def gta_garment(folder: str, seg: int = 40, rings: int = 20, preset: str = "1a2b3c4d") -> None:
    """A tube like a GTA VI top as SixNG writes it: glTF Y-up metres, facing -Z, pelvis near y=1.0,
    UV0 an atlas, UV1 the tiling set in metres (front and back panels side by side)."""
    os.makedirs(folder, exist_ok=True)
    pos, uv0, uv1 = [], [], []
    for r in range(rings + 1):
        y = 1.0 + 0.62 * r / rings
        rad = 0.19
        for s in range(seg + 1):
            a = 2 * math.pi * s / seg
            x, z = -rad * math.sin(a), -rad * math.cos(a)  # a=0 is the front (-Z)
            pos.append((x, y, z))
            uv0.append((s / seg, 1 - r / rings))
            uv1.append((2.4 * s / seg, 1.4 * (1 - r / rings)))
    faces = []
    for r in range(rings):
        for s in range(seg):
            a = r * (seg + 1) + s
            b = a + seg + 1
            faces += [(a, a + 1, b), (a + 1, b + 1, b)]
    w = gltf.Writer()
    w.add_mesh("geom00_0x1000", np.array(pos), np.array(faces), [np.array(uv0), np.array(uv1)],
               color=(0.7, 0.7, 0.7, 1))
    w.save(os.path.join(folder, "model.glb"))
    mj = {
        "meshes": [{"name": "geom00_0x1000", "geometry": 0, "shader_index": 0, "uv_sets": 2, "uv_slots": [0, 1]}],
        "materials": [{
            "shader": 0, "shader_name": "ped_standard_muv", "shader_name_hash": "x",
            "textures": [{"param_name": "materialid", "param_hash": f"{vicemod.joaat('materialid'):08x}",
                          "hash64": "0102030405060708", "store": "ttdb_peds_t.ttpf", "width": 512, "height": 512},
                         {"param_name": "speculartex", "hash64": "1112131415161718", "store": "ttdb_peds_t.ttpf"}],
            "ped_tint": {"shader": 0, "preset": preset, "preset_colours": [[200, 10, 10]]},
        }],
    }
    with open(os.path.join(folder, "model.json"), "w") as f:
        json.dump(mj, f)


# --- vicerpf's XML of the clothing library ---------------------------------------------------------
def _param(name: str, index: int, sub: int, value: str) -> str:
    return (f"<Item><Name>0x{vicemod.joaat(name):08X}</Name><Index>{index}</Index>"
            f"<Value>{value}</Value><_0xAADEB53E>{sub}</_0xAADEB53E></Item>")


def library_xml(path: str, preset: str = "1a2b3c4d", layout: str = "hashmap") -> None:
    other = "0x0000BEEF"
    rec_floats = _param("tilescale", 255, 0, "2.5") + _param("tintablepatternopacity", 255, 0, "0.25")
    rec_tex = _param("tintmaskmap", 0, 0, "1234567890")
    rec_col = _param("tiletint", 0, 0, "4278190335") + _param("tiletint", 0, 1, "4278255360")
    bases = "".join(f"<Item>{v}</Item>" for v in (111, 222, 0, 0, 0, 0, 0, 0))

    def record(f, t, c):
        return (f"<_0x4A1EBC36>{bases}</_0x4A1EBC36>"
                f"<_0x1652FCE8 n=\"{f.count('<Name>')}\">{f}</_0x1652FCE8>"
                f"<_0x0F208402 n=\"{t.count('<Name>')}\">{t}</_0x0F208402>"
                f"<_0xFC24D9C5 n=\"{c.count('<Name>')}\">{c}</_0xFC24D9C5>"
                f"<_0x9F6B5B03 n=\"0\" />")

    other_rec = record(_param("tilescale", 255, 0, "1"), _param("tilematerialmap", 255, 0, "99"), "")
    mine = record(rec_floats, rec_tex, rec_col)
    if layout == "hashmap":
        xml = (f"<_0x8419AB01 block=\"1\"><_0xFD540657>"
               f"<Item key=\"{other}\"><value type=\"_0x756AEF9C\">{other_rec}</value></Item>"
               f"<Item key=\"0x{preset.upper()}\"><value type=\"_0x756AEF9C\">{mine}</value></Item>"
               f"</_0xFD540657></_0x8419AB01>")
    else:
        xml = (f"<_0x8419AB01 block=\"1\"><_0x11112222><_0x93C495AF>"
               f"<Item><Key>{int(other, 16)}</Key><Item type=\"_0x756AEF9C\">{other_rec}</Item></Item>"
               f"<Item><Key>{int(preset, 16)}</Key><Item type=\"_0x756AEF9C\">{mine}</Item></Item>"
               f"</_0x93C495AF></_0x11112222></_0x8419AB01>")
    with open(path, "w") as f:
        f.write(xml)


# --- a VRChat outfit as a .unitypackage --------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
VRC = os.path.join(HERE, "data", "vrc")


def _guid(path: str) -> str:
    import hashlib
    return hashlib.md5(path.encode()).hexdigest()


def _mat(name: str, tex_guid: str | None, prop: str = "_MainTex") -> bytes:
    tex = f"{{fileID: 2800000, guid: {tex_guid}, type: 3}}" if tex_guid else "{fileID: 0}"
    return (f"%YAML 1.1\n%TAG !u! tag:unity3d.com,2011:\n--- !u!21 &2100000\nMaterial:\n  serializedVersion: 8\n"
            f"  m_Name: {name}\n  m_Shader: {{fileID: 4800000, guid: efa77a80ca0344749b4f19fdd5891cbe, type: 3}}\n"
            f"  m_SavedProperties:\n    serializedVersion: 3\n    m_TexEnvs:\n    - _BumpMap:\n"
            f"        m_Texture: {{fileID: 0}}\n        m_Scale: {{x: 1, y: 1}}\n        m_Offset: {{x: 0, y: 0}}\n"
            f"    - {prop}:\n        m_Texture: {tex}\n        m_Scale: {{x: 1, y: 1}}\n"
            f"        m_Offset: {{x: 0, y: 0}}\n").encode()


def _prefab(objects: dict[str, list[str]]) -> bytes:
    """A Unity prefab: one GameObject per entry, each with a SkinnedMeshRenderer using these material GUIDs."""
    out = ["%YAML 1.1", "%TAG !u! tag:unity3d.com,2011:"]
    for i, (name, guids) in enumerate(objects.items()):
        go, smr = 1000 + i, 5000 + i
        out += [f"--- !u!1 &{go}", "GameObject:", "  m_Component:", f"  - component: {{fileID: {smr}}}",
                f"  m_Name: {name}", "  m_IsActive: 1",
                f"--- !u!137 &{smr}", "SkinnedMeshRenderer:", f"  m_GameObject: {{fileID: {go}}}", "  m_Enabled: 1",
                "  m_Materials:"] + [f"  - {{fileID: 2100000, guid: {g}, type: 2}}" for g in guids] + [
                "  m_Mesh: {fileID: 4300000, guid: 0123456789abcdef0123456789abcdef, type: 3}"]
    return ("\n".join(out) + "\n").encode()


def unity_package(path: str, variant: str = "Black", prefabs: bool = False) -> None:
    import tarfile
    root = "Assets/CoolOutfit"
    assets: dict[str, tuple[bytes, str]] = {}  # path -> (bytes, meta)
    for f in sorted(os.listdir(os.path.join(VRC, "Textures"))):
        p = f"{root}/Textures/{f}"
        assets[p] = (open(os.path.join(VRC, "Textures", f), "rb").read(), f"fileFormatVersion: 2\nguid: {_guid(p)}\n")
    tg = lambda n: _guid(f"{root}/Textures/{n}.png")  # noqa: E731
    mats = {"Top_Front_Black": tg("Top_Front_Black"), "Top_Back_Black": tg("Top_Back_Black"),
            "Top_Front_White": tg("Top_Front_White"), "Top_Back_White": tg("Top_Back_White"),
            "Skirt": tg("Skirt")}
    for n, g in mats.items():
        p = f"{root}/Materials/{n}.mat"
        assets[p] = (_mat(n, g), f"fileFormatVersion: 2\nguid: {_guid(p)}\n")
    p = f"{root}/Materials/Body.mat"
    assets[p] = (_mat("Body", tg("Body"), "_BaseMap"), f"fileFormatVersion: 2\nguid: {_guid(p)}\n")
    if prefabs:
        p = f"{root}/Materials/(invisible) Top_Back_Clear.mat"
        assets[p] = (_mat("(invisible) Top_Back_Clear", tg("Top_Back_White")), f"fileFormatVersion: 2\nguid: {_guid(p)}\n")
        mg = lambda n: _guid(f"{root}/Materials/{n}.mat")  # noqa: E731
        # slots deliberately in another order than the FBX's (Top_Front, Top_Back)
        for name, slots in (("(Outfit) 01 White", ["Top_Back_White", "Top_Front_White"]),
                            ("(Outfit) 02 Black", ["Top_Front_Black", "Top_Back_Black"]),
                            ("(Outfit) 03 Front only", ["Top_Front_White", "(invisible) Top_Back_Clear"])):
            p = f"{root}/Prefabs/{name}.prefab"
            assets[p] = (_prefab({"Top": [mg(x) for x in slots], "Skirt": [mg("Skirt")]}),
                         f"fileFormatVersion: 2\nguid: {_guid(p)}\n")
    fbx_path = f"{root}/Outfit.fbx"
    ext = ""
    for slot in ("Front", "Back"):
        mg = _guid(f"{root}/Materials/Top_{slot}_{variant}.mat")
        ext += (f"  - first:\n      type: UnityEngine:Material\n      assembly: UnityEngine.CoreModule\n"
                f"      name: Top_{slot}\n    second: {{fileID: 2100000, guid: {mg}, type: 2}}\n")
    meta = f"fileFormatVersion: 2\nguid: {_guid(fbx_path)}\nModelImporter:\n  serializedVersion: 21300\n  externalObjects:\n{ext}"
    assets[fbx_path] = (open(os.path.join(VRC, "Outfit.fbx"), "rb").read(), meta)
    with tarfile.open(path, "w:gz") as tf:
        for p, (data, meta) in assets.items():
            g = _guid(p)
            for leaf, content in (("pathname", (p + "\n00").encode()), ("asset", data), ("asset.meta", meta.encode())):
                ti = tarfile.TarInfo(f"{g}/{leaf}")
                ti.size = len(content)
                tf.addfile(ti, io.BytesIO(content))


def sims_top_with_sleeves(folder: str, sleeve_angle: float = 45.0) -> str:
    """A Sims-style top in Sims space (glTF axes, adult 1.87 m, facing +Z) with sleeves hanging
    `sleeve_angle` degrees below horizontal, written as junkyard export does (.glb + .json + texture)."""
    os.makedirs(folder, exist_ok=True)
    parts = []
    # torso: x right, y up, z front
    pos, nrm, uv, faces = sims_top(48, 16)
    pos = pos.copy()
    pos[:, 1] = 1.00 + (pos[:, 1] - 1.05) / 0.55 * 0.52  # 1.00 .. 1.52
    parts.append((pos, uv, faces))
    a = math.radians(sleeve_angle)
    for s in (1, -1):
        seg, rings = 16, 8
        p0 = np.array([0.20 * s, 1.47, 0.0])
        d = np.array([math.cos(a) * s, -math.sin(a), 0.0])
        ref = np.array([0, 0, 1.0])
        u = np.cross(d, ref)
        u /= np.linalg.norm(u)
        v = np.cross(d, u)
        P, U = [], []
        for r in range(rings + 1):
            c = p0 + d * 0.36 * r / rings
            for k in range(seg + 1):
                t = 2 * math.pi * k / seg
                P.append(c + (u * math.cos(t) + v * math.sin(t)) * 0.06)
                U.append((0.25 + 0.5 * k / seg, 0.55 + 0.4 * r / rings))
        F = []
        for r in range(rings):
            for k in range(seg):
                i = r * (seg + 1) + k
                j = i + seg + 1
                F += [(i, j, i + 1), (i + 1, j, j + 1)]
        parts.append((np.array(P, np.float32), np.array(U, np.float32), np.array(F, np.uint32)))
    P, U, F, off = [], [], [], 0
    for p, u, f in parts:
        P.append(p)
        U.append(u)
        F.append(f + off)
        off += len(p)
    tex = sims_texture(256, 512)
    tex[256:, :, :] = (240, 200, 40, 255)  # sleeves: yellow, in the lower half of the atlas
    w = gltf.Writer()
    from junkyard import simspart
    w.add_mesh("Sleeved Top", np.concatenate(P), np.concatenate(F), [np.concatenate(U)],
               png=simspart.png_bytes(tex))
    path = os.path.join(folder, "Sleeved Top.glb")
    w.save(path)
    with open(os.path.join(folder, "Sleeved Top.json"), "w") as f:
        json.dump({"name": "Sleeved Top", "body": "Top", "made_for": "sims4"}, f)
    return path


DONOR_ENTRY = "packs.rpf/packs/base/models/metapeds_t.rpf/tshirtcrewneck_fr1_001_slim_cc_un_short_full+hi.glb"


def convert_donor(folder: str, garment_glb: str, axes: np.ndarray | None = None) -> str:
    """A garment laid out the way `vicerpf convert` writes a model by itself (src/model.rs `glb`): one mesh on
    one node, unskinned, float positions with min and max, normals, TEXCOORD_0, indices, the material
    drawable0_shader0 and the primitive's vicerpf extras; its vertices split where the garment's are (UV seams).
    axes: a 3x3 matrix to put the garment in other axes (to test the frame match). Written at DONOR_ENTRY."""
    from junkyard import gltf as G
    prims = G.read(garment_glb)
    pos = np.concatenate([p.positions for p in prims]).astype(np.float32)
    uv = np.concatenate([p.uvs[0] for p in prims]).astype(np.float32)
    faces, base = [], 0
    for p in prims:
        faces.append(p.faces + base)
        base += len(p.positions)
    faces = np.concatenate(faces).astype(np.uint32)
    fn = np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]])
    nrm = np.zeros_like(pos)
    for k in range(3):
        np.add.at(nrm, faces[:, k], fn)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    if axes is not None:
        pos, nrm = (pos @ axes.T).astype(np.float32), (nrm @ axes.T).astype(np.float32)
        if np.linalg.det(axes) < 0:  # a mirror turns the faces inside out: keep them facing out
            faces = faces[:, [0, 2, 1]]
    views, acc, blob = [], [], b""
    for arr, kind, target in ((pos, "VEC3", 34962), (nrm, "VEC3", 34962), (uv, "VEC2", 34962),
                              (faces.reshape(-1), "SCALAR", 34963)):
        data = np.ascontiguousarray(arr).tobytes()
        views.append({"buffer": 0, "byteLength": len(data), "byteOffset": len(blob), "target": target})
        a = {"bufferView": len(views) - 1, "componentType": 5125 if kind == "SCALAR" else 5126,
             "count": int(len(arr)), "type": kind}
        if len(acc) == 0:
            a["min"], a["max"] = pos.min(0).tolist(), pos.max(0).tolist()
        acc.append(a)
        blob += data + b"\x00" * (-len(data) % 4)
    doc = {"asset": {"generator": "vicerpf-like fixture", "version": "2.0"}, "scene": 0,
           "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "tshirtcrewneck_fr1_001"}],
           "meshes": [{"name": "tshirtcrewneck_fr1_001", "primitives": [
               {"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}, "indices": 3, "material": 0,
                "extras": {"vicerpf": {"drawable": 0, "geometry": 0}}}]}],
           "materials": [{"name": "drawable0_shader0", "doubleSided": True}],
           "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    path = os.path.join(folder, *DONOR_ENTRY.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js) + 8 + len(blob)))
        f.write(struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(blob), b"BIN\x00") + blob)
    return path


def save_garage(folder: str) -> str:
    """A Save Garage folder with just the data `slots --save-garage` reads (engine/itemcatalog.py ITEMS,
    engine/garmentfamilies.py FAMILIES and VARIANTS), in its layout."""
    eng = os.path.join(folder, "engine")
    os.makedirs(eng, exist_ok=True)
    items = [
        {"id": "98a3197b", "k": "clothing", "l": 4, "c": "L", "s": "106d71ba", "cat": "tops", "tg": ["game"]},
        {"id": "31b04eab", "k": "clothing", "l": 4, "c": "L", "s": "106d71ba", "cat": "tops", "tg": ["game"]},
        {"id": "1be2fd88", "k": "clothing", "l": 4, "c": "L", "s": "106d71ba", "cat": "tops", "tg": ["edited"]},
        {"id": "dc3ad621", "k": "clothing", "l": 4, "c": "L", "s": "106d71ba", "cat": "tops", "tg": ["game"]},
        {"id": "0aaaaaaa", "k": "clothing", "l": 4, "c": "J", "s": "106d71ba", "cat": "tops", "tg": ["game"]},
    ]
    with open(os.path.join(eng, "itemcatalog.py"), "w") as f:
        f.write(f"ITEMS = {items!r}\n")
    fams = {
        "L:hoodiezip_fr1_008:aa": ["lucia", "hoodiezip_fr1_008", "hoodiezip", "aa", "Baddie Zipped Hoodie", [], ["98a3197b"]],
        "L:hoodiezip_fr1_008:bb": ["lucia", "hoodiezip_fr1_008", "hoodiezip", "bb", "Heat Zipped Hoodie", [], ["31b04eab"]],
        "L:hoodiezip_fr1_002:cc": ["lucia", "hoodiezip_fr1_002", "hoodiezip", "cc", "Basic Zipped Hoodie", [], ["1be2fd88"]],
        "L:hoodiepullover_fr1_003:dd": ["lucia", "hoodiepullover_fr1_003", "hoodiepullover", "dd", "Key Lento Sunset Hoodie",
                                        [], ["dc3ad621"]],
        "J:hoodiezip_mr1_001:ee": ["jason", "hoodiezip_mr1_001", "hoodiezip", "ee", "Jason's", [], ["0aaaaaaa"]],
    }
    variants = {"98a3197b": ["L:hoodiezip_fr1_008:aa", "Lilac", "game", "#ded7ea", "swatch", "white"],
                "31b04eab": ["L:hoodiezip_fr1_008:bb", "Light Gray Heather Melange", "game", "#9c9ea1", "swatch", "grey"],
                "1be2fd88": ["L:hoodiezip_fr1_002:cc", "Gray Heather Melange", "game", "#212121", "swatch", "grey"],
                "dc3ad621": ["L:hoodiepullover_fr1_003:dd", "White Heather Melange", "game", "#d8d8d8", "swatch", "white"]}
    with open(os.path.join(eng, "garmentfamilies.py"), "w") as f:
        f.write(f"FAMILIES = {fams!r}\nVARIANTS = {variants!r}\n")
    return folder


# --- a wardrobe of Sims 4 packages ---------------------------------------------------------------------------------
def png(img: np.ndarray) -> bytes:
    b = io.BytesIO()
    Image.fromarray(img).save(b, "PNG", compress_level=1)
    return b.getvalue()


def sims_tube(rings, seg=40, inside=False):
    """A closed tube through rings of (height, x radius, z radius), its texture in the lower half of the body layout:
    (positions, normals, uvs, faces). inside: the same faces again at the same place, facing in."""
    pos, uv, faces = [], [], []
    for i, (y, rx, rz) in enumerate(rings):
        for s in range(seg + 1):
            a = 2 * math.pi * s / seg
            pos.append((rx * math.sin(a), y, rz * math.cos(a)))
            uv.append((0.02 + 0.96 * s / seg, 0.52 + 0.46 * i / (len(rings) - 1)))
    for i in range(len(rings) - 1):
        for s in range(seg):
            a, b = i * (seg + 1) + s, (i + 1) * (seg + 1) + s
            faces += [(a, b, a + 1), (a + 1, b, b + 1)]  # rings go down: these face out
    pos, uv, faces = np.array(pos, np.float32), np.array(uv, np.float32), np.array(faces, np.uint32)
    nrm = pos * [1, 0, 1]
    nrm = (nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)).astype(np.float32)
    if inside:
        n = len(pos)
        pos, uv, nrm = np.concatenate([pos, pos]), np.concatenate([uv, uv]), np.concatenate([nrm, -nrm])
        faces = np.concatenate([faces, faces[:, ::-1] + n])
    return pos, nrm, uv, faces


def near_joints(pos, names):
    """Weights by how near each named joint of the adult skeleton is."""
    from junkyard import simsrig
    at = {b.name: b.head for b in simsrig.bones()}
    d = np.stack([np.linalg.norm(pos - at.get(simsrig.friendly(n), at["L_Breast"]), axis=1) for n in names], 1)
    return 1 / np.maximum(d, 0.02) ** 3


def sims_wardrobe(folder: str) -> dict:
    """Packages as creators make them: a tee in three colours whose mesh holds bare skin, a skirt built with its inside, a
    recolour without a mesh, a child's part, painted tights, a pet's collar and a script mod."""
    K = dbpf.Key
    side, high = 256, 512
    vv, uu = np.mgrid[0:high, 0:side]
    v, u = (vv + 0.5) / high, (uu + 0.5) / side
    # the tee: bare above a line that dips at the front (u = 0.02 and 0.98), which is where the neck is
    front = np.cos((u - 0.02) / 0.96 * 2 * np.pi)
    cloth = v > 0.60 + 0.04 * front
    def cloth_picture(rgb, mask):
        img = np.zeros((high, side, 4), np.uint8)
        img[mask] = [*rgb, 255]
        return img
    tee = sims_tube([(1.56 - 0.02 * i, 0.15 + 0.01 * math.sin(i), 0.11) for i in range(28)])
    names = ["b__Spine0__", "b__Spine1__", "b__Spine2__", "b__L_Clavicle__", "b__R_Clavicle__", "b__CAS_L_Breast__", "b__L_breastTarget_slot"]
    tw = near_joints(tee[0], names)
    bump = K(dbpf.DST, 0, 0x77)
    nm = np.full((128, 128, 4), 128, np.uint8)  # the lower half of the layout alone: red in the alpha, green in the rest
    nm[:, :64, 3] = 200
    mesh = K(dbpf.GEOM, 0, 0x5001)
    rows = [(mesh, geom_resource(*tee, version=0x0E, instance=mesh.instance, bones=names, weights=tw, normal_map=bump)), (bump, png(nm))]
    low = K(dbpf.GEOM, 0, 0x5002)
    rows.append((low, geom_resource(*sims_tube([(1.56, .15, .11), (1.02, .15, .11)], 8), version=0x0E, instance=low.instance)))
    for i, (word, rgb, argb) in enumerate([("Red", (200, 30, 40), 0xFFC81E28), ("Black", (25, 25, 28), 0xFF19191C), ("SkyBlue", (120, 180, 230), 0xFF78B4E6)]):
        t = K(dbpf.PNG_IMAGE, 0, 0x6000 + i)
        rows += [(t, png(cloth_picture(rgb, cloth))), (K(dbpf.CASP, 0, 0x7000 + i), casp_resource(
            52, f"maker_yfTop_CropTee_{word}", [t, mesh, low], [(0, [1]), (1, [2])], 0, body_type=6, age_gender=0x2078, colour=argb, order=9 - i))]
    child = K(dbpf.CASP, 0, 0x7100)
    rows.append((child, casp_resource(52, "cuTop_CropTee", [rows[3][0], mesh], [(0, [1])], 0, body_type=6, age_gender=0x3004)))
    tights = K(dbpf.CASP, 0, 0x7101)
    rows.append((tights, casp_resource(52, "yfTights_Net", [rows[3][0]], [], 0, body_type=0x2A, age_gender=0x2078)))
    collar = K(dbpf.CASP, 0, 0x7102)
    rows.append((collar, casp_resource(52, "adCollar", [rows[3][0], mesh], [(0, [1])], 0, body_type=0x0C, age_gender=0x3020, species=2)))
    skirt = sims_tube([(1.06 - 0.03 * i, 0.15 + 0.012 * i, 0.12 + 0.012 * i) for i in range(16)], inside=True)
    sm, st = K(dbpf.GEOM, 0, 0x5003), K(dbpf.PNG_IMAGE, 0, 0x6100)
    sn = ["b__Pelvis__", "b__L_Thigh__", "b__R_Thigh__", "b__L_Skirt__", "b__R_Skirt__"]
    srows = [(sm, geom_resource(*skirt, version=0x0D, instance=sm.instance, bones=sn, weights=near_joints(skirt[0], sn))), (st, png(cloth_picture((60, 90, 60), v > 0))),
             (K(dbpf.CASP, 0, 0x7200), casp_resource(48, "maker_yfBottom_PleatedSkirt", [st, sm], [(0, [1])], 0, body_type=7, age_gender=0x2078, colour=0xFF3C5A3C))]
    rt = K(dbpf.PNG_IMAGE, 0, 0x6200)
    rrows = [(rt, png(cloth_picture((240, 200, 40), cloth))), (K(dbpf.CASP, 0, 0x7300), casp_resource(52, "other_CropTee_Mustard", [rt, mesh], [(0, [1])], 0, body_type=6, age_gender=0x2078, colour=0xFFF0C828))]
    out = {"tee": rows, "skirt": srows, "recolour": rrows, "script": [(K(0x03B33DDF, 0, 1), b"<I/>")]}
    os.makedirs(folder, exist_ok=True)
    paths = {}
    for n, r in out.items():
        paths[n] = os.path.join(folder, f"{n}.package")
        with open(paths[n], "wb") as f:
            f.write(package(r))
    return paths
