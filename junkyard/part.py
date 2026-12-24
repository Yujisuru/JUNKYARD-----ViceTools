"""Write a mesh into a GTA VI ped part (.zdd): the part's own file is the template, and every geometry at every level of
detail gets the new mesh, with its bone weights, texture coordinates, meshlets and bounds.

The layout follows vicerpf's docs/FORMAT.md ("Models", MIT, Ethan Aldrich) and what VicePeds found out and tested in
the game (tools/zdd/NOTES.md, MIT, FrosttysBots): the vertex header's words, the vertex count in the declaration, the
bounds 1 m higher, the box of each geometry, the bone list and the memory blocks. This module is written anew, on numpy.

The result is a sized resource (`VRES`), which vicerpf builds into the game's archive although its size changed.

Axes: a part's vertices are x right, y back, z up, with the feet near z = -1. glTF's (y up, facing +z) become
(x, -z, y) (`to_game`).
"""
from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass

import numpy as np

from . import meshopt

VBASE, PBASE = 0x5000_0000, 0x6000_0000
LEVELS = (0x50, 0x58, 0x60, 0x68)  # a drawable's lists of models, one per level of detail
MAX_VERTICES, MAX_TRIANGLES, MAX_BONES = 32766, 65025, 210  # the most in any of the game's own character parts
NO_TEXTURE, NO_TEXTURE_32 = 0x5D7A3A87CC19967D, 0x5C74C225
CLOTH_SHADERS = (0xD5ED50F4, 0xEA8D09D0)  # close up and at middle distance; far away
PLAIN_IMAGE = 0xDC50E20B  # the clothes shader's parameter that is 1, 1 on parts that show a plain image
COUNT_AT = 0x138  # in a declaration: vertex count << 10 | bytes a vertex << 2 | 1


class PartError(ValueError):
    pass


def joaat(s: str) -> int:
    h = 0
    for c in s.lower().encode():
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


def bone_hash(name: str) -> int:
    """The game's hash of a bone's name; vicerpf writes a bone whose name it doesn't know as its hash in hex."""
    return int(name, 16) if re.fullmatch(r"[0-9a-f]{8}", name) else joaat(name)


def to_game(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v)
    return np.stack([v[:, 0], -v[:, 2], v[:, 1]], 1)


@dataclass
class Mesh:
    """A mesh for a part, in the part's axes. weights: (n, k) of bone columns `bones` (names)."""
    positions: np.ndarray  # (n, 3)
    normals: np.ndarray  # (n, 3), unit
    uvs: np.ndarray  # (n, 2), top-down
    bone_index: np.ndarray  # (n, 8) into bones
    bone_weight: np.ndarray  # (n, 8), adding up to 1, strongest first
    bones: list[str]
    faces: np.ndarray  # (m, 3)

    def compact(self) -> "Mesh":
        """Without the vertices no triangle uses, and without the bones no vertex uses."""
        used, inv = np.unique(self.faces, return_inverse=True)
        bi, bw = self.bone_index[used], self.bone_weight[used]
        live = np.unique(bi[bw > 0]) if (bw > 0).any() else np.array([0])
        remap = np.zeros(len(self.bones), np.int64)
        remap[live] = np.arange(len(live))
        return Mesh(self.positions[used], self.normals[used], self.uvs[used], np.where(bw > 0, remap[bi], 0), bw,
                    [self.bones[i] for i in live], inv.reshape(-1, 3))


# --- reading a part ------------------------------------------------------------------------------------------------

class Resource:
    def __init__(self, data: bytes, virtual: int):
        self.d, self.virt = bytes(data), int(virtual)
        if not 0 < self.virt <= len(self.d):
            raise PartError("the part's virtual size doesn't fit its data")

    def u8(self, o): return self.d[o]
    def u16(self, o): return struct.unpack_from("<H", self.d, o)[0]
    def u32(self, o): return struct.unpack_from("<I", self.d, o)[0]
    def u64(self, o): return struct.unpack_from("<Q", self.d, o)[0]
    def floats(self, o, n): return struct.unpack_from(f"<{n}f", self.d, o)

    def v(self, o) -> int | None:
        """Where the pointer at o leads in the virtual block."""
        if o is None or o < 0 or o + 8 > self.virt:
            return None
        p = self.u64(o)
        return p - VBASE if VBASE <= p < VBASE + self.virt else None

    def p(self, o) -> int | None:
        """Where the pointer at o leads in the physical block (an offset into the whole data)."""
        if o is None or o < 0 or o + 8 > self.virt:
            return None
        p = self.u64(o)
        return self.virt + p - PBASE if PBASE <= p < PBASE + len(self.d) - self.virt else None

    def _is_geometry(self, g) -> bool:
        vb, mo = self.v(g + 8), self.v(g + 0x40)
        if vb is None or mo is None or self.p(vb + 0x18) is None or self.v(vb + 0x40) is None:
            return False
        ml = self.v(mo)
        return ml is not None and self.p(ml + 0x18) is not None

    def models(self, lst) -> list[int] | None:
        if lst is None or lst + 10 > self.virt:
            return None
        at, n = self.v(lst), self.u16(lst + 8)
        if at is None or not 0 < n <= 64:
            return None
        out = []
        for i in range(n):
            m = self.v(at + 8 * i)
            if m is None or m + 0x38 > self.virt:
                return None
            ga, gn = self.v(m + 8), self.u16(m + 0x36)
            if ga is None or not 0 < gn <= 1024:
                return None
            for k in range(gn):
                g = self.v(ga + 8 * k)
                if g is None or not self._is_geometry(g):
                    return None
            out.append(m)
        return out

    def drawables(self) -> list[int]:
        """Found by their shape, at multiples of 16, as vicerpf does."""
        return [o for o in range(0, max(0, self.virt - 0x60), 16) if self.models(self.v(o + 0x50))]


