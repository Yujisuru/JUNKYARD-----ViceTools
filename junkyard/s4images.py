"""Sims 4 texture formats to RGBA pixels (numpy uint8, rows top to bottom).

DST: a DDS whose block bytes are regrouped (s4pi DSTResource.cs). DST1 stores all colour endpoints
(4 bytes per block) and then all indices (4 bytes); DST5 stores, for every block in turn, the alpha
endpoints (2), then the colour endpoints (4), then the alpha indices (6), then the colour indices (4).
RLE2 / RLES: run-length coded DXT5 (s4pi RLEResource.cs): per mip a command stream and four (RLES: five)
data streams; a command's low 2 bits say what its count of blocks are (0 transparent, 1 stored,
2 opaque with stored colour).
LRLE: run-length coded 32-bit pixels in 4x4 tiles (s4pi LRLEResource.cs), version 0 or 'V002' (with a
colour palette). Pixels are stored B, G, R, A.
"""
from __future__ import annotations

import io
import struct

import numpy as np
from PIL import Image

from . import dbpf


class ImageError(Exception):
    pass


def _dds_header(width: int, height: int, fourcc: bytes, linear: int) -> bytes:
    h = bytearray(128)
    h[0:4] = b"DDS "
    struct.pack_into("<IIIIIII", h, 4, 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, height, width, linear, 0, 1)
    struct.pack_into("<II", h, 76, 32, 0x4)  # pixel format: size, DDPF_FOURCC
    h[84:88] = fourcc
    struct.pack_into("<I", h, 108, 0x1000)  # caps: texture
    return bytes(h)


def _decode_dds_bytes(data: bytes) -> np.ndarray:
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:  # noqa: BLE001 - Pillow raises many kinds
        raise ImageError(f"DDS not decodable: {e}") from e
    return np.asarray(im.convert("RGBA"))


def unshuffle_dst(data: bytes) -> bytes:
    """A DST file's bytes as the plain DDS they come from."""
    if data[:4] != b"DDS ":
        raise ImageError("DST: no DDS header")
    fourcc = data[84:88]
    body = data[128:]
    if fourcc == b"DST1":
        n = len(body) // 8
        a, b = body[:4 * n], body[4 * n:8 * n]
        arr = np.empty((n, 8), np.uint8)
        arr[:, :4] = np.frombuffer(a, np.uint8).reshape(n, 4)
        arr[:, 4:] = np.frombuffer(b, np.uint8).reshape(n, 4)
        new_fourcc = b"DXT1"
    elif fourcc == b"DST5":
        n = len(body) // 16
        s = np.frombuffer(body[:16 * n], np.uint8)
        a0 = s[:2 * n].reshape(n, 2)
        c0 = s[2 * n:6 * n].reshape(n, 4)
        a1 = s[6 * n:12 * n].reshape(n, 6)
        c1 = s[12 * n:16 * n].reshape(n, 4)
        arr = np.concatenate([a0, a1, c0, c1], axis=1)
        new_fourcc = b"DXT5"
    elif fourcc in (b"DXT1", b"DXT3", b"DXT5", b"DX10", b"ATI1", b"ATI2", b"BC4U", b"BC5U") or fourcc == b"\0\0\0\0":
        return data  # not shuffled
    else:
        raise ImageError(f"DST: unknown format {fourcc!r}")
    head = bytearray(data[:128])
    head[84:88] = new_fourcc
    return bytes(head) + arr.tobytes() + body[arr.size:]


def decode_dst(data: bytes) -> np.ndarray:
    return _decode_dds_bytes(unshuffle_dst(data))


