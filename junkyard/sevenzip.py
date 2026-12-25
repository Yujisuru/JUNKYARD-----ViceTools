"""Downloads that aren't .zip files. Many mods come as a .7z, which this reads itself with Python's own LZMA; a .rar needs a program that can open
one, and Windows, macOS and most Linux systems have one: `tar`."""
from __future__ import annotations

import bz2
import lzma
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

CHUNK = 1 << 20
SEVEN = b"7z\xbc\xaf\x27\x1c"


class ArchiveError(ValueError):
    pass


class Unsupported(ArchiveError):
    pass


class _In:
    def __init__(self, d: bytes):
        self.d, self.at = d, 0

    def byte(self) -> int:
        self.at += 1
        return self.d[self.at - 1]

    def take(self, n: int) -> bytes:
        if n < 0 or self.at + n > len(self.d):
            raise ArchiveError("the .7z file isn't whole. Download it again")
        self.at += n
        return self.d[self.at - n:self.at]

    def num(self) -> int:
        """7-Zip's numbers: the first byte's leading ones say how many bytes follow."""
        first, mask, v = self.byte(), 0x80, 0
        for i in range(8):
            if not first & mask:
                return v | (first & (mask - 1)) << (8 * i)
            v |= self.byte() << (8 * i)
            mask >>= 1
        return v

    def bits(self, n: int) -> list[bool]:
        b = self.take((n + 7) // 8)
        return [bool(b[i // 8] >> (7 - i % 8) & 1) for i in range(n)]

    def some(self, n: int) -> list[bool]:
        return [True] * n if self.byte() else self.bits(n)


def _folder(r: _In) -> dict:
    coders, ins, outs = [], 0, 0
    for _ in range(r.num()):
        b = r.byte()
        cid = r.take(b & 15)
        i, o = (r.num(), r.num()) if b & 0x10 else (1, 1)
        coders.append((cid, r.take(r.num()) if b & 0x20 else b"", i, o))
        ins, outs = ins + i, outs + o
    pairs = [(r.num(), r.num()) for _ in range(outs - 1)]
    packs = ins - len(pairs)
    if packs > 1:
        [r.num() for _ in range(packs)]
    return {"coders": coders, "pairs": pairs, "outs": outs, "packs": packs}


def _streams(r: _In) -> dict:
    s = {"at": 0, "sizes": [], "folders": [], "counts": None, "parts": []}
    k = r.num()
    if k == 6:
        s["at"], n = r.num(), r.num()
        while (k := r.num()) != 0:
            if k == 9:
                s["sizes"] = [r.num() for _ in range(n)]
            elif k == 10:
                r.take(4 * sum(r.some(n)))
        k = r.num()
    if k == 7:
        r.num()
        n = r.num()
        if r.byte():
            raise Unsupported("a kind of .7z that isn't read here")
        s["folders"] = [_folder(r) for _ in range(n)]
        while (k := r.num()) != 0:
            if k == 12:
                for f in s["folders"]:
                    f["sizes"] = [r.num() for _ in range(f["outs"])]
            elif k == 10:
                has = r.some(n)
                for f, h in zip(s["folders"], has):
                    f["crc"] = r.take(4) if h else None
        for f in s["folders"]:
            inner = {o for _i, o in f["pairs"]}
            f["size"] = f["sizes"][next((i for i in range(f["outs"]) if i not in inner), 0)]
        k = r.num()
    s["counts"] = [1] * len(s["folders"])
    s["parts"] = [[f["size"]] for f in s["folders"]]
    if k == 8:
        k = r.num()
        if k == 13:
            s["counts"] = [r.num() for _ in s["folders"]]
            k = r.num()
        s["parts"] = []
        for f, n in zip(s["folders"], s["counts"]):
            row = [r.num() for _ in range(n - 1)] if k == 9 and n else []
            s["parts"].append(row + [f["size"] - sum(row)] if n else [])
        if k == 9:
            k = r.num()
        if k == 10:
            n = sum(n for f, n in zip(s["folders"], s["counts"]) if not (n == 1 and f.get("crc")))
            r.take(4 * sum(r.some(n)))
            k = r.num()
        while k != 0:
            k = r.num()
        k = r.num()
    if k != 0:
        raise Unsupported("a kind of .7z that isn't read here")
    return s


def _decoder(folder: dict):
    """A function that turns packed bytes into unpacked ones, piece by piece: f(bytes, most) -> bytes, and whether it wants more."""
    if any(i != 1 or o != 1 for _c, _p, i, o in folder["coders"]) or folder["packs"] != 1:
        raise Unsupported("a kind of .7z that isn't read here")
    filters = []
    for cid, props, _i, _o in reversed(folder["coders"]):  # from the last step of the packing back
        if cid.startswith(b"\x06\xf1\x07"):
            raise ArchiveError("the .7z has a password. Unpack it yourself, then import what was in it")
        if cid == b"\0":
            filters.append("copy")
        elif cid == b"\x21":
            b = props[0]
            filters.append({"id": lzma.FILTER_LZMA2, "dict_size": 0xFFFFFFFF if b == 40 else (2 | b & 1) << (b // 2 + 11)})
        elif cid == b"\x03\x01\x01":
            b, size = struct.unpack("<BI", props[:5])
            filters.append({"id": lzma.FILTER_LZMA1, "dict_size": max(size, 4096), "lc": b % 9, "lp": b // 9 % 5, "pb": b // 45})
        elif cid in (b"\x03\x03\x01\x03", b"\x04"):
            filters.append({"id": lzma.FILTER_X86})
        elif cid == b"\x03":
            filters.append({"id": lzma.FILTER_DELTA, "dist": props[0] + 1})
        elif cid == b"\x04\x01\x08":
            filters.append("deflate")
        elif cid == b"\x04\x02\x02":
            filters.append("bzip2")
        else:
            raise Unsupported("a kind of .7z that isn't read here")
    # programs differ in the order that they list the steps in; the one that packs is always the last to run
    codecs = [f for f in filters if isinstance(f, str) and f != "copy"]
    chain = [f for f in filters if isinstance(f, dict)]
    packers = (lzma.FILTER_LZMA1, lzma.FILTER_LZMA2)
    if codecs and (len(codecs) > 1 or chain):
        raise Unsupported("a kind of .7z that isn't read here")
    if codecs == ["deflate"]:
        z = zlib.decompressobj(-15)
        return lambda d, most: z.decompress(z.unconsumed_tail + d, most)
    if codecs == ["bzip2"]:
        b = bz2.BZ2Decompressor()
        return lambda d, most: b.decompress(d, most) if not b.eof else b""
    if not chain:
        return None
    chain.sort(key=lambda f: f["id"] in packers)
    if chain[-1]["id"] not in packers or len(chain) > 1 and chain[-1]["id"] == lzma.FILTER_LZMA1:
        raise Unsupported("a kind of .7z that isn't read here")
    x = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=chain)
    return lambda d, most: x.decompress(d, most) if not x.eof else b""


def _unpacked(f, at: int, size: int, folder: dict):
    """A folder's bytes, a megabyte at a time."""
    step, left = _decoder(folder), folder["size"]
    f.seek(at)
    dry = 0
    while left > 0:
        d = f.read(min(CHUNK, size))
        size -= len(d)
        if step is None:
            out = d
            if not d:
                break
        else:
            try:
                out = step(d, CHUNK * 4)
                while out:
                    out = out[:left]
                    left -= len(out)
                    yield out
                    out = step(b"", CHUNK * 4) if left > 0 else b""
            except (lzma.LZMAError, zlib.error, OSError, ValueError, EOFError) as e:
                raise ArchiveError("the .7z file is damaged. Download it again") from e
            dry = dry + 1 if not d else 0
            if dry > 2:
                break
            continue
        left -= len(out)
        yield out
    if left > 0:
        raise ArchiveError("the .7z file isn't whole. Download it again")


def _header(f) -> tuple[dict, list[str], list[bool]]:
    head = f.read(32)
    if head[:6] != SEVEN or len(head) < 32:
        raise ArchiveError("it isn't a .7z file")
    at, n, _crc = struct.unpack_from("<QQI", head, 12)
    if n > 1 << 28:
        raise ArchiveError("the .7z file isn't whole. Download it again")
    f.seek(32 + at)
    r = _In(f.read(n))
    if len(r.d) < n:
        raise ArchiveError("the .7z file isn't whole. Download it again")
    if not n:
        return {"folders": [], "parts": []}, [], []
    k = r.num()
    while k == 0x17:  # the list of files is packed itself
        s = _streams(r)
        if s["folders"][0]["size"] > 1 << 28:
            raise ArchiveError("the .7z file isn't whole. Download it again")
        r = _In(b"".join(_unpacked(f, 32 + s["at"], s["sizes"][0], s["folders"][0])))
        k = r.num()
    if k != 1:
        raise Unsupported("a kind of .7z that isn't read here")
    s, names, empty = {"folders": [], "parts": [], "sizes": [], "at": 0}, [], []
    while (k := r.num()) != 0:
        if k == 2:  # properties of the whole
            while (k := r.num()) != 0:
                r.take(r.num())
        elif k == 4:
            s = _streams(r)
        elif k == 5:
            count = r.num()
            empty, names = [False] * count, [""] * count
            while (k := r.num()) != 0:
                body = _In(r.take(r.num()))
                if k == 14:
                    empty = body.bits(count)
                elif k == 17:
                    if body.byte():
                        raise Unsupported("a kind of .7z that isn't read here")
                    names = body.d[1:].decode("utf-16-le", "replace").split("\0")[:count]
        else:
            raise Unsupported("a kind of .7z that isn't read here")
    return s, names, empty


def unpack(path: str, want) -> None:
    """Write the files of a .7z or .rar. want(name, size): where one goes, or None to leave it out."""
    if path.lower().endswith(".7z"):
        try:
            return _unpack(path, want)
        except Unsupported:
            pass
    _by_program(path, want)


def _unpack(path: str, want) -> None:
    try:
        with open(path, "rb") as f:
            s, names, empty = _header(f)
            files = [n for n, e in zip(names, empty) if not e]
            parts = [p for row in s["parts"] for p in row]
            if len(files) != len(parts):
                raise ArchiveError("the .7z file isn't whole. Download it again")
            at, k, pack = 32 + s["at"], 0, 0
            for folder, row in zip(s["folders"], s["parts"]):
                size = sum(s["sizes"][pack:pack + folder["packs"]])
                here = [(want(files[k + i], n), n) for i, n in enumerate(row)]
                k += len(row)
                if any(to for to, _n in here):
                    _split(_unpacked(f, at, size, folder), here)
                at, pack = at + size, pack + folder["packs"]
    except (IndexError, struct.error, UnicodeError) as e:
        raise ArchiveError("the .7z file is damaged. Download it again") from e


def _split(data, here: list) -> None:
    last = max(i for i, (to, _n) in enumerate(here) if to)
    rest = b""
    for to, n in here[:last + 1]:
        out = None
        if to:
            os.makedirs(os.path.dirname(to), exist_ok=True)
            out = open(to, "wb")
        try:
            while n > 0:
                if not rest:
                    rest = next(data, b"")
                    if not rest:
                        raise ArchiveError("the .7z file isn't whole. Download it again")
                d, rest = rest[:n], rest[n:]
                n -= len(d)
                if out:
                    out.write(d)
        finally:
            if out:
                out.close()


def openers() -> list[list[str]]:
    """Programs on this computer that can unpack a .rar: each as its command, up to the file's name."""
    out = []
    if os.name == "nt":
        at = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")
        out += [[at, "-xf"]] if os.path.isfile(at) else []
        for top in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
            at = os.path.join(top, "7-Zip", "7z.exe") if top else ""
            out += [[at, "x", "-y"]] if at and os.path.isfile(at) else []
    else:
        for name, *more in (("bsdtar", "-xf"), *((("tar", "-xf"),) if sys.platform == "darwin" else ()), ("7zz", "x", "-y"), ("7z", "x", "-y"), ("unrar", "x", "-y"), ("unar", "-f")):
            at = shutil.which(name)
            out += [[at, *more]] if at else []
    return out


def _by_program(path: str, want) -> None:
    """The same with a program of the computer's. It unpacks into an empty folder of its own; from there only the wanted files are taken."""
    kind = os.path.splitext(path)[1]
    with tempfile.TemporaryDirectory(prefix="junkyard-") as top:
        for i, cmd in enumerate(openers()):
            to = os.path.join(top, str(i))
            os.makedirs(to)
            try:
                subprocess.run([*cmd, os.path.abspath(path)], cwd=to, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.SubprocessError):
                continue
            some = False
            for r, ds, fs in os.walk(to):
                ds[:] = [d for d in ds if not os.path.islink(os.path.join(r, d))]
                for f in fs:
                    at = os.path.join(r, f)
                    if os.path.islink(at) or not os.path.isfile(at):
                        continue
                    some = some or os.path.getsize(at) > 0
                    goes = want(os.path.relpath(at, to), os.path.getsize(at))
                    if goes:
                        os.makedirs(os.path.dirname(goes), exist_ok=True)
                        shutil.move(at, goes)
            if some:
                return
    raise ArchiveError(f"this {kind} can't be opened here. Unpack it first (right-click it, Extract), then import what was in it")
