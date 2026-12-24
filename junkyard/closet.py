"""The clothes in Sims 4 .package files, ready for the app: one piece for each mesh, its colour swatches gathered, its
bones' weights on the adult skeleton, and the bare skin cut away.

A package's CAS part is one colour of one item, so an item with ten colours is ten parts that name the same mesh. A
recolour by another creator holds only the picture: its mesh is looked for in the packages beside it, then in the player's
own Sims 4.
"""
from __future__ import annotations

import colorsys
import glob
import os
import re
import struct
import sys
import zlib
from collections import OrderedDict
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from . import atlas, casp, cutout, dbpf, geom, s4images, simsrig, skeleton
from .source import MaterialLook, Outfit

BROKEN = (geom.GeomError, dbpf.PackageError, s4images.ImageError, struct.error, zlib.error, IndexError)
NEAR = 3000  # packages looked through beside a recolour


class ClosetError(ValueError):
    pass


@dataclass
class Swatch:
    id: str
    name: str
    colour: str
    part: casp.CasPart
    where: str  # its package


@dataclass
class Item:
    id: str  # its mesh name in the app
    name: str
    body_type: int | None
    sexes: str
    meshes: list[dbpf.Key]
    swatches: list[Swatch] = field(default_factory=list)
    parts: list | None = None  # (material, triangles, positions) of each mesh, once read
    problem: str = ""


# --- names -----------------------------------------------------------------------------------------------------------

LEAD = re.compile(r"^(?:[a-z0-9]{2,20}_)??[ypctiea][fmu](?:Full)?_?(Body|Top|Bottom|Shoes|Hat|Hair|Head|Socks|Tights|Acc)?(?=[_A-Z ]|$)_?")


def clean_name(names: list[str]) -> str:
    """What an item's parts are called, less what tells their colours apart: yfTop_CropTee_Black, yfTop_CropTee_White
    -> Crop Tee."""
    names = [re.sub(r"[\x00-\x1f]", "", n).strip() for n in names if n and n.strip()]
    if not names:
        return ""
    s = os.path.commonprefix(names)
    if len(set(names)) > 1 and any(n[len(s):][:1].isalnum() and s[-1:].isalnum() for n in names):  # whole words only
        s = s[:max([0] + [x.end() for x in re.finditer(r"[_\- .]|[a-z](?=[A-Z])", s)])]
    s = LEAD.sub("", s, count=1)
    s = re.sub(r"_?(EP|GP|SP|FP|EF|GF|SF)\d{2}(?=_|$)|_?0x[0-9a-fA-F]{8,}|_?[0-9a-fA-F]{16,}", "", s)
    s = re.sub(r"[_]+", " ", s)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    return re.sub(r"\s+", " ", s).strip(" -.")[:80]


def colour_name(argb: int) -> str:
    r, g, b = ((argb >> s & 255) / 255 for s in (16, 8, 0))
    h, light, sat = colorsys.rgb_to_hls(r, g, b)
    if light < 0.1:
        return "Black"
    if light > 0.93:
        return "White"
    if sat < 0.12:
        return "Dark grey" if light < 0.35 else "Light grey" if light > 0.7 else "Grey"
    h *= 360
    if 15 <= h < 50 and light < 0.42:
        return "Brown"
    if 25 <= h < 55 and light > 0.75:
        return "Cream"
    base = next(n for top, n in ((15, "Red"), (42, "Orange"), (68, "Yellow"), (165, "Green"), (195, "Teal"), (255, "Blue"), (290, "Purple"), (345, "Pink"), (361, "Red")) if h < top)
    if base == "Red" and light > 0.7:
        base = "Pink"
    return f"Dark {base.lower()}" if light < 0.25 else f"Light {base.lower()}" if light > 0.75 and base != "Pink" else base


# --- the player's own Sims 4 -----------------------------------------------------------------------------------------

