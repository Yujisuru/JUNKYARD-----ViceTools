"""Updates this copy of JUNKYARD from a newer download: on Windows a zip ("Update JUNKYARD.bat" runs this), on Linux a .tar.xz ("Update JUNKYARD").

It runs twice, because a program can't replace the Python it runs with: first from the copy that is there (ask GitHub for
the newest release, ask the player, download and check it, unpack it in the app's data folder), then from the unpacked new one (--finish), which moves the old
files to JUNKYARD-backup and puts its own in their place. Only files of JUNKYARD are touched. What the player made
(mods, collections, settings, pictures) is in %LOCALAPPDATA%\\JUNKYARD (on Linux ~/.local/share/junkyard) and stays as it is.
A Mac has no updater: there the two apps are put in place of the old ones, as with any other.

Up to 0.19 all this was called VRC2GTAVI. Its updater can go on from there: the zip has app/vrc2gtavi/__init__.py and VRC2GTAVI.exe, by which
it knows a zip as its own, and --finish then takes the files of the old name away with the rest of the old version.
"""
import hashlib
import http.client
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
import zlib

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINUX = os.path.isfile(os.path.join(HERE, "JUNKYARD")) and not os.path.isfile(os.path.join(HERE, "JUNKYARD.exe"))
START, PYTHON, DOWNLOAD = ("JUNKYARD", "app/python/bin/python3.12", "JUNKYARD-...-Linux-x86_64.tar.xz") if LINUX else ("JUNKYARD.exe", "app/python/python.exe", "JUNKYARD-...-Windows.zip")
# what belongs to JUNKYARD in its folder; anything else there is the player's and stays
OURS = (*(("JUNKYARD", "ViceTools", "Update JUNKYARD", "Render characters", "Render hairstyles", "app/icons") if LINUX else ("JUNKYARD.exe", "ViceTools.exe", "Start JUNKYARD.cmd", "Start ViceTools.cmd", "Update JUNKYARD.bat", "Render characters.bat", "Render hairstyles.bat")), "READ ME FIRST.txt", "README.md", "CREDITS.md", "CHANGELOG.md", "LICENSE", "NOTICE-SaveGarage.txt", "NOTICE-AstraXO.txt",
        "docs", "app/licenses", "app/python", "app/junkyard", "app/vicetools", "app/start.pyw", "app/vicetools.pyw", "app/update.py", "app/files.txt")
INIT = "app/junkyard/__init__.py"
BACKUP, MARK, BAT = "JUNKYARD-backup", "unfinished.txt", "Update JUNKYARD" if LINUX else "Update JUNKYARD.bat"
# up to 0.19, and the files of the two batches before they came with the app
FORMER = () if LINUX else ("VRC2GTAVI.exe", "Start VRC2GTAVI.cmd", "app/vrc2gtavi", "Render files")
FORMER_INIT, FORMER_BACKUP, FORMER_BAT = "app/vrc2gtavi/__init__.py", "VRC2GTAVI-backup", "Update VRC2GTAVI.bat"
NAME = re.compile(r"JUNKYARD.*Linux.*\.tar\.(?:xz|gz)$" if LINUX else r"JUNKYARD.*\.zip$", re.I)
OPTIONS = ("/y", "/check", "/nopause", "/nostart")
GO_ON = 10  # to the .bat: the new version is unpacked, go on from there


class Stop(Exception):
    """Something the player should read; nothing was changed."""


def data_folder():
    given = os.environ.get("JUNKYARD_DATA") or os.environ.get("VRC2GTAVI_DATA")
    if given:
        return given
    if LINUX:
        top = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        new, old = os.path.join(top, "junkyard"), os.path.join(top, "vrc2gtavi")
    else:
        top = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        new, old = os.path.join(top, "JUNKYARD"), os.path.join(top, "VRC2GTAVI")
    return old if os.path.isdir(old) and not os.path.isdir(new) else new


WORK = os.path.join(data_folder(), "update")


def version(text):
    m = re.search(r"__version__\s*=\s*[\"'](\d+(?:\.\d+)*)[\"']", text)
    return m.group(1) if m else None


def key(v):
    return tuple(int(x) for x in v.split("."))


def version_of(folder, init=INIT):
    try:
        with open(os.path.join(folder, *init.split("/")), encoding="utf-8") as f:
            return version(f.read())
    except OSError:
        return None


