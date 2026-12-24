"""What Windows, Linux and a Mac do each in their own way: a folder or a message on the screen, the window, Blender."""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"
NAME = "windows" if WINDOWS else "mac" if MAC else "linux"
WORD = {"windows": "Windows", "mac": "Mac", "linux": "Linux"}[NAME]
QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}


def program(name: str) -> str:
    """How a program's file is called here: vicerpf.exe on Windows, vicerpf elsewhere."""
    return name + ".exe" if WINDOWS else name


def show(path: str) -> None:
    """A folder in the system's own file window."""
    if WINDOWS:
        os.startfile(path)  # noqa: S606  (a folder of ours)
        return
    for cmd in ([["/usr/bin/open", path]] if MAC else [["xdg-open", path], ["gio", "open", path]]):
        if shutil.which(cmd[0]):
            subprocess.Popen(cmd, **QUIET)
            return
    raise ValueError(f"No file window could be opened here. The folder is {path}")


def say(title: str, text: str) -> None:
    """A message, for what goes wrong before the app's window is there."""
    if WINDOWS:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
        return
    if sys.stderr:
        print(text, file=sys.stderr, flush=True)
    if MAC:
        tries = [["/usr/bin/osascript", "-e", "on run argv", "-e", 'display dialog (item 1 of argv) with title (item 2 of argv) buttons {"OK"} default button 1 with icon stop', "-e", "end run", text, title]]
    else:
        tries = [["zenity", "--error", "--no-markup", "--width=420", f"--title={title}", f"--text={text}"], ["kdialog", "--title", title, "--error", text], ["notify-send", title, text], ["xmessage", text]]
    for cmd in tries:
        if shutil.which(cmd[0]):
            try:
                if subprocess.run(cmd, timeout=600, **QUIET).returncode in (0, 1):
                    return
            except (OSError, subprocess.TimeoutExpired):
                continue


