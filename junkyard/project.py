"""What the window remembers: the settings, the imported outfits and the swaps, each in a small JSON file."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import uuid

from . import fitting, people

WHO = ("lucia", "jason")


def data_folder() -> str:
    """The player's own things. Up to 0.19 the app was called VRC2GTAVI: whoever has a folder of that name keeps it, with all that is in it
    (mods know their files by where they are). tools/windows/update.py and "Update JUNKYARD.bat" look for it in the same way."""
    given = os.environ.get("JUNKYARD_DATA") or os.environ.get("VRC2GTAVI_DATA")
    if given:
        return given
    if os.name == "nt":
        top, name = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "JUNKYARD"
    elif sys.platform == "darwin":
        top, name = os.path.expanduser("~/Library/Application Support"), "JUNKYARD"
    else:
        top, name = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "junkyard"
    new, old = os.path.join(top, name), os.path.join(top, "VRC2GTAVI" if name.isupper() else "vrc2gtavi")
    return old if os.path.isdir(old) and not os.path.isdir(new) else new


class Project:
    """Mods (the imported outfits) and collections. A collection is a full set of choices: for each mod whether it is
    on, its priority, colour, shapes and edited materials, and which garments its pieces take the place of. One
    collection is in use; that is the one the window shows and installs."""

    def __init__(self, folder: str):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.lock = threading.RLock()
        self.settings = {"game": "", "vicerpf": "", "mods": "", "layer": "auto", "picked": "", "ran_with": "", "alert": "on", "six": ""}
        self.settings.update({k: v for k, v in self._read("settings.json").items() if k in self.settings and isinstance(v, str)})
        self.old_layer = self.settings["layer"]
        if not self.settings["picked"] and self.settings["layer"] == "victory":  # until 0.11.0 this stood there without anyone choosing it
            self.settings["layer"] = "auto"
        p = self._read("project.json")
        self.outfits = [o for o in p.get("outfits", []) if isinstance(o, dict) and o.get("id") and o.get("path")]
        rows = p.get("collections")
        if rows is None:  # 0.5.0 had one set of swaps and no collections
            mods = {}
            for o in self.outfits:
                own = next((s.get("variant") for s in p.get("swaps", []) if s.get("outfit") == o["id"] and s.get("variant")), "")
                mods[o["id"]] = {"model": o.pop("model", "") or "", "variant": o.pop("variant", "") or own}
            rows = [{"id": "first", "name": "My look", "mods": mods, "swaps": p.get("swaps", [])}]
        ids = {o["id"] for o in self.outfits}
        self.collections = []
        for c in rows:
            if isinstance(c, dict) and c.get("id"):
                self.collections.append({
                    **({"pack": c["pack"]} if isinstance(c.get("pack"), dict) else {}), "id": str(c["id"]), "name": str(c.get("name") or "Look")[:60],
                    "mods": {k: clean_settings(v) for k, v in (c.get("mods") or {}).items() if k in ids},
                    "swaps": [{k: v for k, v in s.items() if k != "variant"} for s in c.get("swaps", [])
                              if isinstance(s, dict) and s.get("outfit") in ids and s.get("who") in WHO]})
        if not self.collections:
            self.collections = [{"id": "first", "name": "My look", "mods": {}, "swaps": []}]
        self.current = p.get("current") if any(c["id"] == p.get("current") for c in self.collections) else self.collections[0]["id"]
        self.installed = p.get("installed") or None  # what the last install held
        self.past: list[str] = []  # the collections before each change since the app was opened, for Undo
        self.kept, self.changed_at = self._text(), 0.0

    def _read(self, name: str) -> dict:
        try:
            with open(os.path.join(self.folder, name), encoding="utf-8") as f:
                got = json.load(f)
            return got if isinstance(got, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):  # keep what can't be read, and start again
            try:
                os.replace(os.path.join(self.folder, name), os.path.join(self.folder, name + ".unreadable"))
            except OSError:
                pass
            return {}

    def _write(self, name: str, data: dict) -> None:
        at = os.path.join(self.folder, name)
        with open(at + ".new", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(at + ".new", at)

    # --- taking changes back ------------------------------------------------------------------------------------------

    def _text(self) -> str:
        return json.dumps({"outfits": sorted(o["id"] for o in self.outfits), "current": self.current, "collections": self.collections}, sort_keys=True)

    def _remember(self) -> None:
        """Keeps what was before this change. Changes that follow each other at once (a slider, "Place all") are one."""
        now = self._text()
        if now == self.kept:
            return
        was, new = json.loads(self.kept), json.loads(now)
        if was["outfits"] != new["outfits"]:
            self.past.clear()  # there is no way back to a mod that isn't here any more
        elif was["collections"] != new["collections"] and (time.monotonic() - self.changed_at > 1.2 or not self.past):
            self.past = [*self.past[-39:], self.kept]
        if was["collections"] != new["collections"]:
            self.changed_at = time.monotonic()
        self.kept = now

    def undo(self) -> bool:
        """The collections as they were before the last change."""
        with self.lock:
            if not self.past:
                return False
            was = json.loads(self.past.pop())
            self.collections, self.current = was["collections"], was["current"]
            self.kept, self.changed_at = self._text(), 0.0
            self.save()
            return True

    def undo_all(self) -> bool:
        """The collection as it was installed last; without an install, with none of its swaps."""
        with self.lock:
            look = (self.installed or {}).get("look")
            ids = {o["id"] for o in self.outfits}
            if look:
                if any(c["id"] == look["id"] for c in self.collections):
                    self.current = look["id"]
                self.collection["mods"].update({k: clean_settings(v) for k, v in look["mods"].items() if k in ids})
                self.swaps = [s for s in json.loads(json.dumps(look["swaps"])) if s["outfit"] in ids]
            else:
                self.swaps = []
            self.changed_at = 0.0
            n = len(self.past)
            self.save()
            return len(self.past) > n

    def look(self) -> dict:
        """The collection in use, to be kept with an install."""
        c = self.collection
        return json.loads(json.dumps({"id": c["id"], "name": c["name"], "mods": {o["id"]: self.mod(o["id"]) for o in self.outfits}, "swaps": c["swaps"]}))

    def changes(self) -> list[dict]:
        """What is different from the last install, for the player to read: [{"do", "piece", "to", "who", "id" or "mod"}]."""
        look = (self.installed or {}).get("look") or {"id": self.current, "mods": {}, "swaps": []}
        key = lambda s: (s["outfit"], s.get("model") or "", s["mesh"], s["who"])  # noqa: E731
        was, now, out = {key(s): s for s in look["swaps"]}, {key(s): s for s in self.swaps}, []
        row = lambda do, s, **k: out.append({"do": do, "piece": s.get("piece") or s["mesh"], "to": s.get("gta") or "", "who": s["who"], **k})  # noqa: E731
        for k, s in now.items():
            o = was.get(k)
            if o is None:
                row("on", s, id=s["id"])
            elif (o.get("gta_model") or o["garment"]) != (s.get("gta_model") or s["garment"]):
                row("moved", s, id=s["id"])
            elif bool(o.get("on")) != bool(s.get("on")):
                row("switched on" if s.get("on") else "switched off", s, id=s["id"])
            elif any((o.get(x) or None) != (s.get(x) or None) for x in ("fit", "adjust", "items", "wearers")):
                row("changed", s, id=s["id"])
        for k, s in was.items():
            if k not in now:
                row("off", s)
        used = {s["outfit"] for s in self.swaps}
        for o in self.outfits:
            if self.installed and look.get("mods") and o["id"] in used and o["id"] in look["mods"] and clean_settings(look["mods"][o["id"]]) != clean_settings(self.mod(o["id"])):
                out.append({"do": "settings", "piece": o["name"], "to": "", "who": "", "mod": o["id"]})
        return out

    def save(self) -> None:
        with self.lock:
            self._remember()
            self._write("project.json", {"version": 2, "outfits": self.outfits, "collections": self.collections, "current": self.current, "installed": self.installed})

    def note_renders(self, folder: str) -> None:
        """Where the 3D pictures of the game's characters and hair are (render.py)."""
        self._write("renders.json", {"folder": folder})

    def renders(self) -> str:
        return str(self._read("renders.json").get("folder") or "")

    def save_settings(self) -> None:
        with self.lock:
            self._write("settings.json", self.settings)

    # --- collections -------------------------------------------------------------------------------------------------

    @property
    def collection(self) -> dict:
        return next(c for c in self.collections if c["id"] == self.current)

    @property
    def swaps(self) -> list[dict]:
        return self.collection["swaps"]

    @swaps.setter
    def swaps(self, rows: list[dict]) -> None:
        self.collection["swaps"] = rows

    def change_collection(self, do: str, cid: str = "", name: str = "") -> None:
        with self.lock:
            name = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
            c = next((c for c in self.collections if c["id"] == (cid or self.current)), None)
            if c is None:
                raise KeyError("that collection isn't there any more")
            if do == "use":
                self.current = c["id"]
            elif do in ("new", "copy"):
                n = json.loads(json.dumps(c)) if do == "copy" else {"mods": {}, "swaps": []}
                if do == "new":  # the same mods, on, with nothing placed yet
                    n["mods"] = {k: clean_settings({x: v.get(x) for x in ("model", "variant")}) for k, v in c["mods"].items()}
                n["id"], n["name"] = uuid.uuid4().hex[:8], self._free_name(name or (c["name"] if do == "copy" else "New look"))
                for s in n["swaps"]:
                    s["id"] = uuid.uuid4().hex[:8]
                self.collections.append(n)
                self.current = n["id"]
            elif do == "rename":
                if name and name != c["name"]:
                    c["name"] = self._free_name(name)
            elif do == "delete":
                if len(self.collections) == 1:
                    raise ValueError("This is your only collection. Make another one first.")
                self.collections.remove(c)
                if self.current == c["id"]:
                    self.current = self.collections[0]["id"]
            else:
                raise ValueError("not something to do with a collection")
            self.save()

    def _free_name(self, name: str) -> str:
        have, n, out = {c["name"].lower() for c in self.collections}, 2, name
        while out.lower() in have:
            out, n = f"{name} {n}", n + 1
        return out

    # --- mods --------------------------------------------------------------------------------------------------------

    def outfit(self, oid: str) -> dict:
        o = next((o for o in self.outfits if o["id"] == oid), None)
        if o is None:
            raise KeyError("that mod isn't in your list any more")
        return o

    def mod(self, oid: str, collection: dict | None = None) -> dict:
        """A mod's settings in the collection."""
        c = collection or self.collection
        if oid not in c["mods"]:
            c["mods"][oid] = clean_settings({})
        return c["mods"][oid]

    def chosen(self, oid: str) -> dict:
        """What a mod's settings come to: its own, over the options picked in each of its groups. -> {"materials", "shapes", "off": meshes}"""
        m, o = self.mod(oid), self.outfit(oid)
        out = {"materials": {n: {"hide": True} for n in o.get("hidden") or []}, "shapes": {}, "off": set()}
        for g in o.get("groups") or []:
            for n in m["options"].get(g["name"], g["start"]):
                x = next((x for x in g["options"] if x["name"] == n), None)
                if x is None:
                    continue
                for k, v in x["materials"].items():
                    e = over(out["materials"].get(k), v)
                    if e.pop("show", None):  # a part that is only there with this option
                        e.pop("hide", None)
                    out["materials"][k] = e
                out["shapes"].update(x["shapes"])
                out["off"] |= set(x["off"])
        for k, v in m["materials"].items():
            out["materials"][k] = over(out["materials"].get(k), v)
        out["shapes"].update(m["shapes"])
        return out

    def add_outfit(self, path: str, again: bool = False, **more) -> dict:
        """again: a second mod from the same file (other colours, other garments)."""
        path = os.path.abspath(path)
        with self.lock:
            if not again:
                for o in self.outfits:
                    if os.path.normcase(o["path"]) == os.path.normcase(path):
                        return o
            base = os.path.basename(path)
            name = re.sub(r"[_]+", " ", more.pop("name", "") or (base if os.path.isdir(path) else os.path.splitext(base)[0])).strip()
            o = {"id": uuid.uuid4().hex[:8], "path": path, "name": name or "Outfit", **more}
            self.outfits.append(o)
            self.save()
            return o

    def copy_outfit(self, oid: str) -> dict:
        with self.lock:
            old = self.outfit(oid)
            have, n = {o["name"] for o in self.outfits}, 2
            while f"{old['name']} ({n})" in have:
                n += 1
            o = self.add_outfit(old["path"], again=True, **json.loads(json.dumps({k: v for k, v in old.items() if k in ("folder", "note", "sha256", "author", "modversion", "groups", "hidden", "from_game", "game")})))
            o["name"] = f"{old['name']} ({n})"
            for c in self.collections:
                if oid in c["mods"]:
                    c["mods"][o["id"]] = json.loads(json.dumps(c["mods"][oid]))
            self.save()
            return o

    def set_mod(self, oid: str, d: dict) -> dict:
        """Change a mod's name, folder and note, or (in `settings`) its choices in the collection in use."""
        with self.lock:
            o = self.outfit(oid)
            for k, most in (("name", 120), ("folder", 60), ("note", 2000), ("author", 80), ("modversion", 20)):
                if k in d:
                    v = str(d[k] or "").strip()[:most]
                    if k == "name" and not v:
                        continue
                    o[k] = v
            new = d.get("settings")
            if isinstance(new, dict):
                now = self.mod(oid)
                parts = ("shapes", "materials", "colours", "options")
                merged = {**now, **{k: v for k, v in new.items() if k not in parts}}
                for k in parts:  # one slider, material or piece at a time; null puts it back
                    if isinstance(new.get(k), dict):
                        merged[k] = {n: v for n, v in {**now[k], **new[k]}.items() if v is not None}
                for g in (o.get("groups") or []) if isinstance(new.get("options"), dict) else []:  # an option can bring one of the outfit's own colours: chosen with it, and still free to change after
                    x = next((x for x in g["options"] if g["type"] == "one" and [x["name"]] == new["options"].get(g["name"])), {})
                    if x.get("variant") and "variant" not in new:
                        merged["variant"] = x["variant"]
                    merged["colours"] = {**merged["colours"], **{k: v for k, v in (x.get("colours") or {}).items() if k not in (new.get("colours") or {})}}
                self.collection["mods"][oid] = clean_settings(merged)
            self.save()
            return o

    def edit_options(self, oid: str, d: dict) -> None:
        """A mod's option groups. An option holds how the mod looked when it was made: dyes, pictures, hidden parts, sliders, pieces that are
        switched off and, in a group where one is chosen, which of the outfit's own colours it had."""
        with self.lock:
            o, do = self.outfit(oid), str(d.get("do"))
            gs = o.setdefault("groups", [])
            text = lambda k, most: re.sub(r"\s+", " ", str(d.get(k) or "")).strip()[:most]  # noqa: E731
            g, name = next((g for g in gs if g["name"] == d.get("group")), None), text("name", 80)
            sets = [c["mods"][oid]["options"] for c in self.collections if oid in c["mods"]]
            if do == "group":
                if not name or any(x["name"] == name for x in gs):
                    raise ValueError("Give the group a name that no other group has.")
                if len(gs) >= 20:
                    raise ValueError("A mod can have up to 20 groups.")
                gs.append({"name": name, "type": "many" if d.get("type") == "many" else "one", "options": [], "start": []})
                return self.save()
            if g is None:
                raise ValueError("That group isn't there any more.")
            x = next((x for x in g["options"] if x["name"] == d.get("option")), None)
            if do == "remove_group":
                gs.remove(g)
                for s in sets:
                    s.pop(g["name"], None)
            elif do == "rename_group":
                if name and not any(y["name"] == name for y in gs):
                    for s in sets:
                        if g["name"] in s:
                            s[name] = s.pop(g["name"])
                    g["name"] = name
            elif do == "type":
                g["type"], g["start"] = "many" if d.get("type") == "many" else "one", []
                if g["type"] == "one":
                    g["start"] = [y["name"] for y in g["options"][:1]]
                for s in sets:
                    s.pop(g["name"], None)
            elif do == "add":
                if len(g["options"]) >= 60:
                    raise ValueError("A group can have up to 60 options.")
                n, k, base = name or f"Option {len(g['options']) + 1}", 2, name or "Option"
                while any(y["name"] == n for y in g["options"]):
                    n, k = f"{base} {k}", k + 1
                x = {"name": n, "note": "", "shot": clean_shot(d.get("shot")), **self._looks(oid, g, plain=d.get("plain") is True)}
                g["options"].append(x)
                if g["type"] == "one" and not g["start"]:
                    g["start"] = [n]
                m, now = self.mod(oid), self.mod(oid)["options"]
                if d.get("plain") is True and (m["materials"] or m["shapes"]):
                    now.setdefault(g["name"], [y for y in g["start"] if y != n])  # what is being worked on stays on the stage
                    return self.save()
                now[g["name"]] = [n] if g["type"] == "one" else [y for y in now.get(g["name"], g["start"]) if y != n] + [n]
            elif x is None:
                raise ValueError("That option isn't there any more.")
            elif do == "again":
                x.update({"materials": {}, "shapes": {}, "off": [], **self._looks(oid, g)})
                if clean_shot(d.get("shot")):
                    x["shot"] = clean_shot(d["shot"])
            elif do == "remove":
                g["options"].remove(x)
                g["start"] = [n for n in g["start"] if n != x["name"]] or ([g["options"][0]["name"]] if g["type"] == "one" and g["options"] else [])
                for s in sets:
                    if g["name"] in s:
                        s[g["name"]] = [n for n in s[g["name"]] if n != x["name"]]
                        if g["type"] == "one" and not s[g["name"]]:
                            s.pop(g["name"])
            elif do == "rename":
                if name and not any(y["name"] == name for y in g["options"]):
                    for rows in (g["start"], *(s[g["name"]] for s in sets if g["name"] in s)):
                        rows[:] = [name if n == x["name"] else n for n in rows]
                    x["name"] = name
            elif do == "note":
                x["note"] = text("note", 300)
            elif do == "shot":
                x["shot"] = clean_shot(d.get("shot"))
            elif do == "start":
                g["start"] = [x["name"]] if g["type"] == "one" else [n for n in g["start"] if n != x["name"]] + ([x["name"]] if d.get("on") else [])
            else:
                raise ValueError("not something to do with an option")
            self.save()

    def _looks(self, oid: str, g: dict, plain: bool = False) -> dict:
        """How a mod looks now, as an option of this group: its own changes, over the option that is picked in the group. They belong to the option
        from here on, so the mod's own are cleared. plain: the outfit as it is; what was changed stays with the mod."""
        m, o = self.mod(oid), self.outfit(oid)
        out = {"materials": {}, "shapes": {}, "off": []}
        if g["type"] == "one" and not plain:
            for x in g["options"]:
                if x["name"] in m["options"].get(g["name"], g["start"]):
                    out = json.loads(json.dumps({k: x.get(k) or v for k, v in out.items()}))
        if not plain:
            for k, v in m["materials"].items():
                out["materials"][k] = over(out["materials"].get(k), v)
            out["shapes"].update(m["shapes"])
            for s in self.swaps:
                if s["outfit"] == oid and not s.get("on"):
                    out["off"] += [s["mesh"]] if s["mesh"] not in out["off"] else []
                    s["on"] = True  # the option switches it off now
        if g["type"] == "one" and not o.get("vt"):
            out |= {k: v for k, v in (("variant", m["variant"]), ("colours", dict(m["colours"]))) if v}
        if not plain:
            m["materials"], m["shapes"] = {}, {}
        return out

    def remove_outfit(self, oid: str) -> None:
        with self.lock:
            self.outfits = [o for o in self.outfits if o["id"] != oid]
            for c in self.collections:
                c["mods"].pop(oid, None)
                c["swaps"] = [s for s in c["swaps"] if s["outfit"] != oid]
            self.save()

    # --- swaps -------------------------------------------------------------------------------------------------------

    def put_swap(self, d: dict) -> dict:
        """Add a swap, or change the one with its id. Two pieces of one mod can't be on the same garment: the newest
        stays. Pieces of different mods can; the mods' priorities say which one shows (`effective`)."""
        with self.lock:
            old = next((s for s in self.swaps if s["id"] == d.get("id")), None)
            if old is None and d.get("id") and not d.get("outfit"):  # a change to one that was taken back meanwhile
                raise KeyError("that swap isn't there any more")
            s = dict(old or {"id": uuid.uuid4().hex[:8], "on": True, "adjust": {}, "model": "", "fit": None})
            for k in ("outfit", "model", "mesh", "who", "garment", "gta", "gta_model", "slot", "piece"):
                if k in d:
                    if not isinstance(d[k], str) or len(d[k]) > 600:
                        raise ValueError(f"{k} isn't text")
                    s[k] = d[k]
            if "fit" in d:
                s["fit"] = d["fit"] if isinstance(d["fit"], str) else None
            if "items" in d:
                s["items"] = [i.lower() for i in d["items"] if isinstance(i, str) and re.fullmatch(r"[0-9a-fA-F]{8}", i)]
            if "wearers" in d:  # characters whose own file gets the piece's colours too: [the game's model, name]
                rows = [w for w in d["wearers"] if isinstance(w, (list, tuple)) and len(w) == 2 and all(isinstance(x, str) for x in w)] if isinstance(d["wearers"], list) else []
                s["wearers"] = [[m, n[:60]] for m, n in dict(w for w in rows if people.MODEL.fullmatch(w[0])).items()][:40]
            if "adjust" in d:
                s["adjust"] = clean_adjust(d["adjust"])
            if "on" in d:
                s["on"] = bool(d["on"])
            self.outfit(s.get("outfit", ""))
            if s.get("who") not in WHO or not s.get("items") or not s.get("garment") or "mesh" not in s:
                raise ValueError("a swap needs a piece and a garment")
            gone = lambda o: o["outfit"] == s["outfit"] and place(o) == place(s)  # noqa: E731
            rows = [o for o in self.swaps if o["id"] == s["id"] or not gone(o)]
            self.swaps = [s if o["id"] == s["id"] else o for o in rows] + ([] if old else [s])
            self.save()
            return s

    def remove_swap(self, sid: str) -> None:
        with self.lock:
            self.swaps = [s for s in self.swaps if s["id"] != sid]
            self.save()

    def effective(self) -> list[dict]:
        """Every swap of the collection: whether it shows in the game, and which one shows instead of it."""
        rank = {}
        for n, s in enumerate(self.swaps):
            m = self.mod(s["outfit"])
            rank[s["id"]] = (m["priority"], n) if s.get("on") and m["on"] and s["mesh"] not in self.chosen(s["outfit"])["off"] else None
        best: dict = {}
        for s in self.swaps:
            r = rank[s["id"]]
            if r is not None and (place(s) not in best or r > rank[best[place(s)]]):
                best[place(s)] = s["id"]
        return [{"id": s["id"], "shows": best.get(place(s)) == s["id"], "off": rank[s["id"]] is None,
                 "by": best.get(place(s)) if best.get(place(s)) != s["id"] and rank[s["id"]] is not None else None,
                 "over": [o["id"] for o in self.swaps if o["id"] != s["id"] and best.get(place(s)) == s["id"] and place(o) == place(s) and rank[o["id"]] is not None]}
                for s in self.swaps]

    def showing(self) -> list[dict]:
        ids = {e["id"] for e in self.effective() if e["shows"]}
        return [s for s in self.swaps if s["id"] in ids]

    def signature(self) -> str:
        """What would be in the game now, as text: whether the installed mod is up to date."""
        rows = []
        for s in self.showing():
            m = {**self.mod(s["outfit"]), **self.chosen(s["outfit"])}
            made = self.outfit(s["outfit"]).get("made")  # ViceTools' count of what was sent
            rows.append({**{k: s.get(k) for k in ("outfit", "model", "mesh", "who", "items", "fit", "adjust")}, **{k: m[k] for k in ("variant", "shapes", "materials")}, **({"made": made} if made else {}),
                         **({"colour": m["colours"][s["mesh"]]} if s["mesh"] in m["colours"] else {}), **({"wearers": sorted(w[0] for w in s["wearers"])} if s.get("wearers") else {})})
        return json.dumps(sorted(rows, key=lambda r: json.dumps(r, sort_keys=True)), sort_keys=True)