class Geometry:
    def __init__(self, r: Resource, g: int):
        self.g = g
        self.vb = r.v(g + 8)
        self.vdata = r.p(self.vb + 0x18)
        self.decl = r.v(self.vb + 0x40)
        self.vlen = r.u32(self.vb + 8) * (r.u16(self.vb + 0xC) & 0xFFF)
        self.mo = r.v(g + 0x40)
        self.ml = r.v(self.mo)
        self.mdata = r.p(self.ml + 0x18)
        self.mlen = r.u32(self.ml + 8) * (r.u16(self.ml + 0xC) & 0xFFF)
        self.slots = sorted(((s, r.u32(self.decl + 4 * s), r.u8(self.decl + 0xD0 + s), r.u8(self.decl + 0x104 + s))
                             for s in range(52) if r.u8(self.decl + 0xD0 + s)), key=lambda x: x[1])
        md = self.mdata
        self.nmeshlets, self.ntris, self.nrefs = r.u16(md), r.u32(md + 4), r.u32(md + 8)
        self.wide = self.mlen > 0 and 12 + 16 * self.nmeshlets + 4 * self.ntris + 2 * self.nrefs > self.mlen
        self.refs_at = md + 12 + 16 * self.nmeshlets + 4 * self.ntris
        kind = "<u4" if self.wide else "<u2"
        refs = np.frombuffer(r.d, kind, self.nrefs, self.refs_at) if self.nrefs else np.zeros(0, np.uint32)
        self.nverts = int(refs.max()) + 1 if len(refs) else 0


def geometries(r: Resource) -> list[tuple[int, int, Geometry]]:
    """(drawable, model, geometry) of every level of detail of every drawable."""
    out = []
    for dr in r.drawables():
        for lo in LEVELS:
            for m in r.models(r.v(dr + lo)) or []:
                ga = r.v(m + 8)
                out += [(dr, m, Geometry(r, r.v(ga + 8 * i))) for i in range(r.u16(m + 0x36))]
    return out


def regions(data: bytes, virtual: int) -> tuple[np.ndarray, np.ndarray]:
    """(positions in glTF's axes, region byte) of every point of a skin part's nearest level: what garments hide it by; 0 is no region."""
    r = Resource(data, virtual)
    pos, reg = [np.zeros((0, 3))], [np.zeros(0, np.uint8)]
    for dr in r.drawables():
        for m in r.models(r.v(dr + LEVELS[0])) or []:
            ga = r.v(m + 8)
            for i in range(r.u16(m + 0x36)):
                g = Geometry(r, r.v(ga + 8 * i))
                p = _positions(r, g)
                at = next(((off, size) for s, off, size, _f in g.slots if s == 26), None)
                pos.append(np.stack([p[:, 0], p[:, 2], -p[:, 1]], 1))
                reg.append(np.frombuffer(r.d, np.uint8, g.nverts * at[1], g.vdata + at[0]).reshape(g.nverts, at[1])[:, 0] if at else np.zeros(g.nverts, np.uint8))
    return np.concatenate(pos), np.concatenate(reg)


def _positions(r: Resource, gm: Geometry) -> np.ndarray:
    n = gm.nverts
    off, size, fmt = next((off, size, fmt) for s, off, size, fmt in gm.slots if s == 0)
    if (size, fmt) != (8, 0x10):
        return np.frombuffer(r.d, "<f4", 3 * n, gm.vdata + off).reshape(-1, 3).astype(np.float64)
    q = np.frombuffer(r.d, "<u8", n, gm.vdata + off)
    f = [(q >> np.uint64(8)) & np.uint64(0xFFFFFF),
         ((q >> np.uint64(32)) & np.uint64(0xFFFF)) << np.uint64(8) | (q & np.uint64(0xFF)), q >> np.uint64(48)]
    o, sc, order = r.floats(gm.vdata + 0x60, 3), r.floats(gm.vdata + 0x70, 3), r.u32(gm.vdata + 0x6C)
    pos = np.empty((n, 3))
    for k, axis in enumerate(AXES[order]):
        pos[:, axis] = f[k].astype(np.float64) * sc[k] + o[k]
    return pos


