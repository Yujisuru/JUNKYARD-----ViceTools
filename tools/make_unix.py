"""Put the Linux folder or the Mac apps together: the app, its own Python, the start files.

    python tools/make_unix.py linux <python> <wheels> <helpers> <licences> <out>
    python tools/make_unix.py mac <python for arm64> <python for x86_64> <wheels for arm64> <wheels for x86_64> <helpers> <licences> <out>

python: cpython-3.12.*-install_only_stripped.tar.gz of https://github.com/astral-sh/python-build-standalone; wheels: a folder with numpy,
scipy, pillow and mmh3 for it; helpers: the folder with JUNKYARD.asi and JUNKYARD-files.dll that make_windows.py made (app/junkyard/native):
they run in the game, which is a Windows program everywhere; licences: a copy of that repository, for its LICENSE.*.txt.
tools/get_parts.py gets all of these but the helpers.
Writes <out>/JUNKYARD and packs it beside that. For a Mac it needs zig (ZIG="python3 -m ziglang") and, for an ad-hoc signature,
rcodesign (RCODESIGN, https://github.com/indygreg/apple-platform-rs). The Mac apps run on Apple Silicon and Intel: each program
file holds both.
"""
import glob
import lzma
import os
import plistlib
import shlex
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts  # noqa: E402
import parts_list  # noqa: E402

root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
with open(os.path.join(root, "junkyard", "__init__.py"), encoding="utf-8") as f:
    VERSION = f.read().split('__version__ = "')[1].split('"')[0]

NO_LIB = {"test", "idlelib", "turtledemo", "lib2to3", "ensurepip", "pydoc_data", "site-packages", "venv", "sqlite3", "distutils", "turtle.py"}
NO_MODULES = ("_dbm", "_xxtestfuzz", "xxsubtype", "ossaudiodev", "_curses", "_sqlite3", "_crypt", "spwd", "readline", "_lsprof", "nis")  # not used here
LICENCES = ("cpython", "bzip2", "expat", "libffi", "liblzma", "libuuid", "mpdecimal", "openssl-3", "zlib", "zlib-ng", "zstd")
TK = ("tcl", "libX11", "libXau", "libxcb", "libXft", "libXrender", "freetype", "fontconfig")


def python(archive: str, wheels: str, to: str, tk: bool) -> None:
    """The standalone Python and the four libraries, without what the app never loads."""
    with tarfile.open(archive, "r:gz") as t:
        for i in t:
            p = i.name.split("/")[1:]
            keep = p == ["bin", "python3.12"]
            if p[:2] == ["lib", "python3.12"] and len(p) > 2:
                keep = p[2] not in NO_LIB and "__pycache__" not in p and "tests" not in p and not p[2].startswith("config-3") and (tk or p[2] != "tkinter")
                if p[2] == "lib-dynload" and len(p) > 3 and (p[3].split(".")[0].startswith(NO_MODULES) or p[3].startswith("_tkinter") and not tk):
                    keep = False
            elif tk and p[0] == "lib" and len(p) > 1:
                keep = p[1].startswith(("libtcl9", "tcl9", "tk9"))
            if not keep or not i.isfile():
                continue
            at = os.path.join(to, *p)
            os.makedirs(os.path.dirname(at), exist_ok=True)
            with t.extractfile(i) as a, open(at, "wb") as b:
                shutil.copyfileobj(a, b)
            os.chmod(at, 0o755 if i.mode & 0o100 else 0o644)
    site = os.path.join(to, "lib", "python3.12", "site-packages")
    for w in ("numpy", "scipy", "pillow", "mmh3"):
        with zipfile.ZipFile(glob.glob(os.path.join(wheels, w + "-*.whl"))[0]) as z:
            for n in z.namelist():
                if parts.wanted(n):
                    z.extract(n, site)


def program(app: str, helpers: str, licences: str, tk: bool, native: str) -> None:
    """The app itself. native: the mesh simplifier for this system; the unpacker is called like it."""
    others = [n for n in os.listdir(os.path.join(root, "junkyard", "native")) if n.endswith((".dll", ".so", ".dylib")) and n not in (native, native.replace("meshopt", "unpack"))]
    for p in ("junkyard", "vicetools"):
        shutil.copytree(os.path.join(root, p), os.path.join(app, p), ignore=shutil.ignore_patterns("__pycache__", *others))
    for f in ("JUNKYARD.asi", "JUNKYARD-files.dll"):
        shutil.copy(os.path.join(helpers, f), os.path.join(app, "junkyard", "native"))
    for f in ("start.pyw", "vicetools.pyw"):
        shutil.copy(os.path.join(root, "tools", "windows", f), app)
    lic = os.path.join(app, "licenses")
    os.makedirs(lic)
    for n in LICENCES + (TK if tk else ()):
        shutil.copy(os.path.join(licences, f"LICENSE.{n}.txt"), os.path.join(lic, f"{n}.txt"))
    shutil.copy(os.path.join(root, "tools", "windows", "files", "LICENSE-vicerpf-modloader.txt"), os.path.join(lic, "vicerpf-modloader (its archive check).txt"))
    shutil.copy(os.path.join(root, "tools", "windows", "alert", "LICENSE-Kerosene.txt"), os.path.join(lic, "Kerosene (its addon header).txt"))


