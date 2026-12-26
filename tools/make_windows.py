"""Put the Windows folder together: the app, its own Python, the launcher.

    python tools/make_windows.py <parts> <wheels> <out folder> [<folder for the zip>]

parts: unpacked conda-forge packages (python 3.12, libffi, libzlib, libexpat, liblzma, bzip2, vc14_runtime), one folder
each; wheels: numpy, scipy, pillow, mmh3 for cp312-win_amd64. Needs mingw-w64 (gcc, windres) and Pillow.
tools/get_parts.py gets the parts and the wheels.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts_list  # noqa: E402
from parts import wanted  # noqa: E402

parts, wheels, out = map(os.path.abspath, sys.argv[1:4])
root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
here = os.path.join(root, "tools", "windows")
app, py = os.path.join(out, "app"), os.path.join(out, "app", "python")
shutil.rmtree(out, ignore_errors=True)
os.makedirs(py)


def part(name):
    return next(d for d in glob.glob(os.path.join(parts, name + "-*")))


src = part("python")
for f in ("python.exe", "pythonw.exe", "python312.dll", "python3.dll"):
    shutil.copy(os.path.join(src, f), py)
NO_LIB = {"test", "idlelib", "tkinter", "turtledemo", "lib2to3", "ensurepip", "pydoc_data", "site-packages", "__pycache__", "venv", "sqlite3", "distutils"}
shutil.copytree(os.path.join(src, "Lib"), os.path.join(py, "Lib"),
                ignore=lambda d, fs: [f for f in fs if f == "__pycache__" or (os.path.basename(d) == "Lib" and f in NO_LIB) or f in ("tests", "turtle.py")])
os.makedirs(os.path.join(py, "DLLs"))
for f in glob.glob(os.path.join(src, "DLLs", "*.pyd")):
    if not os.path.basename(f).lower().startswith(("_ssl", "_hashlib", "_sqlite3", "_tkinter", "_test", "_ctypes_test", "xx", "_msi")):
        shutil.copy(f, os.path.join(py, "DLLs"))
for name, files in {"libffi": ["ffi-8.dll"], "libzlib": ["zlib.dll"], "libexpat": ["libexpat.dll"], "liblzma": ["liblzma.dll"], "bzip2": ["libbz2.dll"],
                    "vc14_runtime": ["vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"]}.items():
    for f in files:
        shutil.copy(os.path.join(part(name), "Library", "bin", f), py)

site = os.path.join(py, "Lib", "site-packages")
os.makedirs(site)
for w in ("numpy", "scipy", "pillow", "mmh3"):
    f = glob.glob(os.path.join(wheels, w + "-*.whl"))[0]
    with zipfile.ZipFile(f) as z:
        for n in z.namelist():
            if wanted(n):
                z.extract(n, site)

ignore = shutil.ignore_patterns("__pycache__", "*.so", "*.dylib")
for p in ("junkyard", "vicetools"):
    shutil.copytree(os.path.join(root, p), os.path.join(app, p), ignore=ignore)
for f in ("start.pyw", "vicetools.pyw", "update.py"):
    shutil.copy(os.path.join(here, f), app)
for f in ("Start JUNKYARD.cmd", "Start ViceTools.cmd", "Update JUNKYARD.bat", "Render characters.bat", "Render hairstyles.bat", "READ ME FIRST.txt"):
    shutil.copy(os.path.join(here, f), out)
for f in ("LICENSE", "NOTICE-SaveGarage.txt", "NOTICE-AstraXO.txt", "CREDITS.md", "README.md", "CHANGELOG.md"):
    shutil.copy(os.path.join(root, f), out)
shutil.copytree(os.path.join(root, "docs"), os.path.join(out, "docs"))
lic = os.path.join(app, "licenses")
os.makedirs(lic)
shutil.copy(os.path.join(src, "LICENSE_PYTHON.txt"), os.path.join(lic, "Python.txt"))
shutil.copy(os.path.join(here, "files", "LICENSE-vicerpf-modloader.txt"), os.path.join(lic, "vicerpf-modloader (its archive check).txt"))
shutil.copy(os.path.join(here, "alert", "LICENSE-Kerosene.txt"), os.path.join(lic, "Kerosene (its addon header).txt"))
for d in glob.glob(os.path.join(parts, "*")):
    for f in glob.glob(os.path.join(d, "info", "licenses", "*")):
        if not f.lower().endswith((".rtf", ".docx")):
            shutil.copy(f, os.path.join(lic, f"{os.path.basename(d).rsplit('-', 2)[0]}-{os.path.basename(f)}" + ("" if f.lower().endswith(".txt") else ".txt")))

with tempfile.TemporaryDirectory() as t:
    shutil.copy(os.path.join(here, "launcher.c"), t)
    shutil.copy(os.path.join(here, "icon.ico"), t)
    shutil.copy(os.path.join(here, "app.manifest"), t)  # says that it runs as the user, without administrator rights
    with open(os.path.join(root, "junkyard", "__init__.py"), encoding="utf-8") as f:
        v = f.read().split('__version__ = "')[1].split('"')[0]
    with open(os.path.join(t, "icon.rc"), "w") as f:
        f.write(f'1 ICON "icon.ico"\n1 24 "app.manifest"\n1 VERSIONINFO\nFILEVERSION {v.replace(".", ",")},0\nPRODUCTVERSION {v.replace(".", ",")},0\nBEGIN\nBLOCK "StringFileInfo"\nBEGIN\nBLOCK "040904b0"\nBEGIN\n'
                f'VALUE "FileDescription", "JUNKYARD"\nVALUE "ProductName", "JUNKYARD"\nVALUE "CompanyName", "3Style"\nVALUE "Comments", "https://github.com/Yujisuru/JUNKYARD-----ViceTools"\nVALUE "FileVersion", "{v}"\nVALUE "ProductVersion", "{v}"\nVALUE "LegalCopyright", "GPL-3.0-or-later"\n'
                'END\nEND\nBLOCK "VarFileInfo"\nBEGIN\nVALUE "Translation", 0x409, 1200\nEND\nEND\n')
    subprocess.run(["x86_64-w64-mingw32-windres", "icon.rc", "icon.o"], cwd=t, check=True)
    subprocess.run(["x86_64-w64-mingw32-gcc", "-municode", "-mwindows", "-O2", "launcher.c", "icon.o", "-o", os.path.join(out, "JUNKYARD.exe")], cwd=t, check=True)
    shutil.copy(os.path.join(here, "vicetools.ico"), t)
    with open(os.path.join(t, "icon.rc")) as f:
        rc = f.read().replace("icon.ico", "vicetools.ico").replace('"FileDescription", "JUNKYARD"', '"FileDescription", "ViceTools"').replace('"ProductName", "JUNKYARD"', '"ProductName", "ViceTools"')
    with open(os.path.join(t, "tools.rc"), "w") as f:
        f.write(rc)
    subprocess.run(["x86_64-w64-mingw32-windres", "tools.rc", "tools.o"], cwd=t, check=True)
    subprocess.run(["x86_64-w64-mingw32-gcc", "-municode", "-mwindows", "-O2", "-DVICETOOLS", "launcher.c", "tools.o", "-o", os.path.join(out, "ViceTools.exe")], cwd=t, check=True)
    # JUNKYARD in the game: a page in Kerosene's menu and messages, which the app puts into the mods folder
    with open(os.path.join(t, "icon.rc")) as f:
        rc = f.read().replace('1 ICON "icon.ico"\n1 24 "app.manifest"\n', "").replace('"FileDescription", "JUNKYARD"', '"FileDescription", "JUNKYARD in the game: puts your swaps on, from the Kerosene menu"')
    with open(os.path.join(t, "alert.rc"), "w") as f:
        f.write(rc)
    subprocess.run(["x86_64-w64-mingw32-windres", "alert.rc", "alert.o"], cwd=t, check=True)
    subprocess.run(["x86_64-w64-mingw32-gcc", "-shared", "-O2", "-s", "-static", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type", f'-DVERSION="{v}"', os.path.join(here, "alert", "alert.c"), "alert.o",
                    "-o", os.path.join(app, "junkyard", "native", "JUNKYARD.asi")], cwd=t, check=True)
    # the helper that gives the game the rebuilt archives under a launcher that starts its mods late
    with open(os.path.join(t, "files.rc"), "w") as f:
        f.write(rc.replace("JUNKYARD in the game: puts your swaps on, from the Kerosene menu", "JUNKYARD: gives the game the changed archives in the mods folder"))
    subprocess.run(["x86_64-w64-mingw32-windres", "files.rc", "files.o"], cwd=t, check=True)
    subprocess.run(["x86_64-w64-mingw32-gcc", "-shared", "-O2", "-s", "-static", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type", f'-DVERSION="{v}"', os.path.join(here, "files", "files.c"), "files.o",
                    "-o", os.path.join(app, "junkyard", "native", "JUNKYARD-files.dll")], cwd=t, check=True)
parts_list.write(out)
size = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(out) for f in fs)
print(out, f"{size / 1e6:.0f} MB in {sum(len(fs) for _, _, fs in os.walk(out))} files")
if len(sys.argv) > 4:
    pack = os.path.join(sys.argv[4], f"JUNKYARD-{v}-Windows.zip")
    os.makedirs(sys.argv[4], exist_ok=True)
    # plain zlib, and no tool that packs tighter: what 7-Zip's or zopfli's encoder makes is a valid zip, but Windows' own "Extract all" leaves such big files out
    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for r, ds, fs in os.walk(out):
            ds.sort()
            for f in sorted(fs):
                z.write(os.path.join(r, f), "JUNKYARD/" + os.path.relpath(os.path.join(r, f), out).replace(os.sep, "/"))
    print(f"{pack}: {os.path.getsize(pack) / 1e6:.0f} MB")
