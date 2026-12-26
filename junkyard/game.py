"""The player's own GTA VI through vicerpf: what is in it, the leads' real skeletons, and installing the swaps.

vicerpf (github.com/0x000NULL/vicerpf, MIT) reads and rebuilds the game's archives; it runs here as its own program.
Nothing here writes into the game folder: vicerpf puts rebuilt archives in the mods folder, where its mod loader opens
them instead of the game's.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading

import numpy as np
from scipy.spatial import cKDTree

from . import body, kits, launchers, part, system, vicemod

MODELS = "packs/base/models/"
SKELETONS = "packs.rpf/packs/base/models/metaped_fragments.rpf/ambient_{}body.zft"
ENDS = ("+hi", "", "+lo")
LOADER = "vicerpf_mods.dll"
MOD_NAME = "vrc2gtavi"  # the app's first name: in the mods list of whoever installed with it, and one mod must not become two
LAYERS = ("victory", "larp", "darner", "vodka")
# a garment of each lead made of plain cloth, whose files the swapped meshes are written into (VicePeds' choice)
TEMPLATES = {"lucia": "player_story000_00_pantsjeans_fr1_001_slim_hw_long_full",
             "jason": "player_story000_01_pantsjeans_mr1_002_regular_mw_long_full"}
# the lead's own skin and head, for fitting
BODY_PARTS = {"lucia": ("hand_fr1_000_nude_cull", "feet_fr1_000_nude_cull", "player_story000_00_head_fr1_lat_000_m"),
              "jason": ("hand_mr1_000_nude_cull", "feet_mr1_000_nude_cull", "player_story000_01_head_mr1_cau_000_m")}


class GameError(RuntimeError):
    """What went wrong, in words for the player."""


def _run_flags(aside: bool = False) -> dict:
    """No console window. aside: at a lower priority than what the player does."""
    return {"creationflags": 0x08000000 | (0x4000 if aside else 0)} if os.name == "nt" else {}


def free_memory() -> int:
    """In bytes; 0 when it can't be told."""
    free = 0
    try:
        if os.name == "nt":
            import ctypes

            class Memory(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in ("total", "free", "a", "b", "c", "d", "e"))]
            m = Memory(length=ctypes.sizeof(Memory))
            free = m.free if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else 0
        else:
            free = os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, AttributeError):
        pass
    return free


def lanes() -> int:
    """How many garments SixNG may make at once: two where the processor and the free memory are plenty."""
    return 2 if (os.cpu_count() or 1) >= 8 and free_memory() >= 8 << 30 else 1


