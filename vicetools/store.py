"""ViceTools' own files: the projects, each a folder of its parts, pictures and one page that says how they belong together.

Meshes and pictures are never written over: each is kept under a name made from its contents, and a project is one small page (project.json)
that names them. So an earlier page is an earlier state of the whole project, and undo is putting it back.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import threading
import time
import uuid

import numpy as np
from PIL import Image

from junkyard import project, slots

from .mesh import Mesh, normals  # noqa: F401

STEPS = 60  # of undo
SIDE = 2048  # the most of a part's picture: what the game's spare picture holds
WHO = project.WHO


class StoreError(ValueError):
    pass


def home(data: str) -> str:
    """ViceTools' folder in JUNKYARD's data folder."""
    return os.path.join(data, "ViceTools")


def _folder(data: str, pid: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{12}", str(pid)):
        raise StoreError("not a project")
    return os.path.join(home(data), "projects", pid)


def there(data: str, pid: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{12}", str(pid))) and os.path.isfile(os.path.join(_folder(data, pid), "project.json"))


def rows(data: str) -> list[dict]:
    """Every project, the last changed first."""
    out, top = [], os.path.join(home(data), "projects")
    for n in os.listdir(top) if os.path.isdir(top) else []:
        try:
            with open(os.path.join(top, n, "project.json"), encoding="utf-8") as f:
                d = json.load(f)["now"]
            out.append({"id": n, "name": d["name"], "who": d["who"], "changed": d["changed"], "parts": len(d["parts"]), "picture": os.path.isfile(os.path.join(top, n, "picture.webp"))})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(out, key=lambda r: -r["changed"])


LOOK = {"dye": "", "amount": 1.0, "light": 0.0, "bump": 0.0, "inside": True, "holes": False}


class Work:
    """One project that is open."""

    def __init__(self, data: str, pid: str):
        self.data, self.id, self.folder = data, pid, _folder(data, pid)
        self.lock = threading.RLock()
        try:
            with open(os.path.join(self.folder, "project.json"), encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError) as e:
            raise StoreError("That project can't be opened. Its file is missing or damaged.") from e
        self.now, self.past, self.next = got["now"], got.get("past", []), got.get("next", [])
        self._meshes: dict[str, Mesh] = {}

    # --- making one --------------------------------------------------------------------------------------------------

    @classmethod
    def new(cls, data: str, name: str, who: str = "lucia", real: bool = False, **more) -> "Work":
        pid = uuid.uuid4().hex[:12]
        at = _folder(data, pid)
        for d in ("parts", "pictures"):
            os.makedirs(os.path.join(at, d))
        now = {"name": clean(name, 120) or "New piece", "who": who if who in WHO else "lucia", "real": bool(real), "author": "", "version": "1.0", "link": "", "note": "", "made": int(time.time()),
               "changed": time.time(), "slot": "", "garment": None, "hide_skin": True, "skin": "", "parts": [], "groups": [], "from_game": False, **more}
        with open(os.path.join(at, "project.json"), "w", encoding="utf-8") as f:
            json.dump({"now": now}, f, ensure_ascii=False)
        return cls(data, pid)

    def _write(self) -> None:
        at = os.path.join(self.folder, "project.json")
        with open(at + ".new", "w", encoding="utf-8") as f:
            json.dump({"now": self.now, "past": self.past, "next": self.next}, f, ensure_ascii=False)
        os.replace(at + ".new", at)

    def step(self, what: str = "", same: str = "") -> dict:
        """Before a change: keep how it is now. same: changes that belong together (one slider being dragged) are one step."""
        with self.lock:
            last = self.past[-1] if self.past else None
            if not (same and last and last.get("same") == same and time.time() - last["at"] < 20):
                self.past.append({"what": what, "same": same, "at": time.time(), "page": json.loads(json.dumps(self.now))})
                self.past = self.past[-STEPS:]
            else:
                last["at"] = time.time()
            self.next = []
            return self.now

    def save(self) -> None:
        with self.lock:
            self.now["changed"] = time.time()
            self._write()

    def back(self, forward: bool = False) -> str:
        with self.lock:
            a, b = (self.next, self.past) if forward else (self.past, self.next)
            if not a:
                return ""
            s = a.pop()
            b.append({"what": s["what"], "same": "", "at": time.time(), "page": self.now})
            self.now = s["page"]
            self.save()
            return s["what"] or "the last change"

    def tidy(self) -> None:
        """Take away files that neither this state nor any kept step names."""
        text = json.dumps([self.now, self.past, self.next])
        for d in ("parts", "pictures"):
            for n in os.listdir(os.path.join(self.folder, d)):
                if n.split(".")[0] not in text:
                    try:
                        os.remove(os.path.join(self.folder, d, n))
                    except OSError:
                        pass

    # --- its parts ---------------------------------------------------------------------------------------------------

    def part(self, pid: str) -> dict:
        got = next((p for p in self.now["parts"] if p["id"] == pid), None)
        if got is None:
            raise StoreError("That part isn't there any more.")
        return got

    def put_mesh(self, m: Mesh) -> str:
        m = m.compact()
        if not len(m.f):
            raise StoreError("There is nothing left of the piece.")
        b = io.BytesIO()
        np.savez_compressed(b, p=m.p.astype(np.float32), f=m.f.astype(np.uint32), uv=m.uv.astype(np.float32), names=np.array(m.names), bi=m.bi.astype(np.uint16), bw=m.bw.astype(np.float32))
        h = hashlib.sha256(m.p.astype(np.float32).tobytes() + m.f.tobytes() + m.uv.astype(np.float32).tobytes() + m.bi.tobytes() + m.bw.astype(np.float32).tobytes() + "|".join(m.names).encode()).hexdigest()[:20]
        at = os.path.join(self.folder, "parts", h + ".npz")
        if not os.path.isfile(at):
            with open(at + ".new", "wb") as f:
                f.write(b.getvalue())
            os.replace(at + ".new", at)
        return h

    def mesh(self, h: str) -> Mesh:
        with self.lock:
            if h not in self._meshes:
                if not re.fullmatch(r"[0-9a-f]{20}", h):
                    raise StoreError("not a mesh")
                with np.load(os.path.join(self.folder, "parts", h + ".npz")) as z:
                    self._meshes[h] = Mesh(z["p"], z["f"], z["uv"], [str(n) for n in z["names"]], z["bi"], z["bw"])
                while len(self._meshes) > 24:
                    self._meshes.pop(next(iter(self._meshes)))
            return self._meshes[h]

    def put_picture(self, rgba: np.ndarray | bytes, most: int = SIDE) -> str:
        """A picture, kept as PNG. -> its name"""
        if isinstance(rgba, (bytes, bytearray)):
            try:
                with Image.open(io.BytesIO(rgba)) as im:
                    im.load()
                    im = im.convert("RGBA")
            except Exception as e:  # noqa: BLE001  (Pillow has many ways to say no)
                raise StoreError("That isn't a picture that can be read. Use a PNG, JPG, TGA, BMP or WEBP.") from e
        else:
            im = Image.fromarray(rgba if rgba.shape[2] == 4 else np.dstack([rgba, np.full(rgba.shape[:2], 255, np.uint8)]))
        if max(im.size) > most:
            im.thumbnail((most, most), Image.LANCZOS)
        a = np.asarray(im)
        h = hashlib.sha256(str(a.shape).encode() + a.tobytes()).hexdigest()[:20]
        at = os.path.join(self.folder, "pictures", h + ".png")
        if not os.path.isfile(at):
            (im.convert("RGB") if a[..., 3].min() == 255 else im).save(at + ".new", "PNG", compress_level=2)
            os.replace(at + ".new", at)
        return h

    def picture_path(self, h: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{20}", str(h)):
            raise StoreError("not a picture")
        return os.path.join(self.folder, "pictures", h + ".png")

    def picture(self, h: str) -> np.ndarray:
        with Image.open(self.picture_path(h)) as im:
            return np.asarray(im.convert("RGBA"))

    def add(self, name: str, m: Mesh, picture=None, bump=None, look: dict | None = None, **more) -> dict:
        """A new part. picture: (h, w, 3 or 4) or None for plain cloth; bump: its relief as a normal map."""
        with self.lock:
            have = {p["name"] for p in self.now["parts"]}
            name, n, base = clean(name, 60) or "Part", 2, clean(name, 60) or "Part"
            while name in have:
                name, n = f"{base} {n}", n + 1
            if picture is None:
                picture = np.full((64, 64, 3), 205, np.uint8)
            p = {"id": uuid.uuid4().hex[:8], "name": name, "on": True, "mesh": self.put_mesh(m), "picture": self.put_picture(picture), "bump_map": self.put_picture(bump) if bump is not None else "",
                 "look": {**LOOK, **(look or {})}, **more}
            self.now["parts"].append(p)
            return p


def clean(text, most: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f]", " ", str(text or ""))).strip()[:most]


def clean_look(d: dict, old: dict) -> dict:
    out = {**LOOK, **old}
    num = lambda v, lo, hi: round(min(max(float(v), lo), hi), 3)  # noqa: E731
    if "dye" in d:
        out["dye"] = d["dye"].lower() if isinstance(d["dye"], str) and re.fullmatch(r"#[0-9a-fA-F]{6}", d["dye"]) else ""
    for k, lo, hi in (("amount", 0, 1), ("light", -1, 1), ("bump", 0, 3)):
        if isinstance(d.get(k), (int, float)):
            out[k] = num(d[k], lo, hi)
    for k in ("inside", "holes"):
        if k in d:
            out[k] = bool(d[k])
    return out


def clean_garment(d) -> dict | None:
    """The garment of the game that the piece takes the place of."""
    if not isinstance(d, dict) or not isinstance(d.get("garment"), str) or not isinstance(d.get("items"), list):
        return None
    items = [i.lower() for i in d["items"] if isinstance(i, str) and re.fullmatch(r"[0-9a-fA-F]{8}", i)]
    return {"garment": d["garment"][:200], "gta": str(d.get("gta") or "")[:200], "gta_model": str(d.get("gta_model") or "")[:200], "items": items, "slot": str(d.get("slot") or "")[:60]} if items else None


def copy(data: str, pid: str) -> str:
    """A second project like this one."""
    new = uuid.uuid4().hex[:12]
    shutil.copytree(_folder(data, pid), _folder(data, new))
    w = Work(data, new)
    have, name, n = {r["name"] for r in rows(data)}, w.now["name"], 2
    while f"{name} ({n})" in have:
        n += 1
    w.now["name"], w.past, w.next = f"{name} ({n})", [], []
    w.save()
    return new


def remove(data: str, pid: str) -> None:
    shutil.rmtree(_folder(data, pid), ignore_errors=True)


def label_of(picture_name: str) -> str:
    """What the part with this picture is called: the material's name in a Cyberpunk 2077 mod ("Bomber, zip"), else the picture's own."""
    s = str(picture_name).split("|")[0]
    bits = s.split("/")
    if len(bits) > 3 and bits[3].isdigit():
        return bits[2]
    return re.sub(r"[_]+", " ", os.path.splitext(os.path.basename(s))[0])


def from_prepared(w: Work, p, slot: str | None, painted: dict | None = None) -> None:
    """The parts of a piece that JUNKYARD has fitted: one for each of its pictures. painted: the layers of those that were painted in layers."""
    from junkyard import source

    from . import layers
    names = getattr(p, "texture_names", [])
    for t in np.unique(p.face_tex):
        m = Mesh(p.positions, p.faces[p.face_tex == t], p.uvs, list(p.bones), p.bone_index, p.bone_weight).compact()
        look = p.looks[t] if t < len(p.looks) and p.looks[t] is not None else source.MaterialLook()
        pic = p.textures[t]
        # a picture is laid out over 0..1 here: move what lies elsewhere by whole pictures
        m.uv = whole(m)
        label = label_of(names[t]) if t < len(names) else ""
        q = w.add(label if label and not label.startswith("(") and len(np.unique(p.face_tex)) > 1 else p.name or "Piece", m, pic, look.normal, {"inside": bool(p.two_sided[p.face_tex == t].mean() > 0.5), "holes": bool(look.see_through),
              "bump": 1.0 if look.normal is not None else 0.0})
        if t < len(names) and names[t] in (painted or {}):
            layers.from_rows(w, q, painted[names[t]])
    w.now["slot"] = slot if slot in slots.ALL else ""


def whole(m: Mesh) -> np.ndarray:
    """The places on the picture with each island moved by whole pictures to where it mostly lies in 0..1."""
    from junkyard import atlas
    lab = atlas._islands(len(m.uv), m.f)
    k = lab.max() + 1 if len(lab) else 0
    total, many = np.zeros((k, 2)), np.zeros(k)
    np.add.at(total, lab, m.uv)
    np.add.at(many, lab, 1)
    return m.uv - np.floor(total / np.maximum(many, 1)[:, None] + 1e-6)[lab]


def from_piece(data: str, prepared, body, name: str, swap: dict, placed: dict | None, painted: dict | None = None) -> str:
    """A piece of a JUNKYARD mod, as it fits now, as a project of its own."""
    w = Work.new(data, name, swap["who"], body.real)
    from_prepared(w, prepared, swap.get("fit"), painted)
    if placed:
        w.now["garment"] = clean_garment({**placed, "garment": placed.get("garment"), "slot": placed.get("slot")})
    w.save()
    return w.id
