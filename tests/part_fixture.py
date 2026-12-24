"""A ped part (.zdd) built from scratch in the layout vicerpf's docs/FORMAT.md and VicePeds' notes give, to test the
model writer without any game file: three levels of detail, clothes shaders, bone list, bounds, geometry boxes, a vertex
header with tagged words, and 8 or 4 weights a vertex."""
import struct

import numpy as np

from junkyard import part

V, P = part.VBASE, part.PBASE


class Blob:
    def __init__(self):
        self.b = bytearray()

    def add(self, data, align=16):
        self.b += bytes(-len(self.b) % align)
        at = len(self.b)
        self.b += data
        return at

    def put(self, at, fmt, *v):
        struct.pack_into("<" + fmt, self.b, at, *v)


def _tube(n=20, m=12, r=0.17, y0=-0.2, y1=0.4):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    z = np.linspace(y0, y1, m)
    p = np.array([[r * np.cos(t), r * 0.7 * np.sin(t), h] for h in z for t in a])
    nr = np.array([[np.cos(t), np.sin(t), 0] for h in z for t in a])
    uv = np.array([[i / n, j / (m - 1)] for j in range(m) for i in range(n)])
    f = []
    for j in range(m - 1):
        for i in range(n):
            q = [j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i]
            f += [(q[0], q[1], q[2]), (q[0], q[2], q[3])]
    return p, nr, uv, np.array(f)