class Game:
    def __init__(self, folder: str, vicerpf: str, cache: str, mods: str | None = None, layer: str = "victory",
                 names: str | None = None):
        self.folder, self.vicerpf = folder, vicerpf
        self.cache = cache
        self.mods, self.layer, self.names = mods or None, layer if layer in LAYERS else "", names or None  # "": nobody knows yet
        self._index: dict | None = None
        self._kits: dict[str, str] = {}
        self.lock = threading.RLock()
        self.running: subprocess.Popen | None = None

    # --- running vicerpf ---------------------------------------------------------------------------------------------

    def _command(self, args) -> list[str]:
        head = [sys.executable, self.vicerpf] if self.vicerpf.endswith(".py") else [self.vicerpf]
        more = ["--names", self.names] if self.names else []
        return head + (["--layer", self.layer] if self.layer else []) + more + [str(a) for a in args]

    def run(self, *args, on_line=None, binary: bool = False, ok=(0,)):
        """vicerpf's output. on_line: called with each line it says while it runs."""
        try:
            p = subprocess.Popen(self._command(args), cwd=self.folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, **_run_flags())
        except OSError as e:
            raise GameError(f"vicerpf could not be started ({e.strerror or e}). Check its path in Setup.") from e
        self.running = p
        said: list[str] = []
        got: list[bytes] = []

        def errors():
            for raw in p.stderr:
                for line in raw.decode("utf-8", "replace").replace("\r", "\n").splitlines():
                    if line.strip():
                        said.append(line.strip())
                        tell(line.strip())

        def output():
            if binary or on_line is None:
                while chunk := p.stdout.read(1 << 20):
                    got.append(chunk)
                return
            for raw in p.stdout:
                got.append(raw)
                line = raw.decode("utf-8", "replace").strip()
                if line:
                    tell(line)

        failed: list[BaseException] = []

        def tell(line):
            if on_line and not failed:
                try:
                    on_line(line)
                except Exception as e:  # noqa: BLE001  (Stop was pressed: told to the one who waits)
                    failed.append(e)
                    p.kill()

        readers = [threading.Thread(target=f, daemon=True) for f in (errors, output)]
        for t in readers:
            t.start()
        p.wait()  # the program itself, not its output: what a stopped program left open can't hold the app
        for t in readers:
            t.join(3 if p.returncode not in ok else 60)
        self.running = None
        if failed:
            raise failed[0]
        out = b"".join(got)
        if p.returncode not in ok:
            if system.MAC and p.returncode == -9 and not said and not out:
                raise GameError(system.held_back("vicerpf"))
            raise GameError(plain_error(said, out.decode("utf-8", "replace") if not binary else ""))
        return out if binary else out.decode("utf-8", "replace")

    def stop(self) -> None:
        p = self.running
        if p is not None and p.poll() is None:
            p.kill()

    def rows(self, *args) -> list[dict]:
        out = []
        for line in self.run("--json", *args).splitlines():
            if line.startswith("{"):
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
        return out

    # --- what is there -----------------------------------------------------------------------------------------------

    def mods_folder(self) -> str | None:
        """Where the layer's mod loader looks, by vicerpf's own rule."""
        if self.mods:
            return self.mods
        env = os.environ.get
        if os.name != "nt" and not env("LOCALAPPDATA"):  # in a prefix, where that launcher has a folder already
            want = {"victory": "victory", "larp": "larp", "darner": "darner"}.get(self.layer)
            rows = [r for r in launchers.spots() if want and r.layer == want]
            return next((r.mods for r in rows if r.ran or r.menu), rows[0].mods if rows else None)
        local = env("LOCALAPPDATA")
        if self.layer == "victory":
            return os.path.join(env("VICTORY_HOME"), "mods") if env("VICTORY_HOME") else local and os.path.join(local, "victory", "mods")
        if self.layer == "larp":
            return local and os.path.join(local, "larp", "mods")
        if self.layer == "darner":
            return os.path.join(env("DARNER_HOME"), "mods") if env("DARNER_HOME") else local and os.path.join(local, "darner", "mods")
        return env("LARP_MODS_DIR") if self.layer else None

    def build_id(self) -> str:
        """The game's version as vicerpf names it (its mods.rs game_build)."""
        x = os.path.join(self.folder, "appxmanifest.xml")
        if os.path.isfile(x):
            with open(x, encoding="utf-8", errors="replace") as f:
                m = re.search(r"<Identity[^>]*?\sVersion=\"([^\"]+)\"", f.read(), re.S)
            if m:
                return m.group(1)
        for n in sorted(os.listdir(self.folder)):
            if n.lower().startswith("game_") and n.lower().endswith("_master.exe"):
                with open(os.path.join(self.folder, n), "rb") as f:
                    b = f.read(0x1000)
                if len(b) >= 0x40:
                    pe = struct.unpack_from("<I", b, 0x3C)[0]
                    if b[pe:pe + 4] == b"PE\0\0" and pe + 12 <= len(b):
                        return f"pe-{struct.unpack_from('<I', b, pe + 8)[0]}"
        return "1.0.2.1"

    def status(self) -> dict:
        """Each thing the app needs, and whether it is there."""
        out = {"folder": False, "vicerpf": False, "names": False, "loader": False, "mods": None, "version": "", "problem": ""}
        out["folder"] = bool(self.folder) and os.path.isfile(os.path.join(self.folder, "packs.rpf"))
        if self.vicerpf and os.path.isfile(self.vicerpf) and out["folder"]:
            try:
                out["version"] = self.run("--version").strip()
                out["vicerpf"] = "vicerpf" in out["version"].lower()
                if out["vicerpf"]:
                    out["names"] = any((r.get("name") or "").startswith(MODELS + "metapeds_") for r in self.rows("ls", "packs.rpf"))
            except GameError as e:
                out["problem"] = str(e)
        m = self.mods_folder()
        out["mods"] = m
        out["loader"] = bool(m) and os.path.isfile(os.path.join(m, LOADER))
        return out

    def build_names(self, say=lambda s: None) -> None:
        self.run("names", "build", ".", on_line=say)
        self._index = None

    def get_loader(self, say=lambda s: None) -> None:
        m = self.mods_folder()
        if not m:
            raise GameError("The app doesn't know yet which launcher you play GTA VI with. Choose it in Setup, under \"What runs your game\".")
        os.makedirs(m, exist_ok=True)
        self.run("mod", "loader", *(["--mods", self.mods] if self.mods else []), "--yes", on_line=say)

    # --- the garments' files -----------------------------------------------------------------------------------------

    def _stamp(self) -> list:
        st = os.stat(os.path.join(self.folder, "packs.rpf"))
        return [st.st_size, int(st.st_mtime), self.vicerpf, 3]

    def index(self, say=lambda s: None) -> dict:
        """Every garment file: {"by_name": {name: [archive, virtual size]}, "by_hash": {name64: name}}."""
        with self.lock:
            if self._index:
                return self._index
            at = os.path.join(self.cache, "garments.json")
            stamp = self._stamp()
            try:
                with open(at, encoding="utf-8") as f:
                    got = json.load(f)
                if got.get("stamp") == stamp and got["by_name"]:
                    self._index = got
                    return got
            except (OSError, ValueError, KeyError):
                pass
            archives = [r["path"] for r in self.rows("ls", "packs.rpf")
                        if r.get("type") == "rpf" and (r.get("name") or "").startswith(MODELS + "metapeds_")]
            if not archives:
                raise GameError("vicerpf doesn't know the names in your game yet. Press \"Read the game's names\" in Setup, then try again.")
            by_name, by_hash, unnamed = {}, {}, 0
            for i, a in enumerate(archives):
                say(f"Reading the game's clothes, {i + 1} of {len(archives)}")
                for r in self.rows("ls", a):
                    if r.get("type") != "zdd":
                        continue
                    if not r.get("name"):
                        unnamed += 1
                        by_hash.setdefault(r["hash"], None)
                        continue
                    n = r["name"].rsplit("/", 1)[-1]
                    by_name[n] = [a, r.get("virtual") or 0]
                    by_hash[r["hash"]] = n
            self._index = {"stamp": stamp, "by_name": by_name, "by_hash": by_hash, "unnamed": unnamed}
            os.makedirs(self.cache, exist_ok=True)
            with open(at + ".new", "w", encoding="utf-8") as f:
                json.dump(self._index, f)
            os.replace(at + ".new", at)
            return self._index

    def garment(self, piece: str) -> tuple[str, dict]:
        """(name, {end: archive path}) of a garment model by the name64 the kits hold."""
        ix = self.index()
        n = ix["by_hash"].get(piece)
        if n is None:
            why = "its name isn't known yet: press \"Read the game's names\" in Setup" if piece in ix["by_hash"] else "it isn't in this game"
            raise GameError(f"the model {piece} of this garment can't be found: {why}.")
        for end in ("+hi", "+lo"):
            n = n.removesuffix(end)
        return n, {end: ix["by_name"][n + end][0] for end in ENDS if n + end in ix["by_name"]}

    def garment_file(self, name: str) -> tuple[bytes, int]:
        got = self.index()["by_name"].get(name)
        if got is None:
            raise GameError(f"{name} isn't in this game.")
        data = self.run("cat", f"{got[0]}/{name}.zdd", binary=True)
        if not got[1] or got[1] >= len(data):
            raise GameError(f"{name}: vicerpf didn't say how the file is laid out. Update vicerpf to its latest release.")
        return data, got[1]

    def template(self, who: str) -> dict[str, tuple[bytes, int]]:
        return {end: self.garment_file(TEMPLATES[who] + end) for end in ENDS if TEMPLATES[who] + end in self.index()["by_name"]}

    # --- the wardrobe data -------------------------------------------------------------------------------------------

    def converted(self, entry: str, ending: str) -> str:
        """An entry as XML, converted once and kept."""
        with self.lock:
            stem = os.path.basename(entry)
            at = os.path.join(self.cache, stem + ".xml")
            mark = at + ".stamp"
            stamp = json.dumps(self._stamp())
            try:
                with open(mark, encoding="utf-8") as f:
                    if f.read() == stamp:
                        with open(at, encoding="utf-8", newline="") as g:
                            return g.read()
            except OSError:
                pass
            out = os.path.join(self.cache, "convert")
            shutil.rmtree(out, ignore_errors=True)
            os.makedirs(out)
            self.run("convert", entry, "-o", out)
            hits = [os.path.join(r, f) for r, _, fs in os.walk(out) for f in fs if f.lower().endswith(ending)]
            if len(hits) != 1:
                raise GameError(f"vicerpf didn't turn {stem} into XML. Update vicerpf to its latest release.")
            os.replace(hits[0], at)
            shutil.rmtree(out, ignore_errors=True)
            with open(mark, "w", encoding="utf-8") as f:
                f.write(stamp)
            with open(at, encoding="utf-8", newline="") as g:
                return g.read()

    def kits_xml(self) -> str:
        return self.converted(kits.KITS_ENTRY, ".xml")

    def outfit_xml(self, who: str) -> str:
        return self.converted(f"{kits.OUTFITS}/{kits.OWN_OUTFIT[who]}", ".xml")

    # --- the leads' bodies -------------------------------------------------------------------------------------------

    def body(self, who: str) -> body.Body:
        """The lead's real skeleton and skin, read once from the game."""
        with self.lock:
            at = os.path.join(self.cache, f"body_{who}.glb")
            mark = at + ".stamp"
            stamp = json.dumps(self._stamp())
            try:
                with open(mark, encoding="utf-8") as f:
                    if f.read() == stamp:
                        return self._regions(body.from_glb(who, at), at)
            except (OSError, ValueError):
                pass
            names = self.index()["by_name"]
            joins, home = [], None
            for n in BODY_PARTS[who]:
                if n in names:
                    home = home or names[n][0]
                    joins += ["--join", f"{names[n][0]}/{n}.zdd"]
            if not joins:
                raise GameError("the lead's body parts aren't named in this game yet.")
            out = os.path.join(self.cache, "convert")
            shutil.rmtree(out, ignore_errors=True)
            os.makedirs(out)
            self.run("convert", home, *joins, "--skeleton", SKELETONS.format("female" if who == "lucia" else "male"), "-o", out)
            hits = [os.path.join(r, f) for r, _, fs in os.walk(out) for f in fs if f.lower().endswith(".glb")]
            if len(hits) != 1:
                raise GameError("vicerpf didn't write the lead's body.")
            got = body.from_glb(who, hits[0])
            os.replace(hits[0], at)
            shutil.rmtree(out, ignore_errors=True)
            with open(mark, "w", encoding="utf-8") as f:
                f.write(stamp)
            try:
                os.remove(at + ".regions.npy")
            except OSError:
                pass
            return self._regions(got, at)

    def _regions(self, b: body.Body, at: str) -> body.Body:
        """The regions that garments hide the skin by, from the same parts' own files; without them, no skin is hidden."""
        try:
            got = np.load(at + ".regions.npy")
            if len(got) == len(b.positions):
                b.region = got if got.any() else None
                return b
        except (OSError, ValueError):
            pass
        out = np.zeros(len(b.positions), np.int64)
        near = np.full(len(out), 0.0008)
        for n in BODY_PARTS[b.who]:
            layer = 0 if n.startswith("hand") else 1 if n.startswith("feet") else 2
            try:
                p, r = part.regions(*self.garment_file(n))
            except (GameError, part.PartError, ValueError, IndexError, KeyError, struct.error, StopIteration):
                continue
            if len(p):
                d, j = cKDTree(p).query(b.positions)
                m = d < near
                out[m], near[m] = layer * 256 + r[j[m]].astype(np.int64), d[m]
        np.save(at + ".regions.npy", out)
        b.region = out if (out % 256 > 0).any() else None
        return b

    # --- the mod -----------------------------------------------------------------------------------------------------

    def installed(self) -> bool:
        m = self.mods_folder()
        if not m or not os.path.isdir(m):
            return False
        try:
            return any(r.get("name") == MOD_NAME for r in self.rows("mod", "list", *(["--mods", self.mods] if self.mods else [])))
        except GameError:
            return has_mod(m)

    def room(self) -> tuple[int, int]:
        """(bytes free on the mods folder's drive, bytes a rebuilt packs.rpf needs with room to work)."""
        m = self.mods_folder() or self.folder
        while m and not os.path.isdir(m) and os.path.dirname(m) != m:
            m = os.path.dirname(m)
        need = os.path.getsize(os.path.join(self.folder, "packs.rpf"))
        return shutil.disk_usage(m).free, int(need * 1.4) + (200 << 20)

    def check(self, mod: str) -> tuple[list[str], list[str]]:
        """vicerpf's own check of the mod folder: (errors, warnings)."""
        said: list[str] = []
        self.run("mod", "check", ".", mod, on_line=said.append, ok=(0, 1))
        return ([s[6:].strip() for s in said if s.startswith("error:")],
                [s[8:].strip() for s in said if s.startswith("warning:")])

    def install(self, mod: str, say=lambda s: None) -> None:
        m = self.mods_folder()
        if not m:
            raise GameError("The app doesn't know yet which launcher you play GTA VI with. Choose it in Setup, under \"What runs your game\".")
        if not os.path.isfile(os.path.join(m, LOADER)):
            raise GameError("The mod loader isn't in your mods folder yet, and the game would stop without it. Press \"Get the mod loader\" in Setup.")
        self.run("mod", "install", ".", mod, *(["--mods", self.mods] if self.mods else []), on_line=say)

    def uninstall(self, say=lambda s: None) -> None:
        self.run("mod", "uninstall", ".", MOD_NAME, *(["--mods", self.mods] if self.mods else []), on_line=say)