def find_sims4() -> str | None:
    """Its folder, when the game is on this computer: base-game recolours need the game's own mesh."""
    tries = [os.environ.get("JUNKYARD_SIMS4", "")]
    if os.name == "nt":
        import winreg
        for sub in (r"SOFTWARE\WOW6432Node\Maxis\The Sims 4", r"SOFTWARE\Maxis\The Sims 4"):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub) as k:
                    tries.append(winreg.QueryValueEx(k, "Install Dir")[0])
            except OSError:
                pass
        for root in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
            tries += [os.path.join(root, *p) for p in (("EA Games", "The Sims 4"), ("Origin Games", "The Sims 4"), ("Steam", "steamapps", "common", "The Sims 4"))] if root else []
    else:  # a Mac has the game as a program of its own; Linux runs the Windows one, from Steam or in a prefix
        from . import wine
        tries += [os.path.join(top, "Applications", "The Sims 4.app", "Contents") for top in ("/", os.path.expanduser("~"))] if sys.platform == "darwin" else wine.steam_games("The Sims 4")
        tries += [os.path.join(p, "drive_c", *x) for p in wine.prefixes() for x in (("Program Files", "EA Games", "The Sims 4"), ("Program Files (x86)", "Origin Games", "The Sims 4"), ("Program Files (x86)", "Steam", "steamapps", "common", "The Sims 4"))]
    return next((t for t in tries if t and os.path.isdir(os.path.join(t, "Data", "Client"))), None)


def _game_packages() -> list[str]:
    root = find_sims4()
    if not root:
        return []
    out = [p for p in glob.glob(os.path.join(root, "**", "Client*Build*.package"), recursive=True)]
    return sorted(out, key=lambda p: ("Delta" not in p, "Data" not in p, p))  # patches first, then the base game


# --- the closet ------------------------------------------------------------------------------------------------------

def _layout(img: np.ndarray, body_type: int | None) -> np.ndarray:
    """A normal map over the whole body layout (one wide, two high). The game keeps only the part the garment is in: the
    lower half for clothes, the lowest quarter for shoes."""
    h, w = img.shape[:2]
    if max(h, w) <= 8:
        return None
    if h == 2 * w:
        return img
    if body_type in (5, 6, 7):
        x, y, fw, fh = 0, 0.5, 1, 0.5
    elif body_type == 8:
        x, y, fw, fh = 0, 0.75, 1, 0.25
    elif body_type == 1:
        x, y, fw, fh = 0.5, 0.125, 0.5, 0.125
    else:
        x, y, fw, fh = 0.5 if w <= 512 else 0, 0, w / 1024, h / 2048
    W = int(round(w / fw))
    H = 2 * W
    out = np.full((H, W, 4), (128, 128, 128, 128), np.uint8)
    im = np.asarray(Image.fromarray(img).resize((max(int(round(W * fw)), 1), max(int(round(H * fh)), 1)), Image.BILINEAR))
    x0, y0 = int(round(x * W)), int(round(y * H))
    im = im[:H - y0, :W - x0]
    out[y0:y0 + im.shape[0], x0:x0 + im.shape[1]] = im
    return out


def _normals(img: np.ndarray) -> np.ndarray:
    """The game keeps red in the transparency and green in the picture. -> RGB, green up."""
    x, y = img[..., 3].astype(np.float32) / 127.5 - 1, img[..., 1].astype(np.float32) / 127.5 - 1
    z = np.sqrt(np.clip(1 - x * x - y * y, 0.0025, 1))
    return ((np.stack([x, y, z], 2) + 1) * 127.5).round().astype(np.uint8)


