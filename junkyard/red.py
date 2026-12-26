"""Cyberpunk 2077's files, read only: the archive a mod comes in (.archive), the game's own file format inside it (CR2W), and what clothes are
made of there: meshes with their bones and weights, textures, materials, and the layered masks.

Written anew in numpy after WolvenKit's source (GPL-3.0, https://github.com/WolvenKit/WolvenKit), which is the community's description of these
formats. The compression is Kraken's; a small library of ours around oozextract (MIT), which is safe Rust, unpacks it (tools/unpack): these files come
from the internet, and a damaged one mustn't do more than fail. Nothing of the game itself is read or shipped: only the mod file that the player chose.

Every value in a CR2W file has its name, type and size beside it, so the reader needs no list of the game's classes: it reads what it knows and
steps over the rest."""
from __future__ import annotations

import ctypes
import io
import os
import platform
import struct
import sys
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

HEADER = 0xAC
MOST = 1 << 30  # a file inside an archive


class RedError(ValueError):
    pass


def unkark(data: bytes, size: int | None = None) -> bytes:
    """Kraken, with the game's own small header in front ("KARK", then the size)."""
    if data[:4] != b"KARK":
        return data
    n = struct.unpack_from("<I", data, 4)[0]
    return _kraken(data[8:], n)


def _kraken(data: bytes, n: int) -> bytes:
    if n > MOST:
        raise RedError("a file in it says it is larger than 1 GB")
    if not n:
        return b""
    out = np.empty(n, np.uint8)
    if _library().junkyard_unpack(bytes(data), len(data), out.ctypes.data, n) != n:
        raise RedError("a file in it can't be unpacked: it is damaged. Download it again")
    return out.tobytes()


_lib = None


def _library():
    global _lib
    if _lib is None:
        arm = platform.machine().lower() in ("arm64", "aarch64")
        name = "unpack_win64.dll" if sys.platform == "win32" else "libunpack_mac.dylib" if sys.platform == "darwin" else "libunpack_linux_arm64.so" if arm else "libunpack_linux64.so"
        try:
            lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "native", name))
        except OSError as e:
            raise RedError("the part of JUNKYARD that unpacks Cyberpunk 2077 files can't be loaded. Run the updater again") from e
        lib.junkyard_unpack.restype = ctypes.c_int64
        lib.junkyard_unpack.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        lib.junkyard_unpack_quiet()
        _lib = lib
    return _lib


