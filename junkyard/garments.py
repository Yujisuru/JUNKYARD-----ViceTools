"""Pictures of the game's own clothes, for the wardrobe's tiles: the models come from the player's own game through vicerpf,
a few at a time as the tiles come into view, and are kept small in the app's data folder. Nothing of them is in this app.

vicerpf gives a garment the base colour of its texture set. The game mixes the real colours itself while it runs, so a
garment whose picture doesn't match the colour the wardrobe lists is dyed with it.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import threading

import numpy as np
from PIL import Image

from . import game, gltf, kits, outfits, part

SIDE = 512  # of the kept textures
LIMIT = 16  # models converted at once
HAIR = re.compile(r"(?:player_story\d+_\d+_)?(?:hair|beard|moustache|brow|lash)")


class Shelf:
    def __init__(self, g: game.Game, folder: str):
        self.game, self.folder = g, folder
        self.lock = threading.Lock()
        self._names: dict | None = None
        self._states: dict = {}

    # --- which models an item is -------------------------------------------------------------------------------------

    def _by_item(self) -> dict[str, list[str]]:
        """Item code -> the names of its models, from the game's kits, worked out once."""
        if self._names is not None:
            return self._names
        at, stamp = os.path.join(self.folder, "items.json"), self.game._stamp()
        try:
            with open(at, encoding="utf-8") as f:
                got = json.load(f)
            if got["stamp"] == stamp:
                self._names, self._states = got["items"], got["states"]
                return self._names
        except (OSError, ValueError, KeyError):
            pass
        items: dict[str, list[str]] = {}
        states: dict[str, dict[str, list[str]]] = {}
        try:
            by_hash = self.game.index()["by_hash"]
            k = kits.Kits.of(self.game.kits_xml(), [h for h, n in by_hash.items() if n])
            for i in k.kits:
                got = models_of(k, i, by_hash)
                if got:
                    items[i] = next(iter(got.values()))  # as it is worn at first: open or tucked in is a shape of its own
                    if len(got) > 1:
                        states[i] = got
        except (kits.KitError, game.GameError, KeyError):
            pass  # the names alone do for most
        os.makedirs(self.folder, exist_ok=True)
        with open(at, "w", encoding="utf-8") as f:
            json.dump({"stamp": stamp, "items": items, "states": states}, f)
        self._states = states
        self._names = items
        return items

    def models(self, items: list[str], model: str = "") -> list[str]:
        """The garment files to show: the item's own, else the plainest one of the model the wardrobe names."""
        have = self.game.index()["by_name"]
        for i in items:
            got = [n for n in self._by_item().get(i.lower(), []) if any(n + e in have for e in game.ENDS)]
            if got:
                return got[:4]
        if model:
            near = sorted({re.sub(r"\+(hi|lo)$", "", n) for n in have if n.startswith(model + "_") or n == model}, key=lambda n: ("_alt_" in n, "full" not in n, len(n), n))
            return near[:1]
        return []

    def worn(self, code: str, state: str = "", own: dict | None = None) -> list[str]:
        """The files of a piece as a character wears it. own: what the character's own file says of it, for a piece the
        wardrobe data doesn't hold."""
        have = self.game.index()["by_name"]
        first = self._by_item().get(code)
        for got in (self._states.get(code) or (first and {"": first}), (own or {}).get(code)):
            names = [n for n in (got or {}).get(state) or next(iter((got or {}).values()), []) if any(n + e in have for e in game.ENDS)]
            if names:
                return names[:4]
        return []

    def _file(self, name: str) -> tuple[str, str] | None:
        """(archive, file) of a model, in the middle detail where there is one."""
        have = self.game.index()["by_name"]
        return next(((have[name + e][0], f"{name}{e}.zdd") for e in ("", "+hi", "+lo") if name + e in have), None)

    # --- taking them -------------------------------------------------------------------------------------------------

    def path(self, key: str) -> str:
        return os.path.join(self.folder, key + ".npz")

    def take(self, want: list[dict]) -> dict:
        """want: [{"g": the tile, "items": [codes], "m": model}], or with "names" the files themselves.
        -> {"made": {g: key}, "failed": {g: why}}"""
        with self.lock:
            stamp = json.dumps(self.game._stamp())
            made, failed, todo = {}, {}, {}
            for w in want:
                names = w["names"] if "names" in w else self.models(w["items"], w.get("m") or "")
                if not names:
                    failed[w["g"]] = "it has no model in this version of the game"
                    continue
                key = hashlib.sha256((stamp + "|" + "|".join(names)).encode()).hexdigest()[:20]
                made[w["g"]] = key
                if not os.path.isfile(self.path(key)):
                    todo[key] = names
            keys = list(todo)
            while keys:
                some, n = [], 0
                while keys and (not some or n + len(todo[keys[0]]) <= LIMIT):
                    n += len(todo[keys[0]])
                    some.append(keys.pop(0))
                got = self._convert([m for k in some for m in todo[k]])
                for k in some:
                    prims = [p for m in todo[k] for p in got.get(m, [])]
                    if prims:
                        self._keep(k, prims)
            for g, k in list(made.items()):
                if not os.path.isfile(self.path(k)):
                    failed[g] = "vicerpf couldn't read its model"
                    del made[g]
            return {"made": made, "failed": failed}

    def _convert(self, names: list[str]) -> dict[str, list]:
        """Model name -> its parts [(positions, faces, uvs, picture or None)]."""
        names = list(dict.fromkeys(names))
        files = {n: f for n in names if (f := self._file(n))}
        out: dict[str, list] = {}
        tmp = os.path.join(self.folder, "taking")
        if not files:
            return out

        def run(*args) -> list[tuple]:
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(tmp)
            try:
                self.game.run("convert", *args, "-o", tmp)
                hits = [os.path.join(r, f) for r, _, fs in os.walk(tmp) for f in fs if f.lower().endswith(".glb")]
                rows = []
                for h in hits:
                    pics = gltf.material_images(h)
                    rows += [(p.mesh_name, p.positions, p.faces, p.uvs.get(0), pics.get(p.material)) for p in gltf.read(h) if len(p.faces)]
                return rows
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

        # together, on a body's bones: this way vicerpf adds each garment's own base colour
        first = next(iter(files.values()))[0]
        woman = sum(bool(re.search(r"_f[a-z]\d", n)) for n in files) * 2 >= len(files)
        joins = [a for f in files.values() for a in ("--join", "/".join(f))]
        joined = False
        try:
            for label, *row in run(first, *joins, "--skeleton", game.SKELETONS.format("female" if woman else "male")):
                n = max((n for n, f in files.items() if label.startswith((f[1], f[1][:-4]))), key=len, default=None)
                if n:
                    out.setdefault(n, []).append(tuple(row))
            joined = True
        except (game.GameError, gltf.GltfError, ValueError, KeyError):
            out = {}
        # one by one: a watch, which isn't joined, or all of them where one spoiled the lot
        for n, f in files.items():
            hair = HAIR.match(n)  # what vicerpf leaves out of it is a stand-in: a cube, or one triangle
            if n not in out and not (hair and joined):
                try:
                    out[n] = [tuple(row) for _label, *row in run("/".join(f)) if not hair or len(row[0]) > 24]
                except (game.GameError, gltf.GltfError, ValueError, KeyError):
                    pass
        return out

    def _keep(self, key: str, prims: list[tuple]) -> None:
        pos, uv, faces, tex, pics, off, seen = [], [], [], [], [], 0, {}
        for p, f, u, pic in prims:
            h = hashlib.sha256(pic).hexdigest() if pic else ""
            if h not in seen:
                seen[h] = len(pics)
                pics.append(_small(pic) if pic else b"")
            pos.append(np.asarray(p, np.float32))
            uv.append(np.asarray(u, np.float32) if u is not None else np.zeros((len(p), 2), np.float32))
            faces.append(np.asarray(f, np.int64) + off)
            tex.append(np.full(len(f), seen[h]))
            off += len(p)
        os.makedirs(self.folder, exist_ok=True)
        to = self.path(key)
        with open(to + ".new", "wb") as f:
            np.savez_compressed(f, positions=np.concatenate(pos), uvs=np.concatenate(uv), faces=np.concatenate(faces).astype(np.uint32), tex=np.concatenate(tex).astype(np.uint8),
                                pictures=np.frombuffer(b"".join(pics), np.uint8), sizes=np.array([len(p) for p in pics]))
        os.replace(to + ".new", to)

    # --- showing them ------------------------------------------------------------------------------------------------

    def glb(self, key: str, colour: str | None) -> bytes:
        with np.load(self.path(key)) as z:
            pos, uv, faces, tex, blob, sizes = (z[k] for k in ("positions", "uvs", "faces", "tex", "pictures", "sizes"))
        nrm = part.vertex_normals(pos.astype(np.float64), faces.astype(np.int64)).astype(np.float32)
        w, at = gltf.Writer(), 0
        for t, n in enumerate(sizes):
            pic, at = blob[at:at + n].tobytes(), at + n
            m = tex == t
            if not m.any():
                continue
            used, inv = np.unique(faces[m], return_inverse=True)
            f = inv.reshape(-1, 3)
            if pic:
                img = coloured(np.asarray(Image.open(io.BytesIO(pic)).convert("RGBA")), uv[used], f, pos[used], colour)
                b = io.BytesIO()
                holes = pic[:2] != b"\xff\xd8"  # hair and lashes: cards cut out by their picture
                if holes:
                    Image.fromarray(img).save(b, "PNG", compress_level=3)
                else:
                    Image.fromarray(img[..., :3]).save(b, "JPEG", quality=88)
                w.add_mesh("garment", pos[used], f, [uv[used]], normals=nrm[used], png=b.getvalue(), double_sided=True, **({"alpha": "MASK"} if holes else {}))
            else:
                c = colour or "#9a96a3"
                rgb = [(int(c[i:i + 2], 16) / 255) ** 2.2 for i in (1, 3, 5)]
                w.add_mesh("garment", pos[used], f, normals=nrm[used], color=(*rgb, 1), double_sided=True)
        return w.bytes()


    def mean(self, key: str) -> str | None:
        """The colour a part has on the whole: a head's, for the rest of the skin."""
        with np.load(self.path(key)) as z:
            pos, uv, faces, tex, blob, sizes = (z[k] for k in ("positions", "uvs", "faces", "tex", "pictures", "sizes"))
        t = int(np.argmax(np.bincount(tex, minlength=len(sizes)) * (sizes > 0)))
        if not sizes[t]:
            return None
        at = int(sizes[:t].sum())
        rgb, _ = _mean(np.asarray(Image.open(io.BytesIO(blob[at:at + sizes[t]].tobytes())).convert("RGB")), uv, faces[tex == t].astype(np.int64), pos)
        return "#%02x%02x%02x" % tuple(int(round(v)) for v in rgb)