def make(name="player_story000_00_pantsjeans_fr1_001_slim_hw_long_full", levels=2, weights8=True, shader=0xD5ED50F4,
         bones=("SKEL_Pelvis", "SKEL_L_Thigh", "SKEL_R_Thigh", "SKEL_L_Calf", "SKEL_R_Calf"), pad_physical=0, mesh=None, regions=None):
    """(data, virtual size) of a part of `levels` levels of detail."""
    v, ph = Blob(), Blob()
    v.add(bytes(0x50))  # the dictionary's root
    v.put(0x10, "I", part.joaat(name))
    dr = v.add(bytes(0xC0))
    # shader group: one shader with four textures, two float parameters
    names = [v.add(struct.pack("<IIQQ", 0x11111111 + i, 0, 0, 0x2222222222222222 + i)) for i in range(4)]
    objs = []
    for at in names:
        o = v.add(bytes(0x40))
        v.put(o + 0x30, "Q", V + at + 8)  # the record; its hash at +8, its 32-bit name at -8
        objs.append(o)
    texs = v.add(struct.pack("<4Q", *(V + o for o in objs)))
    vals = v.add(bytes(8) + struct.pack("<8f", 9, 9, 0, 0, 5, 5, 5, 5))
    v.put(vals, "Q", V + vals + 8)
    params = v.add(struct.pack("<8B", 0, 4, 0, 0, 6, 0, 0, 0)
                   + b"".join(struct.pack("<II", h, 4 * i) for i, h in enumerate((0xC6F46E79, 0x1E77BF4C, 0x739E3D0D, 0x8ADB8480)))
                   + struct.pack("<II", 0x12345678, 3 | 8 << 8 | 2 << 22) + struct.pack("<II", part.PLAIN_IMAGE, 3 | 16 << 8 | 2 << 22))
    sh = v.add(bytes(0x40))
    v.put(sh, "I4s", shader, b"atem")
    v.put(sh + 8, "QQ", V + vals, V + texs)
    v.put(sh + 0x20, "Q", V + params)
    shp = v.add(struct.pack("<Q", V + sh))
    group = v.add(bytes(0x20))
    v.put(group + 0x10, "QH", V + shp, 1)
    v.put(dr + 0x10, "Q", V + group)
    allp = []
    hashes = sorted(part.joaat(b) for b in bones)
    for lv in range(levels):
        p, nr, uv, f = mesh or _tube(20 - 6 * lv, 12 - 4 * lv)
        allp.append(p)
        n = len(p)
        slots = [(0, 8, 0x10), (4, 4, 0x29), (16, 4, 0x1C), (20, 16, 0x03), (26, 4, 0x1C), (28, 4, 0x26), (29, 4, 0x26)]
        if weights8:
            slots += [(17, 4, 0x1C), (21, 16, 0x03), (9, 4, 0x18)]
        slots.sort()
        raw, offs, scales, back = part.pack_positions(p, 1)
        q = np.tile([[200, 55, 0, 0]], (n, 1)).astype(np.uint8)
        bi = np.tile([[0, 1, 0, 0]], (n, 1)).astype("<u4")
        st = {0: raw, 4: part.pack_octahedral(nr), 16: q.tobytes(), 20: bi.tobytes(), 26: b"\x20\x00\x07\x09" * n if regions is None else np.stack([regions, regions * 0, regions * 0, regions * 0], 1).astype(np.uint8).tobytes(),
              28: np.rint(uv * 8192).astype("<i2").tobytes(), 29: np.rint(uv * 4096).astype("<i2").tobytes(),
              17: bytes(4 * n), 21: bytes(16 * n), 9: part.pack_1010102(np.tile([[1.0, 0, 0]], (n, 1)), np.ones(n))}
        start, at, offsets = 0x80, 0x80, {}
        for s, size, _ in slots:
            offsets[s] = at
            at += size * n
        head = bytearray(0x80)
        words = [0x4042] + [((offsets[slots[i % len(slots)][0]] + (i % 3) * n) - 64) << 8 | 0x80 + i for i in range(1, 20)] + [0, 0, 0, 0x200]
        struct.pack_into("<24I", head, 0, *words)
        struct.pack_into("<3fI3f", head, 0x60, *offs, 1, *scales)
        vd = ph.add(bytes(head) + b"".join(st[s] for s, *_ in slots))
        vlen = len(ph.b) - vd
        md, nm, nt, nrr = part.build_meshlets(back, f)
        mdat = ph.add(md)
        stride = sum(s[1] for s in slots)
        decl = bytearray(0x140)
        for s, size, fmt in slots:
            struct.pack_into("<I", decl, 4 * s, offsets[s])
            decl[0xD0 + s], decl[0x104 + s] = size, fmt
        struct.pack_into("<I", decl, 0x138, n << 10 | (stride & 0xFF) << 2 | 1)
        dcl = v.add(decl)
        vb = v.add(bytes(0x50))
        v.put(vb + 8, "IHHQ", vlen // 4, 4 | 0x1000, 0, 0)
        v.put(vb + 0x18, "Q", P + vd)
        v.put(vb + 0x40, "Q", V + dcl)
        ml = v.add(bytes(0x30))
        v.put(ml + 8, "IHH", len(md) // 4, 4, 0)
        v.put(ml + 0x18, "Q", P + mdat)
        mo = v.add(bytes(0x10))
        v.put(mo, "QHHI", V + ml, nm, nt, nrr << 8)
        g = v.add(bytes(0x60))
        v.put(g + 8, "Q", V + vb)
        v.put(g + 0x2C, "I", len(hashes))
        v.put(g + 0x40, "Q", V + mo)
        v.b[g + 0x58:g + 0x60] = v.b[vb + 8:vb + 0x10]
        ga = v.add(struct.pack("<Q", V + g))
        bounds = v.add(struct.pack("<8f", *p.min(0), p.min(0)[0], *p.max(0), p.max(0)[0]))
        sidx = v.add(struct.pack("<H", 0))
        bl = v.add(struct.pack(f"<{len(hashes)}I", *hashes))
        m = v.add(bytes(0x40))
        v.put(m + 8, "QH", V + ga, 1)
        v.put(m + 0x14, "HH", len(hashes), 0)
        v.put(m + 0x18, "QQQ", V + bounds, V + sidx, V + bl)
        v.put(m + 0x30, "BB", len(hashes), 0x05)
        v.put(m + 0x36, "H", 1)
        ma = v.add(struct.pack("<Q", V + m))
        lst = v.add(struct.pack("<QH6x", V + ma, 1))
        v.put(dr + 0x50 + 8 * lv, "Q", V + lst)
        v.put(dr + 0x70 + 4 * lv, "f", 5.0 * (lv + 1))
    boxes = v.add(bytes(0x50 * levels))
    for lv in range(levels):
        v.put(boxes + 0x50 * lv, "20f", *allp[lv].min(0), 0, *allp[lv].max(0), 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
    ext = v.add(bytes(0x50))
    v.put(ext + 0x40, "QHxxH", V + boxes, levels, levels)
    v.put(dr + 0xB0, "Q", V + ext)
    v.b += bytes(-len(v.b) % 16)
    ph.b += bytes(-len(ph.b) % 16) + bytes(pad_physical)
    # the memory blocks a real file of this size has: the part up to a multiple of 64 KiB, then the rest
    big, rest = len(ph.b) & ~0xFFFF, len(ph.b) & 0xFFF0
    if big and rest:
        ph.b += bytes(0x10000 - rest)
    return bytes(v.b) + bytes(ph.b), len(v.b)