def path_hash(path: str) -> int:
    """How an archive knows a file: FNV-1a, 64 bits, over its path in small letters with backslashes."""
    h = 0xCBF29CE484222325
    for c in clean(path).encode("utf-8", "replace"):
        h = ((h ^ c) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def clean(path: str) -> str:
    p = path.strip().strip("\"'").replace("/", "\\").lower()
    while "\\\\" in p:
        p = p.replace("\\\\", "\\")
    return p.strip("\\")


class Archive:
    """A mod's .archive: a table of files, known by the hash of their path. Archives made with WolvenKit carry the paths too."""

    def __init__(self, path: str):
        self.path, self.files, self.names = path, {}, {}
        try:
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                head = f.read(HEADER + 20)
                if len(head) < HEADER or head[:4] != b"RDAR":
                    raise RedError("it isn't an archive of Cyberpunk 2077")
                at, n = struct.unpack_from("<QI", head, 8)
                if at + n > size or n > 1 << 28:
                    raise RedError("the archive isn't whole. Download it again")
                f.seek(at)
                index = f.read(n)
                own = head[HEADER:]  # WolvenKit's list of the files' paths lies right after the header
                names = b""
                if own[:4] in (b"SRXL", b"LXRS") and len(own) == 20 and (n := struct.unpack_from("<I", own, 12)[0]) <= 1 << 26:
                    f.seek(HEADER + 20)
                    names = own + f.read(n)
        except (OSError, struct.error) as e:
            raise RedError(f"it can't be read ({e})") from e
        try:
            files, parts, _deps = struct.unpack_from("<III", index, 16)
            at, end = 28, 28 + files * 56 + parts * 16
            if end > len(index):
                raise RedError("the archive isn't whole. Download it again")
            segs = np.frombuffer(index, np.dtype([("at", "<u8"), ("packed", "<u4"), ("size", "<u4")]), parts, at + files * 56)
            for i in range(files):
                h, _time, _inline, a, b = struct.unpack_from("<QqIII", index, at + i * 56)
                if a < b <= parts:
                    self.files[h] = [(int(s["at"]), int(s["packed"]), int(s["size"])) for s in segs[a:b]]
        except struct.error as e:
            raise RedError("the archive isn't whole. Download it again") from e
        for p in self._paths(names):
            self.names[path_hash(p)] = clean(p)

    @staticmethod
    def _paths(d: bytes) -> list[str]:
        if len(d) < 20:
            return []
        _v, size, packed, count = struct.unpack_from("<IIII", d, 4)
        try:
            text = _kraken(d[20:20 + packed], size) if size > packed else d[20:20 + size]
        except RedError:
            return []
        return [x.decode("latin-1") for x in text.split(b"\0")[:count] if x]

    def __contains__(self, h: int) -> bool:
        return h in self.files

    def raw(self, h: int) -> tuple[bytes, list[bytes]]:
        """(the file, unpacked, its buffers as they lie in the archive)"""
        with open(self.path, "rb") as f:
            out = []
            for i, (at, packed, size) in enumerate(self.files[h]):
                if packed > MOST:
                    raise RedError("a file in it says it is larger than 1 GB")
                f.seek(at)
                d = f.read(packed)
                if len(d) < packed:
                    raise RedError("the archive isn't whole. Download it again")
                out.append(unkark(d) if i == 0 and packed != size else d)
        return out[0], out[1:]

    def kind(self, h: int) -> str:
        """The class of a file's first object: CMesh, CBitmapTexture ..."""
        try:
            d, _ = self.raw(h)
            return File(d, [], only_root=True).root_name
        except (RedError, struct.error, IndexError, UnicodeError):
            return ""


# --- the file format -----------------------------------------------------------------------------------------------------

NUMBERS = {"Bool": "?", "Int8": "b", "Uint8": "B", "Int16": "h", "Uint16": "H", "Int32": "i", "Uint32": "I", "Int64": "q", "Uint64": "Q", "Float": "f", "Double": "d",
           "TweakDBID": "Q", "CRUID": "Q", "CDateTime": "Q"}
SIZES = {k: struct.calcsize("<" + v) for k, v in NUMBERS.items()}


class Ref(str):
    """A path to another file."""


class Handle(int):
    """Another object of the same file."""


@dataclass
class Unknown:
    type: str


class File:
    """A CR2W file. `root`: its first object, as a dictionary."""

    def __init__(self, data: bytes, buffers: list[bytes], only_root: bool = False):
        self.d, self.extra = data, buffers
        if data[:4] != b"CR2W":
            raise RedError("not a file of the game's format")
        self.version = struct.unpack_from("<I", data, 4)[0]
        if not 163 <= self.version <= 400:
            raise RedError("a file in it has a version that isn't known")
        tables = [struct.unpack_from("<III", data, 40 + 12 * i) for i in range(10)]
        at, n, _ = tables[0]
        text = data[at:at + n]
        word = lambda o: text[o:text.index(b"\0", o)].decode("utf-8", "replace")  # noqa: E731
        self.names = [word(struct.unpack_from("<I", data, tables[1][0] + 8 * i)[0]) for i in range(tables[1][1])]
        self.imports = [Ref(word(struct.unpack_from("<I", data, tables[2][0] + 8 * i)[0])) for i in range(tables[2][1])]
        self.exports = [struct.unpack_from("<HHIIIII", data, tables[4][0] + 24 * i) for i in range(tables[4][1])]
        self.buffers = [struct.unpack_from("<IIIIII", data, tables[5][0] + 24 * i) for i in range(tables[5][1])]
        self.embedded = [struct.unpack_from("<IIQ", data, tables[6][0] + 16 * i) for i in range(tables[6][1])]
        if not self.exports:
            raise RedError("an empty file")
        self.root_name = self.names[self.exports[0][0]]
        self._objects: dict[int, dict] = {}
        self.root = {} if only_root else self.object(0)

    def object(self, i: int) -> dict:
        """The file's object i, with "" for its class."""
        if i not in self._objects:
            if not 0 <= i < len(self.exports):
                return {}
            c, _f, _p, size, at, _t, _crc = self.exports[i]
            out = self._objects[i] = {"": self.names[c]}
            r = _Reader(self, at, at + size)
            r.fields(out)
            out["\0rest"] = (r.at, at + size)  # what comes after the fields (a material's values)
        return self._objects[i]

    def get(self, v) -> dict:
        """What a handle points at."""
        return self.object(int(v)) if isinstance(v, Handle) and v >= 0 else v if isinstance(v, dict) else {}

    def buffer(self, i) -> bytes:
        """The bytes of a buffer, unpacked."""
        if isinstance(i, bytes):
            return unkark(i)
        if not isinstance(i, int) or i < 0:
            return b""
        if i < len(self.extra):  # in an archive the buffers are pieces of their own
            return unkark(self.extra[i])
        if i < len(self.buffers):
            _f, _i, at, packed, _size, _crc = self.buffers[i]
            return unkark(self.d[at:at + packed])
        return b""

    def values(self, obj: dict) -> dict:
        """A material's own settings: name -> value."""
        at, end = obj.get("\0rest", (0, 0))
        out: dict = {}
        if end - at < 4:
            return out
        r = _Reader(self, at, end)
        for _ in range(min(r.num("I"), 500)):
            stop = r.at + r.num("i")
            name, kind = r.name(), r.name()
            if stop > end or stop <= r.at - 1:
                break
            out[name] = r.value(kind, stop)
            r.at = stop
        return out


class _Reader:
    def __init__(self, f: File, at: int, end: int):
        self.f, self.d, self.at, self.end = f, f.d, at, end

    def num(self, code: str):
        v = struct.unpack_from("<" + code, self.d, self.at)[0]
        self.at += struct.calcsize("<" + code)
        return v

    def name(self) -> str:
        return self.f.names[self.num("H")]

    def fields(self, out: dict) -> dict:
        if self.num("B") != 0:
            raise RedError("a part of a file that isn't understood")
        while self.at < self.end:
            n = self.num("H")
            if n == 0:
                break
            name, kind = self.f.names[n], self.name()
            stop = self.at + self.num("I")
            if stop > self.end or stop < self.at:
                raise RedError("a part of a file that isn't understood")
            try:
                out[name] = self.value(kind, stop)
            except (RedError, struct.error, IndexError, UnicodeError):
                out[name] = Unknown(kind)
            self.at = stop
        return out

    def value(self, kind: str, stop: int):
        """A value whose end is known."""
        if kind.startswith("array:") or kind.startswith("static:") or kind[:1] == "[":
            inner = kind[6:] if kind.startswith("array:") else kind.split(",", 1)[1] if kind.startswith("static:") else kind[kind.index("]") + 1:]
            n = self.num("I")
            if inner in NUMBERS:
                n = min(n, (stop - self.at) // SIZES[inner])
                out = np.frombuffer(self.d, "<" + NUMBERS[inner], n, self.at)
                self.at += n * SIZES[inner]
                return out
            if n > stop - self.at:
                raise RedError("a list that is longer than its file")
            words = stop - self.at == 2 * n  # names of an enumeration, or of anything else that takes two bytes
            return [self._inner(inner, stop, words) for _ in range(n)]
        return self._inner(kind, stop, stop - self.at == 2)

    def _inner(self, kind: str, stop: int, word: bool):
        if kind in NUMBERS:
            return self.num(NUMBERS[kind])
        if kind == "CName":
            return self.name()
        if kind.startswith(("rRef:", "raRef:")):
            i = self.num("H")
            return self.f.imports[i - 1] if 0 < i <= len(self.f.imports) else Ref("")
        if kind.startswith(("handle:", "whandle:")):
            return Handle(self.num("i") - 1)
        if kind in ("String", "NodeRef"):
            return self._string()
        if kind == "DataBuffer":
            n = self.num("I")
            if n > 0x80000000:
                return (n ^ 0x80000000) - 1
            if n == 0x80000000:
                return b""
            v = self.d[self.at:self.at + n]
            self.at += n
            return v
        if kind == "serializationDeferredDataBuffer":
            return self.num("H") - 1
        if kind == "SharedDataBuffer":
            n = self.num("I")
            v = self.d[self.at:self.at + n]
            self.at += n
            return v
        if kind.startswith(("array:", "static:", "[")):
            return self.value(kind, stop)
        if kind.startswith(("curveData:", "multiChannelCurve:", "script_ref:")) or kind in ("Variant", "CGUID", "LocalizationString"):
            raise RedError("not needed for clothes")
        if word:  # one of an enumeration, by its name
            return self.name()
        r = _Reader(self.f, self.at, stop)
        out = r.fields({"": kind})
        self.at = r.at
        return out

    def count(self) -> int:
        """A number of one to five bytes, as lists after an object's fields begin."""
        b = self.num("B")
        n, more, shift = b & 0x3F, bool(b & 0x40), 6
        while more and shift < 40:
            c = self.num("B")
            n |= (c & 0x7F) << shift
            more, shift = bool(c & 0x80), shift + 7
        return 0 if b & 0x80 else n

    def string(self) -> str:
        return self._string()

    def _string(self) -> str:
        b = self.num("B")
        utf8, n, more, shift = bool(b & 0x80), b & 0x3F, bool(b & 0x40), 6
        while more:
            b = self.num("B")
            n |= (b & 0x7F) << shift
            more, shift = bool(b & 0x80), shift + 7
        size = n if utf8 else 2 * n
        v = self.d[self.at:self.at + size]
        self.at += size
        return v.decode("utf-8" if utf8 else "utf-16-le", "replace")


Reader = _Reader


# --- textures ------------------------------------------------------------------------------------------------------------

BLOCKS = {"TCM_DXTNoAlpha": (71, 8), "TCM_DXTAlpha": (77, 16), "TCM_DXTAlphaLinear": (77, 16), "TCM_Normalmap": (83, 16), "TCM_Normals_DEPRECATED": (71, 8), "TCM_NormalsHigh_DEPRECATED": (77, 16),
          "TCM_NormalsGloss_DEPRECATED": (77, 16), "TCM_QualityR": (80, 8), "TCM_QualityRG": (83, 16), "TCM_QualityColor": (98, 16)}  # the number of the format in a .dds, bytes of a 4 x 4 block
RAW = {"TRF_TrueColor": ("<u1", 4), "TRF_Grayscale": ("<u1", 1), "TRF_Grayscale_Font": ("<u1", 1), "TRF_R8G8": ("<u1", 2), "TRF_DeepColor": ("<u2", 4), "TRF_HDRHalf": ("<f2", 4), "TRF_HDRFloat": ("<f4", 4), "TRF_HDRFloatGrayscale": ("<f4", 1)}


def blocks(data: bytes, w: int, h: int, dxgi: int, size: int) -> np.ndarray:
    """A block-compressed picture -> (h, w, 4). Pillow reads it, as a .dds."""
    need = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * size
    if len(data) < need:
        raise RedError("a texture that isn't whole")
    head = struct.pack("<4s7I44x", b"DDS ", 124, 0x81007, h, w, need, 0, 1) + struct.pack("<II4s5I", 32, 4, b"DX10", 0, 0, 0, 0, 0) + struct.pack("<5I", 0x1000, 0, 0, 0, 0) + struct.pack("<5I", dxgi, 3, 0, 1, 0)
    with Image.open(io.BytesIO(head + data[:need])) as im:
        im.load()
        return np.asarray(im.convert("RGBA")) if im.mode != "RGBA" else np.asarray(im)


def texture(f: File, side: int = 2048) -> np.ndarray:
    """A CBitmapTexture -> RGBA, no larger than `side` (the file has the smaller copies too)."""
    t = f.root
    if f.root_name != "CBitmapTexture":
        raise RedError("not a texture")
    setup = t.get("setup") if isinstance(t.get("setup"), dict) else {}
    pack, raw = setup.get("compression", "TCM_None"), setup.get("rawFormat", "TRF_TrueColor")
    res = t.get("renderTextureResource") if isinstance(t.get("renderTextureResource"), dict) else {}
    blob = f.get(res.get("renderResourceBlobPC")) or f.get(t.get("renderResourceBlob"))
    head = blob.get("header") if isinstance(blob.get("header"), dict) else {}
    size = head.get("sizeInfo") if isinstance(head.get("sizeInfo"), dict) else {}
    w, h = int(size.get("width") or t.get("width") or 0), int(size.get("height") or t.get("height") or 0)
    data = f.buffer(blob.get("textureData", -1))
    if not (0 < w <= 16384 and 0 < h <= 16384) or not data:
        raise RedError("a texture without a picture")
    mips = head.get("mipMapInfo") if isinstance(head.get("mipMapInfo"), list) else []
    spots = [(int((m.get("placement") or {}).get("offset", 0)), int((m.get("layout") or {}).get("rowPitch", 0))) for m in mips if isinstance(m, dict)]
    level = 0
    while max(w, h) >> level > side and level + 1 < len(spots):
        level += 1
    at, pitch = spots[level] if spots else (0, 0)
    w, h, data = max(w >> level, 1), max(h >> level, 1), data[at:]
    if pack in BLOCKS:
        dxgi, block = BLOCKS[pack]
        wide, tall = max(1, (w + 3) // 4) * block, max(1, (h + 3) // 4)
        if pitch > wide and len(data) >= pitch * (tall - 1) + wide:  # rows with a gap after them
            data = b"".join(data[y * pitch:y * pitch + wide] for y in range(tall))
        return blocks(data, w, h, dxgi, block)
    if pack not in ("TCM_None", None) or raw not in RAW:
        raise RedError(f"a kind of texture that isn't read ({pack}, {raw})")
    kind, chans = RAW[raw]
    wide = w * chans * np.dtype(kind).itemsize
    pitch = pitch if pitch > wide else wide
    if len(data) < pitch * (h - 1) + wide:
        raise RedError("a texture that isn't whole")
    a = np.stack([np.frombuffer(data, kind, w * chans, y * pitch) for y in range(h)]).reshape(h, w, chans)
    if kind == "<u2":
        a = (a >> 8).astype(np.uint8)
    elif kind != "<u1":
        a = (np.clip(np.nan_to_num(a.astype(np.float32)), 0, 1) * 255).astype(np.uint8)
    out = np.full((h, w, 4), 255, np.uint8)
    out[..., :3] = a[..., :1] if chans == 1 else np.dstack([a, np.zeros_like(a[..., :1])]) if chans == 2 else a[..., :3]
    if chans == 4:
        out[..., 3] = a[..., 3]
    return out


def layers(f: File, side: int = 1024) -> np.ndarray:
    """A Multilayer_Mask -> (layers, h, w): where each layer of a layered material shows. The game keeps them as small tiles in one atlas."""
    if f.root_name != "Multilayer_Mask":
        raise RedError("not a mask")
    res = f.root.get("renderResourceBlob") if isinstance(f.root.get("renderResourceBlob"), dict) else {}
    blob = f.get(res.get("renderResourceBlobPC"))
    head = blob.get("header") if isinstance(blob.get("header"), dict) else {}
    n = lambda k: int(head.get(k, 0) or 0)  # noqa: E731
    aw, ah, count, mw, mh, lw, tile = n("atlasWidth"), n("atlasHeight"), n("numLayers"), n("maskWidth"), n("maskHeight"), n("maskWidthLow"), n("maskTileSize")
    if not (0 < aw <= 16384 and 0 < ah <= 16384 and 0 < mw <= 8192 and 0 < mh <= 8192 and 0 < count <= 32 and tile):
        raise RedError("a mask that isn't understood")
    atlas = blocks(f.buffer(blob.get("atlasData", -1)), aw, ah, 80, 8)[..., 0]
    t = np.frombuffer(f.buffer(blob.get("tilesData", -1)), "<u4")
    step = max(1, max(mw, mh) // side)
    ys, xs = np.mgrid[0:mh:step, 0:mw:step]
    up = lambda a, b: (a + b - 1) // b  # noqa: E731
    small = mw // lw if 0 < lw <= mw else 1
    out = np.zeros((count, *ys.shape), np.uint8)
    for i in range(count):
        done = np.zeros(ys.shape, bool)
        for scale, start, wide in ((1, 0, up(mw, tile)), (small, up(mw, tile) * up(mh, tile), up(mw // small, tile))):
            at = (wide * (ys // tile // scale) + xs // tile // scale + start) * 2
            ok = ~done & (at + 1 < len(t))
            a = np.where(ok, at, 0)
            first, bits = t[a].astype(np.int64), t[np.minimum(a + 1, len(t) - 1)].astype(np.int64)
            ok &= bits >> i & 1 == 1
            below = bits & ((1 << i) - 1)
            before = sum((below >> k & 1) for k in range(i)) if i else np.zeros_like(bits)
            where = first + before
            ok &= where < len(t)
            spot = t[np.where(ok, where, 0)].astype(np.int64)
            ux = np.minimum((xs >> (spot >> 20 & 15)) % tile, tile - 1) + 1 + (spot & 1023) * (tile + 2)
            uy = np.minimum((ys >> (spot >> 24 & 15)) % tile, tile - 1) + 1 + (spot >> 10 & 1023) * (tile + 2)
            ok &= (ux < aw) & (uy < ah)
            out[i][ok] = atlas[uy[ok], ux[ok]]
            done |= ok
    return out


# --- meshes --------------------------------------------------------------------------------------------------------------

@dataclass
class Chunk:
    """One part of a mesh, with one material. glTF's axes: y up, facing +z."""
    positions: np.ndarray
    faces: np.ndarray
    uvs: np.ndarray
    bone_index: np.ndarray  # (n, k) into the mesh's bones
    bone_weight: np.ndarray
    number: int  # among all the mesh's parts: how appearances name its material


@dataclass
class Mesh:
    chunks: list[Chunk]
    bones: list[tuple[str, np.ndarray]]  # name, where it is
    looks: dict = field(default_factory=dict)  # appearance -> the material of each part


def _turn(v: np.ndarray) -> np.ndarray:
    """People there look along y, with z up and their left at -x."""
    return np.stack([-v[:, 0], v[:, 2], v[:, 1]], 1)


def _vec(v, n: int = 4) -> np.ndarray:
    return np.array([float((v or {}).get(k, 0.0)) if isinstance(v, dict) else 0.0 for k in "XYZW"[:n]], np.float64)


def _bones(f: File, head: dict) -> list[tuple[str, np.ndarray]]:
    names = [x for x in f.root.get("boneNames", []) if isinstance(x, str)] if isinstance(f.root.get("boneNames"), list) else []
    rig, spots = f.root.get("boneRigMatrices"), head.get("bonePositions")
    out = []
    for i, name in enumerate(names):
        at = None
        m = rig[i] if isinstance(rig, list) and i < len(rig) and isinstance(rig[i], dict) else None
        if m:
            a = np.stack([_vec(m.get(k)) for k in "XYZW"])
            if np.isfinite(a).all() and abs(np.linalg.det(a)) > 1e-8:
                at = np.linalg.inv(a)[3, :3]  # rows: the last one moves
        if at is None and isinstance(spots, list) and i < len(spots):
            at = _vec(spots[i], 3)
        if at is not None and np.isfinite(at).all():
            out.append((name, _turn(at[None])[0]))
        else:
            out.append((name, np.full(3, np.nan)))
    return out


def mesh(f: File) -> Mesh:
    """A CMesh's best level of detail."""
    if f.root_name != "CMesh":
        raise RedError("not a mesh")
    blob = f.get(f.root.get("renderResourceBlob"))
    head = blob.get("header") if isinstance(blob.get("header"), dict) else {}
    infos = head.get("renderChunkInfos")
    data = f.buffer(blob.get("renderBuffer", -1))
    if not isinstance(infos, list) or not infos or not data:
        raise RedError("a mesh without a shape")
    scale, move, start = _vec(head.get("quantizationScale"), 3), _vec(head.get("quantizationOffset"), 3), int(head.get("indexBufferOffset", 0))
    masks = [int(c.get("lodMask", 0)) if isinstance(c, dict) else 0 for c in infos]
    best = 1 if 1 in masks else min((m & -m for m in masks if m), default=0)  # bit 0 is the nearest
    chunks = []
    for i, c in enumerate(infos):
        if not isinstance(c, dict) or best and not masks[i] & best:
            continue
        got = _chunk(c, data, scale, move, start, i)
        if got is not None:
            chunks.append(got)
    if not chunks:
        raise RedError("a mesh without a shape")
    return Mesh(chunks, _bones(f, head), looks(f, len(infos)))


def looks(f: File, parts: int) -> dict[str, list[str]]:
    """A mesh's appearances: name -> the material of each of its parts. One without a list of its own is made after the first (or the one that its
    tag names), with its own name put in."""
    rows, out = [], {}
    for h in f.root.get("appearances", []) if isinstance(f.root.get("appearances"), list) else []:
        a = f.get(h)
        mats = [x for x in a.get("chunkMaterials", []) if isinstance(x, str)] if isinstance(a.get("chunkMaterials"), list) else []
        tags = a.get("tags", {}).get("tags", []) if isinstance(a.get("tags"), dict) else a.get("tags", [])
        rows.append((str(a.get("name", "default")), mats, [str(t) for t in tags] if isinstance(tags, list) else []))
    full = {n: m for n, m, _t in rows if m}
    for name, mats, tags in rows:
        if not mats and full:
            like = next((t for t in tags if t in full), next(iter(full)))
            mats = [x.replace(like, name, 1) if "@" in x else x for x in full[like]]
        if mats:
            out[name] = _repeat(mats, parts)
    return out


def _repeat(mats: list[str], n: int) -> list[str]:
    """Fewer materials than parts: the row goes on from where its last name was first."""
    out, k = list(mats), mats.index(mats[-1]) + 1
    k = 0 if k >= len(mats) else k
    while len(out) < n:
        out.append(out[k])
        k += 1
    return out


def _chunk(c: dict, data: bytes, scale, move, start: int, number: int) -> Chunk | None:
    v, ix = c.get("chunkVertices"), c.get("chunkIndices")
    n, m = int(c.get("numVertices", 0)), int(c.get("numIndices", 0))
    if not isinstance(v, dict) or n < 3 or m < 3:
        return None
    lay = v.get("vertexLayout") if isinstance(v.get("vertexLayout"), dict) else {}
    offs = [int(x) for x in v.get("byteOffsets", [])]
    strides = [int(x) for x in lay.get("slotStrides", [])]
    if not offs or not strides:
        return None
    stride, first, uv, sets, colour = strides[0], offs[0], None, 0, False
    for e in lay.get("elements", []):
        if not isinstance(e, dict):
            continue
        use, s = e.get("usage", "PS_SysPosition"), int(e.get("streamIndex", 0))
        if use == "PS_TexCoord" and uv is None and s < len(offs):
            uv = offs[s]
        sets += use == "PS_SkinIndices"
    k = 4 * sets
    if stride < 8 + 2 * k or first + n * stride > len(data):
        return None
    rows = np.frombuffer(data, np.uint8, n * stride, first).reshape(n, stride)
    pos = rows[:, :6].copy().view("<i2").astype(np.float64) / 32767 * scale + move
    if k:
        bi, bw = rows[:, 8:8 + k].astype(np.int64), rows[:, 8 + k:8 + 2 * k].astype(np.float32) / 255
        total = bw.sum(1, keepdims=True)
        bw[total[:, 0] <= 0, 0] = 1
        bw /= bw.sum(1, keepdims=True)
    else:
        bi, bw = np.zeros((n, 0), np.int64), np.zeros((n, 0), np.float32)
    uvs = np.zeros((n, 2), np.float32)
    if uv and uv + 4 * n <= len(data):
        uvs = np.nan_to_num(np.frombuffer(data, "<f2", 2 * n, uv).reshape(n, 2).astype(np.float32), nan=0, posinf=0, neginf=0)
    at = start + int(ix.get("teOffset", 0) if isinstance(ix, dict) else 0)
    m -= m % 3
    if at + 2 * m > len(data):
        return None
    faces = np.frombuffer(data, "<u2", m, at).reshape(-1, 3)[:, [1, 0, 2]].astype(np.int64)  # they run the other way round
    if faces.max() >= n:
        return None
    return Chunk(_turn(pos).astype(np.float32), faces, uvs, bi, bw, number)
