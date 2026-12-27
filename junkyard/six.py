"""The game's characters as they really look, through SixNG (github.com/holdmysocks/SixNG, GPL-3.0): the face's own shape,
the skin, the colours the game mixes for their clothes, and their hair.

SixNG is the player's own download and runs here as its own program, like vicerpf, over their own game. It needs an index of
a few game archives once. Nothing of the game comes with this app: what it exports is made small (gltf.slim) and kept in the
app's data folder. Without SixNG the window shows what vicerpf reads: the right clothes, on a plain face and with no hair.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

import numpy as np

from . import game, garments, gltf, people, system

ARCHIVES = ("packs", "data", "common", "textures", "anim")  # the characters; colours; body shapes; which pictures are the same; body shapes
CARDS = (0, 55)  # the first SixNG that joins the strands of a clump into one flat piece
KEEP = 30  # characters
HANGS = 240  # seconds: one garment never takes this long


class SixError(game.GameError):
    """What went wrong with SixNG, in words for the player."""


class NoPicture(SixError):
    """This item has no model of its own to show."""


class Interrupted(SixError):
    """A character was asked for in the middle of it: ask again later."""


def find_six(path: str) -> str:
    """sixng.exe in a folder (or the file itself); '' when it isn't there. On Linux and a Mac it is called sixng; a Mac has it in SixNG.app."""
    path = path.strip().strip('"')
    fits = lambda p: os.path.isfile(p) and (os.name == "nt" or not system.is_windows_program(p))  # noqa: E731
    if fits(path) and os.path.basename(path).lower().startswith("sixng") and "gui" not in os.path.basename(path).lower() and not path.lower().endswith((".gz", ".zip")):
        return system.may_run(os.path.abspath(path))
    for app in (path, os.path.join(path, "SixNG.app")):
        inside = os.path.join(app.rstrip("/\\"), "Contents", "MacOS", "sixng")
        if fits(inside):
            return system.may_run(os.path.abspath(inside))
    base = path if os.path.isdir(path) else os.path.dirname(path)
    for at in (base, *(os.path.join(base, d) for d in (sorted(os.listdir(base)) if os.path.isdir(base) else ()))):
        for n in ("sixng.exe", "sixng"):
            if fits(os.path.join(at, n)):
                return system.may_run(os.path.abspath(os.path.join(at, n)))
    return ""