def look_in(path):
    """(version, the folder inside it) of a JUNKYARD download for this system, or None. A half-downloaded or other file is None."""
    if LINUX:
        try:
            with tarfile.open(path, "r:*") as t:
                names, found = set(), None
                for i in t:
                    names.add(i.name)
                    if i.isfile() and i.name.endswith(INIT) and i.name.count("/") <= 4:
                        found = (version(t.extractfile(i).read().decode("utf-8", "replace")), i.name[:-len(INIT)])
            return found if found and found[0] and {found[1] + n for n in (START, PYTHON, "app/update.py")} <= names else None
        except (OSError, tarfile.TarError, EOFError, zlib.error, lzma.LZMAError):
            return None
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            for n in names:
                if n.endswith(INIT) and n.count("/") <= 4:
                    top = n[:-len(INIT)]
                    if top + "JUNKYARD.exe" in names and top + "app/python/python.exe" in names and top + "app/update.py" in names:
                        v = version(z.read(n).decode("utf-8", "replace"))
                        return (v, top) if v else None
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError):
        pass
    return None


def places():
    home = os.path.expanduser("~")
    out = [HERE, os.path.dirname(HERE), os.path.join(home, "Downloads"), os.path.join(home, "Desktop"), os.path.join(home, "OneDrive", "Desktop")]
    try:  # Downloads can have another name, or be moved to another drive
        with open(os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "user-dirs.dirs"), encoding="utf-8") as f:
            out += [m.replace("$HOME", home) for m in re.findall(r'^XDG_(?:DOWNLOAD|DESKTOP)_DIR="(.+)"', f.read(), re.M)]
    except OSError:
        pass
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for n in ("{374DE290-123F-4565-9164-39C4925E467B}", "Desktop"):
                try:
                    out.append(os.path.expandvars(winreg.QueryValueEx(k, n)[0]))
                except OSError:
                    pass
    except (ImportError, OSError):
        pass
    return list(dict.fromkeys(os.path.normpath(p) for p in out if os.path.isdir(p)))


def newest_zip():
    """The newest version among the zips lying about: (version, zip, folder in it)."""
    found = []
    for p in places():
        try:
            rows = os.listdir(p)
        except OSError:
            continue
        for n in rows:
            if NAME.search(n):
                got = look_in(os.path.join(p, n))
                if got:
                    found.append((key(got[0]), os.path.getmtime(os.path.join(p, n)), got[0], os.path.join(p, n), got[1]))
    return max(found)[2:] if found else None


# --- the releases on GitHub --------------------------------------------------------------------------------------------

GITHUB = "Yujisuru/JUNKYARD-----ViceTools"