def read_mesh(data: bytes, virtual: int, level: int = 0) -> dict:
    """A level's first geometry as arrays: positions, normals, uvs, faces, bone hashes, numbers and weights. For
    checks and previews; the axes stay the part's."""
    r = Resource(data, virtual)
    dr = r.drawables()[0]
    m = (r.models(r.v(dr + LEVELS[level])) or [None])[0]
    if m is None:
        raise PartError(f"the part has no level {level}")
    gm = Geometry(r, r.v(r.v(m + 8)))
    n = gm.nverts
    slots = {s: (off, size, fmt) for s, off, size, fmt in gm.slots}
    out = {}
    pos = _positions(r, gm)
    out["positions"] = pos
    if 4 in slots and slots[4][2] == 0x29:
        w = np.frombuffer(r.d, "<u4", n, gm.vdata + slots[4][0])
        x, y = (w & 1023) / 1023 * 2 - 1, (w >> 10 & 1023) / 1023 * 2 - 1
        z = 1 - np.abs(x) - np.abs(y)
        neg = z < 0
        x2 = np.where(neg, x - np.sign(x) * -z, x)
        y2 = np.where(neg, y - np.sign(y) * -z, y)
        nn = np.stack([x2, y2, z], 1)
        out["normals"] = nn / np.linalg.norm(nn, axis=1, keepdims=True)
    if 28 in slots:
        off, size, fmt = slots[28]
        out["uvs"] = (np.frombuffer(r.d, "<i2", 2 * n, gm.vdata + off).reshape(-1, 2) / 8192 if size == 4 else
                      np.frombuffer(r.d, "<f4", 2 * n, gm.vdata + off).reshape(-1, 2).astype(np.float64))
    nb = r.u16(m + 0x14)
    lst = r.v(m + 0x28)
    out["bone_hashes"] = [r.u32(lst + 4 * i) for i in range(nb)] if lst is not None else []
    bi, bw = [], []
    for a, b in ((20, 16), (21, 17)):
        if a in slots and b in slots:
            o1, s1, _ = slots[a]
            bi.append(np.frombuffer(r.d, "<u4", 4 * n, gm.vdata + o1).reshape(-1, 4) & 0xFFF if s1 == 16 else
                      np.frombuffer(r.d, "<u1", 4 * n, gm.vdata + o1).reshape(-1, 4))
            bw.append(np.frombuffer(r.d, "<u1", 4 * n, gm.vdata + slots[b][0]).reshape(-1, 4))
    if bi:
        out["bone_index"], out["bone_weight"] = np.concatenate(bi, 1), np.concatenate(bw, 1)
    recs = np.frombuffer(r.d, "<u2", 8 * gm.nmeshlets, gm.mdata + 12).reshape(-1, 8)
    vfirst, tfirst = np.unwrap(recs[:, 2].astype(np.int64), period=65536), np.unwrap(recs[:, 3].astype(np.int64), period=65536)
    tris = np.frombuffer(r.d, "<u4", gm.ntris, gm.mdata + 12 + 16 * gm.nmeshlets)
    refs = np.frombuffer(r.d, "<u4" if gm.wide else "<u2", gm.nrefs, gm.refs_at).astype(np.int64)
    which = np.searchsorted(tfirst, np.arange(gm.ntris), side="right") - 1
    local = np.stack([tris & 127, tris >> 7 & 127, tris >> 14 & 127], 1).astype(np.int64)
    out["faces"] = refs[local + vfirst[which][:, None]] if gm.ntris else np.zeros((0, 3), np.int64)
    return out


# --- the streams of a vertex buffer --------------------------------------------------------------------------------

AXES = {0: (2, 1, 0), 1: (2, 0, 1), 2: (0, 1, 2)}  # the axis each packed position field holds
BITS = (24, 24, 16)


