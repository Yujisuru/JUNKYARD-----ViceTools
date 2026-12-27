"""What the library shows of the game besides its clothes: characters, hair, beards, make-up and tattoos, each with a picture, its hash and where it
lies. The names come with the app (tools/make_library.py); the rest is read from the player's own game through SixNG, or was made by the
batches (render.py). Nothing of the game comes with the app."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import threading

from PIL import Image

from . import game, gltf, people, render, six, system

LEADS = {"lucia": "player_story000_00", "jason": "player_story000_01"}
KINDS = ("clothes", "people", "hair", "beards", "brows", "lashes", "makeup", "tattoos")
CODE = re.compile(r"[0-9a-f]{8}")
WOMAN = re.compile(r"^[a-z]+_([fm])_[a-z]_")  # what a character's own name says of the body: a_f_y_...
GROWN_ON = re.compile(r"(?:nails|hair|stubble|mustache)[a-z]*_[a-z]{1,2}\d_|_?(?:sceyes|scmouth)_")
BODY = re.compile(r"_([fm])(?:[a-z]{1,2})?\d_")  # and what the name of a head or a garment says: head_fr1_...
SLOTS = {"Hair": "hair", "Beards": "beards", "Brows": "brows", "Lashes": "lashes", "Makeup": "makeup"}
SIDE = 384  # of a tattoo's picture
SPARE = 3 << 30  # so much of the drive stays free when 3D models are made in a row
SKIN = re.compile(r"(?:^|_)(?:head|hand|feet|body)")


def wears(r: dict) -> list[tuple[str, str]]:
    """The pieces of a row of the batch: (code, the garment's model or -), without nails and body hair."""
    codes, names = [str(c) for c in r.get("codes") or ()], [str(n) for n in r.get("clothes") or ()]
    names = names if len(names) == len(codes) else ["-"] * len(codes)
    return [(c, m.group(1) if (m := people.GARMENT.search(n)) else "-") for c, n in zip(codes, names) if CODE.fullmatch(c) and not GROWN_ON.search(n)]


def listed() -> set[str]:
    """The models of the app's own list."""
    return {p["m"] for p in people.everyone().values() if p.get("m")}


def called(model: str, w: str, names: dict[str, str]) -> str:
    """What to call a character that only the game's files name."""
    if model.startswith("0x"):
        return f"{'Woman' if w == 'L' else 'Man'} {model[2:].upper()}"
    if model.startswith("player_"):
        return "Lucia" if w == "L" else "Jason"
    own = names.get(model.removeprefix("hc_"))  # the game has some of the story's people twice
    if own:
        return own
    m = re.sub(r"^(?:hc_)?(?:cs_)?(?:sc_)?|_\d+$", "", model)
    m = re.sub(r"^[a-z]_[fm]_[a-z]_(?:aa_|kl_)?", "", m)
    m = " ".join(x.upper() if x in ("xxl", "tv", "dj") else x.capitalize() for x in m.split("_") if x not in ("mixed", "low", "mid", "high", ""))
    return f"{m} ({'F' if w == 'L' else 'M'})" if WOMAN.match(model) else m or model


class Library:
    def __init__(self, app):
        self.app = app  # server.App or ViceTools'
        self.lock = threading.Lock()
        self._books: dict[str, tuple[float, dict]] = {}
        self._more: tuple[dict | None, dict] = (None, {})
        self._scan: tuple[str, dict] = ("", {})
        self._spots: tuple[str, dict] = ("", {})

    # --- where things are kept ---------------------------------------------------------------------------------------

    @property
    def folder(self) -> str:
        return os.path.join(self.app.folder, "sixng", "library")

    @staticmethod
    def renders_in(folder: str) -> str:
        """The folder with what the batches made: the one that was named, the one around it, or Renders in it. '' when there is none."""
        for p in (folder, os.path.join(folder, "Renders"), os.path.join(folder, "JUNKYARD", "Renders"), os.path.dirname(folder)) if folder else ():
            if any(os.path.isfile(os.path.join(p, w, "list.json")) for w in ("characters", "hairstyles")):
                return os.path.abspath(p)
        return ""

    @property
    def renders(self) -> str:
        """Where the batches' pictures are: the place they noted, or Renders beside the app when that one is gone."""
        noted = self.app.project.renders()
        return self.renders_in(noted) or self.renders_in(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")) or noted

    def bring(self, folder: str) -> dict:
        """Pictures and 3D models that another copy of JUNKYARD made: they stay where they are, and are shown from there."""
        at = self.renders_in(os.path.abspath(folder)) if folder else ""
        if not at:
            raise ValueError('No characters or hairstyles are in that folder. Choose the one called "Renders", with the folders "characters" and "hairstyles" in it.')
        self.app.project.note_renders(at)
        return self.state()["renders"]

    def _size(self) -> int:
        try:
            return os.path.getsize(os.path.join(self.app.project.settings["game"] or "-", "packs.rpf"))
        except OSError:
            return 0

    def book(self, what: str) -> tuple[str, dict]:
        """The folder and the rows of what a batch made: "characters" or "hairstyles"."""
        folder = os.path.join(self.renders or "-", what)
        at = os.path.join(folder, "list.json")
        try:
            t = os.path.getmtime(at)
            if self._books.get(at, (0,))[0] != t:
                with open(at, encoding="utf-8") as f:
                    rows = json.load(f)["rows"]
                self._books[at] = (t, {k: r for k, r in rows.items() if isinstance(r, dict) and r.get("state") == "ok"})
            return folder, self._books[at][1]
        except (OSError, ValueError, KeyError, AttributeError):
            return folder, {}

    def more(self) -> dict[str, dict]:
        """The characters that a batch made and the app's own list doesn't have, laid out as that list has them (people.everyone): id -> row.
        Most are known only by the number in the game's files, which is then their name."""
        _f, made = self.book("characters")
        if self._more[0] is not made:
            known, names = set(), {}
            for p in people.everyone().values():
                if m := six.named(p.get("m") or ""):
                    known |= {m, "0x" + render.hash_of(m)}
                    names.setdefault(m, p["n"])
            rows, used = [], {p["n"] for p in people.everyone().values()}
            for m, r in made.items():
                worn = [str(r.get("head") or ""), *map(str, r.get("clothes") or ())]
                if m in known or "0x" + render.hash_of(m) in known or not people.MODEL.fullmatch(m) or any(people.CHILD.search(n) for n in worn):
                    continue
                w = WOMAN.search(m) or next(filter(None, map(BODY.search, worn)), None)
                w = "L" if w and w.group(1) == "f" else "J"
                rows.append({"i": f"made/{m}", "w": w, "m": m, "n": called(m, w, names), "k": "cast" if re.match(r"(?:cs|hc|player)_", m) else "people", "u": 1 if m.startswith("0x") else 0,
                             "c": " ".join(c for c, _m in wears(r)), "models": " ".join(m for _c, m in wears(r))})
            for p in sorted(rows, key=lambda p: (p["u"], p["n"].lower())):
                n = 2
                while p["n"] in used:
                    p["n"], n = f"{re.sub(r' #[0-9]+$', '', p['n'])} #{n}", n + 1
                used.add(p["n"])
            self._more = made, {p["i"]: p for p in sorted(rows, key=lambda p: (p["u"], p["n"].lower()))}
        return self._more[1]

    def someone(self, key: str) -> dict | None:
        """A character by the id the windows know them by: of the app's list, or of what a batch made."""
        return people.everyone().get(key) or self.more().get(key)

    def scan(self) -> dict:
        """What SixNG listed of the player's game, or {}."""
        at = os.path.join(self.folder, f"list-{self._size()}.json")
        if self._scan[0] != at:
            try:
                with open(at, encoding="utf-8") as f:
                    self._scan = (at, json.load(f))
            except (OSError, ValueError):
                return {}
        return self._scan[1]

    def state(self) -> dict:
        """What there is to see: which items have a picture, a 3D model, and what was listed."""
        x = self.app.sixng()
        _f, made = self.book("characters")
        g, hair = self.book("hairstyles")
        try:
            here = os.listdir(self.folder)
        except OSError:
            here = []
        shots, none = (sorted(n[:-len(e)] for n in here if n.endswith(e)) for e in (".webp", ".no"))
        models: dict[str, str] = {}
        for n in sorted(here):
            if m := re.fullmatch(r"([a-z]+-[0-9a-f]{8})\.([LJ])\.glb", n):
                models[m[1]] = models.get(m[1], "") + m[2]
        return {"six": bool(x and x.ready()), "clothes": x.pictured()["have"] if x is not None and self._size() else [], "shots": shots, "none": none, "models": models, "scan": self.scan() or None,
                "people": {m: {"whole": "whole" in r.get("files", {}), "where": r.get("where", ""), "head": r.get("head", ""), "looks": r.get("looks", 0)} for m, r in [*made.items(), *((m, made[six.named(m)]) for m in listed() if six.named(m) != m and six.named(m) in made)]},
                "hair": {r["hash"]: {"n": r.get("name", ""), "m": r.get("model", ""), "guid": k, "who": r.get("who", ""), "wearers": r.get("wearers", 0), "where": r.get("where", ""), "triangles": r.get("triangles", 0)} for k, r in hair.items() if CODE.fullmatch(str(r.get("hash", "")))},
                "renders": {"folder": self.renders, "characters": len(made), "hairstyles": len(hair), "can": bool(bat("characters"))}}

    # --- one thing ---------------------------------------------------------------------------------------------------

    def _made(self, kind: str, key: str) -> tuple[str, dict]:
        if kind == "people":
            f, rows = self.book("characters")
            return f, rows.get(six.named(key)) or {}
        if kind == "hair":
            f, rows = self.book("hairstyles")
            return f, next((r for r in rows.values() if r.get("hash") == key), {})
        return "", {}

    def _file(self, kind: str, key: str, names: tuple) -> str:
        folder, row = self._made(kind, key)
        for n in names:
            f = row.get("files", {}).get(n, "")
            if f and os.path.basename(f) == f and os.path.isfile(os.path.join(folder, f)):
                return os.path.join(folder, f)
        return ""

    def picture(self, kind: str, key: str, view: str = "") -> bytes | None:
        """A picture of it as .webp, from wherever there is one."""
        if kind not in KINDS or not re.fullmatch(r"[\w]{3,80}", key):
            raise ValueError("not here")
        at = self._file(kind, key, {"whole": ("whole", "face"), "back": ("back",)}.get(view, ("face", "front", "whole")))
        if not at and CODE.fullmatch(key):
            x = self.app.sixng()
            at = os.path.join(x.pictures, key + ".webp") if kind == "clothes" and x is not None and self._size() else os.path.join(self.folder, f"{kind}-{key}.webp")
        elif not at:
            at = os.path.join(self.folder, f"{kind}-{key}.webp")
        try:
            with open(at, "rb") as f:
                return f.read()
        except OSError:
            return None

    def _kept(self, kind: str, code: str, who: str) -> str:
        """The file of a 3D model made on Lucia or Jason."""
        return os.path.join(self.folder, f"{kind}-{code}.{'J' if who == 'jason' else 'L'}.glb")

    def model(self, kind: str, key: str, who: str = "") -> bytes | None:
        """The 3D model of it: what a batch made, or what was kept from Lucia or Jason."""
        at = self._file(kind, key, ("model",))
        if not at and kind in KINDS and CODE.fullmatch(key):
            at = next((f for w in ((who,) if who in LEADS else LEADS) if os.path.isfile(f := self._kept(kind, key, w))), "")
        if not at:
            return None
        with open(at, "rb") as f:
            return f.read()

    def keep_model(self, kind: str, code: str, who: str, key: str) -> None:
        """Keeps the person SixNG has just made with it as its 3D model. For the head: the head alone, with its strands. For a tattoo: all of
        them as they are dressed, the clothes' pictures small. key: of on()."""
        x = self.app.sixng()
        if x is None or kind not in (*SLOTS.values(), "tattoos") or who not in LEADS or not CODE.fullmatch(code) or not re.fullmatch(r"[0-9a-f]{20}", key):
            raise ValueError("not here")
        files = []
        for at in (x.path(key), x.path(key, "-hair")):
            if os.path.isfile(at):
                with open(at, "rb") as f:
                    files.append(f.read())
        if not files or not os.path.isfile(x.path(key)):
            raise six.SixError("It isn't there any more. Try it again.")
        if kind == "tattoos":
            data = gltf.join([gltf.shrink(files[0], SKIN.search), *files[1:]], lean=True)
        else:
            data = gltf.join(files, render.is_head, lean=True)
        os.makedirs(self.folder, exist_ok=True)
        at = self._kept(kind, code, who)
        with open(at + ".new", "wb") as f:
            f.write(data)
        os.replace(at + ".new", at)

    def keep(self, kind: str, key: str, data: bytes) -> None:
        """The picture the window took of it in 3D."""
        if kind not in KINDS or not re.fullmatch(r"[\w]{3,80}", key):
            raise ValueError("not here")
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ("WEBP", "PNG") or max(im.size) > 1024:
                raise ValueError("not a picture")
            os.makedirs(self.folder, exist_ok=True)
            im.convert("RGBA").save(os.path.join(self.folder, f"{kind}-{key}.webp"), "WEBP", quality=86)

    def on(self, kind: str, code: str, who: str, aside: bool = False, model: bool = False) -> dict:
        """Lucia or Jason with this hairstyle, beard, make-up or tattoo, through SixNG. -> {"key", "hair", "tone"} for /api/person.glb
        aside: for its picture, one of many: {"have"} when there is one, {"none": why} when there can't be, {"busy"} to ask again later.
        model: its 3D model is wanted too."""
        x = self.app.sixng()
        if x is None or not x.ready():
            raise six.SixError("This needs SixNG. Set it up in JUNKYARD, under Setup: it reads your game once.")
        if kind not in SLOTS.values() and kind != "tattoos" or not CODE.fullmatch(code):
            raise ValueError("not here")
        gone, at = "SixNG doesn't find this one in your version of the game.", os.path.join(self.folder, f"{kind}-{code}")
        if aside and os.path.isfile(at + ".webp") and (not model or os.path.isfile(self._kept(kind, code, who))):
            return {"have": True}
        if aside and os.path.isfile(at + ".no"):
            return {"none": gone}
        if aside and model and shutil.disk_usage(self.app.folder).free < SPARE:
            return {"full": "Less than 3 GB are free on the drive, so no more 3D models are made. Make room, then press it again."}
        try:
            return x.wearing(LEADS[who if who in LEADS else "lucia"], code, aside)
        except six.Interrupted:
            return {"busy": True}
        except six.SixError as e:
            if "no catalog item" in str(e).lower() or "unknown" in str(e).lower():
                if aside:
                    os.makedirs(self.folder, exist_ok=True)
                    open(at + ".no", "wb").close()
                    return {"none": gone}
                raise six.SixError(gone) from e
            raise

    def where(self, names: list[str]) -> dict[str, str]:
        """The place of models in packs.rpf: name -> "packs.rpf@offset", or the file's path in the archive when only vicerpf knows it."""
        names = [n.lower() for n in names if isinstance(n, str) and re.fullmatch(r"[\w]{3,140}", n)][:40]
        out: dict[str, str] = {}
        x = self.app.sixng()
        if x is not None and x.ready():
            at = os.path.join(x.work, "index", "packs.json")
            key = f"{at}|{os.path.getmtime(at) if os.path.isfile(at) else 0}"
            with self.lock:
                if self._spots[0] != key:
                    self._spots = (key, {})
                new = {v for n in names for v in (n, n + "_full") if v not in self._spots[1]}
                if new:
                    found = render.places(x.work, new)
                    self._spots[1].update({n: found.get(n, "") for n in new})
                out = {n: p for n in names if (p := self._spots[1].get(n) or self._spots[1].get(n + "_full"))}
        if len(out) < len(names):
            try:
                have = self.app.game().index()["by_name"] if self.app.status().get("ready") else {}
            except (game.GameError, OSError, ValueError, KeyError):
                have = {}
            for n in names:
                hit = next((have[v] for v in (n, n + "_full", n + "+hi", n + "_full+hi") if v in have), None)
                if n not in out and hit:
                    out[n] = f"{hit[0]}/{n}.zdd"
        return out

    # --- the list out of the game ------------------------------------------------------------------------------------

    def read(self, say) -> dict:
        """Lists the hair, beards, brows, lashes, make-up and tattoos of the player's game, and takes the tattoos' pictures out."""
        x = self.app.sixng()
        if x is None or not x.ready():
            raise six.SixError("This needs SixNG. Set it up in JUNKYARD, under Setup: it reads your game once.")
        rows: dict[str, list] = {k: [] for k in (*SLOTS.values(), "tattoos")}
        os.makedirs(self.folder, exist_ok=True)
        for n in os.listdir(self.folder):  # what an older game or SixNG didn't have may be there now
            if n.endswith(".no"):
                os.remove(os.path.join(self.folder, n))
        for i, kind in enumerate(("barbershop", "tattoo")):
            say(0.05 + i * 0.2, "Reading the barbers' shelves" if i == 0 else "Reading the tattoo parlours' books")
            for t in x.run("shops", "--kind", kind, "--limit", 0, say=lambda s, d, i=i: say(0.05 + i * 0.2 + (d or 0) * 0.18, "SixNG is reading your game")).get("items", []):
                if not isinstance(t, dict) or not CODE.fullmatch(str(t.get("id", ""))):
                    continue
                r = {"h": t["id"], "n": str(t.get("label") or "")[:120], "w": {"female": "L", "male": "J"}.get(t.get("fit"), "LJ")}
                if kind == "tattoo":
                    pics = [p for p in (t.get("texture"), *(t.get("textures") or ())) if isinstance(p, str) and re.fullmatch(r"[0-9a-f]{16}", p)]
                    rows["tattoos"].append({**r, "z": str(t.get("slot") or ""), **({"t": pics[0]} if pics else {})})
                elif t.get("slot") in SLOTS:
                    at = next((g for g in t.get("grooms") or () if isinstance(g, int)), None)
                    rows[SLOTS[t["slot"]]].append({**r, **({"m": str(t["drawable"])[:140]} if t.get("drawable") else {}), **({"p": f"packs.rpf@{at:#x}"} if at else {}), **({"c": str(t["category"])[:40]} if t.get("category") else {})})
        want = {r["t"]: r for r in rows["tattoos"] if "t" in r}
        if want:
            self._tattoos(x, want, say)
        at = os.path.join(self.folder, f"list-{self._size()}.json")
        with open(at + ".new", "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(at + ".new", at)
        self._scan = ("", {})
        return {k: len(v) for k, v in rows.items()}

    def _tattoos(self, x: six.Six, want: dict[str, dict], say) -> None:
        """Finds the store each picture is in, writes that down (its place), and keeps a small copy of the picture."""
        stores = [a["id"] for a in x.run("info").get("archives", []) if isinstance(a, dict) and a.get("container") == "rds5" and isinstance(a.get("id"), str)]
        stores.sort(key=lambda s: not re.search(r"ped|tattoo|deco|cloth|char", s))
        left = dict(want)
        tmp = os.path.join(self.folder, "taking")
        try:
            for i, s in enumerate(stores):
                if not left:
                    break
                say(0.45 + 0.5 * i / len(stores), f"Looking for the tattoos' pictures: {len(want) - len(left)} of {len(want)} found")
                try:
                    here = [h for t in x.run("ttpf", s).get("textures", []) if (h := f"{int(t['hash']):016x}") in left]
                except (six.SixError, KeyError, TypeError, ValueError):
                    continue
                for h in here:
                    left.pop(h)["p"] = s
                for k in range(0, len(here), 40):
                    shutil.rmtree(tmp, ignore_errors=True)
                    try:
                        x.run("ttpf", s, "--hash", ",".join(here[k:k + 40]), "--out", tmp)
                    except six.SixError:
                        continue
                    for n in os.listdir(tmp) if os.path.isdir(tmp) else ():
                        m = re.match(r"([0-9a-f]{16}).*\.png$", n)
                        if m and m.group(1) in want:
                            try:
                                self._small(os.path.join(tmp, n), os.path.join(self.folder, f"tattoos-{want[m.group(1)]['h']}.webp"))
                            except (OSError, ValueError):
                                pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @staticmethod
    def _small(png: str, to: str) -> None:
        """A tattoo as ink on skin: what isn't drawn on is left out, and the empty edge cut away."""
        with Image.open(png) as im:
            im = im.convert("RGBA")
        box = im.getchannel("A").point(lambda v: 255 if v > 12 else 0).getbbox()
        if box:
            im = im.crop(box)
        im.thumbnail((SIDE, SIDE), Image.LANCZOS)
        im.save(to, "WEBP", quality=88)


# --- the batches' start files ----------------------------------------------------------------------------------------------

def bat(what: str) -> str:
    """The file that starts a batch, beside the app; '' when this copy has none (a Mac, or the plain source)."""
    top = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    at = os.path.join(top, f"Render {what}" + (".bat" if system.WINDOWS else ""))
    return at if os.path.isfile(at) and not system.MAC else ""


def start(what: str) -> None:
    """Opens the batch in a window of its own, as a double-click does."""
    at = bat(what) if what in ("characters", "hairstyles") else ""
    if not at:
        raise ValueError(f'Start it in a terminal: the app with the words "render {what}" behind it. The guide says how.')
    if system.WINDOWS:
        os.startfile(at)  # noqa: S606  (our own file, by its full path)
    else:
        subprocess.Popen([at], cwd=os.path.dirname(at), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