def place(s: dict) -> tuple:
    """What a swap changes in the game: one garment model of one lead."""
    return s["who"], s.get("gta_model") or s["garment"]


def clean_settings(d) -> dict:
    """A mod's settings with only what is known, inside its limits."""
    d = d if isinstance(d, dict) else {}
    num = lambda v, lo, hi, or_: min(max(float(v), lo), hi) if isinstance(v, (int, float)) and v == v else or_  # noqa: E731
    out = {"on": d.get("on") is not False, "priority": int(num(d.get("priority"), -999, 999, 0)),
           "model": d["model"][:600] if isinstance(d.get("model"), str) else "", "variant": d["variant"][:600] if isinstance(d.get("variant"), str) else "",
           "shapes": {}, "materials": {}, "colours": {}, "options": {}}
    for k, v in (d.get("options") or {}).items() if isinstance(d.get("options"), dict) else ():
        if isinstance(v, list) and isinstance(k, str) and len(k) <= 80:
            out["options"][k] = [x[:80] for x in v if isinstance(x, str)][:60]
    for k, v in (d.get("colours") or {}).items() if isinstance(d.get("colours"), dict) else ():
        if isinstance(v, str) and len(v) <= 100 and len(k) <= 600:
            out["colours"][k] = v
    for k, v in (d.get("shapes") or {}).items() if isinstance(d.get("shapes"), dict) else ():
        if isinstance(v, (int, float)) and len(k) <= 200:
            out["shapes"][k] = round(num(v, 0, 1.5, 0), 3)
    for k, v in (d.get("materials") or {}).items() if isinstance(d.get("materials"), dict) else ():
        if not isinstance(v, dict) or len(k) > 200:
            continue
        m = {}
        if v.get("hide"):
            m["hide"] = True
        elif v.get("show"):
            m["show"] = True
        if isinstance(v.get("dye"), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v["dye"]):
            m["dye"] = v["dye"].lower()
            m["amount"] = round(num(v.get("amount"), 0, 1, 1.0), 2)
        if num(v.get("light"), -1, 1, 0):
            m["light"] = round(num(v.get("light"), -1, 1, 0), 2)
        if isinstance(v.get("picture"), str) and re.fullmatch(r"[0-9a-f]{16}\.png", v["picture"]):
            m["picture"] = v["picture"]
        if isinstance(v.get("paints"), dict):
            p = {a: c.lower() for a, c in v["paints"].items() if isinstance(a, str) and re.fullmatch(r".{0,120}/\d{1,2}", a) and isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)}
            if p:
                m["paints"] = dict(list(p.items())[:400])
        if m:
            out["materials"][k] = m
    return out