def papers(out: str, system: str) -> None:
    with open(os.path.join(root, "tools", "windows", "READ ME FIRST.txt"), encoding="utf-8") as f:
        text = f.read()
    for a, b, name in (("START\n", "USE\n", "readme.txt"), ("UPDATE\n", "IN THE GAME\n", "readme-update.txt")):
        with open(os.path.join(root, "tools", system, name), encoding="utf-8") as f:
            at = text.index("\n" + a) + 1
            text = text[:at] + f.read() + text[text.index("\n" + b, at) + 1:]
    text = text.replace("sixng.exe", "SixNG.app" if system == "mac" else "sixng").replace("(called VRC2GTAVI up to version 0.19)\n", "")
    with open(os.path.join(out, "READ ME FIRST.txt"), "w", encoding="utf-8") as f:
        f.write(text)
    for f in ("LICENSE", "NOTICE-SaveGarage.txt", "NOTICE-AstraXO.txt", "CREDITS.md", "README.md", "CHANGELOG.md"):
        shutil.copy(os.path.join(root, f), out)
    shutil.copytree(os.path.join(root, "docs"), os.path.join(out, "docs"))


def icon(name: str) -> Image.Image:
    """The program's icon, large."""
    big = os.path.join(root, "tools", "icons", name.lower() + ".png")
    if os.path.isfile(big):
        return Image.open(big).convert("RGBA")
    i = Image.open(os.path.join(root, "tools", "windows", {"JUNKYARD": "icon.ico", "ViceTools": "vicetools.ico"}[name]))
    i.size = max(i.info["sizes"])
    return i.convert("RGBA")


# --- both kinds of Mac in one file ------------------------------------------------------------------------------------------

MACH = b"\xcf\xfa\xed\xfe"


ARM, INTEL = 0x100000C, 0x1000007


def part_of(b: bytes, cpu: int) -> bytes:
    """The program for one kind of Mac, from a file that may hold several (some libraries come like that, even with only one in it). b"" when it isn't there."""
    if b[:4] == MACH:
        return b if struct.unpack_from("<I", b, 4)[0] == cpu else b""
    if b[:4] == b"\xca\xfe\xba\xbe" and struct.unpack_from(">I", b, 4)[0] < 20:  # a Java class starts like that too
        for i in range(struct.unpack_from(">I", b, 4)[0]):
            c, _, at, size, _ = struct.unpack_from(">IIIII", b, 8 + 20 * i)
            if c == cpu:
                return b[at:at + size]
    return b""