def may_run(path: str) -> str:
    """A program that the player chose, allowed to run: a zip often loses that mark."""
    if not WINDOWS and os.path.isfile(path) and not os.access(path, os.X_OK):
        with open(path, "rb") as f:
            head = f.read(4)
        if head in (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe") or head[:2] == b"#!":
            try:
                os.chmod(path, os.stat(path).st_mode | 0o100)
            except OSError:
                pass
    return path


def held_back(name: str) -> str:
    """macOS stops a downloaded program that has no Apple signature. The player decides about that, in the Mac's own settings."""
    return f"macOS stopped {name}, because it is a download without an Apple signature. If you trust it: open System Settings, Privacy & Security, scroll down to the message about {name}, press Open Anyway, then try again here."


def is_windows_program(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"MZ"
    except OSError:
        return False


# --- a browser that can show a page as a plain window ------------------------------------------------------------------

FLATPAKS = ("/var/lib/flatpak/exports/bin", os.path.expanduser("~/.local/share/flatpak/exports/bin"))


def browsers() -> list[str]:
    """Edge first on Windows, which every 10 and 11 has."""
    if WINDOWS:
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        tails = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe"]
        found = [os.path.join(r, t) for t in tails for r in roots if r]
    elif MAC:
        found = [f"{top}/Applications/{n}.app/Contents/MacOS/{n}" for n in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium", "Vivaldi") for top in ("", os.path.expanduser("~"))]
    else:
        found = [shutil.which(n) or "" for n in ("google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable", "brave-browser", "brave", "chromium", "chromium-browser", "vivaldi", "vivaldi-stable", "ungoogled-chromium")]
        found += [os.path.join(top, n) for n in ("com.google.Chrome", "org.chromium.Chromium", "io.github.ungoogled_software.ungoogled_chromium", "com.microsoft.Edge", "com.brave.Browser") for top in FLATPAKS]
        found += ["/snap/bin/chromium", "/snap/bin/brave"]
    return list(dict.fromkeys(f for f in found if f and os.path.isfile(f)))


def open_window(url: str, data: str) -> bool:
    """The page as a window of its own. False: none of these browsers is here."""
    for exe in browsers():
        try:
            subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={browser_folder(exe, data)}", "--window-size=1380,900",
                              "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",  # pictures go on behind other windows
                              "--no-first-run", "--no-default-browser-check"], **QUIET)
            return True
        except OSError:
            continue
    return False


def browser_folder(exe: str, data: str) -> str:
    """Where that browser may keep what belongs to our window. From Flatpak and Snap it sees only folders of its own."""
    kind, home, name = os.path.basename(data).lower() or "app", os.path.expanduser("~"), os.path.basename(exe)
    if not WINDOWS and not MAC:
        if os.path.dirname(exe) in FLATPAKS:
            return os.path.join(home, ".var", "app", name, "data", f"{kind}-window")
        script = ""
        if name == "chromium-browser":  # Ubuntu's: a small script that starts the Snap
            try:
                with open(exe, encoding="utf-8", errors="replace") as f:
                    script = f.read(4000)
            except OSError:
                pass
        if exe.startswith("/snap/") or os.path.realpath(exe).startswith("/snap/") or "/snap/" in script or os.path.basename(os.path.realpath(exe)) == "snap":
            return os.path.join(home, "snap", "chromium" if "chromium" in name else name, "common", f"{kind}-window")
    return os.path.join(data, "window")


# --- Blender -----------------------------------------------------------------------------------------------------------

def blender() -> str:
    """The newest Blender in its usual places, or ''."""
    from . import wine
    newest = lambda rows: sorted(rows, key=lambda p: [int(x) for x in re.findall(r"\d+", p)])[-1:]  # noqa: E731
    if WINDOWS:
        tops = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA") and os.path.join(os.environ["LOCALAPPDATA"], "Programs")]
        rows = [p for t in tops if t for p in glob.glob(os.path.join(t, "Blender Foundation", "Blender*", "blender.exe"))]
        rows.sort(key=lambda p: [int(x) for x in re.findall(r"\d+", os.path.basename(os.path.dirname(p)))])
        rows = rows[-1:] + [os.path.join(os.environ.get("ProgramFiles(x86)") or "", "Steam", "steamapps", "common", "Blender", "blender.exe")]
    elif MAC:
        home = os.path.expanduser("~")
        rows = [f"{top}/Applications/{n}/Contents/MacOS/Blender" for top in ("", home) for n in ("Blender.app", "Blender/Blender.app")]
        rows += newest(glob.glob("/Applications/Blender*.app/Contents/MacOS/Blender")) + [os.path.join(home, "Library/Application Support/Steam/steamapps/common/Blender/Blender.app/Contents/MacOS/Blender"), shutil.which("blender") or ""]
    else:
        rows = [shutil.which("blender") or "", *(os.path.join(t, "org.blender.Blender") for t in FLATPAKS), "/snap/bin/blender", *(os.path.join(p, "blender") for p in wine.steam_games("Blender")),
                *newest(glob.glob("/opt/blender*/blender") + glob.glob(os.path.expanduser("~/[Bb]lender*/blender")) + glob.glob(os.path.expanduser("~/Applications/[Bb]lender*/blender")))]
    return next((p for p in rows if p and os.path.isfile(p)), "")


def is_blender(path: str) -> str:
    """The program itself from what the player gave ("" when that is something else): on a Mac, Blender.app is a folder."""
    path = path.strip().strip('"')
    if path.rstrip("/").lower().endswith(".app"):
        path = os.path.join(path.rstrip("/"), "Contents", "MacOS", "Blender")
    return path if os.path.isfile(path) and "blender" in os.path.basename(path).lower() and not path.lower().endswith((".zip", ".xz", ".dmg", ".msi", ".blend")) else ""


# --- the app menu of a Linux desktop -------------------------------------------------------------------------------------

def add_to_menu(root: str) -> list[str]:
    """JUNKYARD and ViceTools among the programs of this desktop. root: the unpacked folder."""
    from . import wine
    to, made = os.path.join(wine.share(), "applications"), []
    os.makedirs(to, exist_ok=True)
    quoted = lambda p: '"' + re.sub(r'(["`$\\])', r"\\\1", p).replace("\\", "\\\\").replace("%", "%%") + '"'  # noqa: E731  (the desktop entry rules: quoted, then escaped once more)
    for name, words in (("JUNKYARD", "Puts VRChat and Sims 4 clothes into GTA VI"), ("ViceTools", "Makes and changes clothes for JUNKYARD")):
        start = os.path.join(root, name)
        if not os.path.isfile(start):
            continue
        at = os.path.join(to, name.lower() + ".desktop")
        text = f"[Desktop Entry]\nType=Application\nName={name}\nComment={words}\nExec={quoted(start)}\nIcon={os.path.join(root, 'app', 'icons', name.lower() + '.png')}\nTerminal=false\nCategories=Game;Utility;\n"
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=to, prefix=".", delete=False) as f:
            f.write(text)
        os.chmod(f.name, 0o644)
        os.replace(f.name, at)
        made.append(at)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", to], **QUIET)
    return made