def pack_positions(p: np.ndarray, order: int):
    """The packed words, the offsets and scales for the header, and the positions as they decode."""
    offs, scales, fields, back = [], [], [], np.empty_like(p, dtype=np.float64)
    for k, axis in enumerate(AXES[order]):
        v = p[:, axis].astype(np.float64)
        top = (1 << BITS[k]) - 1
        lo, hi = np.float32(v.min()), np.float32(v.max())
        sc = np.float32((float(hi) - float(lo)) / top) if hi > lo else np.float32(1.0)
        f = np.clip(np.rint((v - float(lo)) / float(sc)), 0, top).astype(np.uint64)
        offs.append(float(lo))
        scales.append(float(sc))
        fields.append(f)
        back[:, axis] = f.astype(np.float64) * float(sc) + float(lo)
    a, b, c = fields
    u = np.uint64
    words = (b & u(0xFF)) | a << u(8) | (b >> u(8) & u(0xFFFF)) << u(32) | c << u(48)
    return words.astype("<u8").tobytes(), offs, scales, back


def pack_octahedral(n: np.ndarray) -> bytes:
    s = np.maximum(np.abs(n).sum(1), 1e-12)
    x, y, z = (n[:, k] / s for k in range(3))
    sx, sy = np.where(x >= 0, 1.0, -1.0), np.where(y >= 0, 1.0, -1.0)
    x, y = np.where(z < 0, (1 - np.abs(y)) * sx, x), np.where(z < 0, (1 - np.abs(x)) * sy, y)
    fx = np.clip(np.rint((x * 0.5 + 0.5) * 1023), 0, 1023).astype(np.uint32)
    fy = np.clip(np.rint((y * 0.5 + 0.5) * 1023), 0, 1023).astype(np.uint32)
    return (fx | fy << 10 | np.uint32(1 << 31)).astype("<u4").tobytes()


def pack_1010102(v: np.ndarray, w: np.ndarray) -> bytes:
    f = np.clip(np.rint((v * 0.5 + 0.5) * 1023), 0, 1023).astype(np.uint32)
    top = np.where(w >= 0, 3, 0).astype(np.uint32)
    return (f[:, 0] | f[:, 1] << 10 | f[:, 2] << 20 | top << 30).astype("<u4").tobytes()


def tangents(mesh: Mesh) -> tuple[np.ndarray, np.ndarray]:
    P, U, F, N = mesh.positions, mesh.uvs, mesh.faces, mesh.normals
    e1, e2 = P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]
    d1, d2 = U[F[:, 1]] - U[F[:, 0]], U[F[:, 2]] - U[F[:, 0]]
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    r = np.where(np.abs(det) > 1e-14, 1 / np.where(np.abs(det) > 1e-14, det, 1), 0)[:, None]
    sd, td = (d2[:, 1:] * e1 - d1[:, 1:] * e2) * r, (d1[:, :1] * e2 - d2[:, :1] * e1) * r
    t1, t2 = np.zeros_like(P), np.zeros_like(P)
    for k in range(3):
        np.add.at(t1, F[:, k], sd)
        np.add.at(t2, F[:, k], td)
    t = t1 - N * (N * t1).sum(1, keepdims=True)
    ln = np.linalg.norm(t, axis=1)
    flat = ln < 1e-9
    if flat.any():  # any direction across the normal
        a = np.where(np.abs(N[flat, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]])
        t[flat] = a - N[flat] * (N[flat] * a).sum(1, keepdims=True)
        ln = np.linalg.norm(t, axis=1)
    t /= np.maximum(ln, 1e-12)[:, None]
    return t, np.where((np.cross(N, t) * t2).sum(1) >= 0, 1.0, -1.0)


def weight_bytes(w: np.ndarray) -> np.ndarray:
    """(n, k) weights as bytes that add up to 255."""
    w = w / np.maximum(w.sum(1, keepdims=True), 1e-12)
    raw = w * 255
    q = np.floor(raw).astype(np.int64)
    left = 255 - q.sum(1)
    rank = np.argsort(np.argsort(-(raw - q), axis=1, kind="stable"), axis=1, kind="stable")
    q += rank < left[:, None]
    return q.astype(np.uint8)


def _commonest(r: Resource, gm: Geometry, off: int, size: int) -> bytes:
    a = np.frombuffer(r.d, np.uint8, gm.nverts * size, gm.vdata + off).reshape(-1, size)
    if not len(a):
        return bytes(size)
    u, c = np.unique(a, axis=0, return_counts=True)
    return u[c.argmax()].tobytes()


