"""What ViceTools' window talks to: a service on this computer only, built like JUNKYARD's own (and on it: the game, the leads' bodies and the
settings are the same)."""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import secrets
import shutil
import struct
import sys
import threading
import time
import traceback
from http.server import ThreadingHTTPServer
from urllib.parse import unquote

import numpy as np

from junkyard import __version__, body as bodies, cover, fitting, game, gltf, outfits, packs, poses, project, server as shared, six, slots, system

from . import check, cloth, exchange, items, layers, link, mesh as M, pack, patterns, store

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
LINKS = (*shared.LINKS, "https://www.blender.org/download/", "https://github.com/sentfromspacevr/robust-weight-transfer")
PLAIN = (*shared.PLAIN, M.MeshError, store.StoreError, exchange.ExchangeError, items.ItemError, pack.PackError, layers.LayerError)
# files of the window that are JUNKYARD's: the wardrobe, the look, the icons, the 3D library
THEIRS = re.compile(r"(tokens\.css|app\.css|look\.css|done\.js|lists\.js|names\.js|news\.js|news\.css|theme\.js|simple\.css|news/[\w.-]+|viewer\.js|shapes\.css|shapes\.js|icons\.svg|icons-LICENSE\.txt|wardrobe\.json|wardrobe-others\.json|characters\.json|library\.json|fonts/[\w.-]+|vendor/[\w./-]+)")


class Settings(project.Project):
    """JUNKYARD's settings, to read: that program is the only one that writes them."""

    def save(self) -> None:
        pass

    def save_settings(self) -> None:
        pass


