"""Sims 4 GEOM meshes (resource type 0x015A1849), as s4pi's GEOM.cs and GeomResource.cs read them.

A GEOM resource is an RCOL container holding one GEOM chunk:
  RCOL: u32 version, u32 public chunks, u32 unused, u32 external count, u32 internal count,
        internal keys (u64 instance, u32 type, u32 group each), external keys, then per internal
        chunk (u32 position, u32 size).
  GEOM: 'GEOM', u32 version (5, 0x0C-0x0E), u32 key-table offset, u32 key-table size,
        u32 shader (if not 0: u32 size + that many bytes of shader parameters), u32 merge group,
        u32 sort order, u32 vertex count, u32 format count + formats (u32 usage, u32 data type,
        u8 size), the vertices (each format's bytes in turn), u32 sub-mesh count, u8 index size,
        u32 index count, the indices; then lists that differ by version (_tail), the bones' name hashes and
        the keys of the pictures the shader names.
Vertex usages: 1 position (3 floats), 2 normal (3 floats), 3 UV (2 floats; may repeat),
4 bone indices, 5 weights, 6 tangent, 7 colour, 10 vertex id.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

import numpy as np

NORMAL_MAP = 0x6E56548A  # shader parameters, by name hash
GLASS = 0x5EDA9CDE  # the shader of see-through parts


class GeomError(Exception):
    pass


@dataclass
class Mesh:
    positions: np.ndarray  # (n, 3) float32
    normals: np.ndarray | None
    uvs: list[np.ndarray]  # each (n, 2) float32
    faces: np.ndarray  # (m, 3) uint32
    version: int
    shader: int
    bone_index: np.ndarray | None = None  # (n, 4) into bone_hashes
    bone_weight: np.ndarray | None = None  # (n, 4), 0..1
    bone_hashes: list[int] = field(default_factory=list)
    keys: list[tuple[int, int, int]] = field(default_factory=list)  # (type, group, instance)
    normal_map: int | None = None  # index into keys
    note: str = ""

    @property
    def vertex_count(self) -> int:
        return len(self.positions)


def _geom_offset(data: bytes) -> int:
    if data[:4] == b"GEOM":
        return 0
    # RCOL header
    if len(data) >= 20:
        _ver, _pub, _unused, ext, internal = struct.unpack_from("<5I", data, 0)
        if 0 < internal < 64 and ext < 256:
            p = 20 + 16 * (internal + ext)
            for i in range(internal):
                pos, size = struct.unpack_from("<II", data, p + 8 * i)
                if pos + 4 <= len(data) and data[pos:pos + 4] == b"GEOM":
                    return pos
    i = data.find(b"GEOM")
    while i >= 0:
        if i + 8 <= len(data) and struct.unpack_from("<I", data, i + 4)[0] in (5, 0x0C, 0x0D, 0x0E, 0x0F):
            return i
        i = data.find(b"GEOM", i + 1)
    raise GeomError("no GEOM chunk in the resource")


def parse(data: bytes) -> Mesh:
    o = _geom_offset(data)
    p = o + 4
    version, _tgi_off, _tgi_size, shader = struct.unpack_from("<4I", data, p)
    p += 16
    if version not in (5, 0x0C, 0x0D, 0x0E, 0x0F):
        raise GeomError(f"GEOM version 0x{version:X} not known")
    normal_map = None
    if shader:
        size = struct.unpack_from("<I", data, p)[0]
        normal_map = _parameter(data[p + 4:p + 4 + size], NORMAL_MAP)
        p += 4 + size
    _merge, _sort, nverts, nfmt = struct.unpack_from("<4I", data, p)
    p += 16
    if nverts > 2_000_000 or nfmt > 32:
        raise GeomError(f"implausible GEOM ({nverts} vertices, {nfmt} formats)")
    fmts = []
    for _ in range(nfmt):
        usage, dtype = struct.unpack_from("<II", data, p)
        size = data[p + 8]
        fmts.append((usage, dtype, size))
        p += 9
    stride = sum(f[2] for f in fmts)
    vb = np.frombuffer(data, np.uint8, count=nverts * stride, offset=p).reshape(nverts, stride)
    p += nverts * stride
    pos = nrm = bone_i = bone_w = None
    uvs = []
    col = 0
    for usage, _dtype, size in fmts:
        chunk = np.ascontiguousarray(vb[:, col:col + size])
        if usage == 1 and pos is None:
            pos = chunk.view("<f4").reshape(nverts, size // 4)[:, :3].astype(np.float32)
        elif usage == 2 and nrm is None:
            nrm = chunk.view("<f4").reshape(nverts, size // 4)[:, :3].astype(np.float32)
        elif usage == 3:
            uvs.append(chunk.view("<f4").reshape(nverts, size // 4)[:, :2].astype(np.float32))
        elif usage == 4 and size >= 4:
            bone_i = chunk[:, :4].copy()
        elif usage == 5 and size >= 4:
            bone_w = (chunk.view("<f4").reshape(nverts, size // 4)[:, :4] if size >= 16 else chunk[:, :4] / 255).astype(np.float32)
        col += size
    if pos is None:
        raise GeomError("GEOM has no positions")
    _nsub = struct.unpack_from("<I", data, p)[0]
    isize = data[p + 4]
    nidx = struct.unpack_from("<I", data, p + 5)[0]
    p += 9
    dt = {1: np.uint8, 2: "<u2", 4: "<u4"}.get(isize)
    if dt is None:
        raise GeomError(f"index size {isize}")
    idx = np.frombuffer(data, dt, count=nidx, offset=p).astype(np.uint32)
    if idx.size and idx.max() >= nverts:
        raise GeomError("an index points past the vertices")
    p += nidx * isize
    out = Mesh(pos, nrm, uvs, idx[:len(idx) // 3 * 3].reshape(-1, 3), version, shader)
    try:
        out.bone_hashes, out.keys = _tail(data, p, version)
    except (struct.error, GeomError) as e:  # the shape is read; a newer version's end isn't known here
        out.note = f"its bones couldn't be read ({e})"
        return out
    if normal_map is not None and 0 <= normal_map < len(out.keys):
        out.normal_map = normal_map
    if bone_i is not None and bone_w is not None and out.bone_hashes:
        bone_w[bone_i >= len(out.bone_hashes)] = 0
        out.bone_index, out.bone_weight = bone_i, bone_w
    return out


def _parameter(block: bytes, want: int) -> int | None:
    """A shader parameter's first value: 'MTNF', u32, u32 data size, u32 count, then (name hash, kind, values, offset) for
    each, then the values in that order."""
    try:
        if block[:4] != b"MTNF":
            return None
        count = struct.unpack_from("<I", block, 12)[0]
        p = 16 + 16 * count
        for i in range(count):
            name, _kind, n, _at = struct.unpack_from("<4I", block, 16 + 16 * i)
            if name == want and n:
                return struct.unpack_from("<I", block, p)[0]
            p += 4 * n
    except struct.error:
        pass
    return None


def _tail(d: bytes, p: int, version: int) -> tuple[list[int], list[tuple[int, int, int]]]:
    """The bones' name hashes and the pictures' keys, past the lists that sew garments together."""
    def count(at, size):
        n = struct.unpack_from("<I", d, at)[0]
        if n * size > len(d) - at:
            raise GeomError("a list runs past the end")
        return n, at + 4
    if version == 5:
        p += 4
    else:
        n, p = count(p, 8)  # texture seams: vertex, how many, (u, v) each
        for _ in range(n):
            p += 8 + 8 * struct.unpack_from("<I", d, p + 4)[0]
        if version >= 0x0D:
            n, p = count(p, 6)  # seams between garments
            p += 6 * n
        each = 66 if version >= 0x0E else 63
        n, p = count(p, each)  # where hands touch the cloth
        p += each * n
    n, p = count(p, 4)
    hashes = list(struct.unpack_from(f"<{n}I", d, p))
    p += 4 * n
    if version >= 0x0F:
        n, p = count(p, 20)
        p += 20 * n
    keys = []
    if p + 4 <= len(d):
        n, p = count(p, 16)
        keys = [struct.unpack_from("<IIQ", d, p + 16 * i) for i in range(n)]
    return hashes, keys