def streams(mesh: Mesh, r: Resource, gm: Geometry):
    """slot -> bytes for every stream the template's declaration names, and the position header."""
    n = len(mesh.positions)
    have = {s for s, *_ in gm.slots}
    sets = [s for s in (16, 17) if s in have]
    k = 4 * len(sets)
    if not k:
        raise PartError("the garment's file has no bone weights to write")
    bi, bw = mesh.bone_index[:, :k], mesh.bone_weight[:, :k]
    q = weight_bytes(bw)
    bi = np.where(q > 0, bi, bi[:, :1])
    order = r.u32(gm.vdata + 0x6C)
    out, head, tan = {}, None, None
    for s, off, size, fmt in gm.slots:
        if s == 0:
            if (size, fmt) != (8, 0x10) or order not in AXES:
                raise PartError(f"positions of format 0x{fmt:x}, size {size}: only the packed form is written")
            raw, offs, scales, back = pack_positions(mesh.positions, order)
            head, out[s] = (offs, order, scales, back), raw
        elif s == 4:
            if (size, fmt) == (4, 0x29):
                out[s] = pack_octahedral(mesh.normals)
            elif (size, fmt) == (4, 0x18):
                out[s] = pack_1010102(mesh.normals, np.ones(n))
            elif (size, fmt) == (12, 6):
                out[s] = mesh.normals.astype("<f4").tobytes()
            else:
                raise PartError(f"normals of format 0x{fmt:x}, size {size}")
        elif s in (8, 9, 10, 11):
            if (size, fmt) != (4, 0x18):
                raise PartError(f"tangents of format 0x{fmt:x}")
            tan = tan or tangents(mesh)
            out[s] = pack_1010102(*tan)
        elif s in (16, 17):
            if (size, fmt) != (4, 0x1C):
                raise PartError(f"weights of format 0x{fmt:x}")
            at = 4 * sets.index(s)
            out[s] = q[:, at:at + 4].tobytes()
        elif s in (20, 21):
            at = 4 * (s - 20)
            if at >= k:
                raise PartError("bone numbers without weights")
            if (size, fmt) == (16, 0x03):
                out[s] = bi[:, at:at + 4].astype("<u4").tobytes()
            elif (size, fmt) == (4, 0x1E):
                if len(mesh.bones) > 256:
                    raise PartError("more than 256 bones in a part whose bone numbers are bytes")
                out[s] = bi[:, at:at + 4].astype(np.uint8).tobytes()
            else:
                raise PartError(f"bone numbers of format 0x{fmt:x}, size {size}")
        elif s in (28, 29, 30, 31):
            if (size, fmt) == (4, 0x26):
                out[s] = np.clip(np.rint(mesh.uvs * 8192), -32768, 32767).astype("<i2").tobytes()
            elif (size, fmt) == (8, 0x10):
                out[s] = mesh.uvs.astype("<f4").tobytes()
            else:
                raise PartError(f"texture coordinates of format 0x{fmt:x}, size {size}")
        elif s == 26 and size == 4:
            # its first byte is the vertex's cull region + 1: 0 is none, so no other garment can hide the piece
            out[s] = (b"\0\0" + _commonest(r, gm, off, size)[2:]) * n
        else:  # colours and slot 33 are not decoded: every vertex gets the template's commonest value
            out[s] = _commonest(r, gm, off, size) * n
    if head is None:
        raise PartError("the garment's file has no positions")
    return out, head


# --- meshlets ------------------------------------------------------------------------------------------------------

def _half_up(x: float) -> int:
    """The smallest half float that is at least x."""
    h = int(np.frombuffer(np.float16(x).tobytes(), "<u2")[0])
    while float(np.frombuffer(struct.pack("<H", h), "<f2")[0]) < x:
        h += 1
    return h


def build_meshlets(points: np.ndarray, faces: np.ndarray):
    """The meshlet buffer (padded to 16 bytes) and its counts: at most 128 vertices and 128 triangles each, with the
    sphere round each one (its centre in cells of 1/16 m, its radius a half float) and no normal cone."""
    ml = meshopt.meshlets(points, faces, 128, 128)
    nt, nr = sum(len(t) for _, t in ml), sum(len(v) for v, _ in ml)
    if len(ml) >= 1 << 11:
        raise PartError(f"{len(ml)} meshlets: a geometry takes at most 2,047")
    if nt != len(faces):
        raise PartError("the meshlets lost triangles")
    out = bytearray(struct.pack("<HHII", len(ml), 0x8000, nt, nr))
    v0 = t0 = 0
    for refs, tris in ml:
        p = points[refs]
        cell = np.floor((p.min(0) + p.max(0)) / 2 * 16).astype(int)
        if (np.abs(cell) >= 2048).any():
            raise PartError("a part of the mesh is more than 128 m away")
        radius = float(np.linalg.norm(p - (cell + 0.5) / 16, axis=1).max())
        x, y, z = (int(c) + 2048 for c in cell)
        out += struct.pack("<HHHHIHH", (len(tris) - 1) << 7 | (len(refs) - 1), _half_up(radius), v0 & 0xFFFF,
                           t0 & 0xFFFF, x | y << 12, z, 0)
        v0 += len(refs)
        t0 += len(tris)
    for k, (_, tris) in enumerate(ml):
        out += (tris[:, 0] | tris[:, 1] << 7 | tris[:, 2] << 14 | k << 21).astype("<u4").tobytes()
    for refs, _ in ml:
        out += refs.astype("<u2").tobytes()
    out += bytes(-len(out) % 16)
    return bytes(out), len(ml), nt, nr