def both(arm: bytes, intel: bytes) -> bytes:
    """A universal file: a small table, then the two programs, each on a page of its own."""
    assert arm[:4] == intel[:4] == MACH, "not a program for a Mac"
    head, body, at = b"", b"", 1 << 14
    for b in (intel, arm):
        cpu, sub = struct.unpack_from("<II", b, 4)
        head += struct.pack(">IIIII", cpu, sub, at, len(b), 14)
        body += b.ljust((len(b) + 0x3FFF) // 0x4000 * 0x4000, b"\0")
        at = (1 << 14) + len(body)
    return (struct.pack(">II", 0xCAFEBABE, 2) + head).ljust(1 << 14, b"\0") + body


def join(arm: str, intel: str) -> int:
    """intel's programs into arm's tree, so that every program file there holds both kinds."""
    n = 0
    for f in sorted({os.path.relpath(os.path.join(r, f), top) for top in (arm, intel) for r, _, fs in os.walk(top) for f in fs}):
        rows = []
        for top in (arm, intel):
            try:
                with open(os.path.join(top, f), "rb") as x:
                    rows.append(x.read())
            except FileNotFoundError:
                rows.append(b"")
        halves = part_of(rows[0], ARM), part_of(rows[1], INTEL) or part_of(rows[0], INTEL)
        if not any(halves):
            continue  # not a program
        at = os.path.join(arm, f)
        if not all(halves):  # a library that only one of them brings along: its own programs ask for it, the other's don't
            print("  only for", "Apple Silicon:" if halves[0] else "Intel:", f)
            os.makedirs(os.path.dirname(at), exist_ok=True)
        mode = os.stat(at if rows[0] else os.path.join(intel, f)).st_mode
        with open(at, "wb") as x:
            x.write(both(*halves) if all(halves) else halves[0] or halves[1])
        os.chmod(at, mode)
        n += all(halves)
    return n


def compiled(source: str, *more: str) -> bytes:
    with tempfile.TemporaryDirectory() as t:
        out = []
        for target in ("aarch64-macos.12.0", "x86_64-macos.12.0"):
            at = os.path.join(t, target)
            subprocess.run([*shlex.split(os.environ.get("ZIG") or "zig"), "cc", "-target", target, "-O2", "-Wall", "-Wextra", "-Wl,-headerpad,0x1000", *more, source, "-o", at], check=True)
            with open(at, "rb") as f:
                out.append(f.read())
    return both(*out)


def bundle(at: str, name: str) -> str:
    """An app: its page of facts, its icon, and the small program it starts with."""
    inside = os.path.join(at, name + ".app", "Contents")
    for d in ("MacOS", "Resources"):
        os.makedirs(os.path.join(inside, d))
    with open(os.path.join(inside, "Info.plist"), "wb") as f:
        plistlib.dump({"CFBundleName": name, "CFBundleDisplayName": name, "CFBundleIdentifier": f"io.github.junkyard.{name.lower()}", "CFBundleExecutable": name, "CFBundleIconFile": "icon.icns", "CFBundlePackageType": "APPL",
                       "CFBundleInfoDictionaryVersion": "6.0", "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION, "LSMinimumSystemVersion": "12.3", "LSUIElement": True, "NSHighResolutionCapable": True,
                       "LSApplicationCategoryType": "public.app-category.utilities", "NSHumanReadableCopyright": "GPL-3.0-or-later"}, f)
    exe = os.path.join(inside, "MacOS", name)
    with open(exe, "wb") as f:
        f.write(compiled(os.path.join(root, "tools", "mac", "launcher.c"), *(["-DVICETOOLS"] if name == "ViceTools" else [])))
    os.chmod(exe, 0o755)
    pic = Image.new("RGBA", (1024, 1024))
    pic.alpha_composite(icon(name).resize((824, 824), Image.LANCZOS), (100, 100))  # Apple's own icons keep this much room around them
    pic.save(os.path.join(inside, "Resources", "icon.icns"))
    return inside


# --- packing ---------------------------------------------------------------------------------------------------------------

def files(top: str):
    for r, ds, fs in os.walk(top):
        ds.sort()
        for f in sorted(fs):
            p = os.path.join(r, f)
            yield p, os.path.join(os.path.basename(top), os.path.relpath(p, top)), 0o755 if os.stat(p).st_mode & 0o100 else 0o644


def main() -> None:
    kind, *args = sys.argv[1:]
    *_, helpers, licences, out = args = [os.path.abspath(a) for a in args]
    folder = os.path.join(out, "JUNKYARD")
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    now = time.time()
    if kind == "linux":
        app = os.path.join(folder, "app")
        python(args[0], args[1], os.path.join(app, "python"), tk=True)
        program(app, helpers, licences, True, "libmeshopt_linux64.so")
        shutil.copy(os.path.join(root, "tools", "windows", "update.py"), app)
        os.makedirs(os.path.join(app, "icons"))
        for n in ("JUNKYARD", "ViceTools"):
            icon(n).save(os.path.join(app, "icons", n.lower() + ".png"))
        for n in ("JUNKYARD", "ViceTools", "Update JUNKYARD", "Render characters", "Render hairstyles"):
            shutil.copy(os.path.join(root, "tools", "linux", n), folder)
            os.chmod(os.path.join(folder, n), 0o755)
        papers(folder, "linux")
        parts_list.write(folder)
        pack = os.path.join(out, f"JUNKYARD-{VERSION}-Linux-x86_64.tar.xz")
        with tarfile.open(pack, "w:xz", preset=9 | lzma.PRESET_EXTREME) as t:
            for p, n, mode in files(folder):
                i = tarfile.TarInfo(n)
                i.size, i.mode, i.mtime = os.path.getsize(p), mode, int(now)
                with open(p, "rb") as f:
                    t.addfile(i, f)
    else:
        inside = bundle(folder, "JUNKYARD")
        app = os.path.join(inside, "Resources", "app")
        with tempfile.TemporaryDirectory() as t:
            python(args[0], args[2], os.path.join(app, "python"), tk=False)
            python(args[1], args[3], t, tk=False)
            print(join(os.path.join(app, "python"), t), "files hold both kinds of Mac")
        program(app, helpers, licences, False, "libmeshopt_mac.dylib")
        bundle(folder, "ViceTools")
        papers(folder, "mac")
        signer = os.environ.get("RCODESIGN")
        for n in ("JUNKYARD", "ViceTools") if signer else ():
            subprocess.run([signer, "sign", os.path.join(folder, n + ".app")], check=True, stdout=subprocess.DEVNULL)
        pack = os.path.join(out, f"JUNKYARD-{VERSION}-macOS.zip")
        with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for p, n, mode in files(folder):
                i = zipfile.ZipInfo(n, time.localtime(now)[:6])
                i.create_system, i.external_attr, i.compress_type = 3, (0o100000 | mode) << 16, zipfile.ZIP_DEFLATED  # 3: the marks of who may run it are kept
                with open(p, "rb") as f:
                    z.writestr(i, f.read(), compresslevel=9)
    rows = [os.path.getsize(p) for p, _, _ in files(folder)]
    print(f"{pack}: {os.path.getsize(pack) / 1e6:.0f} MB, {sum(rows) / 1e6:.0f} MB in {len(rows)} files unpacked")


if __name__ == "__main__":
    main()