def has_mod(mods: str) -> bool:
    """Whether our mod is in a mods folder, from vicerpf's own list there."""
    try:
        with open(os.path.join(mods, "vicerpf", "mods.json"), encoding="utf-8") as f:
            return any(isinstance(m, dict) and m.get("name") == MOD_NAME for m in json.load(f)["mods"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def plain_error(said: list[str], out: str) -> str:
    """vicerpf's error, with what to do about the usual ones."""
    errs = [s for s in said if s.lower().startswith("error:")] or said[-1:] or [x for x in out.splitlines() if x.strip()][-1:]
    text = " ".join(e[6:].strip() if e.lower().startswith("error:") else e for e in errs[:3]) or "it stopped without saying why"
    low = text.lower()
    if "no space" in low or "not enough space" in low or "disk full" in low:
        return "Your drive is full: a rebuilt game archive needs about 7 GB free. Free some space and try again. Nothing was changed."
    if "used by another process" in low or "being used" in low or "os error 32" in low:
        return "The game's files are in use. Close GTA VI (and other modding tools), then try again. Nothing was changed."
    if "not found in the executable" in low or "key" in low and "executable" in low:
        return f"vicerpf couldn't read this game's version. Update vicerpf to its latest release. (It said: {text})"
    return f"vicerpf stopped: {text}"


def find_vicerpf(path: str) -> str | None:
    """vicerpf's program from what the player picked: the program itself or its folder, also one folder deeper (as archives unpack)."""
    if os.path.isfile(path):
        return None if os.name != "nt" and system.is_windows_program(path) else system.may_run(path)
    rows = [path, *(os.path.join(path, n) for n in sorted(os.listdir(path)) if n.lower().startswith("vicerpf"))] if os.path.isdir(path) else []
    for at in rows:
        for n in ("vicerpf.exe", "vicerpf"):
            p = os.path.join(at, n)
            if os.path.isfile(p) and (os.name == "nt" or not system.is_windows_program(p)):
                return system.may_run(p)
    return None


def find_game(path: str) -> str | None:
    """The folder with packs.rpf: the one picked, one just inside it, or the one round it."""
    if os.path.isfile(path):
        path = os.path.dirname(path)
    if not os.path.isdir(path):
        return None
    near = [path, os.path.dirname(path)]
    try:
        near += [e.path for e in os.scandir(path) if e.is_dir()]
    except OSError:
        pass
    return next((p for p in near if os.path.isfile(os.path.join(p, "packs.rpf"))), None)