class Six:
    def __init__(self, folder: str, exe: str, data: str, tidy: bool = True):
        self.game, self.exe, self.data = folder, exe, data
        self.lock = threading.Lock()  # one character at a time
        self.lanes = threading.BoundedSemaphore(2)  # and two garments, on a computer that can
        self.running: set[subprocess.Popen] = set()
        self.wanted = 0  # characters asked for so far: what was begun before the newest one gives way to it
        self._said: tuple = (0.0, ())  # its version, asked once
        self._passing: list[str] = []  # people made only for a picture, which don't take the place of those that were looked at
        self._looks: dict[str, list] = {}

        for n in os.listdir(data) if tidy and os.path.isdir(data) else ():  # left by an app that was cut off
            if n.startswith("taking-"):
                shutil.rmtree(os.path.join(data, n), ignore_errors=True)

    @property
    def work(self) -> str:
        """SixNG's own index where its window made one already, else ours."""
        near = [os.path.join(os.path.dirname(os.path.realpath(self.exe)), "work"), os.path.expanduser("~/Library/Application Support/SixNG/work") if system.MAC else ""]
        return next((w for w in near if w and self._has(w)), os.path.join(self.data, "work"))

    @staticmethod
    def _has(work: str) -> bool:
        return all(os.path.isfile(os.path.join(work, "index", n)) for n in (*(a + ".json" for a in ARCHIVES), "texture_users.jsonl.gz"))

    def ready(self) -> bool:
        return self._has(self.work)

    # --- running it --------------------------------------------------------------------------------------------------

    def run(self, *args, say=None, turn: int | None = None, aside: bool = False) -> dict:
        """SixNG's answer. say(stage, share done or None): called while it works. turn: what self.wanted was when this was asked for.
        aside: work nobody waits for, which leaves the computer to everything else and is given up when it hangs."""
        if turn is not None and turn != self.wanted:
            raise SixError("Another character was picked.")
        head = [sys.executable, self.exe] if self.exe.endswith(".py") else [self.exe]
        os.makedirs(self.data, exist_ok=True)
        try:
            p = subprocess.Popen([*head, "--game", self.game, "--work", self.work, *(str(a) for a in args)], cwd=self.data, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, **game._run_flags(aside))
        except OSError as e:
            raise SixError(f"SixNG could not be started ({e.strerror or e}). Check its path in Setup.") from e
        self.running.add(p)
        if turn is not None and turn != self.wanted:
            p.kill()  # picked in this very moment
        late = threading.Timer(HANGS, p.kill) if aside else None
        if late:
            late.daemon = True
            late.start()
        said: list[str] = []
        failed: list[BaseException] = []

        def errors():
            for raw in p.stderr:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                    stage, share = str(d["stage"]), d["done"] / d["total"] if d.get("total") else None
                except (ValueError, KeyError, TypeError):
                    said.append(line)
                    continue
                if say and not failed:
                    try:
                        say(stage, share)
                    except Exception as e:  # noqa: BLE001  (Stop was pressed: told to the one who waits)
                        failed.append(e)
                        p.kill()

        t = threading.Thread(target=errors, daemon=True)
        t.start()
        out = p.stdout.read().decode("utf-8", "replace")
        p.wait()
        t.join(5)
        if late:
            late.cancel()
        self.running.discard(p)
        if failed:
            raise failed[0]
        try:
            got = json.loads(out)
        except ValueError:
            got = None
        if isinstance(got, dict) and got.get("ok") or got is not None and p.returncode == 0 and not (isinstance(got, dict) and got.get("ok") is False):  # some of its commands answer without "ok"
            return got
        text = str(got.get("error")) if isinstance(got, dict) and got.get("error") else next((s for s in said if s.lower().startswith("error")), said[-1] if said else "it stopped without saying why")
        raise SixError(plain(text))

    def version(self) -> tuple[int, ...]:
        """Which SixNG this is, as (0, 55, 3); () when it doesn't say."""
        try:
            said = subprocess.run([*([sys.executable, self.exe] if self.exe.endswith(".py") else [self.exe]), "--version"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, **game._run_flags(False)).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.SubprocessError):
            return ()
        m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", said)
        return tuple(int(n or 0) for n in m.groups()) if m else ()

    def stop(self) -> None:
        for p in list(self.running):
            if p.poll() is None:
                p.kill()

    # --- once --------------------------------------------------------------------------------------------------------

    def prepare(self, say) -> None:
        """The index SixNG needs for characters, then one character, so that a fault shows here and its own tables are made."""
        self.wanted += 1  # a garment that is being made gives way
        self.stop()
        steps = len(ARCHIVES) + 3
        names = {"packs": "the game's people and clothes", "data": "the colours of clothes", "common": "body shapes", "textures": "pictures", "anim": "body shapes, 2 of 2"}
        for i, a in enumerate(ARCHIVES):
            self.run("index", a, say=lambda stage, share, i=i, a=a: say((i + (share or 0) * 0.9) / steps, f"SixNG is reading {names[a]}" + (f", {share:.0%}" if share else "")))
        n = len(ARCHIVES)
        self.run("texture-users", "packs", say=lambda stage, share: say((n + (share or 0) * 0.9) / steps, "SixNG is finding which pictures belong to which clothes" + (f", {share:.0%}" if share else "")))
        say((n + 1) / steps, "Trying it on one character")
        self._looks.clear()
        self.person("cs_mandy", [])
        say((n + 2) / steps, "Listing the clothes, for their pictures")
        try:
            self.run("shops", "--build", "--limit", 1)
        except SixError:
            pass  # an older SixNG: characters work, and the clothes keep vicerpf's pictures
        for n in self.pictured()["none"]:  # a newer SixNG may know them
            os.remove(os.path.join(self.pictures, n + ".no"))

    # --- a character -------------------------------------------------------------------------------------------------

    def looks(self, model: str, turn: int | None = None) -> list[dict]:
        """The character's outfits as SixNG knows them: [{"parts": [(slot, file, item code, whether it is hair)]}]."""
        if model not in self._looks:
            got = self.run("ped-look", model, turn=turn)["look"]
            self._looks[model] = [{"parts": [(str(p.get("slot", "")), str(p.get("drawable", "")).lower(), str(p.get("item", "")).lower(), bool(p.get("strands"))) for p in o.get("parts", [])]} for o in got.get("outfits", [])]
            while len(self._looks) > 40:
                del self._looks[next(iter(self._looks))]
        return self._looks[model]

    def path(self, key: str, what: str = "") -> str:
        return os.path.join(self.data, "people", key + what + ".glb")

    def person(self, model: str, worn: list[str], files: dict[str, str] | None = None) -> dict:
        """The character in the outfit nearest to `worn` (item codes; files: code -> the game's file of it).
        -> {"key", "hair", "parts": {file: {"c": the code it is, or None, "skin"}}, "same": whether it is that outfit, "tone"}"""
        ask = self.wanted = self.wanted + 1
        self.stop()  # another character was picked while the last one was still on the way
        with self.lock:
            if ask != self.wanted:
                raise SixError("Another character was picked.")
            model = named(model)
            outfits = self.looks(model, ask)
            if not outfits:
                raise SixError("SixNG knows no outfit of this character.")
            shapes = {c: g.group(1) for c, f in (files or {}).items() if (g := people.GARMENT.match(f))}
            by_shape = {s: c for c, s in shapes.items()}

            def code(part):
                g = people.GARMENT.match(part[1])
                return part[2] if part[2] in worn else by_shape.get(g.group(1)) if g else None

            def alike(o):
                mine = [p for p in o["parts"] if not is_skin(p)]
                hit = len({code(p) for p in mine} - {None})
                return hit / max(len(set(worn) | {p[2] for p in mine}), 1), hit

            k = max(range(len(outfits)), key=lambda i: (alike(outfits[i]), -i)) if worn else 0
            parts = outfits[k]["parts"]
            if any(people.CHILD.search(p[1]) for p in parts):
                raise SixError("This character isn't shown here.")
            st = os.stat(self.exe)
            key = hashlib.sha256(json.dumps([st.st_size, int(st.st_mtime), os.path.getsize(os.path.join(self.game, "packs.rpf")), model, k, 1]).encode()).hexdigest()[:20]
            if not os.path.isfile(self.path(key)):
                self._export(model, k, key, ask)
            hits = alike(outfits[k])[1]
            known = {p[1]: {"c": code(p), "skin": is_skin(p)} for p in parts if not p[3]}
            info = {}
            for n in self._inside(key):  # what it wrote can be a twin of the part: the same shirt, cut to go under a jacket
                g = people.GARMENT.match(n)
                info[n] = known.get(n) or next((v for f, v in known.items() if g and (h := people.GARMENT.match(f)) and h.group(1) == g.group(1)), None) or {"c": None, "skin": bool(people.SKIN.match(n))}
            return {"key": key, "hair": os.path.isfile(self.path(key, "-hair")), "parts": info, "tone": self._tone(key),
                    "same": bool(worn) and hits * 2 >= len([p for p in parts if not is_skin(p)])}

    def wearing(self, model: str, code: str, aside: bool = False) -> dict:
        """The character in their first outfit, with one item of the barber's or the tattoo parlour's on. -> {"key", "hair", "tone"}
        aside: one of many pictures in a row, which gives way to whatever the player picks (Interrupted)."""
        if aside:
            ask = self.wanted
            try:
                return self._wearing(model, code, ask, True)
            except (SixError, OSError) as e:
                if ask != self.wanted:
                    raise Interrupted("A character was picked.") from e
                raise
        ask = self.wanted = self.wanted + 1
        self.stop()
        return self._wearing(model, code, ask, False)

    def _wearing(self, model: str, code: str, ask: int, aside: bool) -> dict:
        with self.lock:
            if ask != self.wanted:
                raise SixError("Another character was picked.")
            st = os.stat(self.exe)
            key = hashlib.sha256(json.dumps([st.st_size, int(st.st_mtime), os.path.getsize(os.path.join(self.game, "packs.rpf")), model, code, 3]).encode()).hexdigest()[:20]
            if not os.path.isfile(self.path(key)):
                more = ("--shop-item", code)
                if self._joins():  # strands as flat pieces, as in the batches: smaller, and better to look at. One of many goes without pores and weave, a third of the time
                    try:
                        self._export(model, 0, key, ask, *more, *(("--no-bake-detail",) if aside else ()), aside=aside, hair=("cards", 600, 8))
                    except SixError as e:
                        if "too old" not in str(e):
                            raise
                if not os.path.isfile(self.path(key)):
                    self._export(model, 0, key, ask, *more, aside=aside)
                if aside:
                    self._passing.append(key)
                    while len(self._passing) > 2:
                        self._drop(self._passing.pop(0))
            return {"key": key, "hair": os.path.isfile(self.path(key, "-hair")), "tone": self._tone(key)}

    def _joins(self) -> bool:
        """Whether this SixNG joins the strands of a clump into one flat piece."""
        t = os.path.getmtime(self.exe)
        if self._said[0] != t:
            self._said = (t, self.version())
        return self._said[1] >= CARDS

    def _export(self, model: str, k: int, key: str, turn: int, *more, aside: bool = False, hair: tuple = ("crossed", 3500, 10)) -> None:
        tmp = os.path.join(self.data, "taking")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        os.makedirs(os.path.join(self.data, "people"), exist_ok=True)
        try:
            at = os.path.join(tmp, "one.glb")
            self.run("outfit", model, "--look", k, "--out", at, "--bake-res", "1k", "--hair-mesh", hair[0], "--hair-max", hair[1], "--hair-points", hair[2], *more, turn=turn, aside=aside)
            if not os.path.isfile(at):
                raise SixError("SixNG didn't write the character.")
            for a, b in ((os.path.join(tmp, "one.hair.glb"), self.path(key, "-hair")), (at, self.path(key))):  # the body last: it says that all is there
                if os.path.isfile(a):
                    try:
                        small = gltf.slim(a)
                    except gltf.GltfError:
                        if a == at:
                            raise
                        continue  # nobody's hair: a bald head
                    with open(b + ".new", "wb") as f:
                        f.write(small)
                    os.replace(b + ".new", b)
            self._forget()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # --- a garment by its hash, for its picture ----------------------------------------------------------------------

    @property
    def pictures(self) -> str:
        """Where the finished pictures are kept, for this version of the game."""
        size = os.path.getsize(os.path.join(self.game, "packs.rpf"))
        return os.path.join(self.data, "pictures", hashlib.sha256(f"{size} 1".encode()).hexdigest()[:12])

    def pictured(self) -> dict:
        """The item codes that have a picture, and those that can't have one."""
        try:
            rows = os.listdir(self.pictures)
        except OSError:
            rows = []
        return {"have": sorted(n[:-5] for n in rows if n.endswith(".webp")), "none": sorted(n[:-3] for n in rows if n.endswith(".no"))}

    def garment(self, code: str) -> bytes:
        """The garment of an item code as the game shows it: its own cut, colours, pattern and prints, as one light .glb."""
        ask = self.wanted
        with self.lanes:
            if self.lock.locked() or ask != self.wanted:
                raise Interrupted("A character is on the way.")
            os.makedirs(self.data, exist_ok=True)
            tmp = tempfile.mkdtemp(prefix="taking-", dir=self.data)
            try:
                self.run("extract", "packs", "--shop-item", code, "--out", tmp, "--lod", 0, "--bake-res", "1k", turn=ask, aside=True)
                got = sorted(os.path.join(r, f) for r, _, fs in os.walk(tmp) for f in fs if f == "model.glb")
                if not got:
                    raise NoPicture("SixNG wrote no model of it.")
                return gltf.slim(got[0], root=tmp)
            except (SixError, gltf.GltfError) as e:
                if ask != self.wanted:
                    raise Interrupted("A character was picked.") from e
                low = str(e).lower()
                if isinstance(e, gltf.GltfError) or "no catalog item" in low or "no standalone mesh" in low:
                    raise NoPicture("SixNG has no model of it.") from e
                raise
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def keep(self, code: str, picture: bytes | None) -> None:
        """The finished picture of an item, or that it can't have one."""
        os.makedirs(self.pictures, exist_ok=True)
        at = os.path.join(self.pictures, code + (".no" if picture is None else ".webp"))
        with open(at + ".new", "wb") as f:
            f.write(picture or b"")
        os.replace(at + ".new", at)

    def _inside(self, key: str) -> list[str]:
        """The parts of a kept character, by the game's names."""
        with open(self.path(key), "rb") as f:
            doc, _ = gltf._read_glb(f.read())
        return list(dict.fromkeys(n["extras"]["part"].lower() for n in doc["nodes"] if "part" in n.get("extras", {})))

    def _forget(self) -> None:
        folder = os.path.join(self.data, "people")
        rows = sorted((n for n in os.listdir(folder) if n.endswith(".glb") and not n.endswith("-hair.glb")), key=lambda n: os.path.getmtime(os.path.join(folder, n)))
        for n in [n for n in rows if n[:-4] not in self._passing][:-KEEP]:
            self._drop(n[:-4])

    def _drop(self, key: str) -> None:
        for at in (self.path(key), self.path(key, "-hair")):
            try:
                os.remove(at)
            except OSError:
                pass

    def _tone(self, key: str) -> str | None:
        """The colour of the character's skin, for the skin that shows where a new piece is smaller than the old one."""
        import io

        from PIL import Image
        at = self.path(key)
        pics = gltf.material_images(at)
        for p in gltf.read(at):
            if re.search(r"(?:^|_)(?:hand|feet)_", p.mesh_name.split("/")[0]) and p.material in pics and 0 in p.uvs and len(p.faces):
                rgb, _ = garments._mean(np.asarray(Image.open(io.BytesIO(pics[p.material])).convert("RGB")), p.uvs[0], p.faces.astype(np.int64), p.positions)
                return "#%02x%02x%02x" % tuple(int(round(v)) for v in rgb)
        return None


def is_skin(part: tuple) -> bool:
    return part[0] in ("head", "eyes", "eyecaps", "teeth", "body upper", "body lower", "hair", "brows", "lashes", "beard") or bool(people.SKIN.match(part[1]))


def named(model: str) -> str:
    """A model as SixNG is asked for it: one known only by its hash as 0x and 8 digits."""
    m = re.fullmatch(r"(?:npc_|ped_(?:0x)?|0x)([0-9a-f]{8})", model.lower())
    return f"0x{m.group(1)}" if m else model.lower()


def plain(text: str) -> str:
    low = text.lower()
    if "not indexed" in low or "texture-users index" in low or "index version" in low:
        return "SixNG hasn't read this game yet, or it was updated since. Press \"Read the game for SixNG\" in Setup."
    if "unexpected argument" in low or "unrecognized subcommand" in low or "invalid value" in low:
        return "This SixNG is too old for the app. Download its latest version, then choose it in Setup again."
    if "not in the game's outfit list" in low or "no parts named" in low:
        return "SixNG has no outfit of this character."
    return f"SixNG stopped: {text[:300]}"