# --- the part ------------------------------------------------------------------------------------------------------

def _blocks(size: int, mask: int) -> int:
    return bool(size & mask) + bool(size & 0xFFF0)


def _physical_size(need: int, template: int) -> int:
    """A length with as many memory blocks as the template's, all buffers inside the first: the game maps the whole
    64 KiB part and the rest as two separate blocks, and nothing may lie across them."""
    big, rest = bool(template & 0xFFFF0000), bool(template & 0xFFF0)
    whole = -(-need // 0x10000) * 0x10000
    if big and rest:
        return whole + 16
    if rest and need <= 0xFFF0:
        return max(need, 16)
    return whole


def _box(p: np.ndarray):
    return p.min(0), p.max(0)


def simulated(data: bytes, virtual: int) -> bool:
    """Whether the game moves a garment's cloth by itself: its file then holds more than meshes beside them, or the bits above a vertex's
    bone numbers are set (vicerpf's docs/FORMAT.md; seen in shirts and canopies)."""
    r = Resource(data, virtual)
    geoms = [g for _, _, g in geometries(r)]
    known = {o for g in geoms for o in (g.vb + 0x18, g.ml + 0x18)}
    ptr = np.frombuffer(data[:virtual // 8 * 8], "<u8")
    if any(int(o) not in known for o in np.nonzero((ptr >= PBASE) & (ptr < PBASE + len(data) - virtual))[0] * 8):
        return True
    for g in geoms:
        for s, off, size, _fmt in g.slots:
            if s in (20, 21) and size == 16 and (np.frombuffer(r.d, "<u4", 4 * g.nverts, g.vdata + off) >> 12).any():
                return True
    return False


def geometry_boxes(r: Resource, dr: int) -> tuple[int, int]:
    """Where a drawable keeps a box for each geometry (low corner, high corner, three axes; 0x50 bytes), and how
    many: from about 15 m the game draws the part squeezed into them."""
    ext = r.v(dr + 0xB0)
    at = r.v(ext + 0x40) if ext is not None else None
    if at is None:
        raise PartError("the garment's file has no geometry boxes")
    return at, r.u16(ext + 0x48)


def write(template: bytes, virtual: int, mesh: Mesh) -> tuple[bytes, bytes]:
    """The template's virtual and physical blocks with `mesh` in every geometry."""
    n, m_ = len(mesh.positions), len(mesh.faces)
    for have, most, what in ((n, MAX_VERTICES, "points"), (m_, MAX_TRIANGLES, "triangles"),
                             (len(mesh.bones), MAX_BONES, "bones")):
        if have > most:
            raise PartError(f"the piece has {have:,} {what}; the game's own clothes stop at {most:,}")
    if not m_:
        raise PartError("the piece has no triangles")
    r = Resource(template, virtual)
    phys_len = len(template) - virtual
    v = bytearray(template[:virtual])
    geoms = geometries(r)
    if not geoms:
        raise PartError("the garment's file holds no model")
    for _, m, _g in geoms:
        if r.u16(m + 0x36) != 1:
            raise PartError("a template model of several geometries")
    known = {}
    for _, _, g in geoms:
        known[g.vb + 0x18] = known[g.ml + 0x18] = g
    ptr = np.frombuffer(template[:virtual // 8 * 8], "<u8")
    for o in np.nonzero((ptr >= PBASE) & (ptr < PBASE + phys_len))[0] * 8:
        if int(o) not in known:
            raise PartError(f"the garment's file holds more than a mesh (a pointer at 0x{int(o):x})")
    # bones: the part's list is the joaat of each name, rising; a vertex's number is its place in it
    hashes = np.array([bone_hash(b) for b in mesh.bones], np.uint64)
    if len(np.unique(hashes)) != len(hashes):
        raise PartError("two bones share a name hash")
    order = np.argsort(hashes)
    place = np.empty(len(order), np.int64)
    place[order] = np.arange(len(order))
    mesh = Mesh(mesh.positions, mesh.normals, mesh.uvs, place[mesh.bone_index], mesh.bone_weight,
                [mesh.bones[i] for i in order], mesh.faces)
    bone_list = hashes[order].astype("<u4").tobytes()

    appended = bytearray()
    buffers: dict[int, bytes] = {}
    points = None
    done = set()
    for dr, m, g in geoms:
        st, (offs, axis_order, scales, back) = streams(mesh, r, g)
        points = back
        start = g.slots[0][1]
        new_at, at = {}, start
        for s, _off, size, _fmt in g.slots:
            new_at[s] = at
            at += size * n
        vlen = at
        if vlen % 4:
            raise PartError("vertex data not a whole number of units")
        head = bytearray(r.d[g.vdata:g.vdata + start])
        starts = sorted((off, s) for s, off, _z, _f in g.slots)
        for w in range(1, min(23, start // 4)):  # words 0 and 23 are constants
            word = struct.unpack_from("<I", head, 4 * w)[0]
            if not word:
                continue
            off, code = (word >> 8) + 64, word & 0xFF
            base, slot = max((x for x in starts if x[0] <= off), default=(None, None))
            if base is None or not g.nverts:
                raise PartError(f"vertex header word {w} (0x{word:08x}) is not understood")
            k, rem = divmod(off - base, g.nverts)
            if rem or k > 16:
                raise PartError(f"vertex header word {w} (0x{word:08x}) is not understood")
            new = new_at[slot] + k * n - 64
            if not 0 <= new < 1 << 24:
                raise PartError("the vertex data is too large for its header")
            struct.pack_into("<I", head, 4 * w, new << 8 | code)
        struct.pack_into("<3fI3f", head, 0x60, *offs, axis_order, *scales)
        buffers[g.vdata - virtual] = bytes(head) + b"".join(st[s] for s, *_ in g.slots)
        for s, *_ in g.slots:
            struct.pack_into("<I", v, g.decl + 4 * s, new_at[s])
        word = r.u32(g.decl + COUNT_AT)
        if word >> 10 != g.nverts:
            raise PartError(f"the declaration counts {word >> 10} vertices, the geometry has {g.nverts}")
        struct.pack_into("<I", v, g.decl + COUNT_AT, n << 10 | word & 0x3FF)
        struct.pack_into("<I", v, g.vb + 8, vlen // 4)
        if r.d[g.g + 0x58:g.g + 0x60] == r.d[g.vb + 8:g.vb + 0x10]:  # the geometry repeats those eight bytes
            v[g.g + 0x58:g.g + 0x60] = v[g.vb + 8:g.vb + 0x10]
        md, nm, nt, nr = build_meshlets(back, mesh.faces)
        buffers[g.mdata - virtual] = md
        struct.pack_into("<I", v, g.ml + 8, len(md) // 4)
        struct.pack_into("<HHI", v, g.mo + 8, nm, nt, nr << 8)
        lo, hi = _box(back)
        mb = r.v(m + 0x18)
        if mb is not None:
            struct.pack_into("<8f", v, mb, *lo, lo[0], *hi, hi[0])
        if m not in done:
            done.add(m)
            old, lst = r.u16(m + 0x14), r.v(m + 0x28)
            if r.u8(m + 0x30) != old & 0xFF:
                raise PartError("the model's two bone counts differ")
            if lst is not None and len(mesh.bones) <= old:
                v[lst:lst + len(bone_list)] = bone_list
            else:
                appended += bytes(-(len(v) + len(appended)) % 16)
                struct.pack_into("<Q", v, m + 0x28, VBASE + len(v) + len(appended))
                appended += bone_list
            struct.pack_into("<H", v, m + 0x14, len(mesh.bones))
            v[m + 0x30] = len(mesh.bones) & 0xFF
        struct.pack_into("<I", v, g.g + 0x2C, len(mesh.bones))
    # the drawables' own bounds lie 1 m higher than the vertices, as in all of the game's parts
    lo, hi = _box(points)
    up = np.array([0, 0, 1.0])
    for dr in {d for d, *_ in geoms}:
        at, count = geometry_boxes(r, dr)
        if count != sum(1 for d, *_ in geoms if d == dr):
            raise PartError("the garment's file has another number of boxes than meshes")
        for k in range(count):
            struct.pack_into("<20f", v, at + 0x50 * k, *lo, 0, *hi, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
        struct.pack_into("<4f", v, dr + 0x20, *((lo + hi) / 2 + up), float(np.linalg.norm(hi - lo)) / 2)
        struct.pack_into("<3f", v, dr + 0x30, *(lo + up))
        struct.pack_into("<3f", v, dr + 0x40, *(hi + up))
    v += appended
    v += bytes(-len(v) % 16)
    if _blocks(len(v), 0x7FFF0000) != _blocks(virtual, 0x7FFF0000):
        raise PartError("the garment's file would take another memory block")
    phys = bytearray()
    for old in sorted(buffers):
        phys += bytes(-len(phys) % 16)
        for o in known:
            if struct.unpack_from("<Q", template, o)[0] - PBASE == old:
                struct.pack_into("<Q", v, o, PBASE + len(phys))
        phys += buffers[old]
    phys += bytes(-len(phys) % 16)
    phys += bytes(_physical_size(len(phys), phys_len) - len(phys))
    if _blocks(len(phys), 0xFFFF0000) != _blocks(phys_len, 0xFFFF0000):
        raise PartError("the garment's file would take another number of memory blocks")
    check(bytes(v), bytes(phys), template, virtual, mesh)
    return bytes(v), bytes(phys)


def check(v: bytes, phys: bytes, template: bytes, virtual: int, mesh: Mesh) -> None:
    """Read the written part back, and refuse it unless every geometry holds the mesh."""
    r, t = Resource(v + phys, len(v)), Resource(template, virtual)
    a, b = geometries(r), geometries(t)
    if len(a) != len(b):
        raise PartError(f"written part: {len(a)} meshes, the template has {len(b)}")
    big = len(phys) & 0xFFFF0000
    for dr, m, g in a:
        if (g.nverts, g.ntris) != (len(mesh.positions), len(mesh.faces)):
            raise PartError(f"written part: a mesh reads back with {g.nverts} points and {g.ntris} triangles")
        if r.u32(g.decl + COUNT_AT) >> 10 != g.nverts or r.u8(m + 0x30) != r.u16(m + 0x14) & 0xFF:
            raise PartError("written part: its counts differ")
        for at, length in ((g.vdata - len(v), g.vlen), (g.mdata - len(v), g.mlen)):
            if big and at < big < at + length:
                raise PartError("written part: a buffer lies across two memory blocks")


def sized(v: bytes, phys: bytes) -> bytes:
    """A sized resource file, as vicerpf's `mod pack` and `mod install` take it."""
    return b"VRES" + struct.pack("<III", 1, len(v), len(phys)) + v + phys


def unsized(data: bytes) -> tuple[bytes, int]:
    if data[:4] != b"VRES":
        raise PartError("not a sized resource")
    _, a, b = struct.unpack_from("<III", data, 4)
    if len(data) != 16 + a + b:
        raise PartError("a sized resource of the wrong length")
    return data[16:], a


# --- the material and the name -------------------------------------------------------------------------------------

def plain_image(data: bytes, virtual: int) -> bytes:
    """The clothes file with the material values of a part that shows the plain picture its kit names: parameter
    0xDC50E20B is 1, 1, and its own wrinkle and pattern pictures are the game's "none"."""
    r, out, seen = Resource(data, virtual), bytearray(data), 0
    for dr in r.drawables():
        group = r.v(dr + 0x10)
        ptrs = r.v(group + 0x10) if group is not None else None
        if ptrs is None:
            continue
        for i in range(r.u16(group + 0x18)):
            sh = r.v(ptrs + 8 * i)
            if sh is None or r.u32(sh) not in CLOTH_SHADERS:
                raise PartError(f"the template's material is {r.u32(sh) if sh is not None else 0:08x}, not plain cloth")
            values, textures, params = r.v(sh + 8), r.v(sh + 0x10), r.v(sh + 0x20)
            nt, na = r.u8(params + 1), r.u8(params + 4)
            for k in range(nt):
                key = r.v(r.v(textures + 8 * k) + 0x30)
                struct.pack_into("<Q", out, key + 8, NO_TEXTURE)
                struct.pack_into("<I", out, key - 8, NO_TEXTURE_32)
            for k in range(nt, na):
                name, where = r.u32(params + 8 + 8 * k), r.u32(params + 12 + 8 * k)
                if name == PLAIN_IMAGE:
                    struct.pack_into("<2f", out, values + (where >> 8 & 0x3FFF), 1.0, 1.0)
                    seen += 1
    if not seen:
        raise PartError("the template's material has no plain picture switch")
    return bytes(out)


def rename(data: bytes, virtual: int, old: int, new: int) -> bytes:
    """The file under another entry's name: it holds the joaat of its own name once."""
    a, b = struct.pack("<I", old), struct.pack("<I", new)
    if data.count(a, 0, virtual) != 1:
        raise PartError("the template doesn't hold its own name once")
    at = data.find(a, 0, virtual)
    return data[:at] + b + data[at + 4:]


def named(data: bytes, virtual: int, old: str, new: str) -> bytes:
    """`rename` for a garment's file: all three of a garment's files hold the name without +hi or +lo."""
    for end in ("+hi", "+lo"):
        old, new = old.removesuffix(end), new.removesuffix(end)
    return rename(data, virtual, joaat(old), joaat(new))


def vertex_normals(p: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Smooth normals; vertices at one place share theirs, so texture seams don't show."""
    fn = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    _, inv = np.unique(np.round(p, 5), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    acc = np.zeros((inv.max() + 1, 3))
    for k in range(3):
        np.add.at(acc, inv[f[:, k]], fn)
    out = acc[inv]
    ln = np.linalg.norm(out, axis=1, keepdims=True)
    return np.where(ln > 1e-12, out / np.maximum(ln, 1e-12), [[0.0, 0.0, 1.0]])