class App(shared.App):
    def __init__(self, data: str):
        self.data = data
        super().__init__(data)
        self.project = Settings(data)
        self.home = store.home(data)
        self.work = os.path.join(self.home, "reading")
        for d in (self.work, os.path.join(self.home, "imports")):  # what was read or brought in last time is in the projects now
            shutil.rmtree(d, ignore_errors=True)
        self.works: dict[str, store.Work] = {}
        self.wanted: dict = self._note()  # what JUNKYARD asked to see
        self.how: list[str] = []
        self.settling = threading.Lock()
        self.asked_for = 1 if self.wanted else 0
        self.kept = self._own()
        self.read_at = 0.0

    # --- what is JUNKYARD's -----------------------------------------------------------------------------------------

    def tell(self) -> str:  # putting things into the game is JUNKYARD's work
        return "off"

    def log(self, text: str) -> None:
        try:
            os.makedirs(self.home, exist_ok=True)
            with open(os.path.join(self.home, "log.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text.rstrip() + "\n")
        except OSError:
            pass

    def _game(self, mods, layer) -> game.Game:
        """The same game with a folder of our own for what is read out of it. What JUNKYARD has read already is taken over."""
        s = self.project.settings
        mine, theirs = os.path.join(self.home, "game"), os.path.join(self.data, "game")
        os.makedirs(mine, exist_ok=True)
        for n in os.listdir(theirs) if os.path.isdir(theirs) else []:
            a, b = os.path.join(theirs, n), os.path.join(mine, n)
            try:
                if os.path.isfile(a) and n.endswith((".json", ".stamp", ".xml", ".glb", ".npy")) and (not os.path.isfile(b) or os.path.getmtime(b) < os.path.getmtime(a)):
                    shutil.copy2(a, b)
            except OSError:
                pass
        return game.Game(s["game"], s["vicerpf"], mine, mods, layer)

    def pictured(self):
        if self.cast is None:
            super().pictured()
            self.shelf.folder = os.path.join(self.home, "game", "garments")
        return self.cast

    def sixng(self) -> six.Six | None:
        x = super().sixng()
        if x is not None:
            x.data = os.path.join(self.data, "sixng")  # its index is read, and nothing of a character is touched
        return x

    def fresh(self) -> None:
        """The settings again, when JUNKYARD has changed them."""
        at = os.path.join(self.data, "settings.json")
        t = os.path.getmtime(at) if os.path.isfile(at) else 0
        if t != self.read_at:
            self.read_at = t
            self.project = Settings(self.data)
            self.game_status = self.cast = self.shelf = None
            self.bodies.clear()

    # --- our own settings --------------------------------------------------------------------------------------------

    def _own(self) -> dict:
        try:
            with open(os.path.join(self.home, "settings.json"), encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            got = {}
        return {k: str(got.get(k) or "") for k in ("blender", "author", "last", "model")}

    def keep(self, **d) -> None:
        self.kept.update({k: str(v)[:600] for k, v in d.items() if k in self.kept})
        at = os.path.join(self.home, "settings.json")
        with open(at + ".new", "w", encoding="utf-8") as f:
            json.dump(self.kept, f)
        os.replace(at + ".new", at)

    def _note(self) -> dict:
        at = os.path.join(self.home, "show.json")
        try:
            with open(at, encoding="utf-8") as f:
                got = json.load(f)
            os.remove(at)
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def show(self, d: dict) -> None:
        self.wanted = {k: d[k] for k in ("project", "item") if k in d}
        self.asked_for += 1

    def close(self) -> None:
        if self.six is not None:
            self.six.stop()
        for w in self.works.values():
            try:
                w.tidy()
            except OSError:
                pass

    # --- projects ----------------------------------------------------------------------------------------------------

    def work_on(self, pid: str) -> store.Work:
        with self.lock:
            if pid not in self.works:
                w = store.Work(self.data, pid)
                w.tidy()
                self.works[pid] = w
                while len(self.works) > 4:
                    self.works.pop(next(iter(self.works)))
            w = self.works[pid]
        with self.settling:
            if not w.now["real"] and self.body(w.now["who"]).real:
                self._to_the_real_body(w)
        return w

    def _to_the_real_body(self, w: store.Work) -> None:
        """The game was connected after this was made on the stand-in: cut its patterns anew, and carry the rest over."""
        who = w.now["who"]
        here, there = bodies.stand_in(who), self.body(who)
        if w.now["parts"]:
            w.step("fitting it to the body from your game")
        for p in w.now["parts"]:
            if p.get("pattern"):
                m, wide, _ = patterns.make(there, p["pattern"]["kind"], p["pattern"]["sliders"])
                p["mesh"], p["wide"] = w.put_mesh(m), round(wide, 4)
                if p.get("fabric") and not p.get("painted"):
                    self._weave(w, p)
            else:
                p["mesh"] = w.put_mesh(exchange.other_lead(w.mesh(p["mesh"]), w.picture(p["picture"]), here, there, w.now["slot"] or None, p["name"]))
        w.now["real"] = True
        w.save()

    def page(self, w: store.Work) -> dict:
        """A project as the window shows it."""
        n = w.now
        parts = []
        for p in n["parts"]:
            m = w.mesh(p["mesh"])
            parts.append({**p, "points": len(m.p), "triangles": len(m.f), "bones": len(m.names), "wide": p.get("wide") or round(cloth.scale_of(m), 3)})
        b = self.body(n["who"])
        return {"id": w.id, **{k: v for k, v in n.items() if k != "parts"}, "parts": parts, "undo": len(w.past), "redo": len(w.next), "same_body": bool(n["real"]) == b.real, "body": "real" if b.real else "stand-in",
                "picture": os.path.isfile(os.path.join(w.folder, "picture.webp"))}

    def state(self, again: bool = False) -> dict:
        self.fresh()
        st = self.status(fresh=again)
        v = shared_open(self.data)
        return {"version": __version__, "projects": store.rows(self.data), "game": {"ready": st["ready"], "six": bool(st.get("six_ready"))}, "junkyard": v, "kept": self.kept, "system": system.NAME, "blender": bool(exchange.find_blender(self.kept["blender"])),
                "kinds": patterns.KINDS, "fabrics": cloth.FABRICS, "slots": list(slots.ALL), "poses": list(poses.POSES), "wanted": self.wanted, "asked": self.asked_for}

    def part_data(self, w: store.Work, pid: str, pose: str = "") -> bytes:
        """A part for the 3D view: counts, then places, picture places, triangles, and which points are one place."""
        m = w.mesh(w.part(pid)["mesh"])
        p = m.p
        if pose in poses.POSES:
            b = self.body(w.now["who"])
            p = poses.bend(m.p, m.names, m.bi, m.bw, poses.turns(b, pose))
        inv, _ = M.weld(m.p)
        return struct.pack("<4sIII", b"VTM1", len(p), len(m.f), 0) + p.astype("<f4").tobytes() + m.uv.astype("<f4").tobytes() + m.f.astype("<u4").tobytes() + inv.astype("<u4").tobytes()

    def body_data(self, who: str, pose: str = "") -> bytes:
        """The lead: places, triangles, and the region of the skin each point is in."""
        b = self.body(who)
        p = poses.of_body(b, pose if pose in poses.POSES else "")
        r = b.region.astype("<u4") if b.region is not None else np.zeros(len(p), "<u4")
        return struct.pack("<4sIII", b"VTB1", len(p), len(b.faces), int(b.region is not None) | int(b.real) << 1) + p.astype("<f4").tobytes() + b.faces.astype("<u4").tobytes() + r.tobytes()

    def weights(self, w: store.Work, pid: str, bone: str) -> bytes:
        m = w.mesh(w.part(pid)["mesh"])
        c = m.columns()
        return (c[:, m.names.index(bone)] if bone in m.names else np.zeros(len(m.p))).astype("<f4").tobytes()

    # --- making and changing -----------------------------------------------------------------------------------------

    def new(self, d: dict) -> store.Work:
        what, who = d.get("what"), d["who"] if d.get("who") in store.WHO else "lucia"
        name = str(d.get("name") or "")
        if what == "item":
            parts, who, seen = items.garment(self, d)
            w = store.Work.new(self.data, name or "Garment", who, self.body(who).real, from_game=True, author=self.kept["author"])
            for p in parts:
                w.add(_named(p["name"], name), p["mesh"], p["picture"], p.get("bump"), {"bump": 1.0 if p.get("bump") is not None else 0.0, "inside": False})
            w.now["slot"] = d["slot"] if d.get("slot") in slots.ALL else ""
            w.now["garment"] = store.clean_garment({"garment": d.get("g"), "gta": name, "gta_model": d.get("m"), "items": d.get("items"), "slot": d.get("slot")})
            w.now["seen"] = seen
        elif what == "file":
            g = self.game()
            fname = str(d.get("file") or "")
            if not re.fullmatch(r"[a-z0-9_]{3,140}", fname):
                raise items.ItemError("not a model")
            who = "jason" if re.search(r"_m[a-z]\d", fname) else "lucia"
            parts = items.read(g, [fname], self.body(who), self.work)
            w = store.Work.new(self.data, fname, who, self.body(who).real, from_game=True, author=self.kept["author"])
            for p in parts:
                w.add(_named(p["name"], fname), p["mesh"], p["picture"], None, {"inside": False})
        elif what == "import":
            w = store.Work.new(self.data, name or "Imported", who, self.body(who).real, author=self.kept["author"])
            try:
                self.how = self.bring_in(w, d)
            except Exception:
                store.remove(self.data, w.id)
                raise
        else:
            kind = d["kind"] if d.get("kind") in patterns.KINDS else None
            w = store.Work.new(self.data, name or (patterns.KINDS[kind]["n"] if kind else "New project"), who, self.body(who).real, author=self.kept["author"])
            if kind:
                self.pattern(w, {"kind": kind, "sliders": d.get("sliders"), "fabric": d.get("fabric")})
        w.past, w.next = [], []
        w.save()
        self.keep(last=w.id)
        return w

    def pattern(self, w: store.Work, d: dict) -> dict:
        """A new part cut from the body, or one of those with other sliders."""
        b = self.body(w.now["who"])
        old = w.part(d["part"]) if d.get("part") else None
        if old is not None and not old.get("pattern"):
            raise store.StoreError("This part was changed by hand since it was cut, so the sliders don't fit it any more. Undo goes back to them.")
        kind = old["pattern"]["kind"] if old else d.get("kind")
        m, wide, sliders = patterns.make(b, kind, {**(old["pattern"]["sliders"] if old and old.get("pattern") else {}), **(d.get("sliders") or {})})
        w.step("the pattern", f"pattern {old['id']}" if old else "")
        slot = patterns.KINDS[kind]["slot"]
        if old is None:
            f = d.get("fabric") if isinstance(d.get("fabric"), dict) else {}
            old = w.add(patterns.KINDS[kind]["n"], m, None, None, {"inside": True})
            if not w.now["slot"]:
                w.now["slot"] = slot
            old["fabric"] = layers.clean_fabric(f or {"kind": "jersey" if kind not in ("jacket", "trousers") else "denim"})
        else:
            old = w.part(old["id"])
            old["mesh"] = w.put_mesh(m)
        old["wide"], old["pattern"] = round(wide, 4), {"kind": kind, "sliders": sliders}
        if old.get("fabric") and not old.get("painted"):
            self._weave(w, old)
        elif old.get("layers"):  # hems and fabrics are laid out anew
            layers.paint(w, old)
        else:  # its own picture stays; it lies on the new layout as it did on the old one
            old["painted"] = True
        w.save()
        return old

    def _weave(self, w: store.Work, p: dict) -> None:
        f, m = p["fabric"], w.mesh(p["mesh"])
        pic, high = cloth.woven(m, f, p.get("wide"))
        p["picture"], p["bump_map"] = w.put_picture(pic), w.put_picture(cloth.relief(high))
        p["look"] = {**p["look"], "bump": p["look"]["bump"] or 0.8, "holes": False}
        p["painted"] = False
        _one_picture(p)

    def fabric(self, w: store.Work, d: dict) -> None:
        w.part(d["part"])
        w.step("the fabric", f"fabric {d['part']}")
        p = w.part(d["part"])
        p["fabric"] = layers.clean_fabric({**(p.get("fabric") or {}), **(d.get("fabric") or {})})
        self._weave(w, p)
        w.save()

    def picture(self, w: store.Work, d: dict, data: bytes) -> dict:
        """A new picture for a part: painted here, or the player's own."""
        w.part(d["part"])
        what = d.get("what")
        if what == "bump":
            w.step("the relief")
            p = w.part(d["part"])
            p["bump_map"], p["look"] = w.put_picture(data), {**p["look"], "bump": p["look"]["bump"] or 1.0}
            if p.get("layers"):
                p["under"] = p["bump_map"]
                layers.paint(w, p)
        elif what in ("layer", "mask"):  # a picture for a layer, or for where it shows
            w.step("the layer's picture")
            p = w.part(d["part"])
            rows = layers.begin(w, p)
            name = w.put_picture(data)
            x = next((x for x in rows if x["id"] == d.get("layer")), None)
            if x is None:
                layers.full(rows)
                x = layers.new("picture", str(d.get("name") or ""), picture=name)
                rows.append(x)
            elif what == "layer":
                x["kind"], x["picture"] = "picture", name
                x.pop("brush", None)
            else:
                a = w.picture(name)  # white on black, or what is not see-through
                g = a[..., 3] if a[..., 3].min() < 250 else (a[..., :3] @ np.array([0.299, 0.587, 0.114])).round().astype(np.uint8)
                x["mask"], x["where"] = layers.put_mask(w, g), "shape"
            layers.paint(w, p)
            d["made"] = x["id"]
        elif what == "paint" and w.part(d["part"]).get("layers"):
            w.step("painting")
            p = w.part(d["part"])
            now, brush = w.picture(w.put_picture(data)), d.get("colour") if re.fullmatch(r"#[0-9a-fA-F]{6}", d.get("colour") or "") else None
            x = next((x for x in p["layers"] if x["id"] == d.get("to")), None)
            if d.get("baked"):
                now_look, p["look"] = p["look"], {**p["look"], "dye": "", "light": 0.0}
            if x is not None and brush:
                layers.mask_on(w, p, x, now, brush, d.get("way") == "take")
            else:
                layers.painted_on(w, p, now, brush, now_look if d.get("baked") else None)
        else:
            w.step("painting" if what == "paint" else "the picture")
            p = w.part(d["part"])
            _one_picture(p)
            p["picture"] = w.put_picture(data)
            p["painted"] = True
            a = w.picture(p["picture"])[..., 3]
            if what != "paint":
                p["look"] = {**p["look"], "holes": bool((a < 128).mean() > 0.002)}
        w.save()
        return p

    def shape(self, w: store.Work, pid: str, data: bytes) -> dict:
        """The places of a part's points after they were pushed about in the window."""
        p = w.part(pid)
        m = w.mesh(p["mesh"])
        if len(data) != len(m.p) * 12:
            raise store.StoreError("The piece has changed in the meantime. Try that again.")
        q = np.frombuffer(data, "<f4").reshape(-1, 3).astype(np.float64)
        if not np.isfinite(q).all() or np.abs(q).max() > 10:
            raise store.StoreError("That shape can't be kept.")
        w.step("shaping")
        p = w.part(pid)
        p["mesh"] = w.put_mesh(M.Mesh(q, m.f, m.uv, m.names, m.bi, m.bw))
        p.pop("pattern", None)
        w.save()
        return p

    def change(self, w: store.Work, d: dict) -> str:
        """One of the mesh tools on a part. -> what to say about it"""
        do, pid = d["do"], d.get("part")
        p = w.part(pid)
        m, b, said = w.mesh(p["mesh"]), self.body(w.now["who"]), ""
        num = lambda k, lo, hi, or_: float(np.clip(float(d.get(k, or_)), lo, hi))  # noqa: E731
        more = []
        if do == "delete":
            w.step("deleting " + p["name"])
            w.now["parts"] = [x for x in w.now["parts"] if x["id"] != pid]
            w.save()
            return ""
        if do == "copy":
            w.step("copying " + p["name"])
            w.now["parts"].append({**json.loads(json.dumps(p)), "id": secrets.token_hex(4), "name": free_name(w, p["name"])})
            w.save()
            return ""
        if do == "faces":  # the triangles that stay, one bit each
            keep = np.unpackbits(np.frombuffer(base64.b64decode(d["keep"]), np.uint8), bitorder="little")[:len(m.f)].astype(bool)
            m = M.cut_out(m, keep)
        elif do == "cut":  # a straight cut by a plane: point and direction to what stays
            n = np.array(d["way"], float)[:3]
            m = M.clip(m, (m.p - np.array(d["at"], float)[:3]) @ (n / np.linalg.norm(n)))
            if not len(m.f):
                raise M.MeshError("That would leave nothing of the piece.")
        elif do == "smooth":
            m = M.smooth(m, 0.5, int(num("rounds", 1, 40, 6)))
        elif do == "inflate":
            m = M.inflate(m, num("by", -0.05, 0.05, 0.003))
        elif do == "thicken":
            m = M.thicken(m, num("by", 0.0005, 0.03, 0.002))
        elif do == "hem":
            m = M.hem(m)
        elif do == "finer":
            m = M.subdivide(m)
        elif do == "lighter":
            m = M.simplify(m, num("share", 0.02, 0.95, 0.5))
        elif do == "mirror":
            m = M.mirror(m, "R" if d.get("keep") == "R" else "L")
        elif do == "flip":
            m = M.flip(m)
        elif do == "inside_out":
            m = M.Mesh(m.p, m.f[:, ::-1], m.uv, m.names, m.bi, m.bw)
        elif do == "move":
            m = M.moved(m, [num(k, 0.2, 5, 1) for k in ("sx", "sy", "sz")], [num(k, -1, 1, 0) for k in ("x", "y", "z")], [num(k, -180, 180, 0) for k in ("rx", "ry", "rz")])
        elif do == "skin_weights":
            m = M.dressed(m, b, w.now["slot"] or None)
            said = "It moves with the skin under it now."
        elif do == "out":
            m, was = M.out_of_the_skin(m, b)
            said = f"{was:.0%} of it was in the body. It is out now." if was > 0.004 else "It isn't in the body anywhere."
        elif do == "close":
            o = check.openings(m)
            n = int(((o > 0.02) & (o < 0.09)).sum())
            m = M.closed(m)
            said = f"{check.count(n, 'hole')} closed." if n else "There are no small holes in it."
        elif do == "bits":
            off = check.loose(m)
            if not off.any():
                raise M.MeshError("There are no loose bits beside it.")
            m = M.pick(m, ~off)
            said = "The loose bits are gone."
        elif do == "split":
            lab = M.pieces(m)
            n = int(lab.max()) + 1
            if n < 2:
                raise M.MeshError("This part is all in one piece.")
            some = [lab == i for i in range(min(n, 12) - 1)] + [lab >= min(n, 12) - 1]
            m, more = M.pick(m, some[0]), [M.pick(m, k) for k in some[1:]]
            said = f"{len(some)} parts now."
        elif do == "join":
            other = w.part(d["other"])
            if other["picture"] != p["picture"]:
                raise M.MeshError("Those two have different pictures. Give them the same one first, or leave them as two parts: they go into the game as one piece either way.")
            m = M.join([m, w.mesh(other["mesh"])])
        else:
            raise ValueError("not a tool")
        w.step({"faces": "cutting", "cut": "cutting", "skin_weights": "the weights", "close": "closing holes", "bits": "the loose bits"}.get(do, do.replace("_", " ")), f"{do} {pid}" if do in ("move",) else "")
        p = w.part(pid)
        p["mesh"] = w.put_mesh(m)
        if do not in ("skin_weights",):
            p.pop("pattern", None)
        if do == "thicken":
            p["look"] = {**p["look"], "inside": False}
        if do == "join":
            w.now["parts"] = [x for x in w.now["parts"] if x["id"] != d["other"]]
        for i, x in enumerate(more):
            w.now["parts"].append({**json.loads(json.dumps(p)), "id": secrets.token_hex(4), "name": free_name(w, p["name"]), "mesh": w.put_mesh(x)})
        w.save()
        return said

    def look(self, w: store.Work, d: dict) -> None:
        w.part(d["part"])
        w.step("the material", f"look {d['part']}")
        p = w.part(d["part"])
        p["look"] = store.clean_look(d.get("look") or {}, p["look"])
        if "name" in d:
            n = store.clean(d["name"], 60)
            if n and n != p["name"]:
                p["name"] = free_name(w, n)
        if "on" in d:
            p["on"] = bool(d["on"])
        if d.get("relief"):
            p["bump_map"] = w.put_picture(cloth.relief_of(w.picture(p["picture"])))
            p["look"]["bump"] = p["look"]["bump"] or 1.0
            if p.get("layers"):
                p["under"] = p["bump_map"]
        w.save()

    def layers(self, w: store.Work, d: dict) -> dict:
        """What the window's list of layers does. -> {"layer": the one to show}"""
        do, pid = d["do"], d["part"]
        w.part(pid)
        same = f"layer {d.get('layer')} {sorted(d['set'])}" if do == "set" and isinstance(d.get("set"), dict) else ""
        w.step({"begin": "the layers", "colours": "taking it apart by its colours", "flat": "making one picture of the layers", "add": "a new layer", "remove": "taking a layer away", "move": "the order of the layers", "copy": "copying a layer"}.get(do, "a layer"), same)
        p = w.part(pid)
        try:
            return self._layers(w, p, do, d)
        except Exception:
            w.back()  # nothing half done stays
            w.next = []
            raise

    def _layers(self, w: store.Work, p: dict, do: str, d: dict) -> dict:
        if do == "colours":
            layers.by_colours(w, p)
            layers.paint(w, p)
            w.save()
            return {"layer": p["layers"][-1]["id"], "said": f"{len(p['layers']) - 1} colours found. Change one, and only that one changes."}
        if do == "flat":
            _one_picture(p)
            w.save()
            return {}
        rows = layers.begin(w, p)
        at = next((i for i, x in enumerate(rows) if x["id"] == d.get("layer")), None)
        out = rows[at if at is not None else -1]["id"]
        if do == "add":
            layers.full(rows)
            x = layers.new(d["kind"] if d.get("kind") in ("colour", "fabric", "tint") else "colour", str(d.get("name") or ""))
            x = layers.clean(d.get("set") or {}, x)
            rows.append(x)
            out = x["id"]
        elif at is None and do != "begin":
            raise layers.LayerError("That layer isn't there any more.")
        elif do == "set":
            more = d.get("set") or {}
            was = rows[at]
            rows[at] = layers.clean(more, was)
            if d.get("together") and was["paint"] and "colour" in more:  # every layer of the same paint
                for i, x in enumerate(rows):
                    if x["paint"] == was["paint"]:
                        rows[i] = layers.clean({"colour": more["colour"]}, x)
        elif do == "first":  # the colour it came with
            for i, x in enumerate(rows):
                if x["first"] and (i == at or d.get("together") and x["paint"] and x["paint"] == rows[at]["paint"]):
                    rows[i] = {**x, "colour": x["first"], "light": 0.0}
        elif do == "remove":
            if len(rows) < 2:
                raise layers.LayerError("This is the only layer. Hide it, or give it another colour.")
            rows.pop(at)
            out = rows[min(max(at - 1, 0), len(rows) - 1)]["id"]
        elif do == "copy":
            layers.full(rows)
            rows.insert(at + 1, {**json.loads(json.dumps(rows[at])), "id": secrets.token_hex(3), "name": store.clean(rows[at]["name"] + " copy", 60)})
            out = rows[at + 1]["id"]
        elif do == "move":
            rows.insert(int(np.clip(at + (1 if d.get("up") else -1), 0, len(rows) - 1)), rows.pop(at))
        elif do != "begin":
            raise ValueError("not something a layer can do")
        layers.paint(w, p)
        w.save()
        return {"layer": out}

    def about(self, w: store.Work, d: dict) -> None:
        w.step("the details", "about")
        n = w.now
        for k, most in (("name", 120), ("author", 80), ("version", 20), ("link", 200)):
            if k in d:
                v = store.clean(d[k], most)
                if v or k != "name":
                    n[k] = v
        if "note" in d:
            n["note"] = str(d["note"] or "")[:1800]
        if "slot" in d:
            n["slot"] = d["slot"] if d["slot"] in slots.ALL else ""
        if "garment" in d:
            n["garment"] = store.clean_garment(d["garment"])
        if "hide_skin" in d:
            n["hide_skin"] = bool(d["hide_skin"])
        if "skin" in d:  # {layer number: [regions]} or None for by itself
            s = d["skin"]
            n["skin"] = pack.skin_text({cover.LAYERS[int(k)]: {int(v) - 1 for v in vs if 1 <= int(v) <= 255} for k, vs in s.items() if k in ("0", "1")}) if isinstance(s, dict) else ""
        if "author" in d:
            self.keep(author=n["author"])
        w.save()

    def shot(self, w: store.Work, q: dict, data: bytes) -> None:
        """A picture to look at: the pack's cover, or what an option looks like. No bytes: none."""
        name = w.put_picture(data, 1280) if data else ""
        if q.get("what") == "cover":
            w.now["cover"] = name
        else:
            x = next((x for g in w.now["groups"] if g["name"] == q.get("group") for x in g["options"] if x["name"] == q.get("option")), None)
            if x is None:
                raise store.StoreError("That option isn't there any more.")
            x["shot"] = name
        w.save()

    def options(self, w: store.Work, d: dict) -> None:
        """Option groups: each option is how the project looked when it was made."""
        do = d["do"]
        w.step("the options")
        gs = w.now["groups"]
        g = next((g for g in gs if g["name"] == d.get("group")), None)
        name = store.clean(d.get("name"), 60)
        if do == "group":
            if name and not any(x["name"] == name for x in gs):
                gs.append({"name": name, "type": "many" if d.get("type") == "many" else "one", "options": [], "start": []})
        elif g is None:
            raise store.StoreError("That group isn't there any more.")
        elif do == "remove_group":
            gs.remove(g)
        elif do == "type":
            g["type"], g["start"] = "many" if d.get("type") == "many" else "one", []
        elif do in ("add", "again"):
            now = {p["id"]: {"on": p["on"], "picture": p["picture"], "look": dict(p["look"]), "fabric": p.get("fabric"), "painted": p.get("painted", False), "mesh": p["mesh"],
                             **({"layers": json.loads(json.dumps(p["layers"])), "under": p.get("under", "")} if p.get("layers") else {})} for p in w.now["parts"]}
            if do == "add":
                n, k, base = name or f"Option {len(g['options']) + 1}", 2, name or "Option"
                while any(x["name"] == n for x in g["options"]):
                    n, k = f"{base} {k}", k + 1
                g["options"].append({"name": n, "note": "", "parts": now})
            else:
                next(x for x in g["options"] if x["name"] == d["option"])["parts"] = now
        elif do == "remove":
            g["options"] = [x for x in g["options"] if x["name"] != d["option"]]
        elif do == "rename":
            x = next(x for x in g["options"] if x["name"] == d["option"])
            if name and not any(y["name"] == name for y in g["options"]):
                g["start"] = [name if n == x["name"] else n for n in g["start"]]
                x["name"] = name
        elif do == "note":
            next(x for x in g["options"] if x["name"] == d["option"])["note"] = store.clean(d.get("note"), 300)
        elif do == "start":
            g["start"] = [d["option"]] if g["type"] == "one" else [n for n in g["start"] if n != d["option"]] + ([d["option"]] if d.get("on") else [])
        elif do == "show":  # put it on the piece, to look at it or go on from it
            x = next(x for x in g["options"] if x["name"] == d["option"])
            for p in w.now["parts"]:
                y = x["parts"].get(p["id"])
                if y:
                    p["on"], p["picture"], p["look"], p["painted"] = y["on"], y["picture"], dict(y["look"]), y.get("painted", True)
                    _one_picture(p)
                    if y.get("layers"):
                        p["layers"], p["under"] = json.loads(json.dumps(y["layers"])), y.get("under", "")
                        layers.paint(w, p)
                    if y.get("fabric"):
                        p["fabric"] = dict(y["fabric"])
                        if not p["painted"] and y.get("mesh") != p["mesh"]:
                            self._weave(w, p)
        g_names = {x["name"] for x in g["options"]} if g else set()
        if g:
            g["start"] = [n for n in g["start"] if n in g_names]
        w.save()

    # --- in and out --------------------------------------------------------------------------------------------------

    def _batch(self, b: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{12}", b):
            raise ValueError("not an upload")
        return os.path.join(self.home, "imports", b)

    def _upload_at(self, batch: str) -> list[str]:
        root = self._batch(batch)
        return sorted(os.path.join(r, f) for r, _, fs in os.walk(root) for f in fs)

    def files_in(self, d: dict) -> list[str]:
        """The model files of what the player gave: a dropped file, a path, or a .zip."""
        if d.get("batch"):
            paths = self._upload_at(d["batch"])
        else:
            p = str(d.get("path") or "").strip().strip('"')
            if not os.path.isfile(p):
                raise exchange.ExchangeError(f"There is nothing at {p}.")
            paths = [p]
        out = []
        for p in paths:
            if p.lower().endswith(outfits.PACKED):
                to = os.path.join(self.home, "imports", secrets.token_hex(6))
                out += outfits.unpack(p, to)
            else:
                out.append(p)
        out = outfits.main_files(out)
        if not out:
            raise exchange.ExchangeError("ViceTools can bring in a .glb, .fbx, .obj, a VRChat .unitypackage, a Sims 4 .package, a Cyberpunk 2077 .archive, or a .zip, .7z or .rar with one of them.")
        return out

    def look_into(self, d: dict) -> dict:
        at = self.files_in(d)[0]
        up = self._upload_at(d["batch"]) if d.get("batch") else [str(d.get("path") or "")]
        src = up[0] if len(up) == 1 and up[0].lower().endswith(outfits.PACKED) else at  # what a download is called says more than the file in it
        return {"path": at, "name": outfits.tidy(outfits.plain_name(os.path.splitext(os.path.basename(src))[0])), "meshes": exchange.meshes_in(at, d.get("who") or "")}

    def bring_in(self, w: store.Work, d: dict) -> list[str]:
        at = str(d.get("path") or "")
        if not os.path.isfile(at):
            at = self.files_in(d)[0]
        meshes = [m for m in d.get("meshes") or [] if isinstance(m, str)] or [m["mesh"] for m in exchange.meshes_in(at, w.now["who"]) if not m["body"]]
        rows = exchange.load(at, meshes, self.body(w.now["who"]), d.get("how") or "auto", w.now["slot"] or d.get("slot") or None, d.get("colours") if isinstance(d.get("colours"), dict) else {})
        w.step("bringing in " + os.path.basename(at))
        slot = d.get("slot")
        if slot not in slots.ALL and not w.now["slot"]:  # what its own names and shape say, where they agree
            said = {m["slot"] for m in exchange.meshes_in(at, w.now["who"]) if m["mesh"] in meshes}
            slot = said.pop() if len(said) == 1 else ""
        if slot in slots.ALL and not w.now["slot"]:
            w.now["slot"] = slot
        for r in rows:
            p = w.add(r["name"], r["mesh"], r["picture"], r["bump"], r["look"])
            if r.get("layers"):
                layers.from_rows(w, p, r["layers"])
        w.save()
        return sorted({r["how"] for r in rows})

    def from_blender(self, w: store.Work) -> dict:
        """What the button in Blender sent: parts of the same name are changed, others are new."""
        at = os.path.join(w.folder, exchange.FROM_BLENDER)
        if not os.path.isfile(at):
            return {"got": 0}
        took = at + ".took.glb"
        os.replace(at, took)
        try:
            names = [m["mesh"] for m in exchange.meshes_in(took) if "(body, not part of the piece)" not in m["mesh"]]
            if not names:
                raise exchange.ExchangeError("Blender sent nothing but the body.")
            rows = exchange.load(took, names, self.body(w.now["who"]), "there", w.now["slot"] or None)
        finally:
            os.remove(took)
        w.step("the work in Blender")
        n = 0
        for r in rows:
            plain = re.sub(r"\.\d{3}$", "", r["name"])
            p = next((p for p in w.now["parts"] if p["name"] == r["name"]), None) or next((p for p in w.now["parts"] if p["name"] == plain and p.get("sent") != id(rows)), None)
            if p is None:
                w.add(r["name"], r["mesh"], r["picture"], r["bump"], r["look"])
            else:
                p["mesh"] = w.put_mesh(r["mesh"])
                p.pop("pattern", None)
                was = w.picture(p["picture"])
                if not np.array_equal(cloth.shown(was, p["look"]).shape, r["picture"].shape) or np.abs(cloth.shown(was, p["look"]).astype(int) - r["picture"]).mean() > 2:  # painted in Blender
                    if p.get("layers") and r["picture"].shape == was.shape:  # as a layer on top of the others
                        layers.painted_on(w, p, r["picture"], None, p["look"])
                    else:
                        _one_picture(p)
                        p["picture"] = w.put_picture(r["picture"])
                    p["look"], p["painted"] = {**p["look"], "dye": "", "light": 0.0}, True
            n += 1
        w.save()
        return {"got": n}

    def export(self, w: store.Work, q: dict) -> tuple[str, bytes, str]:
        kind = q.get("kind")
        rows = pack.rows_of(w, bump=kind != "obj")
        if q.get("part"):
            rows = [r for r in rows if r["id"] == q["part"]] or rows
        name = w.now["name"] + (f" {rows[0]['name']}" if q.get("part") and len(rows) == 1 and len(w.now["parts"]) > 1 else "")
        if kind == "obj":
            return pack.file_name(name, ".obj"), exchange.obj(rows).encode(), "text/plain"
        if kind == "glb":
            return pack.file_name(name, ".glb"), exchange.glb(rows, self.body(w.now["who"]), {"project": w.id, **pack.made_on(w)}, lead=q.get("body") == "1"), "model/gltf-binary"
        if kind == "pack":
            n, data = pack.write(w, self.body(w.now["who"]))
            return n, data, "application/zip"
        raise ValueError("not a kind of file")

    def send(self, w: store.Work) -> dict:
        """The project into JUNKYARD's list of mods."""
        name, data = pack.write(w, self.body(w.now["who"]))
        got = link.send(self.data, f"{w.id}{packs.ENDING}", data)
        return {**got, "size": len(data), "unseen": pack.unseen(w)}

    def blender(self, w: store.Work) -> dict:
        exe = exchange.find_blender(self.kept["blender"])
        if not exe:
            return {"none": True}
        rows = pack.rows_of(w)
        exchange.open_blender(exe, w.folder, exchange.glb(rows, self.body(w.now["who"]), {"project": w.id, **pack.made_on(w)}, lead=True))
        return {"open": True}

    def other(self, w: store.Work) -> store.Work:
        """The project again, made to fit the other lead."""
        here = self.body(w.now["who"])
        who = "jason" if w.now["who"] == "lucia" else "lucia"
        there = self.body(who)
        n = store.Work.new(self.data, f"{w.now['name']} ({who.title()})", who, there.real, **{k: w.now[k] for k in ("author", "version", "link", "note", "slot", "hide_skin", "from_game")})
        for p in w.now["parts"]:
            pic = w.picture(p["picture"])
            m = exchange.other_lead(w.mesh(p["mesh"]), pic, here, there, w.now["slot"] or None, p["name"])
            q = n.add(p["name"], m, pic, w.picture(p["bump_map"])[..., :3] if p["bump_map"] else None, p["look"])
            q["on"], q["painted"] = p["on"], True
            if p.get("layers"):
                for name in {x[k] for x in p["layers"] for k in ("mask", "picture") if x[k]} | ({p["under"]} if p.get("under") else set()):
                    shutil.copyfile(w.picture_path(name), n.picture_path(name))
                q["layers"], q["under"], q["wide"] = json.loads(json.dumps(p["layers"])), p.get("under", ""), p.get("wide") or round(cloth.scale_of(w.mesh(p["mesh"])), 3)
        n.save()
        return n

    def covers(self, w: store.Work) -> dict:
        """The skin that the piece covers, by itself: layer number -> regions."""
        b = self.body(w.now["who"])
        if b.region is None:
            return {"none": True}
        rows = [w.mesh(p["mesh"]) for p in w.now["parts"] if p["on"]]
        if not rows:
            return {"0": [], "1": []}
        m = M.join(rows)
        p = fitting.Prepared("", None, m.p, m.uv, m.f, np.zeros(len(m.p), int), np.zeros(len(m.f), int), m.names, m.bi, m.bw, [], [], [], np.zeros(len(m.f), bool))
        got = cover.hidden(b, cover.covered(b, p))
        return {str(i): sorted(int(r) + 1 for r in got.get(layer, ())) for i, layer in enumerate(cover.LAYERS[:2])}


def shared_open(data: str) -> bool:
    """Whether JUNKYARD is open."""
    try:
        return link.ask(data, "/api/ping?page=vicetools", wait=1.5) is not None
    except store.StoreError:
        return True


def _named(part_name: str, whole: str) -> str:
    n = re.sub(r"\+(hi|lo)\b.*$", "", str(part_name).split("/")[-1].split(".zdd")[0])
    return n if n and not n.startswith("mesh") else whole


def free_name(w: store.Work, name: str) -> str:
    have, base, n = {p["name"] for p in w.now["parts"]}, re.sub(r" \d+$", "", name), 2
    while name in have:
        name, n = f"{base} {n}", n + 1
    return name


def _one_picture(p: dict) -> None:
    """From here on the part has one picture and no layers."""
    p.pop("layers", None)
    p.pop("under", None)


class Handler(shared.Handler):
    app: App

    def _try(self, work) -> None:
        try:
            work()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except PLAIN as e:
            self._json({"error": shared._words(e)}, 400)
        except Exception as e:  # noqa: BLE001  (answered, and kept in the log)
            self.app.log(traceback.format_exc())
            self._json({"error": f"Something went wrong in ViceTools itself: {e}. The details are in log.txt in its data folder."}, 500)

    def _get(self, path: str, q: dict) -> None:
        a = self.app
        if path == "/api/ping":
            if q.get("page") != a.bye:
                a.bye = False
            return self._json({"ok": True, "asked": a.asked_for, "wanted": a.wanted})
        if path.startswith("/api/lib"):
            a.fresh()
            return self._library(path, q)
        if path == "/api/state":
            return self._json(a.state("again" in q))
        if path == "/api/body.bin":
            return self._send(200, a.body_data(q["who"] if q.get("who") in store.WHO else "lucia", q.get("pose", "")), "application/octet-stream")
        if path == "/api/files":
            return self._json(items.files(a.game(), q.get("q", "")))
        if path == "/api/raw":
            if not re.fullmatch(r"[a-z0-9_]{3,140}", q.get("name", "")):
                raise ValueError("not a model")
            name, data = items.raw(a.game(), q["name"])
            return self._file(data, "application/octet-stream", name)
        if path.startswith("/api/") and "id" in q:
            w = a.work_on(q["id"])
            if path == "/api/project":
                return self._json(a.page(w))
            if path == "/api/part.bin":
                return self._send(200, a.part_data(w, q["part"], q.get("pose", "")), "application/octet-stream")
            if path == "/api/weights.bin":
                return self._send(200, a.weights(w, q["part"], q.get("bone", "")), "application/octet-stream")
            if path == "/api/bones":
                m = w.mesh(w.part(q["part"])["mesh"])
                c = m.columns().sum(0)
                return self._json([{"name": m.names[i], "share": round(float(c[i] / max(c.sum(), 1e-9)), 4)} for i in np.argsort(-c)])
            if path in ("/api/layer.png", "/api/found.png"):  # one layer by itself, small; or where it is on the whole
                p = w.part(q["part"])
                x = next((x for x in p.get("layers") or [] if x["id"] == q.get("layer")), None)
                if x is None:
                    return self._send(404, b"Not here", "text/plain")
                return self._send(200, cloth.png(layers.seen(w, p, x) if path == "/api/layer.png" else layers.found(w, p, x)), "image/png", {"Cache-Control": "max-age=3600" if q.get("v") else "no-store"})
            if path == "/api/picture.png":
                with open(w.picture_path(q["name"]), "rb") as f:
                    return self._send(200, f.read(), "image/png", {"Cache-Control": "max-age=31536000, immutable"})
            if path == "/api/covered":
                return self._json(a.covers(w))
            if path == "/api/thumb.webp":
                at = os.path.join(w.folder, "picture.webp")
                if not os.path.isfile(at):
                    return self._send(404, b"Not here", "text/plain")
                with open(at, "rb") as f:
                    return self._send(200, f.read(), "image/webp")
            if path == "/api/export":
                name, data, kind = a.export(w, q)
                return self._file(data, kind, name)
            if path == "/api/texture":  # to save: as it is worked on, or as it is shown
                p = w.part(q["part"])
                img = w.picture(p["bump_map"] if q.get("what") == "bump" and p["bump_map"] else p["picture"])
                return self._file(cloth.png(cloth.shown(img, p["look"]) if q.get("what") == "shown" else img, 6), "image/png", pack.file_name(f"{w.now['name']} {p['name']}{' relief' if q.get('what') == 'bump' else ''}", ".png"))
            if path == "/api/blender":  # has Blender sent something?
                return self._json({"there": os.path.isfile(os.path.join(w.folder, exchange.FROM_BLENDER))})
        if path in ("/api/garment.glb", "/api/person.glb", "/api/body.glb", "/api/real", "/api/real.glb", "/api/real.webp"):  # a part of a person, as JUNKYARD makes them
            return super()._get(path, q)
        name = unquote(path).lstrip("/") or "index.html"
        root = shared.WEB if THEIRS.fullmatch(name) else WEB
        at = os.path.realpath(os.path.join(root, name))
        if not at.startswith(os.path.realpath(root) + os.sep) or not os.path.isfile(at):
            return self._send(404, b"Not here", "text/plain")
        kind = {".js": "text/javascript", ".json": "application/json", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".txt": "text/plain"}.get(os.path.splitext(at)[1]) or mimetypes.guess_type(at)[0] or "application/octet-stream"
        with open(at, "rb") as f:
            data = f.read()
        self._send(200, data, kind + ("; charset=utf-8" if kind.startswith(("text/", "application/json")) else ""), {"Cache-Control": "no-cache"})

    def do_POST(self):
        u, q = self.path.split("?", 1)[0], {}
        if u not in ("/api/shape", "/api/texture", "/api/thumb", "/api/shot"):
            return super().do_POST()
        from urllib.parse import parse_qs, urlsplit
        self.app.asked += 1
        q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query, keep_blank_values=True).items()}
        n = int(self.headers.get("Content-Length") or 0)
        if not self._allowed() or self.headers.get("X-JUNKYARD") != "1":
            self.close_connection = True
            return self._send(403, b"Open ViceTools from its own icon.", "text/plain; charset=utf-8")
        if n > 128 << 20:
            self.close_connection = True
            return self._json({"error": "That is too much at once."}, 413)
        data = self.rfile.read(n)

        def work():
            a = self.app
            w = a.work_on(q["id"])
            with w.lock:
                if u == "/api/shape":
                    a.shape(w, q["part"], data)
                elif u == "/api/texture":
                    a.picture(w, q, data)
                elif u == "/api/shot":
                    a.shot(w, q, data)
                else:
                    import io

                    from PIL import Image
                    with Image.open(io.BytesIO(data)) as im:
                        if im.format not in ("WEBP", "PNG") or max(im.size) > 1024:
                            raise ValueError("not a picture")
                        im.convert("RGBA").save(os.path.join(w.folder, "picture.webp"), "WEBP", quality=86)
                    return self._json({"ok": True})
                self._json({"project": a.page(w), **({"layer": q["made"]} if q.get("made") else {})})

        self._try(work)
        return None

    def _post(self, path: str, d: dict) -> None:
        a = self.app
        if path.startswith("/api/lib/"):
            a.fresh()
            return self._library_do(path, d)
        if path == "/api/show":
            a.show(d)
            return self._json({"ok": True})
        if path == "/api/new":
            w = a.new(d)
            return self._json({"project": a.page(w), "projects": store.rows(a.data), **({"how": a.how} if d.get("what") == "import" else {})})
        if path == "/api/look":
            return self._json(a.look_into(d))
        if path in ("/api/person", "/api/person/real"):  # someone from the player's own game, to see the piece on
            return self._json(a.person(d) if path == "/api/person" else a.real_person(d))
        if path in ("/api/garments", "/api/real/take", "/api/real/keep"):  # the library's models of clothes and their pictures, which JUNKYARD shows too
            a.fresh()
            return super()._post(path, d)
        if path == "/api/pick":
            return self._json({"path": shared.pick("picture" if d.get("what") == "picture" else "outfit")})
        if path == "/api/copy":
            return self._json({"id": store.copy(a.data, d["id"]), "projects": store.rows(a.data)})
        if path == "/api/delete":
            a.works.pop(d["id"], None)
            store.remove(a.data, d["id"])
            return self._json({"projects": store.rows(a.data)})
        if path == "/api/keep":
            if d.get("blender"):
                d["blender"] = system.is_blender(str(d["blender"]))
                if not d["blender"]:
                    raise ValueError(f"That isn't {'Blender.app' if system.MAC else system.program('blender')}.")
            a.keep(**{k: d[k] for k in ("blender", "model") if k in d})
            return self._json({"kept": a.kept, "blender": bool(exchange.find_blender(a.kept["blender"]))})
        if path == "/api/junkyard":
            link.start("JUNKYARD")
            return self._json({"ok": True})
        if path == "/api/open":
            if d.get("folder") == "project" and d.get("id"):
                at = a.work_on(d["id"]).folder
                system.show(at)
                return self._json({"ok": True})
            if d.get("link") in LINKS:
                import webbrowser
                webbrowser.open(d["link"])
                return self._json({"ok": True})
            raise ValueError("not a link of this app")
        if path == "/api/bye":
            a.bye = str(d.get("page") or "") or True
            return self._json({"ok": True})
        if path == "/api/quit":
            self._json({"ok": True})
            a.quit.set()
            return None
        if "id" not in d:
            return self._json({"error": "not here"}, 404)
        w = a.work_on(d["id"])
        with w.lock:
            more = {}
            if path == "/api/pattern":
                more["part"] = a.pattern(w, d)["id"]
            elif path == "/api/fabric":
                a.fabric(w, d)
            elif path == "/api/change":
                more["said"] = a.change(w, d)
            elif path == "/api/material":
                a.look(w, d)
            elif path == "/api/layers":
                more.update(a.layers(w, d))
            elif path == "/api/about":
                a.about(w, d)
            elif path == "/api/options":
                a.options(w, d)
            elif path == "/api/undo":
                more["said"] = w.back(bool(d.get("forward")))
            elif path == "/api/import":
                more["how"] = a.bring_in(w, d)
            elif path == "/api/from-blender":
                more.update(a.from_blender(w))
            elif path == "/api/check":
                return self._json(check.look(w, a.body(w.now["who"])))
            elif path == "/api/blender":
                return self._json(a.blender(w))
            elif path == "/api/send":
                return self._json(a.send(w))
            elif path == "/api/other-lead":
                n = a.other(w)
                return self._json({"project": a.page(n), "projects": store.rows(a.data)})
            else:
                return self._json({"error": "not here"}, 404)
            return self._json({"project": a.page(w), **more})


def serve(app: App, port: int = 0) -> ThreadingHTTPServer:
    handler = type("H", (Handler,), {"app": app})
    srv = shared.Service(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


address = shared.address
__all__ = ["App", "address", "bodies", "gltf", "serve", "sys", "__version__"]
