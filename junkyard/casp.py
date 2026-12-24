"""Sims 4 CAS parts (resource type 0x034AEECB): the piece of clothing a player picks in Create a Sim.

The fields are read in the order TS4SimRipper's CASP.cs (GPL-3.0, versions up to 52+) reads them. The
part's key table is also found through the offset at +4, which every version keeps, so a CAS part of a
newer version still gives its meshes and textures (by type) even if the field walk fails.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

from . import dbpf

BODY_TYPES = {
    0: "All", 1: "Hat", 2: "Hair", 3: "Head", 4: "Face", 5: "Full body", 6: "Top", 7: "Bottom", 8: "Shoes",
    9: "Accessories", 0x0A: "Earrings", 0x0B: "Glasses", 0x0C: "Necklace", 0x0D: "Gloves",
    0x0E: "Bracelet left", 0x0F: "Bracelet right", 0x10: "Lip ring left", 0x11: "Lip ring right", 0x12: "Nose ring left",
    0x13: "Nose ring right", 0x14: "Brow ring left", 0x15: "Brow ring right", 0x16: "Ring, left index", 0x17: "Ring, right index",
    0x18: "Ring, left third", 0x19: "Ring, right third", 0x1A: "Ring, left middle", 0x1B: "Ring, right middle",
    0x1C: "Facial hair", 0x1D: "Lipstick", 0x1E: "Eyeshadow", 0x1F: "Eyeliner", 0x20: "Blush", 0x21: "Face paint",
    0x22: "Eyebrows", 0x23: "Eye colour", 0x24: "Socks", 0x25: "Mascara", 0x26: "Forehead crease", 0x27: "Freckles",
    0x28: "Dimple left", 0x29: "Dimple right", 0x2A: "Tights", 0x2B: "Mole", 0x2C: "Mole", **{t: "Tattoo" for t in range(0x2D, 0x37)},
    0x3A: "Skin overlay", 0x3B: "Fur", 0x3C: "Ears", 0x3D: "Tail", 0x49: "Fingernails", 0x4A: "Toenails",
}
AGES = [(0x01, "baby"), (0x80, "infant"), (0x02, "toddler"), (0x04, "child"), (0x08, "teen"),
        (0x10, "young adult"), (0x20, "adult"), (0x40, "elder")]


class CaspError(Exception):
    pass


@dataclass
class CasPart:
    version: int
    name: str
    keys: list[dbpf.Key]
    body_type: int | None = None
    age_gender: int | None = None
    species: int = 1  # 1 is human
    order: int = 0  # among the swatches of one item
    colours: list[int] = field(default_factory=list)  # the swatch in Create a Sim, 0xAARRGGBB
    lods: list[tuple[int, list[int]]] = field(default_factory=list)  # (lod level, key indices)
    diffuse: int | None = None  # key index
    shadow: int | None = None
    normal: int | None = None
    specular: int | None = None
    walked: bool = False  # all fields read and they ended where the key table begins
    note: str = ""

    @property
    def body_name(self) -> str:
        if self.body_type is None:
            return "?"
        return BODY_TYPES.get(self.body_type, f"type {self.body_type}")

    @property
    def who(self) -> str:
        if self.age_gender is None:
            return "?"
        ages = [n for b, n in AGES if self.age_gender & b]
        g = self.age_gender & 0x3000
        sex = {0x1000: "male", 0x2000: "female", 0x3000: "unisex"}.get(g, "")
        return (", ".join(ages) + (f"; {sex}" if sex else "")) or "?"

    @property
    def adult(self) -> bool:
        """Teens to elders share the adult body; children and younger have bodies of their own."""
        return self.age_gender is None or not self.age_gender & 0xFF or bool(self.age_gender & 0x78)

    @property
    def human(self) -> bool:
        return self.species in (0, 1)

    @property
    def sexes(self) -> str:
        """'f', 'm' or 'fm'."""
        g = (self.age_gender or 0) & 0x3000
        return {0x1000: "m", 0x2000: "f"}.get(g, "fm")

    def key(self, i: int | None) -> dbpf.Key | None:
        if i is None or i < 0 or i >= len(self.keys):
            return None
        return self.keys[i]

    def mesh_keys(self) -> list[tuple[int, dbpf.Key]]:
        """(LOD level, GEOM key), best detail first."""
        out = []
        for lod, idx in self.lods:
            for i in idx:
                k = self.key(i)
                if k and k.type == dbpf.GEOM:
                    out.append((lod, k))
        if not out:  # fall back to the key table
            out = [(n, k) for n, k in enumerate(k for k in self.keys if k.type == dbpf.GEOM)]
        return sorted(out, key=lambda x: x[0])

    def diffuse_key(self) -> dbpf.Key | None:
        k = self.key(self.diffuse)
        if k and k.type in dbpf.IMAGE_TYPES:
            return k
        for t in (dbpf.LRLE, dbpf.RLE2):  # diffuse maps use these; DST is shadow / normal
            for k in self.keys:
                if k.type == t:
                    return k
        return None


class _R:
    def __init__(self, b: bytes, p: int = 0):
        self.b, self.p = b, p

    def take(self, fmt: str):
        v = struct.unpack_from("<" + fmt, self.b, self.p)
        self.p += struct.calcsize("<" + fmt)
        return v if len(v) > 1 else v[0]

    def bytes(self, n: int) -> bytes:
        v = self.b[self.p:self.p + n]
        if len(v) != n:
            raise CaspError("CAS part ends early")
        self.p += n
        return v

    def dotnet_string_be16(self) -> str:
        n = 0
        shift = 0
        while True:
            c = self.take("B")
            n |= (c & 0x7F) << shift
            shift += 7
            if not c & 0x80:
                break
        return self.bytes(n).decode("utf-16-be", "replace")


def parse(data: bytes) -> CasPart:
    if len(data) < 16:
        raise CaspError("CAS part too short")
    r = _R(data)
    version = r.take("I")
    off = r.take("I")
    table_at = 8 + off
    keys = _keys(data, table_at)
    _presets = r.take("i")
    try:
        name = r.dotnet_string_be16()
    except Exception:  # noqa: BLE001
        name = ""
    part = CasPart(version, name, keys)
    try:
        _walk(r, part)
        part.walked = r.p == table_at
        if not part.walked:
            part.note = f"fields ended at {r.p}, key table at {table_at}: version {version} may differ"
    except Exception as e:  # noqa: BLE001 - a newer layout
        part.note = f"fields not read past the name ({e}); meshes and textures picked by type"
    if not part.walked:
        # keep what is safe to trust only when the walk ended right
        part.lods, part.diffuse, part.shadow, part.normal, part.specular = [], None, None, None, None
    return part


def _keys(data: bytes, at: int) -> list[dbpf.Key]:
    if at <= 0 or at >= len(data):
        raise CaspError("CAS part key table is outside the resource")
    n = data[at]
    out = []
    p = at + 1
    for _ in range(n):
        inst, group, typ = struct.unpack_from("<QII", data, p)
        out.append(dbpf.Key(typ, group, inst))
        p += 16
    return out


def _walk(r: _R, part: CasPart) -> None:
    v = part.version
    r.take("f")  # sort priority
    part.order = r.take("H")
    r.take("I")  # outfit id
    r.take("I")  # material hash
    r.take("B")  # parameter flags
    if v >= 39:
        r.take("B")
    if v >= 50:
        r.take("H")  # layer id
    if v >= 51:
        n = r.take("i")
        r.bytes(8 * n)
    else:
        r.take("Q")
        if v >= 41:
            r.take("Q")
    r.take("Q" if v > 36 else "I")  # exclude modifier region flags
    ntags = r.take("i")
    r.bytes(ntags * (6 if v >= 37 else 4))
    r.take("I")  # price
    r.take("I")  # title key
    r.take("I")  # description key
    if v >= 0x2B:
        r.take("I")
    r.take("B")  # texture space
    part.body_type = r.take("I")
    r.take("I")  # body sub type
    part.age_gender = r.take("I")
    if v >= 32:
        part.species = r.take("I")
    if v >= 34:
        r.take("H")
        r.take("B")
        r.bytes(9)
    else:
        u2 = r.take("B")
        if u2 > 0:
            r.take("B")
    ncol = r.take("B")
    part.colours = list(struct.unpack(f"<{ncol}I", r.bytes(4 * ncol)))
    r.take("B")  # buff key
    r.take("B")  # swatch / variant thumbnail key
    if v >= 28:
        r.take("Q")  # voice effect
    if v >= 30:
        nmat = r.take("B")
        if nmat > 0:
            r.bytes(12)
    if v >= 31:
        r.take("I")  # occult flags
    if v >= 0x2E:
        r.take("Q")
    if v >= 38:
        r.take("Q")  # opposite gender part
    if v >= 39:
        r.take("Q")  # fallback part
    if v >= 44:
        r.bytes(8 + 12 + 12 + 12)  # opacity, hue, saturation, brightness sliders
    if v >= 0x2E:
        n = r.take("B")
        r.bytes(n)
    r.take("B")  # naked key
    r.take("B")  # parent key
    r.take("i")  # sort layer
    nlod = r.take("B")
    for _ in range(nlod):
        level = r.take("B")
        r.take("I")
        nassets = r.take("B")
        r.bytes(12 * nassets)
        nidx = r.take("B")
        idx = list(r.bytes(nidx))
        part.lods.append((level, idx))
    nslots = r.take("B")
    r.bytes(nslots)
    part.diffuse = r.take("B")
    part.shadow = r.take("B")
    r.take("B")  # composition method
    r.take("B")  # region map
    nov = r.take("B")
    r.bytes(5 * nov)
    part.normal = r.take("B")
    part.specular = r.take("B")
    if v >= 27:
        r.take("I")  # UV override
    if v >= 29:
        r.take("B")  # emission
    if v >= 42:
        r.take("B")
    if v >= 49:
        r.take("B")
    if v >= 52:
        r.take("B")