def over(old: dict | None, new: dict) -> dict:
    """One edit of a material over another. Its paints count one by one."""
    out = {**(old or {}), **new}
    if (old or {}).get("paints") and new.get("paints"):
        out["paints"] = {**old["paints"], **new["paints"]}
    return out


def clean_shot(name) -> str:
    """The name of a picture to look at: of an option, or a pack's cover."""
    return name if isinstance(name, str) and re.fullmatch(r"[0-9a-f]{16}\.(?:png|webp)", name) else ""


def clean_groups(rows) -> list[dict]:
    """A mod's option groups, as its maker wrote them into a pack: pick one of them, or any number."""
    out = []
    for g in rows[:20] if isinstance(rows, list) else []:
        if not isinstance(g, dict) or not isinstance(g.get("name"), str) or not g["name"].strip() or any(x["name"] == g["name"].strip()[:80] for x in out):
            continue
        many, options = g.get("type") == "many", []
        for x in g["options"][:60] if isinstance(g.get("options"), list) else []:
            if not isinstance(x, dict) or not isinstance(x.get("name"), str) or not x["name"].strip() or any(y["name"] == x["name"].strip()[:80] for y in options):
                continue
            s = clean_settings({k: x.get(k) for k in ("materials", "shapes", "variant", "colours")})
            options.append({"name": x["name"].strip()[:80], "note": str(x.get("note") or "")[:300], "shot": clean_shot(x.get("shot")), "materials": s["materials"], "shapes": s["shapes"],
                            **{k: s[k] for k in ("variant", "colours") if s[k]}, "off": [y for y in x["off"] if isinstance(y, str) and len(y) <= 200][:60] if isinstance(x.get("off"), list) else []})
        if options:
            names = [x["name"] for x in options]
            start = [n for n in g["start"] if n in names] if isinstance(g.get("start"), list) else []
            out.append({"name": g["name"].strip()[:80], "type": "many" if many else "one", "options": options, "start": start if many else (start or names)[:1]})
    return out


def clean_adjust(d) -> dict:
    """Only the values that differ from the automatic fit."""
    a, base = fitting.Adjust.of(d if isinstance(d, dict) else {}), fitting.Adjust()
    return {k: v for k, v in vars(a).items() if v != getattr(base, k)}