def curl(url, to, kind="application/octet-stream", more=()):
    """An https address into a file. -> what curl says about it (see newest_release)"""
    feed = os.environ.get("JUNKYARD_UPDATE_FEED")  # for the tests: a folder that stands for GitHub
    if feed:
        try:
            shutil.copyfile(os.path.join(feed, "releases.json" if "api.github.com" in url else url.rsplit("/", 1)[-1]), to)
        except OSError as e:
            raise Stop(f"The download didn't work: {e}") from e
        return ""
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")  # part of Windows 10 and 11
    exe = exe if os.path.isfile(exe) else shutil.which("curl")
    if not exe:
        raise Stop(("curl" if LINUX else "Windows' own curl.exe") + " isn't on this PC, so nothing can be downloaded. Download the new version yourself, then run this again.")
    for extra in ((), ("--ssl-no-revoke",)):  # 35: Windows couldn't ask whether the certificate was called back (an antivirus or a proxy in the way). The certificate itself is checked all the same
        r = subprocess.run([exe, "-fsSL", *extra, "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "20", "--retry", "2", "-A", "JUNKYARD-updater", "-H", f"Accept: {kind}", *more, "-o", to, url], capture_output=True)
        if r.returncode != 35 or LINUX:
            break
    if r.returncode:
        raise Stop(f"The download didn't work: {r.stderr.decode('utf-8', 'replace').strip()[:200] or f'curl said {r.returncode}'}")
    return r.stdout.decode("utf-8", "replace")


def repo():
    """owner/name of where the releases are. A file update-from.txt beside the updater can name another page, or say "off"."""
    try:
        with open(os.path.join(HERE, "update-from.txt"), encoding="utf-8-sig") as f:
            said = f.read()
    except OSError:
        return GITHUB
    m = re.search(r"^\s*(?:https://github\.com/)?([\w.-]+/[\w.-]+?)(?:\.git|/.*)?\s*$", said, re.M)
    return m.group(1) if m else None


def newest_release(name, get=curl):
    """(version, address, size, SHA-256 or '', file name) of the newest release that has a download for this system."""
    at = os.path.join(WORK, "releases.json")
    try:
        get(f"https://api.github.com/repos/{name}/releases?per_page=20", at, "application/vnd.github+json")
    except Stop as e:
        if not re.search(r"\b(?:403|429)\b", str(e)):
            raise
        # GitHub answers only so many of these an hour. The page of the newest release always opens, and its address ends in the version
        end = get(f"https://github.com/{name}/releases/latest", os.path.join(WORK, "latest.html"), "text/html", ("-w", "%{url_effective}")) or ""
        m = re.search(r"/releases/tag/v?(\d+(?:\.\d+)+)$", end.strip())
        if not m:
            raise
        file = f"JUNKYARD-{m.group(1)}-" + ("Linux-x86_64.tar.xz" if LINUX else "Windows.zip")
        return m.group(1), f"https://github.com/{name}/releases/download/{end.strip().rsplit('/', 1)[-1]}/{file}", 0, "", file
    with open(at, encoding="utf-8") as f:
        rows = json.load(f)
    best = None
    for r in rows if isinstance(rows, list) else []:
        if r.get("draft"):
            continue
        for a in r.get("assets") or []:
            name = str(a.get("name"))
            m = re.match(r"JUNKYARD.*Linux.*\.tar\.[xg]z$" if LINUX else r"JUNKYARD.*Windows.*\.zip$", name, re.I)
            v = m and (re.search(r"JUNKYARD-v?(\d+(?:\.\d+)+)", name, re.I) or re.search(r"(\d+(?:\.\d+)+)", str(r.get("tag_name"))))  # its name says the version, or else the release does
            url = str(a.get("browser_download_url"))
            if v and url.startswith("https://") and (best is None or key(v.group(1)) > key(best[0])):
                d = str(a.get("digest") or "")
                best = (v.group(1), url, int(a.get("size") or 0), d[7:].lower() if d.startswith("sha256:") else "", name)
    return best


def download(rel, get=curl):
    v, url, size, sha, name = rel
    to = os.path.join(WORK, os.path.basename(name))
    print(f"  Downloading {name}" + (f", {size / 1e6:.0f} MB" if size else "") + " ...", flush=True)
    get(url, to)
    if size and os.path.getsize(to) != size:
        raise Stop("The download was cut short. Run this again.")
    if sha:
        h = hashlib.sha256()
        with open(to, "rb") as f:
            while b := f.read(1 << 20):
                h.update(b)
        if h.hexdigest() != sha:
            raise Stop("The download doesn't match the release's SHA-256, so it wasn't used.")
        print("  Checked: it matches the release's SHA-256.")
    return to


# --- first half: from the copy that is there ----------------------------------------------------------------------------

def room(need):
    for folder in (data_folder(), HERE):
        if shutil.disk_usage(folder).free < need * 1.2:
            raise Stop(f"There isn't enough room on the drive of {folder}: the update needs {need * 1.2 / 1e6:.0f} MB.")


def unpack(path, top):
    to = os.path.join(WORK, "new")
    shutil.rmtree(to, ignore_errors=True)
    root = os.path.realpath(to)
    if LINUX:
        with tarfile.open(path, "r:*") as t:
            rows = [i for i in t if i.isfile() and i.name.startswith(top)]
            room(sum(i.size for i in rows))
            for i in rows:
                at = os.path.realpath(os.path.join(to, *i.name[len(top):].split("/")))
                if not at.startswith(root + os.sep):
                    raise Stop("That package has a file that points outside its own folder, so it wasn't used.")
                os.makedirs(os.path.dirname(at), exist_ok=True)
                with t.extractfile(i) as a, open(at, "wb") as b:
                    shutil.copyfileobj(a, b, 1 << 20)
                os.chmod(at, 0o755 if i.mode & 0o100 else 0o644)
        print("  Unpacked.")
        return to
    with zipfile.ZipFile(path) as z:
        rows = [i for i in z.infolist() if i.filename.startswith(top) and not i.is_dir()]
        room(sum(i.file_size for i in rows))
        for n, i in enumerate(rows):
            at = os.path.realpath(os.path.join(to, *i.filename[len(top):].split("/")))
            if not at.startswith(root + os.sep):
                raise Stop("That zip has a file that points outside its own folder, so it wasn't used.")
            os.makedirs(os.path.dirname(at), exist_ok=True)
            with z.open(i) as a, open(at, "wb") as b:  # a damaged file fails its checksum here
                shutil.copyfileobj(a, b, 1 << 20)
            if n % 300 == 0:
                print(f"\r  Unpacking {n * 100 // len(rows)}% ", end="", flush=True)
    print("\r  Unpacked.        ")
    return to


def close_app():
    """Ask a JUNKYARD and a ViceTools that are open to close, as their own windows do."""
    close_one("ViceTools", os.path.join(data_folder(), "ViceTools"))
    close_one("JUNKYARD", data_folder())


def close_one(name, folder):
    try:
        with open(os.path.join(folder, "running.json"), encoding="utf-8") as f:
            r = json.load(f)
        c = http.client.HTTPConnection("127.0.0.1", int(r["port"]), timeout=3)
        cookie = {"Cookie": f"v2g{r['port']}={r['token']}"}
        c.request("GET", "/api/job", headers=cookie)
        a = c.getresponse()
        said = a.read()
        j = json.loads(said or b"null") if a.status == 200 else None  # ViceTools 0.19 has no such page
        if j and not j.get("done"):
            raise Stop(f"{name} is in the middle of something (installing or reading your game). Let it finish, then run this again.")
        c.request("POST", "/api/quit", b"{}", {**cookie, "X-JUNKYARD": "1", "X-VRC2GTAVI": "1"})
        c.getresponse().read()
        print(f"  Closed {name}.")
        time.sleep(1.5)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        pass  # not open


def from_github(name, now, args):
    """(version, file, folder in it) of the newest release, downloaded; an exit code when there is nothing to do; None when that page has nothing for us."""
    print(f"  Asking GitHub for the newest release (github.com/{name}) ...")
    try:
        rel = newest_release(name)
    except Stop as e:
        print(f"    {e}")
        return None
    if not rel:
        print(f"    There is no {'Linux' if LINUX else 'Windows'} download on that page yet.")
        return None
    print(f"    Newest release: {rel[0]}\n")
    gone = lost(HERE)
    if key(rel[0]) == key(now) and gone:
        print(f"  You have the newest one, but {len(gone)} of its files {'is' if len(gone) == 1 else 'are'} missing or damaged here: {', '.join(gone[:4])}{' ...' if len(gone) > 4 else ''}")
        if "/check" in args:
            print("  Run this again without /check to get them again.")
            return 0
        if "/y" not in args and not yes("  Get them again? Your mods, settings and pictures stay."):
            return 2
        at = download(rel)
        got = look_in(at)
        if not got or got[0] != rel[0]:
            raise Stop("The download isn't the version its page says, so it wasn't used.")
        return got[0], at, got[1]
    if key(rel[0]) <= key(now):
        print("  You have the newest one already. Nothing was changed.")
        mine = newest_zip()
        if mine and key(mine[0]) > key(now):
            print(f"  There is a newer one on this PC, {mine[0]}: {mine[1]}\n  To use that, " + ("name it behind this command." if LINUX else "drag it onto this file."))
        return 0
    print(f"  What's new: https://github.com/{name}/releases")
    if "/check" in args:
        print(f"  Run this again without /check to update {now} to {rel[0]}.")
        return 0
    if "/y" not in args and not yes(f"  Update JUNKYARD and ViceTools from {now} to {rel[0]}? Your mods, settings and pictures stay."):
        return 2
    at = download(rel)
    got = look_in(at)
    if not got or got[0] != rel[0]:
        raise Stop("The download isn't the version its page says, so it wasn't used.")
    return got[0], at, got[1]


def begin(args):
    given = [a for a in args if a not in OPTIONS]
    now, ask = version_of(HERE) or "0", "/y" not in args
    print(f"\n  JUNKYARD updater\n  ================\n\n  This copy: {now}\n  {HERE}\n")
    os.makedirs(WORK, exist_ok=True)
    best = None
    if given:
        got = look_in(given[0])
        if not got:
            raise Stop(f"{given[0]} isn't a JUNKYARD {'package for Linux' if LINUX else 'Windows zip'} that this updater can use, or it wasn't downloaded completely.")
        best = (got[0], given[0], got[1])
    else:
        name = repo()
        if name:
            best = from_github(name, now, args)
            if isinstance(best, int):
                return best
        if best:
            ask = False  # asked and answered
        else:
            print("  Looking for a " + ("package" if LINUX else "zip") + " you downloaded (this folder, Downloads, Desktop) ...")
            best = newest_zip()
            if best is None:
                raise Stop(f"No JUNKYARD {'package' if LINUX else 'zip'} was found here either. " + (f"Try again later, or get {DOWNLOAD} from https://github.com/{name}/releases and " if name else f"Download the new {DOWNLOAD} and ")
                           + ("name it behind this command." if LINUX else "drag it onto this file."))
    if best[1] != os.path.join(WORK, os.path.basename(best[1])):
        print(f"  Found {best[0]}: {best[1]}\n")
    if key(best[0]) == key(now) and not given and not lost(HERE):
        print("  That is the version you have. Nothing was changed.")
        return 0
    if key(best[0]) < key(now):
        print("  That is older than this copy. Nothing was changed.")
        return 0
    if "/check" in args:
        print(f"  Run this again without /check to update {now} to {best[0]}.")
        return 0
    if ask and not yes((f"  Update {now} to {best[0]}?" if best[0] != now else f"  Put {now} in place again?") + " Your mods, settings and pictures stay."):
        return 2
    close_app()
    new = unpack(best[1], best[2])
    if os.path.dirname(best[1]) == WORK:  # what this downloaded isn't needed any more
        os.remove(best[1])
    if LINUX:  # a program's files can be replaced there while it runs, so one go does it
        done = subprocess.call([os.path.join(new, *PYTHON.split("/")), "-I", "-X", "utf8", os.path.join(new, "app", "update.py"), "--finish", HERE, *(["/nostart"] if "/nostart" in args else [])])
        shutil.rmtree(new, ignore_errors=True)
        return done
    return GO_ON


def yes(question):
    try:
        return input(question + " Y = yes, N = no: ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


# --- second half: from the new copy ------------------------------------------------------------------------------------

def lost(folder):
    """The files of app/files.txt that aren't in a folder, or not whole. [] without such a list."""
    out = []
    try:
        with open(os.path.join(folder, "app", "files.txt"), encoding="utf-8") as f:
            rows = [x.split(" ", 2) for x in f.read().splitlines()]
    except OSError:
        return []
    for size, _, n in rows:
        try:
            if os.path.getsize(os.path.join(folder, *n.split("/"))) != int(size):
                out.append(n)
        except OSError:
            out.append(n)
    return out


def say_lost(names):
    few = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    return (f"These files were taken away as soon as they were written: {few}. An antivirus program does that. Look in its history"
            + (" (Windows Security, Virus & threat protection, Protection history)" if not LINUX else "") + ", allow them there if you trust JUNKYARD, and run this again")


def finish(dest, start=True):
    """Put this (unpacked, new) copy in place of the one in dest. All of it, or nothing.

    The slow part, copying, happens beside the app and changes nothing of it. Then each old piece is renamed into the
    backup and the new one into its place: a moment. If that moment is cut off (the window closed, the power gone),
    unfinished.txt says so, and the .bat puts the old version back when it is run again.
    """
    dest, new = os.path.abspath(dest), version_of(HERE)
    old = version_of(dest)
    former = old is None and version_of(dest, FORMER_INIT) is not None  # from the updater of VRC2GTAVI, which looks for its own backup
    old = old or version_of(dest, FORMER_INIT) or "old"
    if not new or os.path.normcase(dest) == os.path.normcase(HERE):
        raise Stop("The new version isn't unpacked where it should be. Run the updater again.")
    close_app()  # what the old version's updater left open
    backup = os.path.join(dest, FORMER_BACKUP if former else BACKUP)
    keep, fresh, mark = os.path.join(backup, old), os.path.join(backup, "new"), os.path.join(backup, MARK)
    at = lambda root, n: os.path.join(root, *n.split("/"))  # noqa: E731
    moved, put = [], []
    try:
        for p in (keep, fresh):
            shutil.rmtree(p, ignore_errors=True)
        copy(HERE, fresh)
        gone = lost(fresh)
        for n in gone:  # once more, one by one
            if os.path.isfile(at(HERE, n)):
                copy_file(at(HERE, n), at(fresh, n))
        if version_of(fresh) != new or lost(fresh):
            raise OSError(say_lost(lost(fresh)) if lost(fresh) else "the new files aren't all there")
        os.makedirs(keep, exist_ok=True)
        for n in (BAT, FORMER_BAT):
            if os.path.isfile(at(dest, n)):
                copy_file(at(dest, n), at(keep, n))
        with open(mark, "w", encoding="utf-8") as f:
            f.write(old + "\n")
        for n in OURS + FORMER:
            if n == BAT:
                continue
            if os.path.exists(at(dest, n)):
                os.makedirs(os.path.dirname(at(keep, n)), exist_ok=True)
                move(at(dest, n), at(keep, n))
                moved.append(n)
            if n not in FORMER and os.path.exists(at(fresh, n)):
                os.makedirs(os.path.dirname(at(dest, n)), exist_ok=True)
                move(at(fresh, n), at(dest, n))
                put.append(n)
        if version_of(dest) != new or [n for n in lost(dest) if n != BAT]:
            raise OSError(say_lost([n for n in lost(dest) if n != BAT]) if version_of(dest) == new else "the new files aren't all there")
        os.remove(mark)
    except BaseException as e:
        for n in reversed(put):
            p = at(dest, n)
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.path.exists(p) and os.remove(p)
        for n in reversed(moved):
            os.replace(at(keep, n), at(dest, n))
        for p in (keep, fresh):
            shutil.rmtree(p, ignore_errors=True)
        if os.path.exists(mark):
            os.remove(mark)
        if isinstance(e, KeyboardInterrupt):
            raise Stop("Stopped. The old version is still in its place.") from e
        raise Stop(f"The files couldn't be replaced ({e}). The old version is still in its place. Close JUNKYARD, ViceTools and any window that shows their folder, then run this again.") from e
    if os.path.isfile(at(fresh, BAT)):  # it is running: put in place where that can be, else the old one stays, which does the same
        for way in (os.replace, copy_file):
            try:
                way(at(fresh, BAT), at(dest, BAT))
                break
            except OSError:
                pass
    for n in os.listdir(backup):  # one older version is enough to keep
        if n != old:
            shutil.rmtree(os.path.join(backup, n), ignore_errors=True)
    if not former:  # what the name VRC2GTAVI left here goes
        shutil.rmtree(os.path.join(dest, FORMER_BACKUP), ignore_errors=True)
        try:
            with open(os.path.join(dest, FORMER_BAT), encoding="utf-8", errors="replace") as f:
                ours = "VRC2GTAVI - updater" in f.read(4000)
            if ours:
                os.remove(os.path.join(dest, FORMER_BAT))
        except OSError:
            pass
    print("\n  Done: " + (f"all files of {new} are in place again." if old == new else f"{old} is now {new}.") + f" The old files are in {os.path.basename(backup)}." + (" VRC2GTAVI is called JUNKYARD now: open JUNKYARD.exe." if former else ""))
    exe = os.path.join(dest, START)
    if start and (LINUX or os.name == "nt"):
        print("  Starting JUNKYARD ...", flush=True)
        subprocess.Popen([exe], cwd=dest, close_fds=True, start_new_session=LINUX, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def copy_file(a, b):
    os.makedirs(os.path.dirname(b), exist_ok=True)
    with open(a, "rb") as f, open(b, "wb") as t:
        shutil.copyfileobj(f, t, 1 << 20)
    if LINUX:
        shutil.copymode(a, b)


def copy(a, b):
    """All of the new version, in plain reads and writes."""
    rows = [os.path.relpath(os.path.join(r, f), a) for r, ds, fs in os.walk(a) if "__pycache__" not in r for f in fs]
    for n, f in enumerate(rows):
        copy_file(os.path.join(a, f), os.path.join(b, f))
        if n % 300 == 0:
            print(f"\r  Putting the new files in place {n * 100 // len(rows)}% ", end="", flush=True)
    print("\r" + " " * 44 + "\r", end="")


def move(a, b):
    for wait in (0.5, 1, 2, 4, 0):  # a program that is closing holds its files for a moment
        try:
            os.replace(a, b)
            return
        except OSError:
            if not wait:
                raise
            time.sleep(wait)


def main(args):
    try:
        if args[:1] == ["--finish"]:
            return finish(args[1], "/nostart" not in args)
        return begin([a.lower() if a.lower() in OPTIONS else a for a in args if a])
    except Stop as e:
        print(f"\n  {e}\n  Nothing was changed." if args[:1] != ["--finish"] else f"\n  {e}")
        return 1
    except KeyboardInterrupt:
        print("\n  Stopped. Nothing was changed.")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