def _drop_insides(pos: np.ndarray, faces: np.ndarray, bones: list) -> tuple[np.ndarray, bool]:
    """Skirts are often built twice at one place, the copy facing in. Keep the side that faces out and say that both show:
    two sides at one place would cancel each other's shading."""
    _, spot = np.unique(np.round(pos, 5), axis=0, return_inverse=True)
    g = spot.reshape(-1)[faces]
    turn = g.argmin(1)
    g = np.take_along_axis(g, (turn[:, None] + np.arange(3)) % 3, 1)
    n = int(g.max()) + 1
    key = (g[:, 0] * n + g[:, 1]) * n + g[:, 2]
    twin = np.isin(key, (g[:, 0] * n + g[:, 2]) * n + g[:, 1])
    if twin.mean() < 0.02:
        return np.ones(len(faces), bool), False
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]]])
    lab = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(len(pos), len(pos))), directed=False)[1][faces[:, 0]]
    a, b, c = (pos[faces[:, k]] for k in range(3))
    nrm, mid = np.cross(b - a, c - a), (a + b + c) / 3
    heads = {x.name: np.asarray(x.head) for x in bones}
    segs = [(heads[x.parent], heads[x.name]) for x in bones if x.parent in heads and "Clavicle" not in x.name] or [(np.zeros(3), np.array([0, 1.7, 0]))]
    best, near = np.full(len(faces), np.inf), np.zeros((len(faces), 3))
    for p, q in segs:
        v = q - p
        t = np.clip(((mid - p) @ v) / max(float(v @ v), 1e-9), 0, 1)
        at = p + t[:, None] * v
        d = np.linalg.norm(mid - at, axis=1)
        near[d < best], best = at[d < best], np.minimum(best, d)
    out = np.bincount(lab, np.where(twin, (nrm * (mid - near)).sum(1), 0))
    return ~twin | (out[lab] >= 0), True


