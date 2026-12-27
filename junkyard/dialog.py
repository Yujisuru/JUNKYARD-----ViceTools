"""The system's own window for choosing a file or folder, in a small program of its own: `python dialog.py game`.

It runs apart from the app, so nothing that goes wrong in a file window (a broken shell extension, a drive that hangs)
can take the app with it. The chosen path goes to standard output as UTF-8; nothing when the player closes the window.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys

EXE = ".exe" if os.name == "nt" else ""

TITLES = {"game": "Choose your GTA VI folder (the one with packs.rpf)", "vicerpf": f"Choose vicerpf{EXE}", "six": f"Choose sixng{EXE}", "mods": "Choose your mods folder",
          "outfit": "Choose an outfit: VRChat, Sims 4 or Cyberpunk 2077", "picture": "Choose a picture", "pack": "Choose a mod pack",
          "renders": 'Choose the "Renders" folder of the JUNKYARD that made the 3D pictures'}
FOLDERS = ("game", "mods", "renders")
FILTERS = {"vicerpf": [("vicerpf", "vicerpf*.exe"), ("Programs", "*.exe")], "six": [("SixNG", "sixng.exe"), ("Programs", "*.exe")], "picture": [("Pictures", "*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp")],
           "outfit": [("VRChat, Sims 4, Cyberpunk 2077 and mod packs", "*.unitypackage;*.package;*.archive;*.zip;*.7z;*.rar;*.fbx;*.glb;*.vrm;*.obj;*.junkpack;*.v2gmod"), ("All files", "*.*")],
           "pack": [("JUNKYARD mod packs", "*.junkpack;*.v2gmod")]}


def windows(what: str) -> str:
    import ctypes
    from ctypes import POINTER, byref, c_int, c_uint, c_void_p, c_wchar_p, cast
    from ctypes import wintypes as w

    class GUID(ctypes.Structure):
        _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]

    class Spec(ctypes.Structure):
        _fields_ = [("name", c_wchar_p), ("spec", c_wchar_p)]

    ole, user = ctypes.WinDLL("ole32"), ctypes.WinDLL("user32")
    ole.CoCreateInstance.argtypes = [c_void_p, c_void_p, w.DWORD, c_void_p, c_void_p]
    ole.CLSIDFromString.argtypes = [c_wchar_p, c_void_p]
    ole.CoTaskMemFree.argtypes = [c_void_p]
    user.GetForegroundWindow.restype = w.HWND

    def guid(text):
        g = GUID()
        ole.CLSIDFromString(text, byref(g))
        return g

    def call(obj, n, *args, types=()):
        table = cast(cast(obj, POINTER(c_void_p))[0], POINTER(c_void_p))
        return ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, *types)(table[n])(obj, *args)

    def good(hr, what_for):
        if hr < 0:
            raise OSError(f"{what_for}: {hr & 0xFFFFFFFF:08x}")

    good(ole.CoInitializeEx(None, 2), "CoInitializeEx")  # one apartment, as a window needs
    dlg = c_void_p()
    good(ole.CoCreateInstance(byref(guid("{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}")), None, 1,
                              byref(guid("{D57C7288-D4AD-4768-BE02-9D969532D960}")), byref(dlg)), "FileOpenDialog")
    opts = w.DWORD()
    good(call(dlg, 10, byref(opts), types=(c_void_p,)), "GetOptions")
    folder = what in FOLDERS
    good(call(dlg, 9, opts.value | 0x40 | 0x800 | (0x20 if folder else 0x1000), types=(w.DWORD,)), "SetOptions")
    call(dlg, 17, TITLES[what], types=(c_wchar_p,))
    if not folder:
        rows = FILTERS[what]
        specs = (Spec * len(rows))(*[Spec(a, b) for a, b in rows])
        call(dlg, 4, len(rows), specs, types=(c_uint, c_void_p))
    hr = call(dlg, 3, user.GetForegroundWindow(), types=(w.HWND,))  # over the app's window
    if hr & 0xFFFFFFFF == 0x800704C7:  # closed without a choice
        return ""
    good(hr, "Show")
    item, text = c_void_p(), c_void_p()
    good(call(dlg, 20, byref(item), types=(c_void_p,)), "GetResult")
    good(call(item, 5, c_int(-0x7FFA8000), byref(text), types=(c_int, c_void_p)), "GetDisplayName")  # SIGDN_FILESYSPATH
    got = ctypes.wstring_at(text)
    ole.CoTaskMemFree(text)
    return got


def mac(what: str) -> str:
    """macOS' own window, through osascript. It can choose SixNG.app too: that is one thing there."""
    kind = "folder" if what in FOLDERS else "file"
    r = subprocess.run(["/usr/bin/osascript", "-e", "on run argv", "-e", "tell me to activate", "-e", f"POSIX path of (choose {kind} with prompt (item 1 of argv))", "-e", "end run", TITLES[what]], capture_output=True)
    if r.returncode and b"-128" not in r.stderr:  # -128: closed without a choice
        raise OSError(r.stderr.decode("utf-8", "replace"))
    return "" if r.returncode else os.fsdecode(r.stdout).rstrip("\n").rstrip("/")


def linux(what: str) -> str:
    """The desktop's own: KDE's kdialog or GNOME's zenity, whichever is there; else the plain one of Tk, which comes with the app."""
    folder, title, start = what in FOLDERS, TITLES[what], os.path.expanduser("~")
    rows = [] if folder or what in ("vicerpf", "six") else FILTERS[what]  # a program has no ending there
    both = lambda p: " ".join(x for y in p.split(";") for x in dict.fromkeys((y, y.upper())) if y != "*.*") or "*"  # noqa: E731  (upper and lower case are two names there)
    zenity = ["zenity", "--file-selection", f"--title={title}", f"--filename={start}/", *(["--directory"] if folder else []), *(f"--file-filter={n} | {both(p)}" for n, p in rows)]
    kdialog = ["kdialog", "--title", title, *(["--getexistingdirectory", start] if folder else ["--getopenfilename", start, *([f"{rows[0][0]} ({both(rows[0][1])})"] if rows else [])])]
    order = [kdialog, zenity] if re.search("kde|plasma|lxqt", os.environ.get("XDG_CURRENT_DESKTOP", ""), re.I) else [zenity, kdialog]
    for cmd in order:
        if shutil.which(cmd[0]):
            r = subprocess.run(cmd, capture_output=True)
            if r.returncode == 0:
                return os.fsdecode(r.stdout).rstrip("\n")
            if r.returncode == 1 and not re.search(rb"cannot open display|could not connect|no protocol", r.stderr, re.I):
                return ""  # closed without a choice
    return plain(what)


def plain(what: str) -> str:
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    if what in FOLDERS:
        return filedialog.askdirectory(title=TITLES[what]) or ""
    return filedialog.askopenfilename(title=TITLES[what]) or ""


if __name__ == "__main__":
    path = (windows if os.name == "nt" else mac if sys.platform == "darwin" else linux)(sys.argv[1])
    os.write(1, path.encode("utf-8", "surrogatepass" if os.name == "nt" else "surrogateescape"))