def decode_rle(data: bytes) -> np.ndarray:
    if len(data) < 16:
        raise ImageError("RLE: too short")
    fourcc, version, width, height, mips, unk = struct.unpack_from("<4sIHHHH", data, 0)
    if fourcc == b"L8  " or fourcc[:2] == b"L8":
        return _decode_rle_l8(data, width, height, mips)
    if fourcc != b"DXT5":
        raise ImageError(f"RLE: unknown pixel format {fourcc!r}")
    rles = version == 0x53454C52  # 'RLES'
    if version not in (0x32454C52, 0x53454C52):
        raise ImageError(f"RLE: unknown version 0x{version:08X}")
    per = 6 if rles else 5
    heads = [struct.unpack_from(f"<{per}i", data, 16 + 4 * per * i) for i in range(mips)]
    # mip header: command, offset2, offset3, offset0, offset1[, offset4]
    cmd, o2, o3, o0, o1 = heads[0][:5]
    end_cmd = heads[1][0] if mips > 1 else heads[0][1]  # the next mip's commands, else offset2 of mip 0
    nb = ((width + 3) // 4) * ((height + 3) // 4)
    out = bytearray()
    trans_a = bytes([0x00, 0x05, 0, 0, 0, 0, 0, 0])
    trans_c = bytes([0xFF, 0xFF, 0, 0, 0, 0, 0, 0]) if not rles else bytes(8)
    opaque_a = bytes([0x00, 0x05, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])
    p = cmd
    while p < end_cmd and len(out) < nb * 16:
        c = struct.unpack_from("<H", data, p)[0]
        p += 2
        op, count = c & 3, c >> 2
        if op == 0:
            out += (trans_a + trans_c) * count
        elif op == 1 or (op == 2 and rles):
            for _ in range(count):
                out += data[o0:o0 + 2] + data[o1:o1 + 6] + data[o2:o2 + 4] + data[o3:o3 + 4]
                o0 += 2
                o1 += 6
                o2 += 4
                o3 += 4
        elif op == 2:
            for _ in range(count):
                out += opaque_a + data[o2:o2 + 4] + data[o3:o3 + 4]
                o2 += 4
                o3 += 4
        else:
            raise ImageError(f"RLE: unknown command {op}")
    if len(out) < nb * 16:
        out += (trans_a + trans_c) * (nb - len(out) // 16)
    dds = _dds_header(width, height, b"DXT5", nb * 16) + bytes(out[:nb * 16])
    return _decode_dds_bytes(dds)


def _decode_rle_l8(data: bytes, width: int, height: int, mips: int) -> np.ndarray:
    heads = [struct.unpack_from("<2i", data, 16 + 8 * i) for i in range(mips)]
    cmd, o0 = heads[0]
    end_cmd = heads[1][0] if mips > 1 else o0
    bw = (width + 3) // 4
    bh = (height + 3) // 4
    blocks = []
    p = cmd
    while p < end_cmd:
        c = struct.unpack_from("<H", data, p)[0]
        p += 2
        op, count = c & 3, c >> 2
        for _ in range(count):
            if op == 0:
                blocks.append(bytes(16))
            elif op == 1:
                blocks.append(data[o0:o0 + 16])
                o0 += 16
            elif op == 2:
                blocks.append(b"\xff" * 16)
            else:
                raise ImageError(f"RLE L8: unknown command {op}")
    img = np.zeros((bh * 4, bw * 4), np.uint8)
    for i, b in enumerate(blocks[:bw * bh]):
        by, bx = divmod(i, bw)
        img[by * 4:by * 4 + 4, bx * 4:bx * 4 + 4] = np.frombuffer(b, np.uint8).reshape(4, 4)
    g = img[:height, :width]
    return np.dstack([g, g, g, np.full_like(g, 255)])


def _varint(m: bytes, p: int, first_shift: int, first_div: int) -> tuple[int, int]:
    """The run lengths of LRLE: the first byte's 7 low bits shifted down, then 7 bits a byte."""
    count = (m[p] & 0x7F) >> first_div
    shift = first_shift
    while m[p] & 0x80:
        p += 1
        count += (m[p] & 0x7F) << shift
        shift += 7
    return count, p


def _varints(m: bytes, p: int, count: int) -> tuple[np.ndarray, int]:
    """`count` numbers of 7 bits a byte, at once."""
    b = np.frombuffer(m, np.uint8, min(5 * count, len(m) - p), p)
    last = np.nonzero(b < 128)[0][:count]
    if len(last) < count:
        raise IndexError
    first = np.concatenate([[0], last[:-1] + 1])
    out = (b[first] & 127).astype(np.int64)
    for k in range(1, int((last - first).max()) + 1):
        at = first + k
        more = at <= last
        out[more] |= (b[at[more]] & 127).astype(np.int64) << (7 * k)
    return out, p + int(last[-1]) + 1


def size(data: bytes) -> tuple[int, int]:
    """(width, height) without decoding; (0, 0) when it isn't known."""
    try:
        if data[:4] == b"DDS ":
            h, w = struct.unpack_from("<II", data, 12)
            return w, h
        if data[:4] == b"LRLE" or data[4:8] in (b"RLE2", b"RLES"):
            return struct.unpack_from("<HH", data, 8)
        return Image.open(io.BytesIO(data)).size
    except Exception:  # noqa: BLE001  (Pillow raises many kinds)
        return 0, 0


def decode_lrle(data: bytes) -> np.ndarray:
    magic, version, width, height, nmips = struct.unpack_from("<IIHHI", data, 0)
    if magic != 0x454C524C:
        raise ImageError("LRLE: bad magic")
    if version not in (0, 0x32303056):
        raise ImageError(f"LRLE: unknown version 0x{version:08X}")
    offs = list(struct.unpack_from(f"<{nmips}i", data, 16))
    p = 16 + 4 * nmips
    palette: list[bytes] = []
    if version == 0x32303056:
        npal = struct.unpack_from("<I", data, p)[0]
        p += 4
        palette = [data[p + 4 * i:p + 4 * i + 4] for i in range(npal)]
        table = np.frombuffer(data, np.uint8, 4 * npal, p).reshape(-1, 4)
        p += 4 * npal
    mip_len = (offs[1] - offs[0]) if nmips > 1 else len(data) - p
    mip = data[p:p + mip_len]
    total = width * height * 4
    px = bytearray(total)
    o = 0
    q = 0
    n = len(mip)
    try:
        if version == 0:
            while q < n and o < total:
                b = mip[q]
                op = b & 3
                if op == 1:
                    count = b >> 2
                    q += 1
                    px[o:o + 4 * count] = mip[q:q + 4 * count]
                    o += 4 * count
                    q += 4 * count
                elif op == 2:
                    count, q = _varint(mip, q, 5, 2)
                    q += 1
                    px[o:o + 4 * count] = mip[q:q + 4] * count
                    o += 4 * count
                    q += 4
                elif op == 0:
                    count, q = _varint(mip, q, 5, 2)
                    q += 1
                    o += 4 * count  # zeros
                else:
                    count = b >> 2
                    q += 1
                    chans, q = _embedded_rle(mip, q, count)
                    for i in range(count):
                        px[o:o + 4] = bytes((chans[i], chans[i + count], chans[i + 2 * count], chans[i + 3 * count]))
                        o += 4
        else:
            while q < n and o < total:
                b = mip[q]
                if b & 1 and b & 2:  # stored pixels
                    count, q = _varint(mip, q, 5, 2)
                    q += 1
                    px[o:o + 4 * count] = mip[q:q + 4 * count]
                    o += 4 * count
                    q += 4 * count
                elif not b & 1 and b & 2 and b & 4:  # one stored pixel repeated
                    count, q = _varint(mip, q, 4, 3)
                    q += 1
                    px[o:o + 4 * count] = mip[q:q + 4] * count
                    o += 4 * count
                    q += 4
                elif b & 1 and not b & 2:  # palette indices, one each
                    count, q = _varint(mip, q, 5, 2)
                    q += 1
                    if count > 24:
                        got, q = _varints(mip, q, count)
                        px[o:o + 4 * count] = table[got].tobytes()
                        o += 4 * count
                        continue
                    for _ in range(count):
                        idx, q = _varint(mip, q, 7, 0)
                        px[o:o + 4] = palette[idx]
                        o += 4
                        q += 1
                elif b & 2 and not b & 1 and not b & 4:  # palette index (1 byte) repeated
                    count, q = _varint(mip, q, 4, 3)
                    q += 1
                    px[o:o + 4 * count] = palette[mip[q]] * count
                    o += 4 * count
                    q += 1
                elif b & 4 and not b & 1 and not b & 2:  # palette index (2 bytes) repeated
                    count, q = _varint(mip, q, 4, 3)
                    q += 1
                    idx = struct.unpack_from("<H", mip, q)[0]
                    px[o:o + 4 * count] = palette[idx] * count
                    o += 4 * count
                    q += 2
                else:
                    raise ImageError(f"LRLE: unknown command 0x{b:02X}")
    except (IndexError, ValueError) as e:
        raise ImageError("LRLE: data ends early") from e
    if len(px) != total:
        raise ImageError("LRLE: more pixels than the picture has")
    # 4x4 tiles, each 64 bytes = 4 rows of 4 pixels, tiles left to right then down
    a = np.frombuffer(bytes(px), np.uint8).reshape(height // 4, width // 4, 4, 4, 4)
    a = a.transpose(0, 2, 1, 3, 4).reshape(height, width, 4)
    return a[:, :, [2, 1, 0, 3]].copy()  # BGRA -> RGBA


def _embedded_rle(m: bytes, p: int, pixels: int) -> tuple[bytes, int]:
    res = bytearray(pixels * 4)
    r = 0
    while r < pixels * 4:
        b = m[p]
        if b & 1:
            count = (b & 0x7F) >> 1
            if b & 0x80:
                p += 1
                count += m[p] << 6
            p += 1
            res[r:r + count] = m[p:p + count]
            r += count
            p += count
        elif b & 2:
            count = (b & 0x7F) >> 2
            if b & 0x80:
                p += 1
                count += m[p] << 5
            p += 1
            res[r:r + count] = bytes([m[p]]) * count
            r += count
            p += 1
        else:
            count = (b & 0x7F) >> 2
            if b & 0x80:
                p += 1
                count += m[p] << 5
            r += count
            p += 1
    return bytes(res), p


def decode(type_id: int, data: bytes) -> np.ndarray:
    """Any image resource of a package to RGBA."""
    if data[:4] == b"DDS ":
        return decode_dst(data)
    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:2] == b"\xff\xd8":
        return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))
    if data[:4] == b"LRLE":
        return decode_lrle(data)
    if data[4:8] in (b"RLE2", b"RLES"):
        return decode_rle(data)
    if type_id == dbpf.DST:
        return decode_dst(data)
    raise ImageError(f"image of type {type_id:08X} not recognised (starts {data[:8]!r})")