class Closet:
    def __init__(self, path: str):
        self.path = path
        files = sorted(glob.glob(os.path.join(glob.escape(path), "**", "*.package"), recursive=True)) if os.path.isdir(path) else [path]
        self.packages = [dbpf.Package(p) for p in files]
        self.items: list[Item] = []
        self.left_out: OrderedDict[str, int] = OrderedDict()  # why -> how many colours
        self.borrowed: dict[str, None] = {}  # packages beside this one that a mesh or picture came from
        self._away: dict = {}  # (type, instance) -> (package, entry) found outside
        self._asked: set = set()
        self._read()

    # --- finding things ----------------------------------------------------------------------------------------------

    def _find(self, key: dbpf.Key):
        for p in self.packages:
            e = p.find(key)
            if e is not None:
                return p.path, e, p
        got = self._away.get((key.type, key.instance))
        return (*got, None) if got else None

    def data(self, key: dbpf.Key) -> bytes | None:
        got = self._find(key)
        if got is None:
            return None
        path, e, p = got
        return p.read(e) if p is not None else dbpf.read_entry(path, e)

    def _look_away(self, wanted: set) -> None:
        """Look for these outside the outfit's own packages: beside them, then in the game."""
        wanted = {w for w in wanted if w not in self._away and w not in self._asked and self._find(dbpf.Key(w[0], 0, w[1])) is None}
        self._asked |= wanted
        if not wanted:
            return
        mine = {os.path.normcase(os.path.abspath(p.path)) for p in self.packages}
        top = self.path if os.path.isdir(self.path) else os.path.dirname(os.path.abspath(self.path))
        near = [p for p in sorted(glob.glob(os.path.join(glob.escape(top), "*.package")))[:NEAR] if os.path.normcase(os.path.abspath(p)) not in mine]
        for own, rows in ((True, near), (False, None)):
            for p in _game_packages() if rows is None else rows:
                left = wanted - set(self._away)
                if not left:
                    return
                try:
                    got = dbpf.search(p, left)
                except OSError:
                    continue
                for k, e in got.items():
                    self._away[k] = (p, e)
                    if own:
                        self.borrowed[p] = None

    # --- what is in it -----------------------------------------------------------------------------------------------

    def _read(self) -> None:
        rows, wanted, broken = [], set(), 0
        for pk in self.packages:
            for e in pk.of_type(dbpf.CASP):
                try:
                    part = casp.parse(pk.read(e))
                except Exception:  # noqa: BLE001  (a damaged part mustn't lose the others)
                    broken += 1
                    continue
                rows.append((pk, e, part))
                wanted |= {(k.type, k.instance) for _l, k in part.mesh_keys()}
        out = lambda why: self.left_out.__setitem__(why, self.left_out.get(why, 0) + 1)  # noqa: E731
        for _ in range(broken):
            out("couldn't be read")
        good = []
        for pk, e, part in rows:
            kind = part.body_type
            if not part.human:
                out("made for pets")
            elif not part.adult:
                out("made for children")
            elif kind == 2:
                out("hair")
            elif kind in (3, 4) or kind is not None and (0x1C <= kind <= 0x23 or 0x25 <= kind <= 0x29 or 0x2B <= kind):
                out("skin, face or body details")
            elif not part.mesh_keys():
                out("painted on the Sim's skin, with no shape of its own (tights, socks and tattoos often are)")
            else:
                good.append((pk, e, part))
        self._look_away({(k.type, k.instance) for _p, _e, part in good for _l, k in part.mesh_keys()})
        groups: OrderedDict = OrderedDict()
        for pk, e, part in good:
            have = [(lod, k) for lod, k in part.mesh_keys() if self._find(k) is not None]
            if not have:
                out("recolours of a mesh that isn't here")
                continue
            best = min(lod for lod, _k in have)
            meshes = list(dict.fromkeys(k for lod, k in have if lod == best))
            groups.setdefault((part.body_type, part.sexes, tuple(sorted((k.type, k.instance) for k in meshes))), (meshes, []))[1].append((pk, e, part))
        taken: set[str] = set()
        for (kind, sexes, _), (meshes, parts) in groups.items():
            parts.sort(key=lambda r: r[2].order)
            word = casp.BODY_TYPES.get(kind, "Piece")
            name = clean_name([p.name for _, _, p in parts]) or word
            iid, n = name, 2
            while iid.lower() in taken:
                iid, n = f"{name} ({n})", n + 1
            taken.add(iid.lower())
            item = Item(iid, iid, kind, sexes, meshes)
            stems = [re.sub(r"[_]+", " ", p.name[len(os.path.commonprefix([q.name for _, _, q in parts])):]).strip(" -.") if len(parts) > 1 else "" for _, _, p in parts]
            told = len(set(stems)) == len(stems) and sum(bool(re.search(r"[A-Za-z]{3}", s)) and len(s) < 30 for s in stems) > 0.7 * len(stems)
            seen: dict[str, int] = {}
            for i, (pk, e, p) in enumerate(parts):
                argb = p.colours[0] if p.colours else None
                nm = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stems[i]) if told and stems[i] else colour_name(argb) if argb is not None else f"Colour {i + 1}"
                seen[nm] = seen.get(nm, 0) + 1
                item.swatches.append(Swatch(f"{e.key.instance:016x}", nm if seen[nm] == 1 else f"{nm} {seen[nm]}", f"#{argb & 0xFFFFFF:06x}" if argb is not None else "", p, pk.path))
            self.items.append(item)

    def why_empty(self) -> str:
        if not self.left_out:
            return "there are no clothes in it. It may be a script mod, furniture or another kind of Sims 4 mod."
        why = max(self.left_out, key=self.left_out.get)
        if why.startswith("recolours"):
            return ("it only holds new colours for clothes made by someone else, or for the game's own. Put the original mesh's .package in the same folder and import it again"
                    + (". The mesh isn't in your Sims 4 either." if find_sims4() else ". Clothes from the game itself also work on a computer that has The Sims 4 installed."))
        return f"nothing in it can be worn in GTA VI: {why}."

    def note(self) -> str:
        """What was left out, for people."""
        if not self.left_out:
            return ""
        return "Left out: " + "; ".join(f"{n} {'colour' if n == 1 else 'colours'} {why}" if why.startswith(("made", "painted", "couldn't")) else f"{n} of {why}" for why, n in self.left_out.items()) + "."

    def item(self, iid: str) -> Item:
        got = next((i for i in self.items if i.id == iid), None)
        if got is None:
            raise ClosetError(f"\"{iid}\" is no longer in this file.")
        return got

    # --- one piece ---------------------------------------------------------------------------------------------------

    def load(self, iid: str, swatch: str | None = None) -> Outfit:
        try:
            return self._load(iid, swatch)
        except BROKEN as e:
            raise ClosetError(f"{iid} can't be read: it may be damaged, or made in a way not known here ({e}).") from e

    def _load(self, iid: str, swatch: str | None) -> Outfit:
        it = self.item(iid)
        sw = next((s for s in it.swatches if s.id == swatch), it.swatches[0])
        dk = sw.part.diffuse_key()
        if dk is None:
            raise ClosetError(f"{it.name} names no picture.")
        self._look_away({(dk.type, dk.instance)})
        raw = self.data(dk)
        if raw is None:
            raise ClosetError(f"The picture of {it.name} in {sw.name} isn't in this package.")
        rgba = s4images.decode(dk.type, raw)
        notes, bones = [], simsrig.bones()
        pos, uvs, faces, mats, names, skins, looks = [], [], [], [], [], [], []
        textures, tex_names, tex_of = [], [], []
        off = strange = 0
        for n, key in enumerate(it.meshes):
            try:
                m = geom.parse(self.data(key))
            except BROKEN as e:
                notes.append(f"One of its parts can't be read ({e}).")
                continue
            if not m.uvs or not len(m.faces):
                continue
            keep, both = _drop_insides(m.positions.astype(np.float64), m.faces.astype(np.int64), bones)
            f = m.faces[keep].astype(np.int64)
            glass = m.shader == geom.GLASS
            sk, odd = simsrig.skin(m.bone_index, m.bone_weight, m.bone_hashes) if m.bone_index is not None else ({}, 0)
            strange += odd
            normal = None
            if m.normal_map is not None:
                t, g, i = m.keys[m.normal_map]
                self._look_away({(t, i)})
                if self._find(dbpf.Key(t, g, i)):
                    try:
                        got = self.data(dbpf.Key(t, g, i))
                        full = _layout(s4images.decode(t, got), it.body_type)
                        normal = _normals(full) if full is not None and np.ptp(full[..., [1, 3]].reshape(-1, 2), axis=0).max() > 8 else None
                    except (*BROKEN, ValueError):
                        pass  # the clothes are fine without their creases
            pos.append(m.positions)
            uvs.append(m.uvs[0])
            faces.append(f + off)
            off += len(m.positions)
            skins.append((sk, len(m.positions)))
            mats.append(np.full(len(f), len(names)))
            names.append(("Glass" if glass else "Cloth") + (f" {n + 1}" if len(it.meshes) > 1 else ""))
            looks.append(MaterialLook(normal=normal, double_sided=both))
        if not pos:
            raise ClosetError(f"{it.name}'s mesh has no shape that can be read.")
        P, U, F = np.concatenate(pos).astype(np.float64), np.concatenate(uvs).astype(np.float64), np.concatenate(faces)
        M = np.concatenate(mats)
        skin = {}
        at = 0
        for sk, n in skins:
            for b, v in sk.items():
                skin.setdefault(b, np.zeros(off, np.float32))[at:at + n] = v
            at += n
        # the bare skin of the Sim in the mesh, where the picture is see-through
        alpha = rgba[..., 3]
        if int(alpha.min()) < 250:
            level, facts = cutout.level_for(alpha, U, F, P)
            if facts["some"] < 0.0005:
                raise ClosetError(f"{it.name}'s picture is see-through all over, so there is nothing to show.")
            W, F2, src = cutout.cut(P, U, F, alpha, level)
            if not len(F2):
                raise ClosetError(f"{it.name}'s picture is see-through all over, so there is nothing to show.")
            P, U, F, M = W @ P, W @ U, F2, M[src]
            skin = {b: np.asarray(W @ v, np.float32) for b, v in skin.items()}
            if facts["sheer"]:
                notes.append("Its cloth is see-through in The Sims. GTA VI's garments are solid, so it will be too.")
        W, P, F, src = cutout.refine(P, F)
        U, M = W @ U, M[src]
        skin = {b: np.asarray(W @ v, np.float32) for b, v in skin.items()}
        if any(n.startswith("Glass") for n in names):
            notes.append("It has glass or see-through parts. They will be solid in the game.")
        if strange:
            notes.append(f"{strange} of its bones aren't a Sim's. Those parts go with the hips.")
        solid = np.empty_like(rgba)
        solid[..., :3], solid[..., 3] = atlas.fill_holes(rgba), 255
        same: dict = {}
        ft = np.zeros(len(F), np.int32)
        for i, lk in enumerate(looks):  # parts that look alike share one picture
            k = (id(lk.normal) if lk.normal is not None else 0, lk.double_sided)
            if k not in same:
                same[k] = len(textures)
                textures.append(solid)
                tex_names.append(f"{sw.id}/{dk}/{same[k]}")
                tex_of.append(lk)
            ft[M == i] = same[k]
        return Outfit(it.name, P.astype(np.float32), F.astype(np.uint32), U.astype(np.float32), ft, textures, tex_names, "+Z", notes, bones, skin,
                      "sims4", tex_of, names, M.astype(np.int32))

    def facts(self, iid: str, swatch: str | None = None) -> dict:
        """A piece's materials and triangles, without opening its picture."""
        it = self.item(iid)
        sw = next((s for s in it.swatches if s.id == swatch), it.swatches[0])
        if it.parts is None:
            it.parts = []
            for n, key in enumerate(it.meshes):
                try:
                    m = geom.parse(self.data(key))
                except BROKEN as e:
                    it.problem = f"Its mesh can't be read ({e})."
                    continue
                if m.uvs and len(m.faces):
                    it.parts.append((("Glass" if m.shader == geom.GLASS else "Cloth") + (f" {n + 1}" if len(it.meshes) > 1 else ""), len(m.faces), m.positions))
            it.problem = "" if it.parts else it.problem or "Its mesh is empty."
        dk = sw.part.diffuse_key()
        self._look_away({(dk.type, dk.instance)} if dk else set())
        try:
            raw = self.data(dk) if dk else None
        except BROKEN:
            raw = None
        return {"names": [n for n, _, _ in it.parts], "triangles": sum(t for _, t, _ in it.parts), "side": max(s4images.size(raw)) if raw else 0, "colour": sw.colour or "#808080",
                "picture": raw is not None, "positions": [p for _, _, p in it.parts]}

    def about(self) -> list[str]:
        """For a help report: what the reader made of the files, no names of people or folders."""
        out = [f"Sims files: {len(self.packages)}, {sum(len(p.entries) for p in self.packages)} resources, {len(self.items)} pieces. {self.note()}"]
        for it in self.items[:40]:
            p, meshes = it.swatches[0].part, []
            for k in it.meshes:
                try:
                    m = geom.parse(self.data(k))
                    meshes.append(f"v{m.version} {m.vertex_count} points {len(m.faces)} triangles {len(m.uvs)} uv {len(m.bone_hashes)} bones shader {m.shader:08X}{' ' + m.note if m.note else ''}")
                except BROKEN as e:
                    meshes.append(f"unreadable: {e}")
            dk = p.diffuse_key()
            out.append(f"  {it.id}: type {it.body_type}, {it.sexes}, {len(it.swatches)} colours, part v{p.version}{' ' + p.note if p.note else ''}, picture {dk.type if dk else 0:08X} "
                       f"{'x'.join(map(str, s4images.size(self.data(dk) or b''))) if dk else 'none'}; " + "; ".join(meshes))
        return out

    def files(self) -> list[str]:
        """This outfit's packages, and those beside it that it needs."""
        return [p.path for p in self.packages] + list(self.borrowed)
