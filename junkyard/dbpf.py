"""Reader for Sims 4 .package files (DBPF 2.1).

Layout (from s4pi's Package.cs, PackageIndex.cs and ResourceIndexEntry.cs, GPL-3.0):
  header, 96 bytes: b"DBPF", major 2, minor 1, ... index count at 36, index position at 64
  (or at 40 when 64 holds 0), index size at 44.
  index: u32 flags, then one u32 for each bit set (bit 0 type, bit 1 group, bit 2 instance high:
  the value every entry shares), then per entry the remaining fields of
  type, group, instance high, instance low, offset, file size (top bit set), memory size,
  u16 compression, u16 committed.
Compression: 0x0000 stored; otherwise the data says which: zlib (starts 0x78) or the older
"internal" RefPack form (second byte 0xFB). 0xFFE0 marks a deleted entry.
"""
from __future__ import annotations

import os
import struct
import zlib
from dataclasses import dataclass

import numpy as np

# Resource types this tool cares about (names as the community tools use them)
CASP = 0x034AEECB
GEOM = 0x015A1849
RLE2 = 0x3453CF95
RLES = 0xBA856C78
LRLE = 0x2BC04EDF
DST = 0x00B2D882
PNG_IMAGE = 0x2F7D0004
THUMB_CAS = 0x3C1AF1F2
THUMB_CAS2 = 0x5B282D45
REGION_MAP = 0xAC16FBEC

TYPE_NAMES = {
    CASP: "CASP (CAS part)",
    GEOM: "GEOM (mesh)",
    RLE2: "RLE2 image",
    RLES: "RLES image",
    LRLE: "LRLE image",
    DST: "DST image",
    PNG_IMAGE: "PNG image",
    THUMB_CAS: "CAS thumbnail",
    THUMB_CAS2: "CAS thumbnail",
    REGION_MAP: "region map",
}
IMAGE_TYPES = (RLE2, LRLE, DST, RLES, PNG_IMAGE)


class PackageError(Exception):
    pass


@dataclass(frozen=True)
class Key:
    type: int
    group: int
    instance: int

    def __str__(self) -> str:
        return f"{self.type:08X}:{self.group:08X}:{self.instance:016X}"


@dataclass
class Entry:
    key: Key
    offset: int
    file_size: int
    mem_size: int
    compression: int

    @property
    def deleted(self) -> bool:
        return self.compression == 0xFFE0


class Package:
    """The list of what is inside is read at once; each resource only when it is asked for (the game's own packages are
    gigabytes). The file isn't kept open, so it can be moved or deleted meanwhile."""

    def __init__(self, path: str | None = None, data: bytes | None = None):
        if data is None and path is None:
            raise ValueError("give a path or the bytes")
        self.path = path
        self.data = data
        self.size = len(data) if data is not None else os.path.getsize(path)
        self.entries: list[Entry] = []
        self._by_key: dict = {}
        self._by_name: dict = {}
        self._parse()
        for e in self.live():
            self._by_key.setdefault(e.key, e)
            self._by_name.setdefault((e.key.type, e.key.instance), e)

    def _at(self, offset: int, n: int) -> bytes:
        if self.data is not None:
            return self.data[offset:offset + n]
        with open(self.path, "rb") as f:
            f.seek(offset)
            return f.read(n)

    def _parse(self) -> None:
        d = self._at(0, 96)
        if len(d) < 96 or d[:4] != b"DBPF":
            raise PackageError("not a Sims 4 .package file (no DBPF header)")
        major, minor = struct.unpack_from("<II", d, 4)
        if major != 2:
            raise PackageError(f"DBPF version {major}.{minor}: only The Sims 4's 2.x is read")
        count = struct.unpack_from("<i", d, 36)[0]
        pos = struct.unpack_from("<I", d, 64)[0] or struct.unpack_from("<I", d, 40)[0]
        if count == 0 or pos == 0:
            return
        if pos + 4 > self.size or count < 0:
            raise PackageError("index is outside the file")
        d = self._at(pos, min(16 + count * 32, self.size - pos))
        flags = struct.unpack_from("<I", d, 0)[0]
        p = 4
        shared = {}
        for bit, name in ((1, "type"), (2, "group"), (4, "ihi")):
            if flags & bit:
                shared[name] = struct.unpack_from("<I", d, p)[0]
                p += 4
        per = 8 - len(shared)  # fields per entry: 3 key words not shared + 5 others
        need = count * per * 4
        if p + need > len(d):
            raise PackageError("index is cut short")
        for _ in range(count):
            vals = {}
            for name in ("type", "group", "ihi"):
                if name in shared:
                    vals[name] = shared[name]
                else:
                    vals[name] = struct.unpack_from("<I", d, p)[0]
                    p += 4
            ilo, off, fsize, msize = struct.unpack_from("<IIII", d, p)
            comp, _committed = struct.unpack_from("<HH", d, p + 16)
            p += 20
            key = Key(vals["type"], vals["group"], (vals["ihi"] << 32) | ilo)
            self.entries.append(Entry(key, off, fsize & 0x7FFFFFFF, msize, comp))

    # --- access -------------------------------------------------------------------------
    def live(self) -> list[Entry]:
        return [e for e in self.entries if not e.deleted]

    def of_type(self, t: int) -> list[Entry]:
        return [e for e in self.live() if e.key.type == t]

    def find(self, key: Key) -> Entry | None:
        # The group is often 0 in one place and the package's own in another: match type + instance.
        return self._by_key.get(key) or self._by_name.get((key.type, key.instance))

    def read(self, e: Entry) -> bytes:
        if e.deleted:
            raise PackageError(f"{e.key} is a deleted entry")
        raw = self._at(e.offset, e.file_size)
        if len(raw) != e.file_size:
            raise PackageError(f"{e.key}: data runs past the end of the file")
        if e.compression == 0x0000 or e.file_size == e.mem_size and raw[:1] != b"\x78" and raw[1:2] != b"\xfb":
            return raw
        if raw[:1] == b"\x78":
            out = zlib.decompressobj().decompress(raw, max(e.mem_size, 1) + 1)
        elif len(raw) > 1 and raw[1] == 0xFB:
            out = refpack_decompress(raw)
        else:
            raise PackageError(f"{e.key}: unknown compression 0x{e.compression:04X}")
        if e.mem_size and len(out) != e.mem_size:
            raise PackageError(f"{e.key}: unpacked {len(out)} bytes, the index says {e.mem_size}")
        return out