def models_of(k: kits.Kits, item: str, by_hash: dict) -> dict[str, list[str]]:
    """How an item can be worn (the shape's hash, as Save Garage writes it) -> the names of its models."""
    b, out = k.base(item), {}
    for v, p, _l in b.models if b else ():
        n = by_hash.get(p)
        if n:
            n = re.sub(r"\+(hi|lo)$", "", n)
            rows = out.setdefault(shape_hash(v), [])
            if n not in rows:
                rows.append(n)
    return out


def shape_hash(name: str | None) -> str:
    return kits.key(name or "Base")[2:].lower()


def _small(pic: bytes) -> bytes:
    """A picture at most SIDE wide. One with holes keeps them."""
    with Image.open(io.BytesIO(pic)) as im:
        holes = im.mode in ("RGBA", "LA", "PA") and im.getchannel("A").getextrema()[0] < 128
        im = im.convert("RGBA" if holes else "RGB")
        if max(im.size) > SIDE:
            im.thumbnail((SIDE, SIDE), Image.LANCZOS)
        b = io.BytesIO()
        im.save(b, "PNG", compress_level=6) if holes else im.save(b, "JPEG", quality=90)
        return b.getvalue()


def _mean(img: np.ndarray, uv: np.ndarray, faces: np.ndarray, pos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(the picture's colour over the surface that shows it, [the faces' own colours, their areas])"""
    h, w = img.shape[:2]
    mid = uv[faces].mean(1) % 1.0
    got = img[np.minimum((mid[:, 1] * h).astype(int), h - 1), np.minimum((mid[:, 0] * w).astype(int), w - 1), :3].astype(float)
    a = np.linalg.norm(np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]]), axis=1) + 1e-12
    return (got * a[:, None]).sum(0) / a.sum(), (got, a)


def coloured(img: np.ndarray, uv: np.ndarray, faces: np.ndarray, pos: np.ndarray, colour: str | None) -> np.ndarray:
    """The texture as it is where it already shows the listed colour, else dyed with it. A print keeps some of its own."""
    if not colour:
        return img
    mean, (got, a) = _mean(img, uv, faces, pos)
    want = np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], float)
    if np.linalg.norm(mean - want) < 48:
        return img
    tint = got - got.mean(1, keepdims=True)  # hue without light: how far it varies tells a print from plain cloth
    spread = float(np.sqrt((np.linalg.norm(tint - (tint * a[:, None]).sum(0) / a.sum(), axis=1) ** 2 * a).sum() / a.sum()))
    return outfits.dyed(img, colour, 0.7 if spread > 30 else 1.0)


_own: dict[str, tuple] = {}


def own_pictures(folder: str) -> dict[str, str]:
    """The player's own pictures, folders in the folder too -> their files. Each goes by its name without the ending (an item
    code, or a model's name) and by every item code in its name: "0x98A3197B_jacket.png" is 98a3197b."""
    try:
        if folder in _own and all(os.stat(d).st_mtime_ns == t for d, t in _own[folder][0]):
            return _own[folder][1]
    except OSError:
        pass
    seen, out = [], {}
    for at, folders, files in os.walk(folder):
        folders.sort()
        seen.append((at, os.stat(at).st_mtime_ns))
        for f in sorted(files):
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                stem, rel = os.path.splitext(f)[0].lower(), os.path.relpath(os.path.join(at, f), folder)
                out.setdefault(stem, rel)
                for code in re.findall(r"(?<![0-9a-z])(?:0x)?([0-9a-f]{8})(?![0-9a-z])", stem.replace("_", " ")):
                    out.setdefault(code, rel)
    if seen:
        _own[folder] = (seen, out)
    return out
