"""The window's local service: it answers only this computer, and only the page it opened."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

import numpy as np
from PIL import Image

from . import __version__, alert, body, build, cover, dialog, fbx, files, fitting, game, garments, gltf, kits, launchers, library, outfits, packs, part, people, poses, project, six, source, system, unitypkg

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
ROOT, UPDATER = os.path.abspath(os.path.join(WEB, "..", "..", "..")), "Update JUNKYARD.bat" if system.WINDOWS else "Update JUNKYARD"  # the unpacked download
PAGE = "https://github.com/Yujisuru/JUNKYARD-----ViceTools"  # the source, the downloads, and where problems go
DISCORD = "https://discord.gg/FtReAqN5Nh"
LINKS = (PAGE, PAGE + "/releases", PAGE + "/issues", PAGE + "/issues/new/choose", DISCORD, "https://github.com/NotHGM/save-garage", "https://savegarage.dev/support", "https://github.com/0x000NULL/vicerpf",
         "https://github.com/FrosttysBots/VicePeds", "https://github.com/xivdev/Penumbra", "https://github.com/TexTools/FFXIV_TexTools_UI",
         "https://github.com/jazzbuzz/astraxo-gta6-save-editor", "https://github.com/Loomirr/VIceStudio", "https://github.com/CmarNYC-Tools/TS4SimRipper", "https://github.com/s4ptacle/Sims4Tools", "https://github.com/ACDevkit/Kerosene", "https://github.com/0x000NULL/vicehook", "https://github.com/holdmysocks/SixNG/releases", "https://github.com/holdmysocks/SixNG", "https://github.com/Boyley1996")
PLAIN = (ValueError, KeyError, OSError, outfits.OutfitError, source.SourceError, unitypkg.UnityPackageError, game.GameError,
         build.BuildError, fitting.FitError, packs.PackError, fbx.FbxError, gltf.GltfError, kits.KitError, part.PartError)
MAX_UPLOAD = 6 << 30
MOST_PICTURES = 500 << 20  # bytes of pictures that fitted pieces keep: a Sims swatch can take 32 MB


class Job:
    """One long task at a time: what it is, how far, and how it ended."""

    def __init__(self, what: str):
        self.what, self.text, self.part, self.done, self.error, self.result, self.stopped = what, "Starting", 0.0, False, "", None, False

    def say(self, fraction, text):
        if self.stopped:
            raise build.BuildError("Stopped. Nothing was installed.")
        self.part, self.text = float(fraction), str(text)[:300]

    def row(self) -> dict:
        return {"what": self.what, "text": self.text, "part": round(self.part, 3), "done": self.done, "error": self.error, "result": self.result}


class App:
    def __init__(self, folder: str | None = None):
        self.folder = folder or project.data_folder()
        self.project = project.Project(self.folder)
        self._place_of_old_install()
        self.token = secrets.token_urlsafe(24)
        self.opened: OrderedDict[str, outfits.OpenOutfit] = OrderedDict()
        self.lock = threading.RLock()
        self.job: Job | None = None
        self.running: game.Game | None = None
        self.game_status: dict | None = None
        self.bodies: dict[str, body.Body] = {}
        self.body_notes: dict[str, str] = {}
        self.fits: OrderedDict = OrderedDict()
        self.covered: OrderedDict = OrderedDict()
        self.shelf: garments.Shelf | None = None  # takes the pictures of the game's own clothes
        self.cast: people.Cast | None = None  # and of its characters
        self.six: six.Six | None = None  # SixNG, for how they really look
        self.library = library.Library(self)  # hair, tattoos, make-up and people, with their pictures and places
        self.reading: Job | None = None  # its list, while it is made
        self.made: dict[str, bytes] = {}  # the garments it made last
        self.asked = 0  # questions from the page so far: it is open while this grows
        self.bye: str | bool = False  # the page that said it is closing
        self.news = {"n": 0, "ids": [], "names": []}  # what ViceTools sent last
        self.waiting: dict[str, dict] = {}  # packs that are open to choose from
        self.made_packs: dict[str, tuple[str, str]] = {}  # number -> (file, name) of the packs that were written last
        self.quit = threading.Event()

    # --- the game ----------------------------------------------------------------------------------------------------

    def game(self) -> game.Game:
        s = self.project.settings
        if not s["game"] or not s["vicerpf"]:
            raise game.GameError("Connect your game first: open Setup and choose your GTA VI folder and vicerpf.")
        return self._game(*self.place()[:2])

    def _game(self, mods: str | None, layer: str) -> game.Game:
        s = self.project.settings
        return game.Game(s["game"], s["vicerpf"], os.path.join(self.folder, "game"), mods, layer)

    def _place_of_old_install(self) -> None:
        """Until 0.11.0 the folder wasn't written down, and VIctory's was taken when nothing was chosen."""
        inst = self.project.installed
        if inst and "mods" not in inst:
            inst["mods"] = self.project.settings["mods"] or game.Game("", "", "", None, self.project.old_layer).mods_folder()

    def playing(self) -> bool:
        """Whether the game is open. The launcher that runs it is remembered: its mods folder is the one to install into."""
        p = launchers.running()
        if p:
            old = self.project.settings["ran_with"].partition("|")
            if old[2] != p or time.time() - float(old[0] or 0) > 60:
                self.project.settings["ran_with"] = f"{time.time():.0f}|{p}"
                self.project.save_settings()
        return bool(p)

    def spots(self, fresh: bool = False) -> list:
        self.playing()
        return launchers.spots(ran_with=self.project.settings["ran_with"], fresh=fresh, game=self.project.settings["game"])

    def goes(self) -> list:
        """The mods folders that the launcher goes through which was open with the game last."""
        program = self.project.settings["ran_with"].partition("|")[2]
        return launchers.chain(program, game=self.project.settings["game"]) if program else []

    def place(self, rows: list | None = None) -> tuple[str | None, str, str]:
        """(mods folder, vicerpf's word for the launcher, its name): what the player set, else the launcher that is really used."""
        s = self.project.settings
        layer = s["layer"] if s["layer"] in game.LAYERS else ""
        if s["mods"]:
            return s["mods"], layer or launchers.layer_of(s["mods"]), ""
        rows = self.spots() if rows is None else rows
        b = launchers.best(rows, layer)
        if layer and not b:  # nothing is known of it yet: vicerpf's own rule, else a folder that is there
            m, b = game.Game("", "", "", None, layer).mods_folder(), next((r for r in rows if r.layer == layer), None)
            if m and (not b or os.path.isdir(m)):
                return m, layer, ""
        was = (self.project.installed or {}).get("mods")
        if launchers.stays(was, b, self.goes()):
            return was, b.layer, b.name
        return (b.mods, b.layer, b.name) if b else (None, layer, "")

    def seen(self, rows: list | None = None) -> dict | None:
        """Whether the game has read what was installed last."""
        inst = self.project.installed
        if not inst:
            return None
        rows = self.spots() if rows is None else rows
        mods = inst.get("mods")
        got = launchers.seen(mods, inst.get("when", 0), rows)
        return {**got, "in": mods, "helper": self.help_late(mods), "wear": alert.found(mods, inst.get("when", 0)) if got["state"] == "read" else {}}

    def tell(self) -> str:
        """JUNKYARD in the game: put it where the swaps are, or take it out, as the player chose. -> "on", "off", "hook" (it needs
        ViceHook there), "app" (this copy of the app has none), "wait" (nothing is installed, or not what is set up now)."""
        p, inst = self.project, self.project.installed
        mods = inst.get("mods") if inst else self.place()[0]
        self.help_late(mods if inst else None)
        if p.settings["alert"] != "on":
            alert.take(mods)
            return "off"
        no = alert.possible(mods)
        if no or not inst:
            return no or "wait"
        try:
            alert.rename(mods)
        except OSError as e:  # the game is open: next time
            self.log(f"VRC2GTAVI.asi in {mods} could not become JUNKYARD.asi: {e}")
        if inst.get("signature") != p.signature():
            return "on" if alert.there(mods) else "wait"
        try:
            return "on" if alert.put(mods, p.showing(), {o["id"]: o["name"] for o in p.outfits}) else "wait"
        except OSError as e:
            self.log(f"JUNKYARD.asi could not be put into {mods}: {e}")
            return "wait"

    def help_late(self, mods: str | None) -> bool:
        """larp-more-better starts its mods too late for vicerpf's loader: our helper goes in beside the installed swaps."""
        try:
            return files.put(mods)
        except OSError as e:  # the game has the old one open: next time
            self.log(f"{files.HELPER} could not be put into {mods}: {e}")
            return files.there(mods)

    def status(self, fresh: bool = False) -> dict:
        if fresh or self.game_status is None:
            s = self.project.settings
            try:
                st = self.game().status() if s["game"] and s["vicerpf"] else {"folder": bool(s["game"]), "vicerpf": False, "names": False, "loader": False,
                                                                              "mods": self.place()[0], "version": "", "problem": ""}
            except PLAIN as e:
                st = {"folder": False, "vicerpf": False, "names": False, "loader": False, "mods": None, "version": "", "problem": str(e)}
            st["ready"] = bool(st["folder"] and st["vicerpf"] and st["names"])
            rows = self.spots(fresh)
            st["spots"], st["launcher"] = [{**r.row(), "used": bool(st["mods"]) and launchers.same(r.mods, st["mods"])} for r in rows[:9]], self.place(rows)[2]
            st["alert"] = self.tell()
            st["menu"] = alert.menu((self.project.installed or {}).get("mods") or st["mods"])
            x = self.sixng()
            st["six"], st["six_ready"] = x is not None, bool(x and x.ready())
            if st["ready"]:
                try:
                    st["installed"] = self.game().installed()
                    free, need = self.game().room()
                    st["free"], st["need"] = free, need
                except PLAIN:
                    pass
            if fresh or not st["ready"]:
                self.shelf = self.cast = None
                self.bodies.clear()
                self.fits.clear()
            self.game_status = st
        return self.game_status

    def body(self, who: str) -> body.Body:
        """The lead: from the player's game when it is connected, else the drawn stand-in."""
        with self.lock:
            if who not in self.bodies:
                b = None
                if self.status()["ready"]:
                    try:
                        b = self.game().body(who)
                    except PLAIN as e:
                        self.body_notes[who] = f"{who.title()}'s own body couldn't be read from the game ({e}), so the fit uses a stand-in."
                self.bodies[who] = b or body.stand_in(who)
            return self.bodies[who]

    # --- outfits -----------------------------------------------------------------------------------------------------

    def open(self, oid: str) -> outfits.OpenOutfit:
        path = self.project.outfit(oid)["path"]
        key = os.path.normcase(path)  # one copy, however many mods are made from the file
        with self.lock:
            if key not in self.opened:
                self.opened[key] = outfits.OpenOutfit(path)
                while len(self.opened) > 4:
                    self.opened.popitem(last=False)
            self.opened.move_to_end(key)
            return self.opened[key]

    @property
    def pictures(self) -> str:
        return os.path.join(self.folder, "pictures")

    @property
    def own_pictures(self) -> str:
        return os.path.join(self.folder, "garment pictures")

    def garment_pictures(self, want) -> dict:
        """Take pictures of these garments from the player's game, or say that they are taken already."""
        rows = []
        for w in want[:12] if isinstance(want, list) else []:
            items = [i for i in w.get("items", []) if isinstance(i, str) and re.fullmatch(r"[0-9a-fA-F]{8}", i)][:40]
            m = w.get("m") or ""
            rows.append({"g": str(w.get("g"))[:200], "items": items, "m": m if isinstance(m, str) and re.fullmatch(r"[a-z0-9_]{3,120}", m) else ""})
        if self.job is not None and not self.job.done:
            return {"busy": True}
        return self.pictured().shelf.take(rows)

    def pictured(self) -> people.Cast:
        """What shows the player's own game: its clothes and its characters."""
        if not self.status()["ready"]:
            raise game.GameError("Connect your game first: open Setup.")
        with self.lock:
            if self.cast is None:
                g = self.game()
                self.shelf = garments.Shelf(g, os.path.join(self.folder, "game", "garments"))
                self.cast = people.Cast(g, self.shelf)
            return self.cast

    def sixng(self) -> six.Six | None:
        s = self.project.settings
        if not s["six"] or not s["game"] or not os.path.isfile(s["six"]):
            self.six = None
        elif self.six is None or (self.six.exe, self.six.game) != (s["six"], s["game"]):
            self.six = six.Six(s["game"], s["six"], os.path.join(self.folder, "sixng"))
        return self.six

    def read_library(self) -> None:
        """Lists the hair, make-up and tattoos of the player's game, aside of everything else."""
        if self.reading is not None and not self.reading.done:
            return
        job = self.reading = Job("library")

        def work():
            try:
                job.result = self.library.read(job.say)
            except (*PLAIN, six.SixError) as e:
                job.error = _words(e)
            except Exception as e:  # noqa: BLE001
                self.log(traceback.format_exc())
                job.error = f"Something went wrong in the app itself: {e}"
            job.done = True
        threading.Thread(target=work, daemon=True).start()

    def real_garment(self, code: str, aside: bool = False) -> dict:
        """Have SixNG make the garment of an item code, for the window to photograph. The picture comes back through keep_picture.
        aside: nobody is looking at it, so it waits while the game is open."""
        x = self.sixng()
        if x is None or not x.ready():
            return {"none": "SixNG isn't set up"}
        if self.job is not None and not self.job.done:
            return {"busy": True}
        if aside and self.playing():
            return {"busy": True, "playing": True}
        try:
            self.made[code] = x.garment(code)
            while len(self.made) > 4:
                del self.made[next(iter(self.made))]
        except six.Interrupted:
            return {"busy": True}
        except six.NoPicture as e:
            x.keep(code, None)
            return {"none": str(e)}
        return {"made": True}

    def keep_picture(self, code: str, data: str) -> dict:
        x = self.sixng()
        kind, _, b64 = data.partition(";base64,")
        if x is None or kind not in ("data:image/webp", "data:image/png", ""):
            raise ValueError("not a picture")
        if not b64:  # nothing to see in it
            x.keep(code, None)
            return {"ok": True}
        raw = base64.b64decode(b64, validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if max(im.size) > 1024:
                raise ValueError("that picture is too large")
            if im.format != "WEBP":  # a browser that can't write them
                b = io.BytesIO()
                im.save(b, "WEBP", quality=88)
                raw = b.getvalue()
        x.keep(code, raw)
        return {"ok": True}

    def real_person(self, d: dict) -> dict:
        """The character as they really look, once the plain one is on the stage. -> {"none": True} without SixNG."""
        p = self.library.someone(str(d.get("id")))
        if p is None:
            raise ValueError("that character isn't in the list")
        s = self.sixng()
        if s is None or not s.ready():
            return {"none": True}
        if self.job is not None and not self.job.done:
            return {"busy": True}
        worn = [c for c in d.get("codes", []) if isinstance(c, str) and re.fullmatch(r"[0-9a-f]{8}", c)][:60]
        files = {c: f for c, f in (d.get("files") or {}).items() if isinstance(f, str) and len(f) < 200} if isinstance(d.get("files"), dict) else {}
        lead = p["i"].startswith("look/")  # a ready-made outfit: the lead's own head, hair and skin
        return s.person(f"player_story000_0{'1' if p['w'] == 'J' else '0'}" if lead else p["m"], worn, files)

    def person(self, d: dict) -> dict:
        """One of the game's characters in one of their outfits, or a ready-made look on its lead."""
        p = self.library.someone(str(d.get("id")))
        if p is None:
            raise ValueError("that character isn't in the list")
        if self.job is not None and not self.job.done:
            return {"busy": True}
        return self.pictured().look(p, d["outfit"] if isinstance(d.get("outfit"), int) else 0)

    @staticmethod
    def colour_of(o: outfits.OpenOutfit, m: dict, mesh: str) -> str | None:
        """Unity outfits change colour as a whole (a prefab each), Sims' and V's pieces one by one."""
        return (m["colours"].get(mesh) if o.closet is not None else m["variant"]) or None

    def _under(self, s: dict, worn: list[dict] | None) -> list[dict]:
        """The pieces that are worn under this one: those of its lead that go nearer to the skin. worn: what is worn, else what the game will show."""
        mine = fitting.OVER.get(s.get("fit"))
        if not mine:
            return []
        rows = self.project.showing() if worn is None else worn
        rows = [u for u in rows if u["who"] == s["who"] and fitting.OVER.get(u.get("fit"), 99) < mine and not u.get("wearers")]
        return sorted(rows, key=lambda u: json.dumps([u["outfit"], u.get("model") or "", u["mesh"]]))

    def _fit_key(self, s: dict, worn: list[dict] | None) -> str:
        m = {**self.project.mod(s["outfit"]), **self.project.chosen(s["outfit"])}
        o = self.open(s["outfit"])
        colour = self.colour_of(o, m, s["mesh"])
        piece = o.edited(s["mesh"], s.get("model") or "", colour, m["shapes"], m["materials"], self.pictures)
        return json.dumps([o.path, s.get("model") or "", s["mesh"], colour, s["who"], s.get("fit"), project.clean_adjust(s.get("adjust")),
                           {k: v for k, v in m["shapes"].items() if k in piece.shapes}, {k: v for k, v in m["materials"].items() if k in piece.materials},
                           [self._fit_key(u, worn) for u in self._under(s, worn)]], sort_keys=True)

    def covers(self, s: dict, worn: list[dict] | None = None) -> dict:
        """The regions of the skin that a piece covers on its lead: what the game can leave out while it is worn."""
        b, adj = self.body(s["who"]), fitting.Adjust.of(s.get("adjust"))
        if b.region is None or not adj.hide_skin:
            return {}
        if adj.skin:  # chosen by hand, in ViceTools
            return cover.by_hand(adj.skin)
        key = self._fit_key(s, worn)
        with self.lock:
            if key in self.covered:
                return self.covered[key]
        got = cover.hidden(b, cover.covered(b, self.prepared(s, worn)))
        with self.lock:
            self.covered[key] = got
            while len(self.covered) > 200:
                self.covered.popitem(last=False)
        return got

    def prepared(self, s: dict, worn: list[dict] | None = None) -> fitting.Prepared:
        """A piece with its mod's choices, fitted on its lead and over what is worn under it (kept, so looking and building do the work once)."""
        m = {**self.project.mod(s["outfit"]), **self.project.chosen(s["outfit"])}
        o = self.open(s["outfit"])
        colour = self.colour_of(o, m, s["mesh"])
        piece = o.edited(s["mesh"], s.get("model") or "", colour, m["shapes"], m["materials"], self.pictures)
        key = self._fit_key(s, worn)
        with self.lock:
            if key in self.fits:
                self.fits.move_to_end(key)
                return self.fits[key]
        under = []
        for u in self._under(s, worn):
            try:
                under.append(self.prepared(u, worn))
            except PLAIN:  # that piece tells of its own trouble
                pass
        p = fitting.prepare(piece, self.body(s["who"]), s.get("fit") or None, fitting.Adjust.of(s.get("adjust")), [piece, *o.mates(s["mesh"], s.get("model") or "")], under,
                            self._cut_on(piece, s["who"]))
        with self.lock:
            self.fits[key] = p
            while len(self.fits) > 60 or len(self.fits) > 8 and self._weight() > MOST_PICTURES:
                self.fits.popitem(last=False)
        return p

    def _cut_on(self, piece, who: str) -> body.Body | None:
        """The other lead's own body, for a piece that ViceTools made on it."""
        home = fitting.made_on(piece)
        if home:
            return self.body(home[0]) if home[1] and home[0] != who else None
        here = self.body(who)
        if fitting.on_game_bones(piece, here) and not fitting.lies_on(piece, here):  # hung on the game's bones by hand: on the other one's?
            other = self.body("jason" if who == "lucia" else "lucia")
            return other if fitting.lies_on(piece, other) else None
        return None

    def _weight(self) -> int:
        return sum({id(t): t.nbytes for f in self.fits.values() for t in f.textures}.values())

    def outfit_info(self, oid: str) -> dict:
        """A mod's models, colours and pieces, with what can be changed on each."""
        o, m = self.open(oid), self.project.mod(oid)
        models = o.models()
        model = m["model"] if any(x["id"] == m["model"] for x in models) else models[0]["id"]
        variants = o.variants(model)
        variant = m["variant"] if any(v["id"] == m["variant"] for v in variants) else (variants[0]["id"] if variants else "")
        if (m["model"], m["variant"]) != (model, variant):
            self.project.set_mod(oid, {"settings": {"model": model, "variant": variant}})
        pieces = o.pieces(model, variant or None)
        for p in pieces:
            if p.get("variants"):
                mine = m["colours"].get(p["mesh"])
                p["variant"] = mine if any(v["id"] == mine for v in p["variants"]) else p["variants"][0]["id"]
            try:
                p.update(o.details(p["mesh"], model, p.get("variant") or variant or None))
            except PLAIN as e:
                p.update(shapes=[], materials=[], problem=_words(e))
        return {"id": oid, "models": models, "model": model, "variants": variants, "variant": variant, "pieces": pieces, "closet": o.kind if o.closet is not None else "",
                "left_out": o.closet.note() if o.closet is not None else ""}

    def set_mod(self, d: dict) -> None:
        before = self.project.mod(d["id"])["model"]
        self.project.set_mod(d["id"], d)
        now = self.project.mod(d["id"])["model"]
        if now != before:  # another avatar's model: the swaps go on with its piece of the same name
            names = {p["mesh"] for p in self.open(d["id"]).pieces(now)}
            for s in self.project.swaps:
                if s["outfit"] == d["id"] and s["mesh"] in names:
                    s["model"] = now
            self.project.save()

    def fit_glb(self, s: dict, pose: str = "", worn: list[dict] | None = None) -> bytes:
        o, p = self.open(s["outfit"]), self.prepared(s, worn)
        w = gltf.Writer()
        pos = poses.of_piece(p, self.body(s["who"]), pose)
        nrm = _normals(pos, p.faces)
        for t in np.unique(p.face_tex):
            for two in (False, True):
                m = (p.face_tex == t) & (p.two_sided == two)
                if not m.any():
                    continue
                used, inv = np.unique(p.faces[m], return_inverse=True)
                look = p.looks[t] if t < len(p.looks) else None
                pic = o.picture(p.texture_names[t], p.textures[t])
                bump = o.picture(f"{p.texture_names[t]} (bumps)", look.normal) if look and look.normal is not None else None
                see = bool(look and look.see_through)
                w.add_mesh(p.name, pos[used], inv.reshape(-1, 3), [p.uvs[used]], normals=nrm[used], png=pic, double_sided=bool(two),
                           alpha="BLEND" if see else "OPAQUE" if pic[:2] == b"\xff\xd8" else "MASK", normal_png=bump, bumps=look.normal_scale if bump else 1.0)
        return w.bytes()

    def weights_glb(self, s: dict) -> bytes:
        """A piece as it fits now, on the lead's body and the game's own bones: to change its weights by hand in Blender. The body is there to
        look at and to copy weights from; it is left out when the file comes back."""
        from vicetools import exchange
        name = outfits.tidy(s["mesh"])
        return exchange.glb(exchange._pieces_of(self.prepared(s), name), self.body(s["who"]), {}, lead=True, one=name)

    def body_glb(self, who: str, pose: str = "", worn: list[dict] | None = None) -> bytes:
        """worn: leave out the skin that these pieces cover, as the game will."""
        b = self.body(who)
        off = cover.gone(b, [self.covers(s, worn) for s in worn or []])
        w = gltf.Writer()
        pos = poses.of_body(b, pose)
        w.add_mesh("body", pos, b.faces[~off], normals=_normals(pos, b.faces), color=(0.62, 0.60, 0.64, 1), extras={"real": b.real})
        return w.bytes()

    def new_folder(self) -> str:
        return os.path.join(self.folder, "imports", secrets.token_hex(6))

    def do_import(self, d: dict, straight: bool = False) -> dict:
        """straight: a pack goes into the mods without asking first (it comes from the player's own ViceTools)."""
        paths: list[str] = []
        if d.get("batch"):
            root = self._batch(d["batch"])
            paths = [os.path.join(r, f) for r, _, fs in os.walk(root) for f in fs]
        elif d.get("path"):
            p = str(d["path"]).strip().strip('"')
            if not os.path.exists(p):
                raise outfits.OutfitError(f"There is nothing at {p}.")
            paths = [p] if os.path.isfile(p) else [os.path.join(r, f) for r, _, fs in os.walk(p) for f in fs][:20000]
        out, bad = [], []
        theirs = [p for p in paths if p.lower().endswith(packs.ENDINGS)]
        for p in [p for p in paths if p.lower().endswith(".zip") and not theirs]:  # some sites only take a .zip
            theirs += packs.zipped(p, self.new_folder)
        if theirs and not straight:
            return {"packs": [self.look_at(p, d.get("batch") or "") for p in theirs[:12]], "outfits": [], "skipped": []}
        for p in theirs:
            got = self._added(packs.add(self.project, p, self.pictures, self.new_folder))
            out += got["outfits"]
            bad += got["skipped"]
        if out:
            return {"outfits": out, "skipped": bad, "pack": True}
        named: dict[str, str] = {}  # sets of Sims packages: a folder each -> what it is called
        for p in list(paths):
            if p.lower().endswith(outfits.PACKED):
                to = os.path.join(self.folder, "imports", secrets.token_hex(6))
                got = outfits.unpack(p, to)
                if not got:
                    raise outfits.OutfitError(f"{os.path.basename(p)} has no .unitypackage, .fbx, .glb, .package or .archive in it.")
                name = outfits.plain_name(os.path.splitext(os.path.basename(p))[0])
                named[to] = name
                many = sum(g.lower().endswith(outfits.SET_EXT) for g in got) > 1
                if not many and got[0].lower().endswith(".archive"):  # what the download is called says more than the file in it
                    named[got[0]] = name
                paths += [to] if many else got
        loose = [p for p in paths if p.lower().endswith(outfits.SET_EXT) and os.path.isfile(p) and p not in named]
        if 1 < len(loose) <= outfits.SET and len({os.path.splitext(p)[1].lower() for p in loose}) == 1 and (d.get("batch") or os.path.isdir(str(d.get("path") or ""))):  # chosen together: one set
            top = root if d.get("batch") else str(d["path"])
            named[top] = f"{os.path.splitext(os.path.basename(loose[0]))[0]} and {len(loose) - 1} more" if d.get("batch") else os.path.basename(os.path.normpath(top))
            paths = [p for p in paths if p not in loose] + [top]
        main = [p for p in paths if p in named and os.path.isdir(p)] + outfits.main_files([p for p in paths if not os.path.isdir(p) and not p.lower().endswith(outfits.PACKED)])
        if not main:
            kinds = sorted({os.path.splitext(p)[1].lower() for p in paths if os.path.splitext(p)[1]})
            raise outfits.OutfitError("No outfit found there. Import a VRChat .unitypackage, .fbx or .glb, a Sims 4 .package, a Cyberpunk 2077 .archive, or the .zip, .7z or .rar they came in" + (f" (this was {', '.join(kinds[:4])})." if kinds else "."))
        if len(main) > 12:
            bad.append(f"only 12 of the {len(main)} outfits there were imported: import the others a few at a time")
        for p in main[:12]:
            try:
                op = outfits.OpenOutfit(p)
                if not op.pieces(op.models()[0]["id"]):
                    raise outfits.OutfitError("it has no meshes")
            except PLAIN as e:
                bad.append(f"{os.path.basename(p)}: {_words(e)}")
                continue
            except Exception as e:  # noqa: BLE001  (a damaged file can fail anywhere in the reader)
                self.log(f"{p}\n{traceback.format_exc()}")
                bad.append(f"{os.path.basename(p)} couldn't be read. It may be damaged or of a kind not known here ({type(e).__name__}).")
                continue
            o = self.project.add_outfit(p, **({"name": named[p]} if p in named else {}), **({"game": "cyber"} if op.kind == "cyber" else {}))
            with self.lock:
                self.opened[os.path.normcase(o["path"])] = op
            out.append(o)
        if not out:
            raise outfits.OutfitError("; ".join(bad))
        return {"outfits": out, "skipped": bad}

    # --- packs -------------------------------------------------------------------------------------------------------

    def look_at(self, path: str, batch: str = "") -> dict:
        """A pack that waits for the player to say what to add of it."""
        got = packs.look(self.project, path)
        t = secrets.token_hex(6)
        with self.lock:
            self.waiting[t] = {"path": path, "batch": batch, "paths": {}}
        return {"t": t, **got}

    def _waits(self, t) -> dict:
        w = self.waiting.get(str(t))
        if w is None or not os.path.isfile(w["path"]):
            raise packs.PackError("That pack isn't open any more. Open its file again.")
        return w

    def pack_own(self, d: dict) -> dict:
        """The player's own copy of an outfit that a pack is for. It counts when it is the same file, or has the same pieces."""
        w, i = self._waits(d["t"]), int(d["i"])
        need, src, also = packs.meshes(w["path"], i)
        if d.get("batch"):
            root = self._batch(d["batch"])
            paths = [os.path.join(r, f) for r, _, fs in os.walk(root) for f in fs]
        else:
            root = str(d.get("path") or "").strip().strip('"')
            paths = [root] if os.path.isfile(root) else [os.path.join(r, f) for r, _, fs in os.walk(root) for f in fs][:20000]
        folders = [root] if os.path.isdir(root) else []
        for p in [p for p in paths if p.lower().endswith(outfits.PACKED)]:
            to = self.new_folder()
            paths += outfits.unpack(p, to)
            folders.append(to)
        have = outfits.main_files(paths)
        sets = [f for f in folders if outfits.set_files(f)]
        same = next((p for p in sets + have if packs.same_file(self.project, {"path": p, "sha256": ""}, str(src.get("sha256", "")), src.get("size"))), None)
        for p in [] if same else (sets + have)[:12]:
            try:
                o = outfits.OpenOutfit(p)
                if need and any(need <= {x["mesh"] for x in o.pieces(m["id"])} for m in o.models()):
                    same = p
                    break
            except PLAIN:
                continue
            except Exception:  # noqa: BLE001  (a damaged file can fail anywhere in the reader)
                self.log(f"{p}\n{traceback.format_exc()}")
        if same is None:
            raise packs.PackError(f"That isn't the outfit this mod was made for. It needs \"{str(src.get('file', 'unknown'))[:120]}\"." if have or sets else "There is no outfit in that file.")
        w["paths"].update({j: same for j in also})
        return {"t": d["t"], **packs.look(self.project, w["path"], w["paths"])}

    def pack_add(self, d: dict) -> dict:
        w = self._waits(d["t"])
        with self.lock:
            got = self._added(packs.add(self.project, w["path"], self.pictures, self.new_folder, d.get("mods") if isinstance(d.get("mods"), list) else None, w["paths"], "new" if d.get("into") == "new" else ""))
        self.pack_drop(d["t"])
        return got

    def _added(self, got: dict) -> dict:
        for p in got.pop("was"):
            self._drop(p)
        if got["left_out"]:
            got["skipped"].append(f"{got['left_out']} of its swaps couldn't be read and were left out")
        return got

    def pack_drop(self, t) -> None:
        """Closed: a pack that was dropped on the window was copied for this, and isn't needed any more."""
        w = self.waiting.pop(str(t), None)
        if w and w["batch"] and not any(x["batch"] == w["batch"] for x in list(self.waiting.values())):
            self._drop(w["path"])

    def pack_make(self, d: dict) -> dict:
        """Write a pack of mods of the collection in use; it is fetched under its number afterwards."""
        folder = os.path.join(self.folder, "packs")
        t = secrets.token_hex(6)
        at = os.path.join(folder, t + packs.ENDING)
        rows = [{"id": str(m["id"]), "files": m.get("files") is True} for m in d["mods"] if isinstance(m, dict)]
        about = {k: d.get(k) for k in ("name", "author", "note", "version", "cover")}
        with self.lock:  # one after the other, also when the button is pressed twice
            os.makedirs(folder, exist_ok=True)
            keep = {os.path.basename(a) for a, _n in list(self.made_packs.values())[-1:]}  # the one before may still be on its way to the downloads
            for n in os.listdir(folder):
                if n not in keep:
                    with contextlib.suppress(OSError):
                        os.remove(os.path.join(folder, n))
            got = packs.write(self.project, rows, self.pictures, at, about, d["shots"] if isinstance(d.get("shots"), dict) else None)
            home = self.project.collection if d.get("of") != "mod" else self.project.outfit(rows[0]["id"])
            home["pack"] = {**{k: str(about[k] or "")[:2000] for k in about}, "mods": rows}  # filled in the next time
            self.project.save()
            self.made_packs[t] = at, got["name"]
        return {"t": t, "size": os.path.getsize(at), **got}

    def _drop(self, path: str | None) -> None:
        """A copy that this app made and nothing uses any more."""
        if not path:
            return
        with self.lock:
            self.opened.pop(os.path.normcase(path), None)
        ours = os.path.realpath(os.path.join(self.folder, "imports"))
        try:
            top = os.path.relpath(os.path.realpath(path), ours).split(os.sep)[0]
        except ValueError:  # on another drive: the player's own file
            return
        if re.fullmatch(r"[0-9a-f]{12}", top) and not any(os.path.realpath(o["path"]).startswith(os.path.join(ours, top) + os.sep) for o in self.project.outfits):
            shutil.rmtree(os.path.join(ours, top), ignore_errors=True)

    # --- ViceTools ---------------------------------------------------------------------------------------------------

    def inbox(self) -> list[dict]:
        """Take in the mods that ViceTools has sent."""
        folder, got = os.path.join(self.folder, "inbox"), []
        for n in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if not n.endswith(packs.ENDINGS):
                continue
            at = os.path.join(folder, n)
            try:
                with self.lock:
                    got += self.do_import({"path": at}, straight=True)["outfits"]
                os.remove(at)
            except PLAIN as e:
                self.log(f"{n} from ViceTools: {e}")
                os.replace(at, at + ".unreadable")
                if os.path.isfile(at + ".unreadable") and not got:
                    raise
        if got:
            self.news = {"n": self.news["n"] + 1, "ids": [o["id"] for o in got], "names": [o["name"] for o in got]}
        return got

    def to_vicetools(self, d: dict) -> dict:
        """Open ViceTools: by itself, with a piece of a mod as it fits now, or with a garment of the game."""
        from vicetools import link, store
        what, ask = d.get("what"), {}
        if what == "piece":
            s = {"outfit": str(d["outfit"]), "model": str(d.get("model") or ""), "mesh": str(d["mesh"]), "who": d["who"] if d.get("who") in project.WHO else "lucia", "fit": d.get("fit") or None,
                 "adjust": d.get("adjust") or {}}
            o = self.project.outfit(s["outfit"])
            if o.get("vt") and store.there(self.folder, o["vt"]):
                ask = {"project": o["vt"]}
            else:
                on = next((x for x in self.project.swaps if x["outfit"] == s["outfit"] and x["mesh"] == s["mesh"] and x["who"] == s["who"]), None)
                f, m = self.open(s["outfit"]), {**self.project.mod(s["outfit"]), **self.project.chosen(s["outfit"])}
                painted = f.layers(s["mesh"], self.colour_of(f, m, s["mesh"]), m["materials"]) if f.kind == "cyber" else {}
                ask = {"project": store.from_piece(self.folder, self.prepared(s), self.body(s["who"]), f"{o['name']}: {d.get('name') or outfits.tidy(s['mesh'])}", s, on, painted)}
        elif what == "garment":
            ask = {"item": {k: d.get(k) for k in ("g", "code", "who")}}
        return link.open_vicetools(self.folder, ask)

    def _batch(self, b: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{12}", b):
            raise ValueError("not an upload")
        return os.path.join(self.folder, "imports", b)

    # --- long tasks --------------------------------------------------------------------------------------------------

    def start(self, what: str, then_install: bool = True) -> dict:
        with self.lock:
            if self.job is not None and not self.job.done:
                raise ValueError("Something is already running: wait for it to finish.")
            job = self.job = Job(what)
        work = {"install": self._install, "fix": self._install, "build": self._build, "uninstall": self._uninstall, "names": self._names, "loader": self._loader, "six": self._six}[what]

        def run():
            try:
                job.result = work(job)
                job.part, job.text = 1.0, "Done"
            except PLAIN as e:
                job.error = "Stopped. Nothing was installed." if job.stopped else _words(e)
            except Exception as e:  # noqa: BLE001  (shown to the player, and kept in the log)
                self.log(traceback.format_exc())
                job.error = f"Something went wrong in JUNKYARD itself: {e}. The details are in log.txt in its data folder."
            finally:
                self.running = None
                self.game_status = None
                job.done = True

        threading.Thread(target=run, daemon=True).start()
        return job.row()

    def stop(self) -> None:
        if self.job and not self.job.done:
            self.job.stopped = True
            if self.running is not None:
                self.running.stop()

    def _jobs(self) -> list[build.Job]:
        out = []
        for s in self.project.showing():
            out.append(build.Job(f"{s.get('piece') or s['mesh']} in place of {s.get('gta') or 'a garment'}", s["who"], s["items"], self.prepared(s), [tuple(w) for w in s.get("wearers") or []], self.covers(s)))
        return out

    def _build(self, job: Job) -> dict:
        g = self.running = self.game()
        job.say(0.01, "Fitting your pieces")
        jobs = self._jobs()
        rep = build.build(g, jobs, os.path.join(self.folder, "build", game.MOD_NAME), lambda f, t: job.say(f * (1 if job.what == "build" else 0.5), t), bodies=self.bodies)
        return {"swaps": rep.swaps, "warnings": rep.warnings + [n for n in self.body_notes.values()], "folder": rep.folder}

    def _install(self, job: Job) -> dict:
        if job.what == "fix":  # into the folder that the game really uses
            self.project.settings.update(mods="", layer="auto")
            self.project.save_settings()
        g = self.running = self.game()
        m = g.mods_folder()
        if m and job.what == "fix" and not os.path.isfile(os.path.join(m, game.LOADER)):
            job.say(0.01, "Getting vicerpf's mod loader")
            g.get_loader(lambda s: job.say(0.02, s))
        free, need = g.room()
        if free < need:
            raise game.GameError(f"Your mods drive has {free / 1e9:.1f} GB free and the rebuilt game archive needs about {need / 1e9:.1f} GB. Free some space first.")
        if not m:
            raise game.GameError("The app doesn't know yet which launcher you play GTA VI with. Choose it in Setup, under \"What runs your game\".")
        if not os.path.isfile(os.path.join(m, game.LOADER)):
            raise game.GameError("The mod loader isn't in your mods folder yet, and the game would stop without it. Press \"Get the mod loader\" in Setup.")
        sig = self.project.signature()
        out = self._build(job)
        job.say(0.52, "Installing: rebuilding the game's archive (a few minutes)")
        g = self.running = self.game()
        t0 = time.time()

        def said(line):
            # vicerpf gives no percentage here: move slowly towards the end while it works
            job.say(0.52 + 0.45 * (1 - 1 / (1 + (time.time() - t0) / 90)), "Installing: " + line[:200])

        g.install(out["folder"], said)
        was = (self.project.installed or {}).get("mods")
        if was and not launchers.same(was, m):
            alert.take(was)
            files.take(was)
        self.project.installed = {"when": int(time.time()), "signature": sig, "collection": self.project.collection["name"], "swaps": [s["label"] for s in out["swaps"]], "look": self.project.look(), "mods": m, "fitting": fitting.VERSION}
        self.project.save()
        out["warnings"] += self._tidy(m, job)
        out["alert"], out["menu"] = self.tell(), alert.menu(m)
        return {**out, "into": m, "launcher": self.place()[2]}

    def _tidy(self, keep: str, job: Job) -> list[str]:
        """Take our own mod out of the mods folders no game has ever run with: until 0.11.0 it went into VIctory's, whoever used what."""
        same = launchers._key
        said, folders = [], {same(s.mods): s.mods for s in self.spots()}
        # two copies in one launcher's folders: only the first is used, and old larps start both
        near = {same(p) for p, _ in self.goes()}
        near = near if same(keep) in near else set()
        for layer in ("victory", "larp", "darner"):
            p = game.Game("", "", "", None, layer).mods_folder()
            if p:
                folders.setdefault(same(p), p)
        for k, p in folders.items():
            if k == same(keep) or launchers.last_run(p) and k not in near or not game.has_mod(p):
                continue
            job.say(0.98, "Taking the old copy out of a folder your game doesn't use")
            try:
                self._game(p, "").uninstall()
                alert.take(p)
                files.take(p)
                said.append(f"An older copy was in {p}, which your game doesn't use. It was taken out.")
            except game.GameError as e:
                said.append(f"An older copy is still in {p}, which your game doesn't use. You can delete the folders rpf and vicerpf in it. ({e})")
        return said

    def _uninstall(self, job: Job) -> dict:
        there = (self.project.installed or {}).get("mods")
        g = self.running = self._game(there, "") if there and os.path.isdir(there) else self.game()
        job.say(0.1, "Putting your game's own clothes back")
        g.uninstall(lambda s: job.say(0.5, s))
        alert.take(there or g.mods_folder())
        files.take(there or g.mods_folder())
        self.project.installed = None
        self.project.save()
        return {}

    def _names(self, job: Job) -> dict:
        g = self.running = self.game()
        n = [0]

        def said(line):
            n[0] += 1
            job.say(1 - 1 / (1 + n[0] / 40), line)

        job.say(0.02, "Reading the names in your game (this can take a few minutes, once)")
        g.build_names(said)
        return {}

    def _loader(self, job: Job) -> dict:
        g = self.running = self.game()
        job.say(0.2, "Downloading vicerpf's mod loader")
        g.get_loader(lambda s: job.say(0.6, s))
        return {}

    def _six(self, job: Job) -> dict:
        x = self.running = self.sixng()
        if x is None:
            raise six.SixError(f"Choose {system.program('sixng')} in Setup first.")
        free = shutil.disk_usage(self.folder).free
        if free < 3 << 30:
            raise six.SixError(f"SixNG's index needs up to 3 GB and this drive has {free / 1e9:.1f} GB free. Free some space first.")
        job.say(0.01, "SixNG is reading your game (several minutes, once)")
        x.prepare(job.say)
        return {}

    # --- the rest ----------------------------------------------------------------------------------------------------

    def state(self) -> dict:
        p = self.project
        inst = p.installed
        same = bool(inst) and inst.get("signature") == p.signature()
        older = bool(inst) and inst.get("fitting") != fitting.VERSION
        if older and inst.get("fitting") == 4:  # nothing changed for the other kinds of outfit
            older = any(p.outfit(s["outfit"])["path"].lower().endswith((".glb", ".vrm")) for s in p.showing())
        return {"version": __version__, "settings": p.settings, "outfits": [{**o, "set": p.mod(o["id"]), "missing": not os.path.exists(o["path"])} for o in p.outfits], "swaps": p.swaps, "effective": p.effective(),
                "collections": [{"id": c["id"], "name": c["name"], "swaps": len(c["swaps"])} for c in p.collections], "collection": p.current, "pack": p.collection.get("pack"), "data": self.folder, "own": sorted(own := garments.own_pictures(self.own_pictures)), "own_files": len(set(own.values())), "updater": not system.MAC and os.path.isfile(os.path.join(ROOT, UPDATER)),
                "changes": p.changes(), "undo": len(p.past),
                "job": self.job.row() if self.job else None, "system": system.NAME, "menu": system.NAME == "linux" and os.path.isfile(os.path.join(ROOT, "JUNKYARD")),
                "installed": {**{k: inst[k] for k in ("when", "swaps", "collection") if k in inst}, "current": same and not older, "refit": same and older, "seen": self.seen()} if inst else None}

    def set_settings(self, d: dict) -> dict:
        s = self.project.settings
        for k in ("game", "vicerpf", "mods", "six"):
            if k in d:
                v = launchers.expand(str(d[k] or ""))
                if v and k == "game":
                    got = game.find_game(v)
                    if not got:
                        raise ValueError(f"There is no packs.rpf in {v}. Choose the folder GTA VI is installed in.")
                    v = got
                if v and k == "vicerpf":
                    got = game.find_vicerpf(v)
                    if not got:
                        raise ValueError(_not_there("vicerpf", v))
                    v = got
                if v and k == "six":
                    got = six.find_six(v)
                    if not got:
                        raise ValueError(_not_there("sixng", v))
                    v = got
                if v and k == "mods":
                    if not os.path.exists(v) and not (os.path.basename(v.rstrip("/\\")).lower() == "mods" and os.path.isdir(os.path.dirname(v.rstrip("/\\")))):
                        raise ValueError(f"There is no folder at {v}.")
                    v = launchers.mods_in(v)
                    os.makedirs(v, exist_ok=True)
                s[k] = v
        if d.get("alert") in ("on", "off"):
            s["alert"] = d["alert"]
        if d.get("layer") in ("auto", *game.LAYERS):
            s["layer"], s["picked"] = d["layer"], "yes"
            if "mods" not in d:  # the folder goes with the launcher
                s["mods"] = ""
        self.project.save_settings()
        return self.status(fresh=True)

    def report(self) -> str:
        """What helps to find a fault: no outfit files, and the player's own folder names shortened."""
        import platform
        p, st = self.project, self.status()
        home = os.path.expanduser("~")
        short = lambda t: re.sub(re.escape(home), "~", str(t), flags=re.I) if len(home) > 3 else str(t)  # noqa: E731
        rows = [f"JUNKYARD {__version__}, Python {platform.python_version()}, {platform.platform()}",
                "Game: " + ", ".join(f"{k} {short(st.get(k))}" for k in ("ready", "folder", "vicerpf", "names", "loader", "installed", "version", "mods", "problem")) + f", SixNG {bool(st.get('six'))} {bool(st.get('six_ready'))}",
                f"Collection {p.collection['name']!r}: {len(p.swaps)} swaps, {len(p.showing())} showing, {len(p.outfits)} mods"]
        rows += [f"  {s.get('piece')} ({s['who']}, {s.get('fit')}) on {s.get('gta')} [{s.get('gta_model')}] {s.get('items', [])[:3]} {json.dumps(s.get('adjust'))}" for s in p.showing()]
        try:
            found = self.spots()
            rows += ["Launchers: " + ("; ".join(f"{x.name} {short(x.mods)} (last run {time.strftime('%d %b %H:%M', time.localtime(x.ran)) if x.ran else 'never'}{', menu' if x.menu else ''})" for x in found) or "none found")]
            ran = p.settings["ran_with"].partition("|")
            if ran[2]:
                rows.append(f"Open with the game {time.strftime('%d %b %H:%M', time.localtime(float(ran[0] or 0)))}: {short(ran[2])}. It goes through: " + "; ".join(f"{short(m)}{'' if os.path.isdir(m) else ' (not there)'}" for m, _ in self.goes()))
            see = self.seen(found)
            if see:
                rows.append(f"Installed {time.strftime('%d %b %H:%M', time.localtime(p.installed.get('when', 0)))} into {short(see['in'])}: {see['state']}" + (f" ({see.get('name')} {short(see['mods'])})" if see.get("mods") else ""))
            for m in dict.fromkeys(x for x in (see and see["in"], self.place(found)[0]) if x):
                rows += [f"  loader log, {short(m)} (helper: {'yes' if files.there(m) else 'no'}):"] + [f"    {short(x)}" for x in launchers.log_lines(m)]
                if alert.there(m):
                    rows += [f"  in the game, {short(m)}, Kerosene's menu: {alert.menu(m)}:"] + [f"    {short(x)}" for x in alert.log_lines(m)]
        except OSError as e:
            rows.append(f"Launchers: not read ({e})")
        for who, b in list(self.bodies.items()):
            limbs = getattr(b.landmarks, "limbs", None) or {}
            rows.append(f"{who}, {'real' if b.real else 'stand-in'}: " + "; ".join(f"{k} {s} " + " > ".join(f"{n} {' '.join(f'{v:.3f}' for v in at)}" for n, at in c) for (k, s), c in limbs.items())
                        + "; " + ", ".join(f"{k} {' '.join(f'{v:.3f}' for v in at)}" for k, at in (getattr(b.landmarks, "points", None) or {}).items()))
            if b.real:
                at = b.region if b.region is not None else np.zeros(0, int)
                rows.append(f"{who}: {len(b.positions)} points of skin; regions of it that garments can hide: " + ", ".join(f"{layer} {len(np.unique(at[(at // 256 == i) & (at % 256 > 0)]))}" for i, layer in enumerate(cover.LAYERS)))
                loose = sorted(x.name for x in b.bones if x.name.startswith("SEC_"))
                rows.append(f"{who}: {len(b.bones)} bones, {sum(bool(re.fullmatch('[0-9a-f]{8}', x.name)) for x in b.bones)} without a name, {len(loose)} secondary: {', '.join(loose)}")
                free = b.spare()
                rows.append(f"{who}: {len(free)} bones without skin: " + ", ".join(f"{x.name}<{x.parent or '-'}" for x in free))
        rows += list(self.body_notes.values())
        for o in list(self.opened.values()):
            if o.closet is not None:
                try:
                    rows += o.closet.about()
                except Exception as e:  # noqa: BLE001  (a report must always come out)
                    rows.append(f"{o.kind} files: not described ({e})")
        try:
            with open(os.path.join(self.folder, "build", game.MOD_NAME + "-report.json"), encoding="utf-8") as f:
                rep = json.load(f)
            rows.append("Last build:")
            rows.append(f"  lists of hidden skin: {json.dumps(rep.get('picture', {}).get('hide_lists'))}")
            rows += [f"  {s['label']}: {json.dumps({k: s.get(k) for k in ('garments', 'models', 'moves', 'others', 'changed', 'notes', 'pictures')})}" for s in rep.get("swaps", [])] + [f"  {w}" for w in rep.get("warnings", [])]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if self.job:
            rows.append("Last task: " + json.dumps({k: v for k, v in self.job.row().items() if k != "result"}))
        try:
            with open(os.path.join(self.folder, "log.txt"), encoding="utf-8", errors="replace") as f:
                rows += ["Log:"] + [x.rstrip() for x in f.readlines()[-60:]]
        except OSError:
            pass
        return short("\n".join(rows))

    def log(self, text: str) -> None:
        try:
            with open(os.path.join(self.folder, "log.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text.rstrip() + "\n")
        except OSError:
            pass


def _not_there(name: str, at: str) -> str:
    kin = os.path.isfile(at) and system.is_windows_program(at) or any(os.path.isfile(os.path.join(at, *x)) for x in ((name + ".exe",), (name, name + ".exe")))
    if not system.WINDOWS and kin:
        return f"That is {name} for Windows. Download the one for {'macOS' if system.MAC else 'Linux'} from the same page, unpack it and choose that."
    return f"{system.program(name)} isn't in {at}. Choose the folder you unpacked it into."


def _words(e: Exception) -> str:
    if isinstance(e, KeyError):
        return str(e.args[0]) if e.args else "something is missing"
    if isinstance(e, OSError) and e.strerror:
        return f"{e.strerror}" + (f": {e.filename}" if e.filename else "")
    return str(e) or type(e).__name__


def _normals(p: np.ndarray, f: np.ndarray) -> np.ndarray:
    from . import part
    return part.vertex_normals(p, f)


def pick(what: str) -> str:
    """The system's own window for choosing a file or folder; '' when the player closes it."""
    if what not in dialog.TITLES:
        raise ValueError("not something to choose")
    flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
    got = subprocess.run([sys.executable, "-I", "-X", "utf8", dialog.__file__, what], stdin=subprocess.DEVNULL, capture_output=True, **flags)
    if got.returncode:
        raise OSError("The file window couldn't be opened here. Type or paste the path instead.")
    return got.stdout.decode("utf-8", "replace").strip()


def _worn(q: dict) -> list[dict] | None:
    """The pieces that the window says are on the stage."""
    if "worn" not in q:
        return None
    rows = json.loads(q["worn"])
    return [{"outfit": str(r["outfit"]), "model": str(r.get("model") or ""), "mesh": str(r["mesh"]), "who": r["who"] if r.get("who") in project.WHO else "lucia",
             "fit": r.get("fit") or None, "adjust": r.get("adjust") or {}} for r in rows[:40]]


class Handler(BaseHTTPRequestHandler):
    app: App
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # --- answers -----------------------------------------------------------------------------------------------------

    def _send(self, code: int, data: bytes, kind: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; connect-src 'self' blob: data:; frame-ancestors 'none'")
        for k, v in (extra or {"Cache-Control": "no-store"}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _file(self, data: bytes, kind: str, name: str | None) -> None:
        """An answer the browser saves under a name (or shows, without one)."""
        head = {"Cache-Control": "no-store"}
        if name:
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip()
            head["Content-Disposition"] = f"attachment; filename=\"{name.encode('ascii', 'replace').decode().replace('?', '_')}\"; filename*=UTF-8''{quote(name)}"
        self._send(200, data, kind, head)

    def _from_disk(self, at: str, name: str) -> None:
        """A file to save, which can be bigger than the memory."""
        name, size = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip(), os.path.getsize(at)
        self.send_response(200)
        for k, v in (("Content-Type", "application/zip"), ("Content-Length", str(size)), ("Cache-Control", "no-store"),
                     ("Content-Disposition", f"attachment; filename=\"{name.encode('ascii', 'replace').decode().replace('?', '_')}\"; filename*=UTF-8''{quote(name)}")):
            self.send_header(k, v)
        self.end_headers()
        with open(at, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def _json(self, data, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _allowed(self) -> bool:
        """Only this computer's own page: the address must be ours (no DNS tricks) and the cookie the one we gave."""
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        cookies = dict(c.strip().split("=", 1) for c in (self.headers.get("Cookie") or "").split(";") if "=" in c)
        return secrets.compare_digest(cookies.get(f"v2g{port}", ""), self.app.token)

    def _try(self, work) -> None:
        try:
            work()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except PLAIN as e:
            self._json({"error": _words(e)}, 400)
        except Exception as e:  # noqa: BLE001  (answered, and kept in the log)
            self.app.log(traceback.format_exc())
            self._json({"error": f"Something went wrong in JUNKYARD itself: {e}. The details are in log.txt in its data folder."}, 500)

    # --- questions ---------------------------------------------------------------------------------------------------

    def do_GET(self):
        self.app.asked += 1
        u = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        port = self.server.server_address[1]
        if u.path == "/open" and secrets.compare_digest(q.get("t", ""), self.app.token):
            self.send_response(303)
            self.send_header("Set-Cookie", f"v2g{port}={self.app.token}; Path=/; HttpOnly; SameSite=Strict")
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not self._allowed():
            self._send(403, b"Open JUNKYARD from its own icon.", "text/plain; charset=utf-8")
            return
        self._try(lambda: self._get(u.path, q))

    do_HEAD = do_GET

    def _library(self, path: str, q: dict) -> None:
        """Questions about the library, in both windows."""
        a = self.app
        if path == "/api/lib":
            return self._json({**a.library.state(), "job": a.reading.row() if a.reading else None})
        if path == "/api/lib/more":
            return self._json({"people": list(a.library.more().values())})
        if path in ("/api/lib/picture", "/api/lib/model.glb"):
            data = a.library.picture(q["kind"], q["id"], q.get("view", "")) if path.endswith("picture") else a.library.model(q["kind"], q["id"], q.get("who", ""))
            return self._send(200, data, "image/webp" if path.endswith("picture") else "model/gltf-binary") if data else self._send(404, b"Its file is no longer in the Renders folder.", "text/plain")
        return self._json({"error": "not here"}, 404)

    def _library_do(self, path: str, d: dict) -> None:
        a = self.app
        if path == "/api/lib/where":
            return self._json(a.library.where(d.get("names") or []))
        if path == "/api/lib/on":
            return self._json(a.library.on(str(d.get("kind")), str(d.get("code")), str(d.get("who")), d.get("aside") is True, d.get("model") is True))
        if path == "/api/lib/keep":
            if d.get("picture") or not d.get("key"):
                kind, _, b64 = str(d.get("picture")).partition(";base64,")
                if kind not in ("data:image/webp", "data:image/png"):
                    raise ValueError("not a picture")
                a.library.keep(str(d.get("kind")), str(d.get("id")), base64.b64decode(b64, validate=True))
            if d.get("key"):  # and its 3D model, from the person SixNG has made
                a.library.keep_model(str(d.get("kind")), str(d.get("id")), str(d.get("who")), str(d["key"]))
            return self._json({"ok": True})
        if path == "/api/lib/read":
            a.read_library()
            return self._json({"ok": True})
        if path == "/api/lib/bring":
            return self._json(a.library.bring(str(d.get("folder") or "")))
        if path == "/api/lib/render":
            library.start(str(d.get("what")))
            return self._json({"ok": True})
        return self._json({"error": "not here"}, 404)

    def _get(self, path: str, q: dict) -> None:
        a = self.app
        if path.startswith("/api/lib"):
            return self._library(path, q)
        if path == "/api/state":
            return self._json(a.state())
        if path == "/api/status":
            return self._json(a.status(fresh="fresh" in q))
        if path == "/api/seen":
            return self._json(a.seen())
        if path == "/api/job":
            return self._json(a.job.row() if a.job else None)
        if path == "/api/ping":
            if q.get("page") != a.bye:  # a reload says goodbye and comes back as another page; a late ping of the closed one doesn't count
                a.bye = False
            return self._json({"ok": True, "news": a.news})
        if path == "/api/outfit":
            return self._json(a.outfit_info(q["id"]))
        if path == "/api/icon.webp":  # the picture that a mod's maker made for the game's own inventory
            got = a.open(q["outfit"]).icon(q["mesh"], q.get("colour") or None)
            return self._send(200, got, "image/webp", {"Cache-Control": "max-age=86400"}) if got else self._send(404, b"Not here", "text/plain")
        if path == "/api/material.png":
            m = a.project.mod(q["outfit"])
            o = a.open(q["outfit"])
            e = m["materials"].get(q["material"], {}) if "edited" in q else {}
            img = o.material_picture(q["mesh"], q["material"], m["model"], a.colour_of(o, m, q["mesh"]), e.get("paints"))
            if e.get("picture"):
                img = outfits.read_picture(os.path.join(a.pictures, e["picture"]))
            if e:
                img = outfits.dyed(img, e.get("dye"), e.get("amount", 1.0), e.get("light", 0.0))
            if q.get("side"):
                n = max(16, min(512, int(q["side"])))
                img = np.asarray(Image.fromarray(img).resize((n, n), Image.BILINEAR))
            return self._file(outfits.png_bytes(img), "image/png", f"{a.project.outfit(q['outfit'])['name']} {q['material']}.png" if "save" in q else None)
        if path == "/api/model.glb":
            m = a.project.mod(q["outfit"])
            o = a.open(q["outfit"])
            meshes = [q["mesh"]] if "mesh" in q else [p["mesh"] for p in o.pieces(m["model"], m["variant"] or None) if not p["body"]]
            return self._file(o.model_glb(meshes, m["model"], lambda mesh: a.colour_of(o, m, mesh)), "model/gltf-binary", f"{a.project.outfit(q['outfit'])['name']} {outfits.tidy(q.get('mesh', ''))}.glb")
        if path == "/api/pack/file":
            at, name = a.made_packs.get(q["t"], ("", ""))
            if not os.path.isfile(at):
                raise ValueError("that pack isn't here any more: save it again")
            return self._from_disk(at, name)
        if path == "/api/pack/picture":
            return self._send(200, packs.picture(a._waits(q["t"])["path"], q["n"]), "image/webp", {"Cache-Control": "max-age=3600"})
        if path == "/api/shot":  # an option's picture, or a cover, among the player's own
            at = os.path.join(a.pictures, project.clean_shot(q["n"]) or "-")
            if not os.path.isfile(at):
                return self._send(404, b"Not here", "text/plain")
            return self._send(200, packs.shot(at, 640), "image/webp", {"Cache-Control": "max-age=3600"})
        if path == "/api/report":
            return self._json({"text": a.report()})
        if path in ("/api/fit.glb", "/api/fit", "/api/weights.glb"):
            s = {"outfit": q["outfit"], "model": q.get("model", ""), "mesh": q["mesh"], "who": q["who"] if q.get("who") in project.WHO else "lucia",
                 "fit": q.get("fit") or None, "adjust": json.loads(q.get("adjust") or "{}")}
            if path == "/api/fit":
                return self._json(json.loads(json.dumps(a.prepared(s, _worn(q)).info, default=str)))
            if path == "/api/weights.glb":
                return self._file(a.weights_glb(s), "model/gltf-binary", f"{a.project.outfit(s['outfit'])['name']} {outfits.tidy(s['mesh'])} on {s['who'].title()}.glb")
            return self._send(200, a.fit_glb(s, q.get("pose", ""), _worn(q)), "model/gltf-binary")
        if path == "/api/garment.glb":
            if not re.fullmatch(r"[0-9a-f]{20}", q["key"]) or not re.fullmatch(r"(#[0-9a-fA-F]{6})?", q.get("c", "")):
                raise ValueError("not a garment")
            shelf = a.shelf or garments.Shelf(a.game(), os.path.join(a.folder, "game", "garments"))
            return self._send(200, shelf.glb(q["key"], q.get("c") or None), "model/gltf-binary")
        if path == "/api/person.glb":
            x = a.sixng()
            if x is None or not re.fullmatch(r"[0-9a-f]{20}", q["key"]):
                raise ValueError("not a character")
            with open(x.path(q["key"], "-hair" if "hair" in q else ""), "rb") as f:
                return self._send(200, f.read(), "model/gltf-binary")
        if path == "/api/real":
            x = a.sixng()
            return self._json({"ready": True, "lanes": game.lanes(), **x.pictured()} if x is not None and x.ready() else {"ready": False, "lanes": 1, "have": [], "none": []})
        if path in ("/api/real.glb", "/api/real.webp"):
            if not re.fullmatch(r"[0-9a-f]{8}", q["c"]):
                raise ValueError("not an item code")
            if path == "/api/real.glb":
                data = a.made.get(q["c"])
                return self._send(200, data, "model/gltf-binary") if data else self._send(404, b"Not here", "text/plain")
            x = a.sixng()
            at = os.path.join(x.pictures, q["c"] + ".webp") if x is not None else ""
            if not os.path.isfile(at):
                return self._send(404, b"Not here", "text/plain")
            with open(at, "rb") as f:
                return self._send(200, f.read(), "image/webp")
        if path == "/api/own.png":
            f = garments.own_pictures(a.own_pictures).get(q["n"].lower())
            if not f:
                return self._send(404, b"Not here", "text/plain")
            with open(os.path.join(a.own_pictures, f), "rb") as h:
                return self._send(200, h.read(), mimetypes.guess_type(f)[0] or "image/png")
        if path == "/api/body.glb":
            return self._send(200, a.body_glb(q["who"] if q.get("who") in project.WHO else "lucia", q.get("pose", ""), _worn(q)), "model/gltf-binary")
        name = unquote(path).lstrip("/") or "index.html"
        at = os.path.realpath(os.path.join(WEB, name))
        if not at.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(at):
            return self._send(404, b"Not here", "text/plain")
        kind = {".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json", ".woff2": "font/woff2", ".svg": "image/svg+xml",
                ".md": "text/plain", ".txt": "text/plain"}.get(os.path.splitext(at)[1]) or mimetypes.guess_type(at)[0] or "application/octet-stream"
        with open(at, "rb") as f:
            data = f.read()
        self._send(200, data, kind + ("; charset=utf-8" if kind.startswith(("text/", "application/json")) else ""), {"Cache-Control": "no-cache"})

    def do_POST(self):
        self.app.asked += 1
        u = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        n = int(self.headers.get("Content-Length") or 0)
        # a header no other site's page can send here without being asked first
        if not self._allowed() or self.headers.get("X-JUNKYARD") != "1":
            self.close_connection = True
            self._send(403, b"Open JUNKYARD from its own icon.", "text/plain; charset=utf-8")
            return
        if u.path == "/api/upload":
            return self._try(lambda: self._upload(q, n))
        if n > 4 << 20:
            self.close_connection = True
            return self._json({"error": "too much at once"}, 413)
        raw = self.rfile.read(n)

        def work():
            d = json.loads(raw or b"{}")
            if not isinstance(d, dict):
                raise ValueError("not understood")
            self._post(u.path, d)

        self._try(work)

    def _upload(self, q: dict, n: int) -> None:
        """One dropped file, kept under its own (cleaned) name with the others of its batch."""
        self.close_connection = True  # after a refusal the rest of the file is still on its way
        if n > MAX_UPLOAD:
            raise ValueError("that file is over 6 GB")
        root = self.app._batch(q["batch"])
        parts = [re.sub(r'[<>:"|?*\x00-\x1f]', "_", p).rstrip(". ")[:120] for p in q["name"].replace("\\", "/").split("/")]
        parts = [p for p in parts if p and set(p) != {"."}][-6:]
        if not parts:
            raise ValueError("a file needs a name")
        to = os.path.join(root, *parts)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        left = n
        with open(to, "wb") as f:
            while left:
                b = self.rfile.read(min(left, 1 << 20))
                if not b:
                    raise ValueError("the copy was cut off: try again")
                f.write(b)
                left -= len(b)
        self.close_connection = False
        self._json({"ok": True})

    def _post(self, path: str, d: dict) -> None:
        a, p = self.app, self.app.project
        if path.startswith("/api/lib/"):
            return self._library_do(path, d)
        if path == "/api/settings":
            return self._json(a.set_settings(d))
        if path == "/api/pick":
            return self._json({"path": pick(d["what"])})
        if path == "/api/import":
            return self._json({**a.do_import(d), "state": a.state()})
        if path == "/api/outfit/remove":
            path_of = p.outfit(d["id"])["path"]
            p.remove_outfit(d["id"])
            a._drop(path_of)  # a copy this app made goes too; the player's file never does
            return self._json(a.state())
        if path == "/api/mod":
            a.set_mod(d)
            return self._json(a.state())
        if path == "/api/mod/copy":
            o = p.copy_outfit(d["id"])
            return self._json({"id": o["id"], "state": a.state()})
        if path == "/api/collection":
            p.change_collection(str(d.get("do")), str(d.get("id") or ""), d.get("name") or "")
            return self._json(a.state())
        if path == "/api/picture":
            files = [str(d["path"])] if d.get("path") else [os.path.join(r, f) for r, _, fs in os.walk(a._batch(d["batch"])) for f in fs]
            if not files:
                raise ValueError("no picture came with that")
            return self._json({"picture": outfits.keep_picture(files[0], a.pictures)})
        if path == "/api/options":
            p.edit_options(d["id"], d)
            return self._json(a.state())
        if path == "/api/pack/own":
            return self._json(a.pack_own(d))
        if path == "/api/pack/add":
            return self._json({**a.pack_add(d), "state": a.state()})
        if path == "/api/pack/close":
            a.pack_drop(d.get("t"))
            return self._json({"ok": True})
        if path == "/api/pack/make":
            return self._json(a.pack_make(d))
        if path == "/api/inbox":  # ViceTools put something there
            return self._json({"outfits": a.inbox()})
        if path == "/api/vicetools":
            return self._json(a.to_vicetools(d))
        if path == "/api/swap":
            s = p.put_swap(d)
            return self._json({"swap": s, "state": a.state()})
        if path == "/api/undo":
            done = p.undo_all() if d.get("all") else p.undo()
            return self._json({"done": done, "state": a.state()})
        if path == "/api/swap/remove":
            p.remove_swap(d["id"])
            return self._json(a.state())
        if path == "/api/job":
            if d.get("do") not in ("install", "fix", "build", "uninstall", "names", "loader", "six"):
                raise ValueError("not a task")
            return self._json(a.start(d["do"]))
        if path == "/api/person/real":
            return self._json(a.real_person(d))
        if path == "/api/person":
            return self._json(a.person(d))
        if path in ("/api/real/take", "/api/real/keep"):
            code = str(d.get("code"))
            if not re.fullmatch(r"[0-9a-f]{8}", code):
                raise ValueError("not an item code")
            return self._json(a.real_garment(code, bool(d.get("aside"))) if path.endswith("take") else a.keep_picture(code, str(d.get("data") or "")))
        if path == "/api/update":
            at = os.path.join(ROOT, UPDATER)
            if system.MAC or not os.path.isfile(at):
                raise ValueError(f"\"{UPDATER}\" isn't in the app's folder.")
            if system.WINDOWS:
                os.startfile(at)  # noqa: S606  (our own updater, in a window of its own that asks before it changes anything)
                return self._json({"ok": True})
            if a.job is not None and not a.job.done:
                raise ValueError("Let the task that is running finish first.")
            if d.get("go"):  # asked and answered in the window: it closes this app, puts the new files in place and starts them
                with open(os.path.join(a.folder, "update.txt"), "wb") as f:
                    subprocess.Popen([at, "/y"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
                return self._json({"ok": True})
            r = subprocess.run([at, "/check"], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
            found = re.search(r"to update (\S+) to (\d[\d.]*\d)", said := r.stdout.decode("utf-8", "replace"))
            return self._json({"found": found.group(2) if found else "", "said": "\n".join(x.strip() for x in said.splitlines() if x.strip())})
        if path == "/api/menu":
            made = system.add_to_menu(ROOT) if system.NAME == "linux" else []
            if not made:
                raise ValueError("The app's own start files aren't here. Unpack the whole download again.")
            return self._json({"ok": True})
        if path == "/api/garments":
            return self._json(a.garment_pictures(d.get("want")))
        if path == "/api/job/stop":
            a.stop()
            return self._json({"ok": True})
        if path == "/api/open":
            if d.get("link") in LINKS:
                webbrowser.open(d["link"])
            elif d.get("folder") in ("data", "build", "mods", "own"):
                os.makedirs(a.own_pictures, exist_ok=True)
                at = {"own": a.own_pictures, "data": a.folder, "build": os.path.join(a.folder, "build", game.MOD_NAME), "mods": a.status().get("mods") or ""}[d["folder"]]
                if not os.path.isdir(at):
                    raise ValueError("that folder isn't there yet")
                system.show(at)
            else:
                raise ValueError("not a link of this app")
            return self._json({"ok": True})
        if path == "/api/bye":
            a.bye = str(d.get("page") or "") or True
            return self._json({"ok": True})
        if path == "/api/quit":
            self._json({"ok": True})
            a.quit.set()
            return None
        return self._json({"error": "not here"}, 404)


class Service(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass  # the page went away in the middle of an answer


def serve(app: App, port: int = 0) -> ThreadingHTTPServer:
    handler = type("H", (Handler,), {"app": app})
    srv = Service(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def address(app: App, srv: ThreadingHTTPServer) -> str:
    return f"http://127.0.0.1:{srv.server_address[1]}/open?t={app.token}"