def refpack_decompress(src: bytes) -> bytes:
    """The older 'internal' compression (RefPack / QFS), as s4pi's Compression.OldDecompress."""
    if len(src) < 5:
        raise PackageError("RefPack data too short")
    flags = src[0]
    p = 2
    if flags & 0x80:  # 4-byte size
        size = int.from_bytes(src[p:p + 4], "big")
        p += 4
    else:
        size = int.from_bytes(src[p:p + 3], "big")
        p += 3
    out = bytearray(size)
    o = 0
    n = len(src)
    while o < size:
        if p >= n:
            raise PackageError("RefPack data ends early")
        b0 = src[p]
        if b0 <= 0x7F:
            b1 = src[p + 1]
            p += 2
            plain = b0 & 0x03
            copy = ((b0 & 0x1C) >> 2) + 3
            dist = ((b0 & 0x60) << 3) + b1 + 1
        elif b0 <= 0xBF:
            b1, b2 = src[p + 1], src[p + 2]
            p += 3
            plain = (b1 >> 6) & 0x03
            copy = (b0 & 0x3F) + 4
            dist = ((b1 & 0x3F) << 8) + b2 + 1
        elif b0 <= 0xDF:
            b1, b2, b3 = src[p + 1], src[p + 2], src[p + 3]
            p += 4
            plain = b0 & 0x03
            copy = ((b0 & 0x0C) << 6) + b3 + 5
            dist = ((b0 & 0x10) << 12) + (b1 << 8) + b2 + 1
        elif b0 <= 0xFB:
            p += 1
            plain = ((b0 & 0x1F) << 2) + 4
            copy = 0
            dist = 0
        else:
            p += 1
            plain = b0 & 0x03
            copy = 0
            dist = 0
        if plain:
            out[o:o + plain] = src[p:p + plain]
            o += plain
            p += plain
        if copy:
            start = o - dist
            if start < 0:
                raise PackageError("RefPack copy reaches before the start")
            for i in range(copy):  # may overlap itself
                out[o + i] = out[start + i]
            o += copy
        if b0 > 0xFB:
            break
    return bytes(out[:size])


def search(path: str, wanted: set[tuple[int, int]]) -> dict[tuple[int, int], Entry]:
    """The entries with these (type, instance) in a package, without listing the rest: the game's own have hundreds of
    thousands. A file that isn't a package gives none."""
    with open(path, "rb") as f:
        d = f.read(96)
        if len(d) < 96 or d[:4] != b"DBPF" or struct.unpack_from("<I", d, 4)[0] != 2:
            return {}
        count = struct.unpack_from("<I", d, 36)[0]
        pos = struct.unpack_from("<I", d, 64)[0] or struct.unpack_from("<I", d, 40)[0]
        if not count or not pos or count > 20_000_000:
            return {}
        f.seek(pos)
        d = f.read(16 + 32 * count)
    flags = struct.unpack_from("<I", d, 0)[0]
    names = ["type", "group", "ihi"]
    shared = [n for i, n in enumerate(names) if flags & (1 << i)]
    fixed = dict(zip(shared, struct.unpack_from(f"<{len(shared)}I", d, 4)))
    own = [n for n in names if n not in fixed]
    rows = np.frombuffer(d, np.dtype([(n, "<u4") for n in own + ["ilo", "offset", "size", "mem"]] + [("comp", "<u2"), ("done", "<u2")]),
                         count=min(count, (len(d) - 4 - 4 * len(shared)) // (4 * (8 - len(shared)))), offset=4 + 4 * len(shared))
    out = {}
    get = lambda n: rows[n] if n in own else np.full(len(rows), fixed[n], np.uint32)  # noqa: E731
    lows = np.array(sorted({i & 0xFFFFFFFF for _t, i in wanted}), np.uint32)
    at = np.nonzero(np.isin(rows["ilo"], lows) & (rows["comp"] != 0xFFE0))[0]
    kinds, groups, highs = get("type"), get("group"), get("ihi")
    for i in at:
        k = (int(kinds[i]), int(highs[i]) << 32 | int(rows["ilo"][i]))
        if k in wanted and k not in out:
            r = rows[i]
            out[k] = Entry(Key(k[0], int(groups[i]), k[1]), int(r["offset"]), int(r["size"]) & 0x7FFFFFFF, int(r["mem"]), int(r["comp"]))
    return out


def read_entry(path: str, e: Entry) -> bytes:
    """One resource of a package found by `search`."""
    p = Package.__new__(Package)
    p.path, p.data = path, None
    return p.read(e)
