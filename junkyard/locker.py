"""The clothes in Cyberpunk 2077 mods, ready for the app: one piece for each garment, its appearances as colours, its weights on V's main bones, and
its pictures.

Only the mod's own .archive files are read, never the game's. Much of a mod can point at the game's own files: a picture that isn't in the mod shows
as a plain colour. Most clothes there are painted in layers (a mask says where, a list says with what), and what a paint looks like is in the game's
files too, unless the mod brings its own. So the layers' places are exact and their colours a guess, from the names that the mod's maker gave, which
the player can change paint by paint."""
from __future__ import annotations

import glob
import os
import re
import struct
import threading
from collections import Counter, OrderedDict
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from . import body, labels, red, skeleton, slots
from .source import MaterialLook, Outfit

BROKEN = (red.RedError, struct.error, IndexError, KeyError, ValueError, TypeError, AttributeError, ArithmeticError, MemoryError, RecursionError, SyntaxError, OSError, Image.DecompressionBombError)  # what a damaged file can come to
MOST = 150  # garments of one mod
SIDE = 2048  # the largest picture


class LockerError(ValueError):
    pass


# --- names ---------------------------------------------------------------------------------------------------------------

CODE = re.compile(r"^(?P<at>[a-z]{1,2})(?P<layer>\d?)_(?P<no>\d{2,4})(?:_|$)")
WOMEN = {"pwa", "wa", "wb", "ws", "wf", "wat", "female", "fem", "femv", "femme", "woman", "women", "wom", "f", "w", "girl", "girls"}
MEN = {"pma", "ma", "mb", "mf", "mm", "mat", "male", "masc", "mascv", "man", "men", "m", "boy", "boys"}
CHILD = re.compile(r"(^|[\\/_\-. ])(p?mc|p?wc|child(ren)?|kids?|teen(ager)?s?|toddler|baby)(?=[\\/_\-. ]|$)|man_child|woman_child|preteen", re.I)
NOT_WORN = re.compile(r"(^|_)(fpp|shadow(mesh)?|shadows|seamfix|morphs?|proxy|lod\d|collision|cloth_sim|cape_collision|holstered|vehicle|weapons?|w_melee|w_handgun|prop|device)(?=_|$)", re.I)
BODY = re.compile(r"^[a-z]\d?_000_|(^|_)(base__?(full|body|arms?|hands?|feet|foot|legs?|head)|basehead|body_?base|cs_flat|nude|nipples?|genital\w*|penis|vagina|anus|cyberware|tattoos?|strongarms|mantis\w*|heb?_000)(?=_|$)", re.I)
SKIN = re.compile(r"characters\\common\\skin\\|\\skin(_\w*)?\.(mt|remt|mi)$|character_mat_instance|\\player_base_bodies\\|(^|\\)skin\.", re.I)
DULL = {"mesh", "main", "body", "item", "garment", "t1", "t2", "l1", "s1", "h1", "h2", "i1", "new", "base", "default", "full", "model", "geometry", "geo", "obj", "object", "cloth", "clothes"}
PARTS = re.compile(r"^_*(dec|decals?|decal\d*|zips?|zippers?|stitch(es|ing)?|buttons?|trims?|metals?|hardware|logos?|holo\w*|emissives?|glow|straps?|buckles?|laces?|belts?|patch(es)?|studs?|spikes?|chains?|lining|inner|inside|fur|"
                   r"pockets?|collar|hood|sleeves?|cuffs?|sole|soles|text|print|lights?|leds?|wires?|part\d*|p\d|\d{1,2})(_\d+)?$", re.I)


GROWN = {"Head": 1.42, "Neck": 1.28, "LeftArm": 1.22, "RightArm": 1.22, "Spine3": 1.14, "Hips": 0.8, "LeftUpLeg": 0.8, "RightUpLeg": 0.8, "LeftLeg": 0.42, "RightLeg": 0.42}  # metres: no adult's joints there are lower


def small(bones: list) -> bool:
    """Whether a mesh hangs on a child's skeleton, whatever its file is called."""
    rows = [at[1] < GROWN[n] for n, at in bones if n in GROWN and np.isfinite(at).all()]
    return len(rows) > 0 and sum(rows) * 2 > len(rows)


def _tokens(s: str) -> list[str]:
    return [t for t in re.split(r"[\\/_\-. +]+", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", s).lower()) if t]


def sex_of(path: str) -> str:
    """"f", "m", or "fm" where nothing tells: from the file's name, then its folders from the nearest up."""
    for part in reversed(path.split("\\")):
        t = _tokens(part.rsplit(".", 1)[0] if part.endswith(".mesh") else part)
        w, m = any(x in WOMEN for x in t), any(x in MEN for x in t)
        if w != m:
            return "f" if w else "m"
    return "fm"


def clean_name(path: str) -> str:
    """A garment's name for people: "...\\t2_047_pwa_jacket__neon_red.mesh" -> "Neon red jacket"."""
    parts = path.rsplit(".mesh", 1)[0].split("\\")
    for part in reversed(parts):
        s = CODE.sub("", part.lower())
        kind, _, more = s.partition("__")  # the game's own way: what it is, then which one
        s = f"{more}_{kind}" if more.strip("_") else s
        words = [t for t in _tokens(s) if t not in WOMEN | MEN and t not in ("a0", "archive", "meshes", "textures", "garment", "player", "equipment", "archivexl", "base", "characters", "common")]
        words = [w for i, w in enumerate(words) if w not in words[:i]]
        if [w for w in words if w not in DULL and not w.isdigit()]:
            s = " ".join(words)
            return (s[:1].upper() + s[1:])[:80]
    return ""


COLOURS = {"black": "1c1c1e", "carbon": "232325", "onyx": "1a1a1c", "coal": "2a2a2c", "charcoal": "38383b", "graphite": "3f4145", "dark": "2b2b2e", "white": "e9e8e4", "snow": "eceded", "ivory": "ebe3d0", "cream": "e8dcc0",
           "grey": "7d7e80", "gray": "7d7e80", "ash": "8d8d8b", "silver": "b4b6b9", "chrome": "bcc0c4", "steel": "8f959b", "red": "a51f24", "crimson": "8e1626", "scarlet": "b3202a", "burgundy": "561523", "maroon": "551a20", "wine": "5a1a2a",
           "cherry": "85142a", "blood": "6e1216", "pink": "e08fae", "rose": "c9778c", "hotpink": "e0418f", "magenta": "b32483", "fuchsia": "c22a86", "purple": "5f3585", "violet": "65439b", "lavender": "ab9bcb", "lilac": "b59dcb", "plum": "532a4c",
           "blue": "2d4f8e", "navy": "1f2a48", "sky": "7fafd6", "azure": "3f86c8", "cobalt": "24479c", "royal": "2c3f94", "cyan": "2ea9b8", "teal": "1f6f72", "turquoise": "35a39c", "aqua": "4db4b6", "mint": "9ad0b5", "green": "38683d", "emerald": "1f6b4c",
           "lime": "9fc437", "olive": "5a5a34", "khaki": "8d8260", "camo": "5b6045", "army": "4d5338", "military": "4d5338", "yellow": "d9b32a", "mustard": "b5862a", "gold": "b08d45", "golden": "b08d45", "brass": "a08346", "bronze": "7d5f3f", "copper": "a2643f",
           "orange": "cc6824", "rust": "8e4524", "peach": "e5b090", "coral": "db7362", "salmon": "dc8c7c", "brown": "573c2a", "chocolate": "43291d", "coffee": "4c3528", "tan": "b08e69", "beige": "c9b795", "sand": "c4ac84", "camel": "a97f4f", "nude": "cba58b",
           "denim": "44597a", "jeans": "44597a", "blonde": "c8a76a", "blond": "c8a76a", "ginger": "8f4522", "brunette": "3f2a1f", "platinum": "d8d0c0", "arasaka": "8e1a20", "militech": "4e5540", "samurai": "1c1c1e", "corpo": "35373c", "nomad": "7a6248"}
CLOTHS = [  # a paint's file name -> what it is called, and its colour where nothing says more
    (r"gold", "gold", "b08d45"), (r"brass", "brass", "a08346"), (r"copper|bronze", "bronze", "7d5f3f"), (r"chrome|silver|alumin|steel|titan|iron|metal", "metal", "8b8f94"), (r"denim|jean", "denim", "44597a"), (r"leather|suede", "leather", "2e2825"),
    (r"latex|vinyl", "latex", "202022"), (r"rubber", "rubber", "262628"), (r"plastic|polymer|carbon", "plastic", "323437"), (r"fur|wool|knit|fleece", "wool", "77716a"), (r"silk|satin", "silk", "9b928c"), (r"velvet", "velvet", "4a3440"),
    (r"lace|mesh|fishnet", "lace", "2a2a2c"), (r"glass|crystal", "glass", "8fa3ad"), (r"neon|emissive|led|light", "light", "cfe3e6"), (r"paint|enamel|lacquer", "paint", "6c6e70"), (r"dirt|dust|mud|grime|rust|stain", "dirt", "5c5247"),
    (r"skin", "skin", "b98d74"), (r"wood", "wood", "6b4d36"), (r"cotton|linen|fabric|oxford|nylon|polyester|jersey|canvas|cloth|textile|weave|twill|cord|flannel|tweed|spandex|lycra", "cloth", "6f6f71")]


def _hex(s: str) -> np.ndarray:
    s = s.lstrip("#")
    return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], np.float64)


def colours_in(*texts: str) -> list[str]:
    """The colours that names tell of, in their order: "black_lime" -> black's and lime's."""
    out = []
    for text in texts:
        for t in _tokens(text or ""):
            c = COLOURS.get(t) or COLOURS.get(re.sub(r"\d+$", "", t))
            if c and c not in out:
                out.append(c)
    return out


def cloth_of(path: str) -> tuple[str, str]:
    low = path.rsplit("\\", 1)[-1].lower()
    return next(((n, c) for pat, n, c in CLOTHS if re.search(pat, low)), next(((n, c) for pat, n, c in CLOTHS if re.search(pat, path.lower())), ("paint", "6c6e70")))


# --- V's bones -----------------------------------------------------------------------------------------------------------

FINGER = ("Thumb", "Index", "Middle", "Ring", "Pinky")
UP = {"Hips": None, "Spine": "Hips", "Spine1": "Spine", "Spine2": "Spine1", "Spine3": "Spine2", "Neck": "Spine3", "Neck1": "Neck", "Head": "Neck1"}
OURS = {"Hips": "SKEL_Pelvis", "Spine": "SKEL_Spine0", "Spine1": "SKEL_Spine1", "Spine2": "SKEL_Spine2", "Spine3": "SKEL_Spine3", "Neck": "SKEL_Neck1", "Head": "SKEL_Head"}  # our own stand-in's, to fill what a mod's bones leave open
for _s, _l in (("Left", "L"), ("Right", "R")):
    UP.update({f"{_s}Shoulder": "Spine3", f"{_s}Arm": f"{_s}Shoulder", f"{_s}ForeArm": f"{_s}Arm", f"{_s}Hand": f"{_s}ForeArm", f"{_s}UpLeg": "Hips", f"{_s}Leg": f"{_s}UpLeg", f"{_s}Foot": f"{_s}Leg", f"{_s}ToeBase": f"{_s}Foot"})
    UP.update({f"{_s}Hand{f}{i}": f"{_s}Hand{f}{i - 1}" if i > 1 else f"{_s}Hand" for f in FINGER for i in (1, 2, 3)})
    OURS.update({f"{_s}{a}": f"SKEL_{_l}_{b}" for a, b in (("Shoulder", "Clavicle"), ("Arm", "UpperArm"), ("ForeArm", "Forearm"), ("Hand", "Hand"), ("UpLeg", "Thigh"), ("Leg", "Calf"), ("Foot", "Foot"), ("ToeBase", "Toe0"))})
MUST = [n for n in UP if n in OURS]
SEGMENTS = [("Hips", "Spine"), ("Spine", "Spine1"), ("Spine1", "Spine2"), ("Spine2", "Spine3"), ("Spine3", "Neck"), ("Neck", "Head")] + [
    (s + a, s + b) for s in ("Left", "Right") for a, b in (("Shoulder", "Arm"), ("Arm", "ForeArm"), ("ForeArm", "Hand"), ("UpLeg", "Leg"), ("Leg", "Foot"), ("Foot", "ToeBase"))]


def main_bone(name: str) -> str | None:
    """A main bone's name here, or None for the many small ones that help muscles, cloth and faces along."""
    m = re.fullmatch(r"(Left|Right)(In)?Hand(Thumb|Index|Middle|Ring|Pinky)(\d?)", name)
    if m:
        side, palm, finger, no = m.groups()
        if palm:
            return f"{side}HandThumb1" if finger == "Thumb" else f"{side}Hand"
        n = int(no or 1) + (finger == "Thumb")
        return f"{side}Hand{finger}{min(n, 3)}"
    return name if name in UP else None


def whole(known: dict[str, np.ndarray], man: bool = False) -> list[skeleton.Bone]:
    """V's main bones: those that the mod's meshes tell, and for the rest a person's usual ones, sized and placed by them."""
    ours = {b.name: np.asarray(b.head, float) + [0, 1.0, 0] for b in body.stand_in("jason" if man else "lucia").bones}
    usual = {n: ours[OURS[n]] for n in MUST}
    have = [n for n in MUST if n in known]
    size = 1.0
    if len(have) > 1:
        a, b = np.array([usual[n][1] for n in have]), np.array([known[n][1] for n in have])
        if np.ptp(a) > 0.12:
            size = float(np.clip(((a - a.mean()) @ (b - b.mean())) / ((a - a.mean()) @ (a - a.mean())), 0.7, 1.4))
    out = dict(known)
    if not have:
        out.update(usual)
        have = MUST
    for n in MUST:
        if n not in out:
            near = min(have, key=lambda k: np.linalg.norm(usual[k] - usual[n]))
            out[n] = known[near] + (usual[n] - usual[near]) * size if near in known else usual[n]
    bones = []
    for n, up in UP.items():
        if n in out:
            while up and up not in out:
                up = UP[up]
            bones.append(skeleton.Bone(n, np.asarray(out[n], float), up))
    return bones


HEAD = re.compile(r"jaw|eye|lid|brow|\blip|mouth|cheek|nose|tongue|teeth|ear_|hair|skull|nosabial", re.I)


def carrier(name: str, at: np.ndarray, bones: dict[str, np.ndarray]) -> str:
    """The main bone that a small one goes with: the nearest limb of its side."""
    if HEAD.search(name):
        return "Head"
    side = "Left" if re.match(r"l_|left|.*_l(_|$)|.*left", name, re.I) else "Right" if re.match(r"r_|right|.*_r(_|$)|.*right", name, re.I) else ""
    if not np.isfinite(at).all():
        return "Spine2"
    best, out = np.inf, "Spine2"
    for a, b in SEGMENTS + [("Head", None)]:
        if side and a.startswith(("Left", "Right")) and not a.startswith(side):
            continue
        p, q = bones[a], bones[b] if b else bones[a] + [0, 0.2, 0]
        v = q - p
        t = float(np.clip(((at - p) @ v) / max(float(v @ v), 1e-9), 0, 1))
        d = float(np.linalg.norm(at - p - t * v))
        if d < best - 1e-4:
            best, out = d, a
    return out


# --- the locker ----------------------------------------------------------------------------------------------------------

@dataclass
class Swatch:
    id: str
    name: str
    colour: str = ""
    icon: tuple | None = None  # (atlas, part): the mod's own picture of it


@dataclass
class Item:
    id: str  # its mesh name in the app
    name: str
    path: str
    code: str  # t1, l1, s1 ...: where the game's names say it is worn
    sexes: str
    meshes: list  # (archive, its key): the garment, then what belongs to it (decals, zips)
    swatches: list[Swatch] = field(default_factory=list)
    triangles: int = 0
    positions: np.ndarray | None = None  # a sample of its points
    problem: str = ""
    placed: object = None
    extra: list = field(default_factory=list)  # what each of its meshes adds: "", "zip", "decals"
    title: str = ""  # what the mod calls it in the game, where it says so (labels.py)
    icon: tuple | None = None
    labels: dict | None = None  # (which mesh, which part) -> its material's name in the app


@dataclass
class Paint:
    """Where one paint of a layered material shows, and with what."""
    id: str
    name: str
    colour: str
    share: float
    known: bool = False  # the mod itself says its colour


@dataclass
class Material:
    name: str
    base: str
    values: dict
    look: str = ""  # the appearance it is for
    masked: bool = False

    def get(self, *names: str):
        low = {k.lower(): v for k, v in self.values.items()}
        return next((low[n.lower()] for n in names if n.lower() in low), None)

    def path(self, *names: str) -> str:
        low = {k.lower(): v for k, v in self.values.items()}
        return next((str(low[n.lower()]) for n in names if isinstance(low.get(n.lower()), red.Ref) and low[n.lower()]), "")


PICTURE = ("BaseColor", "DiffuseTexture", "Diffuse", "Albedo", "DiffuseMap", "ColorTexture", "BaseTexture", "MainTexture", "BaseColorTexture", "SecondaryDiffuse")
NORMAL = ("GlobalNormal", "Normal", "NormalTexture", "NormalMap", "BakedNormal")


class Locker:
    def __init__(self, path: str):
        self.path = path
        files = archives(path) if os.path.isdir(path) else [path]
        self.archives = [red.Archive(p) for p in files]
        self.items: list[Item] = []
        self.left_out: OrderedDict[str, int] = OrderedDict()
        self.known: dict[str, dict[str, np.ndarray]] = {"f": {}, "m": {}}  # the main bones that the mod's meshes tell of, for each body
        self._files: OrderedDict = OrderedDict()
        self._setups: dict = {}
        self._facts: dict = {}
        self._masks: OrderedDict = OrderedDict()
        self._made: dict = {}  # which material each picture of the piece loaded last shows
        self.missing: set[str] = set()  # pictures and paints that are only in the game
        self._side = SIDE
        self._lock = threading.RLock()
        self._kinds: dict | None = None
        self._read()
        self.named = 0
        if self.items:
            try:
                self.named = labels.put_on(self)
            except BROKEN:  # names are a nicety: without them the files' own do
                pass

    # --- finding things --------------------------------------------------------------------------------------------------

    def _find(self, path: str, near=None):
        """(archive, key) of a file by its path: in the asking file's own archive first."""
        if not path:
            return None
        h = red.path_hash(path.lstrip("*"))
        for a in ([near] if near is not None else []) + self.archives:
            if h in a:
                return a, h
        return None

    def by_path(self, path: str, near=None) -> red.File | None:
        """A file of the mod by its path; None where only the game has it."""
        got = self._find(path, near)
        try:
            return self.file(*got) if got else None
        except BROKEN:
            return None

    def of_kind(self, kind: str, tell: bool = False):
        """The mod's files of one class: (archive, file), or with their keys too."""
        if self._kinds is None:
            self._kinds = {}
            ends = {".csv": "C2dArray", ".json": "JsonResource"}
            for a in self.archives:
                for h in a.files:
                    p = a.names.get(h, "")
                    k = ends.get(os.path.splitext(p)[1]) if p else a.kind(h) if sum(s[2] for s in a.files[h]) < 32 << 20 else ""
                    if k:
                        self._kinds.setdefault(k, []).append((a, h))
        for a, h in self._kinds.get(kind, []):
            try:
                f = self.file(a, h)
            except BROKEN:
                continue
            if f.root_name == kind:
                yield (a, f, h) if tell else (a, f)

    def icon(self, iid: str, swatch: str | None = None) -> np.ndarray | None:
        """The mod's own picture of a garment (in one colour), as RGBA."""
        with self._lock:
            it = self.item(iid)
            at = next((s.icon for s in it.swatches if s.id == swatch), None) if swatch else None
            at = at or (None if swatch else it.icon)
            try:
                return labels.icon(self, *at) if at else None
            except BROKEN:
                return None

    def file(self, a, h) -> red.File:
        k = (a.path, h)
        if k in self._files:
            self._files.move_to_end(k)
            return self._files[k]
        f = self._files[k] = red.File(*a.raw(h))
        while len(self._files) > 24:
            self._files.popitem(last=False)
        return f

    # --- what is in it ---------------------------------------------------------------------------------------------------

    def _read(self) -> None:
        found, broken = [], 0
        for a in self.archives:
            told: dict[int, str] = {}  # what files without a name are called by others that use them
            blind = []
            for h in a.files:
                if h not in a.names:
                    try:
                        d, _ = a.raw(h)
                        f = red.File(d, [], only_root=True)
                    except BROKEN:
                        continue
                    told.update((red.path_hash(p), red.clean(p)) for p in f.imports)
                    if f.root_name == "CMesh":
                        blind.append(h)
                elif a.names[h].endswith(".mesh"):
                    found.append((a, h, a.names[h]))
            found += [(a, h, told.get(h, "")) for h in blind]
        out = lambda why: self.left_out.__setitem__(why, self.left_out.get(why, 0) + 1)  # noqa: E731
        seen, rows = {}, []
        for a, h, path in found:
            if path and self._unworn(path, out):
                continue
            same = (h, tuple(s[1:] for s in a.files[h]))
            if same in seen:  # the same file in two of its archives
                continue
            seen[same] = 1
            try:
                f = self.file(a, h)
                m = red.mesh(f)
            except BROKEN:
                broken += 1
                continue
            if small(m.bones):
                out("made for children")
                continue
            path = path or self._name_of(f)
            shape = (tuple((len(c.faces), c.positions.tobytes()[:4096]) for c in m.chunks), str(m.looks))
            twin = (*shape, sex_of(path)) if path else shape
            if twin in seen:  # one more of the same, for V's cyberware or for somebody else in the game
                continue
            if not path or self._unworn(path, out):
                if not path:
                    path = f"piece {len(rows) + 1}.mesh"
                else:
                    continue
            seen[twin] = seen[shape] = 1
            rows.append((a, h, path, m))
            if len(rows) >= MOST:
                out("more garments than one mod can show here")
                break
        for _ in range(broken):
            out("couldn't be read")
        for a, h, path, m in rows:
            sx = sex_of(path)
            for n, at in m.bones:
                k = main_bone(n)
                if k and np.isfinite(at).all():
                    for s in sx:
                        self.known[s].setdefault(k, at)
        self._gather(rows)

    @staticmethod
    def _unworn(path: str, out) -> bool:
        stem = path.rsplit("\\", 1)[-1].rsplit(".", 1)[0]
        if CHILD.search(path):
            out("made for children")
        elif BODY.search(stem):
            out("bodies, skin and cyberware")
        elif NOT_WORN.search(stem):
            return True  # copies for shadows and for the view through V's own eyes: nothing is lost
        else:
            return False
        return True

    def _name_of(self, f: red.File) -> str:
        """A path for a mesh that nothing names: its textures lie beside it, and are called like it."""
        got: Counter = Counter()
        for e in f.root.get("materialEntries", []) if isinstance(f.root.get("materialEntries"), list) else []:
            try:
                mat = self._material(f, str(e.get("name", "")), "")
            except BROKEN:
                continue
            for v in (mat.values.values() if mat else ()):
                if isinstance(v, red.Ref) and "\\" in v and not v.startswith(("engine\\", "base\\surfaces", "base\\materials")):
                    for part in v.lower().split("\\"):
                        m = re.search(r"[a-z]{1,2}\d_\d{3}_[a-z]{2,3}_[a-z0-9_]+", part)
                        if m:
                            got[re.sub(r"(_masksset|_d\d+|_n\d+|_[a-z]?\d{1,2})$", "", m.group(0).split(".")[0])] += 1
        return got.most_common(1)[0][0] + ".mesh" if got else ""

    def _gather(self, rows: list) -> None:
        """Garments from their files: a file named like another with "_decals" or "_zip" after it is a part of that one."""
        stem = lambda p: p.rsplit(".mesh", 1)[0]  # noqa: E731
        taken, items = set(), []
        order = sorted(range(len(rows)), key=lambda i: len(rows[i][2]))
        host: dict[int, int] = {}
        for i in order:
            a, _h, p, _m = rows[i]
            for j in order:
                q = rows[j][2]
                if j != i and j not in host and rows[j][0] is a and len(q) < len(p) and stem(p).startswith(stem(q)) and PARTS.match(stem(p)[len(stem(q)):]):
                    host[i] = j
                    break
        for i, (a, h, path, m) in enumerate(rows):
            if i in host:
                continue
            files = [(a, h)] + [(rows[j][0], rows[j][1]) for j in range(len(rows)) if host.get(j) == i]
            name = clean_name(path) or "Piece"
            clash = sum(clean_name(r[2]) == name and sex_of(r[2]) == sex_of(path) for k, r in enumerate(rows) if k not in host) > 1
            if clash and len({r[0].path for r in rows}) > 1:
                name = f"{name} ({os.path.splitext(os.path.basename(a.path))[0]})"
            sx = sex_of(path)
            n = 2
            while (name.lower(), sx) in taken:
                name, n = f"{name} ({n})" if n == 2 else re.sub(r"\(\d+\)$", f"({n})", name), n + 1
            taken.add((name.lower(), sx))
            iid = f"{name}, for men" if sx == "m" and any(clean_name(r[2]) == clean_name(path) and "f" in sex_of(r[2]) for r in rows) else name
            code = CODE.match(path.rsplit("\\", 1)[-1])
            it = Item(iid, name, path, code.group("at") + code.group("layer") if code else "", sx, files)
            it.extra = [""] + [tidy(stem(rows[j][2])[len(stem(path)):]).lower() for j in range(len(rows)) if host.get(j) == i]
            pts = [c.positions for _a, _h, _p, x in [rows[i]] + [rows[j] for j in range(len(rows)) if host.get(j) == i] for c in x.chunks]
            it.triangles = sum(len(c.faces) for j in [i] + [j for j in range(len(rows)) if host.get(j) == i] for c in rows[j][3].chunks)
            try:
                first = self._material(self.file(a, h), next(iter(m.looks.values()), [""])[0], "", a)
                if first is not None and first.path("Strand_Alpha"):
                    it.code = "hh"
            except BROKEN:
                pass
            p = np.concatenate(pts)
            it.positions = p[::max(1, len(p) // 4000)].copy()
            taken_looks: set[str] = set()
            for look in m.looks or {"default": []}:
                nm = re.sub(r"\s+", " ", re.sub(r"[_+]+|(?<=[a-z])(?=[A-Z])", " ", look)).strip()
                nm = nm[:1].upper() + nm[1:60] or "Default"
                if look not in taken_looks:
                    taken_looks.add(look)
                    c = colours_in(look)
                    it.swatches.append(Swatch(look, nm, "#" + c[0] if c else ""))
            it.swatches.sort(key=lambda s: self._short_of(it, s.id))  # those that the mod has all pictures for come first
            items.append(it)
        self.items = items
        for it in items:
            it.placed = place(it, self.landmarks(it))

    def _short_of(self, it: Item, look: str) -> int:
        """How much of an appearance is only in the game."""
        a, h = it.meshes[0]
        try:
            f = self.file(a, h)
            m = f.__dict__.setdefault("_looks", None) or red.looks(f, 1)
            f.__dict__["_looks"] = m
            short = 0
            for n in dict.fromkeys(m.get(look, [])):
                mat = self._material(f, n, look, a)
                if mat is None:
                    short += 2
                    continue
                if mat.path("MultilayerSetup") or mat.path("MultilayerMask"):
                    wants = [mat.path("MultilayerSetup"), mat.path("MultilayerMask")]
                else:
                    wants = [mat.path(*PICTURE) or mat.path("Strand_Alpha")]
                    short += 2 * (not wants[0]) + 3 * ("\\fx\\" in mat.base.lower())  # holograms and other tricks of light
                short += sum(1 for w in wants if w and not plain(w) and self._find(w, a) is None)
            return short
        except BROKEN:
            return 9

    def landmarks(self, it: Item):
        return skeleton.landmarks(self.bones(it.sexes))

    def bones(self, sexes: str) -> list[skeleton.Bone]:
        man = sexes == "m"
        return whole(self.known["m" if man else "f"], man)

    def why_empty(self) -> str:
        if not self.left_out:
            return "there are no clothes in it. It may hold only textures, scripts, cars or places: import the mod that has the clothes' meshes."
        why = max(self.left_out, key=self.left_out.get)
        return f"nothing in it can be worn in GTA VI: {why}."

    def note(self) -> str:
        """What was left out, for people."""
        if not self.left_out:
            return ""
        return "Left out: " + "; ".join(f"{n} {why}" if why.startswith(("made", "couldn't")) else why if why.startswith("more") else f"{n} of {why}" for why, n in self.left_out.items()) + "."

    def item(self, iid: str) -> Item:
        got = next((i for i in self.items if i.id == iid), None)
        if got is None:
            raise LockerError(f"\"{iid}\" is no longer in this file.")
        return got

    def files(self) -> list[str]:
        return [a.path for a in self.archives]

    def about(self) -> list[str]:
        """For the help report."""
        rows = [f"Cyberpunk mod: {len(self.archives)} archive(s), {sum(len(a.files) for a in self.archives)} files, {sum(len(a.names) for a in self.archives)} with names. {self.note()}"]
        for it in self.items[:30]:
            rows.append(f"  {it.id}: {it.code or '-'}, {it.sexes}, {it.triangles} triangles, {len(it.meshes)} mesh(es), {len(it.swatches)} colours, {it.placed.slot if it.placed else None}. {it.problem}".rstrip())
        if self.missing:
            rows.append(f"  only in the game: {len(self.missing)} files, such as {', '.join(sorted(self.missing)[:4])}")
        return rows

    # --- materials -------------------------------------------------------------------------------------------------------

    def _material(self, f: red.File, name: str, look: str, near=None) -> Material | None:
        """A mesh's material by its name, with what it inherits. "red@cloth" is one "@cloth" for many colours: its paths have {material} in them."""
        entries = {str(e.get("name", "")): e for e in f.root.get("materialEntries", []) if isinstance(e, dict)} if isinstance(f.root.get("materialEntries"), list) else {}
        word = name.split("@")[0] if "@" in name else name
        e = entries.get(name) or (entries.get("@" + name.split("@", 1)[1]) or entries.get(name.split("@", 1)[1]) if "@" in name else None)
        if e is None:
            return None
        i = int(e.get("index", 0) or 0)
        values, base, masked = {}, "", False
        nth = lambda key: (f.root.get(key) or [])[i] if isinstance(f.root.get(key), list) and i < len(f.root[key]) else None  # noqa: E731
        inst = None
        if e.get("isLocalInstance"):
            buf = f.root.get("localMaterialBuffer") if isinstance(f.root.get("localMaterialBuffer"), dict) else {}
            heads = buf.get("rawDataHeaders") if isinstance(buf.get("rawDataHeaders"), list) else []
            if i < len(heads):
                raw = f.__dict__.setdefault("_raw_materials", None) or f.buffer(buf.get("rawData", -1))
                f.__dict__["_raw_materials"] = raw
                at, n = int(heads[i].get("offset", 0)), int(heads[i].get("size", 0))
                if raw[at:at + 4] == b"CR2W":
                    inst = red.File(raw[at:at + n], [])
            if inst is None:
                inner = buf.get("materials") if isinstance(buf.get("materials"), list) else []
                hold = inner[i] if i < len(inner) else nth("preloadLocalMaterialInstances") if nth("preloadLocalMaterialInstances") is not None else nth("localMaterialInstances")
                if isinstance(hold, red.Handle):
                    o = f.get(hold)
                    values, base, masked = f.values(o), str(o.get("baseMaterial") or ""), bool(o.get("enableMask"))
        else:
            base = str(nth("externalMaterials") or nth("preloadExternalMaterials") or "")
        if inst is not None:
            values, base, masked = inst.values(inst.root), str(inst.root.get("baseMaterial") or ""), bool(inst.root.get("enableMask"))
        names = {"material": word, "variant": word}
        for k, bit in enumerate(word.split("+"), 1):
            names[f"material.{k}"] = names[f"variant.{k}"] = bit
        fill = lambda s: re.sub(r"\{([a-z_.0-9]+)\}", lambda m: names.get(m.group(1), {"gender": "w"}.get(m.group(1), m.group(0))), s.lstrip("*")) if "{" in s or s.startswith("*") else s  # noqa: E731
        base = fill(base)
        for _ in range(8):  # what it is made after, as long as the mod has it
            got = self._find(base, near)
            if got is None:
                break
            g = self.file(*got)
            if g.root_name != "CMaterialInstance":
                break
            values = {**g.values(g.root), **values}
            masked = masked or bool(g.root.get("enableMask"))
            base, near = fill(str(g.root.get("baseMaterial") or "")), got[0]
        return Material(name, base, {k: red.Ref(fill(v)) if isinstance(v, red.Ref) else v for k, v in values.items()}, look, masked)

    def _picture(self, path: str, near=None, side: int = 0):
        """A texture of the mod, or None where only the game has it."""
        got = self._find(path, near)
        if got is None:
            self.missing.add(path)
            return None
        f = self.file(*got)
        try:
            img = red.texture(f, side or self._side)
        except BROKEN:
            return None
        setup = f.root.get("setup") if isinstance(f.root.get("setup"), dict) else {}
        if not setup.get("isGamma") and setup.get("compression") in ("TCM_DXTNoAlpha", "TCM_DXTAlpha", "TCM_QualityColor") and "Normal" not in str(setup.get("group")):
            return img, True
        return img, False

    def _stack(self, mat: Material, near=None, colours: dict | None = None):
        """A layered material -> (masks, [one row for each layer, from the cloth up], its paints). colours: the player's, by a paint's id."""
        key = (mat.path("MultilayerSetup"), mat.path("MultilayerMask"))
        setup, mask, spot = self._setup(key[0], near), None, (key[1], self._side)
        if spot in self._masks:
            mask = self._masks[spot]
            self._masks.move_to_end(spot)
        else:
            got = self._find(key[1], near)
            if got is not None:
                try:
                    mask = red.layers(self.file(*got), min(self._side, 1024))
                except BROKEN:
                    mask = None
            elif key[1] and not plain(key[1]):
                self.missing.add(key[1])
            self._masks[spot] = mask
            while len(self._masks) > 6:
                self._masks.popitem(last=False)
        n = len(setup) if mask is None else min(len(mask), max(len(setup), 1))
        if mask is None:
            mask = np.zeros((max(n, 1), 8, 8), np.uint8)
            mask[:min(3, max(n, 1)) if "white" in key[1].lower() else 1] = 255
            n = len(mask)
        rows = (setup + [{}] * n)[:n]
        few = mask[:n, ::max(1, mask.shape[1] // 128), ::max(1, mask.shape[2] // 128)].astype(np.float32) / 255
        left, share = np.ones(few.shape[1:], np.float32), np.zeros(n)
        cover = [few[i] * float(np.clip(rows[i].get("opacity", 1.0), 0, 1)) if i else np.ones_like(left) for i in range(n)]
        for i in reversed(range(n)):
            share[i] = float((cover[i] * left).mean())
            left = left * (1 - cover[i])
        groups: OrderedDict = OrderedDict()
        for i, r in enumerate(rows):
            groups.setdefault((str(r.get("material") or ""), str(r.get("colorScale") or "")), []).append(i)
        out, stack = [], [None] * n
        told = colours_in(mat.look if mat.look != "default" else "", mat.name, key[0].rsplit("\\", 1)[-1].rsplit(".", 1)[0])
        for (path, scale), at in sorted(groups.items(), key=lambda g: -share[g[1]].sum()):
            word, usual = cloth_of(path) if path else ("cloth", "6f6f71")
            exact = self._own_colour(path, scale, near)
            c = exact
            if c is None:
                c = usual if word in ("metal", "gold", "brass", "bronze", "dirt", "light") else told.pop(0) if told else usual
            pid = f"{mat.look}/{at[0]}"
            mine = (colours or {}).get(pid)
            if share[at].sum() > 0.004:
                out.append(Paint(pid, word, "#" + c, round(float(share[at].sum()), 3), exact is not None))
            for k, i in enumerate(at):  # a second layer of one paint is usually worn edges and folds: a shade lighter
                stack[i] = {"name": paint_name(path) or word.capitalize(), "paint": pid, "colour": (mine or "#" + c).lower(), "first": "#" + c.lower(), "shade": min(k, 2), "opacity": float(np.clip(rows[i].get("opacity", 1.0), 0, 1)) if i else 1.0,
                            "share": float(share[i]), "known": exact is not None}
        return mask, stack, out

    def paints(self, mat: Material, near=None, colours: dict | None = None) -> tuple[np.ndarray, list[Paint]]:
        """A layered material -> (its picture, its paints)."""
        mask, stack, out = self._stack(mat, near, colours)
        h, w = mask.shape[1:]
        img = np.empty((h, w, 3), np.float32)
        for i, r in enumerate(stack):
            c = shaded(_hex(r["colour"]), r["shade"]).astype(np.float32)
            if not i:
                img[:] = c
            elif r["opacity"] > 0 and r["share"]:
                img += (c - img) * (mask[i].astype(np.float32)[..., None] * (r["opacity"] / 255))
        rgba = np.full((h, w, 4), 255, np.uint8)
        rgba[..., :3] = img.round().clip(0, 255)
        return rgba, out

    def layers(self, iid: str, swatch: str | None = None, colours: dict | None = None) -> dict[str, list[dict]]:
        """The layers of a garment's layered pictures, from the cloth up, by the names that load() gives the pictures. Each says its colour, where it is
        ("mask", None: everywhere) and how much of what lies under it it covers ("opacity")."""
        with self._lock:
            self.load(iid, swatch, colours)
            out: dict[str, list[dict]] = {}
            for name, (a, mat, label) in self._made.items():
                if mat is not None and (mat.path("MultilayerSetup") or mat.path("MultilayerMask")):
                    mask, stack, _p = self._stack(mat, a, (colours or {}).get(label))
                    out[name] = [{**r, "mask": mask[i] if i else None} for i, r in enumerate(stack) if not i or r["opacity"] > 0 and r["share"] > 0.0004]
            return out

    def _setup(self, path: str, near=None) -> list[dict]:
        if path not in self._setups:
            got, rows = self._find(path, near), []
            if got is not None:
                f = self.file(*got)
                rows = [x if isinstance(x, dict) else {} for x in f.root.get("layers", [])] if isinstance(f.root.get("layers"), list) else []
            elif path:
                self.missing.add(path)
            self._setups[path] = rows
        return self._setups[path]

    def _own_colour(self, path: str, scale: str, near=None) -> str | None:
        """A paint's colour, where the mod brings the paint's own file."""
        got = self._find(path, near) if path else None
        if got is None:
            if path:
                self.missing.add(path)
            return None
        f = self.file(*got)
        over = f.root.get("overrides") if isinstance(f.root.get("overrides"), dict) else {}
        base = np.ones(3)
        tex = str(f.root.get("colorTexture") or "")
        pic = self._picture(tex, got[0], 64) if tex else None
        if pic is not None:
            base = linear(pic[0][..., :3].reshape(-1, 3).mean(0)) if not pic[1] else pic[0][..., :3].reshape(-1, 3).mean(0) / 255
        for c in over.get("colorScale", []) if isinstance(over.get("colorScale"), list) else []:
            v = c.get("v") if isinstance(c, dict) else None
            if v is not None and str(c.get("n")) == scale and len(v) >= 3:
                rgb = shown(np.asarray([float(x) for x in v[:3]]) * base)
                return "".join(f"{int(round(x)):02x}" for x in rgb)
        return None

    def picture(self, mat: Material, near=None, colours: dict | None = None, force: bool = False):
        """(RGBA, MaterialLook, notes, paints) of a material; None for one that isn't cloth: skin, or a print whose picture only the game has."""
        low = mat.base.lower()
        if SKIN.search(low) or re.search(r"(^|_)skin(_|$)", mat.name, re.I) and not mat.path("MultilayerSetup"):
            return None
        look, notes, paints = MaterialLook(double_sided=False), [], []
        n = self._picture(mat.path(*NORMAL), near) if mat.path(*NORMAL) and not plain(mat.path(*NORMAL)) else None
        if n is not None and np.ptp(n[0][::8, ::8, :2].reshape(-1, 2), axis=0).max() > 8:
            look.normal = up_normals(n[0])
        s = mat.get("NormalStrength")
        look.normal_scale = float(np.clip(s, 0, 2)) if isinstance(s, float) else 1.0
        if mat.path("MultilayerSetup") or mat.path("MultilayerMask") or "multilayer" in low:
            rgba, paints = self.paints(mat, near, colours)
            return rgba, look, notes, paints
        if mat.path("CapDiffuseTexture", "CapMaskTexture"):  # what hair paints on the scalp under it
            return None
        if mat.path("Strand_Alpha") or mat.path("Strand_Gradient"):
            return self._hair(mat, near, look)
        where = mat.path(*PICTURE)
        got = self._picture(where, near) if where and not plain(where) else None
        decal = "decal" in low
        tint, words = np.ones(3), colours_in(mat.look if mat.look != "default" else "", mat.name, where.rsplit("\\", 1)[-1].rsplit(".", 1)[0])
        v = mat.get("BaseColorScale")
        if isinstance(v, dict) and "X" in v or isinstance(v, dict) and v.get("") == "Vector4":
            tint = np.clip([float(v.get(k, 0) or 0) for k in "XYZ"], 0, 4)
        v = next((x for x in (mat.get("DiffuseColor"), mat.get("TintColor") if "glass" in low else None, mat.get("Color")) if isinstance(x, dict) and x.get("") == "Color"), None)
        if v is not None:
            tint = tint * linear(np.array([float(v.get(k, 0)) for k in ("Red", "Green", "Blue")]))
        if got is None:
            if decal and where and not plain(where):
                if not force:
                    return None
                notes.append("game")
                return self._plain(tint, words if v is None else [], look, notes)
            if where and not plain(where):
                notes.append("game")
            if "black" in where.lower() and plain(where):
                tint = tint * 0
            return self._plain(tint, words if where and not plain(where) and v is None else [], look, notes)
        img, raw = got
        img = img.copy()
        if raw or not np.allclose(tint, 1, atol=0.01):  # the game multiplies light, not the picture's numbers
            x = np.arange(256) / 255.0
            for c in range(3):
                img[..., c] = shown((x if raw else linear(x * 255)) * tint[c]).round().astype(np.uint8)[img[..., c]]
        cut = decal or mat.masked
        if not cut:
            img[..., 3] = 255
        elif mat.masked and not decal:
            t = mat.get("AlphaThreshold")
            t = float(t) if isinstance(t, float) else 0.38
            img[..., 3] = np.where(img[..., 3] > t * 255, 255, 0)
        look.see_through = bool(cut and img[..., 3].min() < 250)
        return img, look, notes, paints

    @staticmethod
    def _plain(tint, words, look, notes):
        rgba = np.full((8, 8, 4), 255, np.uint8)
        c = shown(tint * linear(_hex(words[0]))) if words else shown(np.minimum(tint, 1)) if not np.allclose(tint, 1, atol=0.01) else np.array([150, 150, 150]) if "game" in notes else np.array([235, 235, 235])
        rgba[..., :3] = np.clip(c, 0, 255).round()
        return rgba, look, notes, []

    def _hair(self, mat: Material, near, look):
        """Hair comes in strips with a picture of strands: their outline, and light and dark from root to tip."""
        a = self._picture(mat.path("Strand_Alpha"), near)
        if a is None:
            return None
        cut = a[0][..., 0] if np.ptp(a[0][..., 0]) > 8 else a[0][..., 3]
        c = _hex((colours_in(mat.look if mat.look != "default" else "", mat.name) or ["3a2b22"])[0])
        rgba = np.empty((*cut.shape, 4), np.uint8)
        g = self._picture(mat.path("Strand_Gradient"), near)
        light = np.ones(cut.shape, np.float32)
        if g is not None:
            light = np.asarray(Image.fromarray(g[0][..., 0]).resize(cut.shape[::-1], Image.BILINEAR), np.float32) / 255
            light = 0.6 + 0.6 * light
        rgba[..., :3] = np.clip(c * light[..., None], 0, 255)
        rgba[..., 3] = np.clip(cut.astype(np.float32) * 1.5, 0, 255)
        look.see_through = look.double_sided = True
        return rgba, look, [], []

    # --- one piece -------------------------------------------------------------------------------------------------------

    def _parts(self, it: Item, look: str):
        """Every part of a garment in one appearance: (which of its meshes, archive, chunk, bones, Material or None)."""
        for k, (a, h) in enumerate(it.meshes):
            f = self.file(a, h)
            try:
                m = red.mesh(f)
            except BROKEN:
                if not k:
                    raise
                continue
            mine = look if look in m.looks else "default" if "default" in m.looks else next(iter(m.looks), "")
            mats = m.looks.get(mine, [])
            for c in m.chunks:
                name = mats[c.number] if c.number < len(mats) else ""
                try:
                    mat = self._material(f, name, look, a) if name else None
                except BROKEN:
                    mat = None
                yield k, a, c, m.bones, mat

    def _labels(self, it: Item) -> dict:
        """What the parts' materials are called here: the same in every appearance, so that a change to one stays when the colour is changed."""
        if it.labels is None:
            rows: OrderedDict = OrderedDict()
            for k, (a, h) in enumerate(it.meshes):
                f = self.file(a, h)
                m = red.mesh(f)
                for c in m.chunks:
                    names = [v[c.number] if c.number < len(v) else "" for v in m.looks.values()] or [""]
                    rows.setdefault((k, *names), []).append((k, c.number, f, a))
            it.labels, used = {}, Counter()
            for (_k, *names), parts in rows.items():
                ends = {n.split("@", 1)[1] if "@" in n else n for n in names}
                f, a = parts[0][2:]
                try:
                    mat = self._material(f, names[0], "", a)
                except BROKEN:
                    mat = None
                low = mat.base.lower() if mat else ""
                word = it.extra[_k] or ("print" if "decal" in low else "glass" if "glass" in low else "")
                if len(ends) == 1 and (len(names) > 1 or "@" in names[0]) and not colours_in(next(iter(ends))):
                    said = tidy(next(iter(ends))).lower()
                    word = said if 2 < len(said) < 26 and not re.search(r"\d{2}|dynamic|material", said) and said != it.name.lower() else word
                word = f"{it.name}, {word}" if word else it.name  # the edits of a mod are kept by the material's name: each garment has its own
                used[word] += 1
                word = word if used[word] == 1 else f"{word} {used[word]}"
                for p in parts:
                    it.labels[p[0], p[1]] = word
        return it.labels

    def load(self, iid: str, swatch: str | None = None, colours: dict | None = None) -> Outfit:
        """colours: {material: {paint: "#rrggbb"}}, the player's own."""
        try:
            with self._lock:
                return self._load(self.item(iid), swatch, colours or {})
        except LockerError:
            raise
        except BROKEN as e:
            raise LockerError(f"{iid} can't be read: it may be damaged, or made in a way not known here ({e}).") from e

    def _load(self, it: Item, swatch: str | None, colours: dict, force: bool = False) -> Outfit:
        look = next((s.id for s in it.swatches if s.id == swatch), it.swatches[0].id)
        bones = self.bones(it.sexes)
        spots = {b.name: np.asarray(b.head, float) for b in bones}
        pos, uvs, faces, mats, names, skins = [], [], [], [], [], []
        textures, tex_names, looks, tex_of = [], [], [], []
        off, game, skipped, pictures, self._made = 0, 0, 0, {}, {}
        paints: dict[str, list[Paint]] = {}
        labels = self._labels(it)
        for k, a, c, own, mat in self._parts(it, look):
            if len(c.faces) < 8 and len(c.positions) < 24:  # a stub that a mod's maker left in place of a part they took out
                continue
            label = labels.get((k, c.number), it.name)
            key = (a.path, mat.name if mat else "", label if colours.get(label) else "")
            if key not in pictures:
                got = self.picture(mat, a, colours.get(label), force) if mat else self._plain(np.ones(3), colours_in(look), MaterialLook(), ["game"])
                pictures[key] = got
            got = pictures[key]
            if got is None:
                skipped += 1
                continue
            rgba, lk, notes, pt = got
            if label not in names:
                names.append(label)
                paints[label] = pt
            if key not in [t[0] for t in tex_of]:
                tex_of.append((key, len(textures)))
                textures.append(rgba)
                tex_names.append(f"{it.id}/{look}/{label}/{len(textures)}" + ("" if not colours.get(label) else f"/{sorted(colours[label].items())}"))
                looks.append(lk)
                self._made[tex_names[-1]] = (a, mat, label)
                game += "game" in notes
            t = next(i for k, i in tex_of if k == key)
            pos.append(c.positions)
            uvs.append(c.uvs)
            faces.append(c.faces + off)
            mats.append((np.full(len(c.faces), names.index(label)), np.full(len(c.faces), t)))
            sk: dict[str, np.ndarray] = {}
            for k in range(c.bone_index.shape[1]):
                w = c.bone_weight[:, k]
                for b in np.unique(c.bone_index[w > 0, k]):
                    if b >= len(own):
                        continue
                    n, at = own[b]
                    to = main_bone(n) or carrier(n, at, spots)
                    if to not in spots:
                        to = re.sub(r"(Thumb|Index|Middle|Ring|Pinky)\d$", "", to)
                    m = c.bone_index[:, k] == b
                    sk.setdefault(to, np.zeros(len(c.positions), np.float32))[m] += w[m]
            skins.append((sk, off, len(c.positions)))
            off += len(c.positions)
        if not pos and skipped and not force:  # all of it is prints that only the game has: better a plain colour than nothing
            return self._load(it, swatch, colours, True)
        if not pos:
            raise LockerError(f"{it.name} has nothing to show: " + ("its pictures are part of Cyberpunk 2077 itself, and only the mod's own files are read." if skipped else "its mesh is empty."))
        skin: dict[str, np.ndarray] = {}
        for sk, at, n in skins:
            for b, w in sk.items():
                skin.setdefault(b, np.zeros(off, np.float32))[at:at + n] += w
        notes = []
        guessed = [p for ps in paints.values() for p in ps if not p.known]
        if guessed and max(len(ps) for ps in paints.values()) > 1:
            notes.append("It is painted in layers. Where each paint goes is exact, but most colours are part of Cyberpunk 2077 itself, so they are guessed from the names in the mod. Change the paints under Mods, Edit.")
        elif guessed:
            notes.append("Its colour is part of Cyberpunk 2077 itself, so it is guessed from the names in the mod. Change it under Mods, Edit.")
        if game:
            notes.append("Some of its pictures are part of Cyberpunk 2077 itself and not in the mod. Those parts have a plain colour.")
        if any(", glass" in n for n in names):
            notes.append("It has glass or see-through parts. They will be solid in the game.")
        out = Outfit(it.name, np.concatenate(pos).astype(np.float32), np.concatenate(faces).astype(np.uint32), np.concatenate(uvs).astype(np.float32), np.concatenate([t for _m, t in mats]).astype(np.int32), textures,
                     tex_names, "+Z", notes, bones, skin, "cp77", looks, names, np.concatenate([m for m, _t in mats]).astype(np.int32))
        out.paints = {k: [vars(p) for p in v] for k, v in paints.items() if v}
        return out

    def facts(self, iid: str, swatch: str | None = None) -> dict:
        """A piece's materials, colours and paints, from small copies of its pictures: a mod can hold a hundred garments."""
        it = self.item(iid)
        look = next((s.id for s in it.swatches if s.id == swatch), it.swatches[0].id)
        if (iid, look) not in self._facts:
            with self._lock:
                self._side = 64
                try:
                    o = self.load(iid, look)
                finally:
                    self._side = SIDE
            rows = []
            for i, n in enumerate(o.materials):
                t = int(o.face_tex[o.face_material == i][0])
                img = o.textures[t]
                px = img[::max(1, img.shape[0] // 32), ::max(1, img.shape[1] // 32)].reshape(-1, 4).astype(float)
                w = px[:, 3:] / 255
                c = (px[:, :3] * w).sum(0) / max(w.sum(), 1e-6)
                rows.append({"name": n, "colour": "#" + "".join(f"{int(round(v)):02x}" for v in c), "plain": max(img.shape[:2]) <= 8, "clear": bool(o.look[t].see_through),
                             "paints": o.paints.get(n, [])})
            self._facts[iid, look] = {"materials": rows, "triangles": int(len(o.faces)), "notes": o.notes}
        return self._facts[iid, look]


def archives(folder: str) -> list[str]:
    return sorted(glob.glob(os.path.join(glob.escape(folder), "**", "*.archive"), recursive=True))


def shaded(c: np.ndarray, k: int) -> np.ndarray:
    """A paint's colour where a later layer of it lies: a shade lighter each time."""
    return np.clip(c * (1 + 0.09 * k) + 3 * k, 0, 255)


def paint_name(path: str) -> str:
    """"...\\fabric\\cotton\\cotton_oxford_01_100.mltemplate" -> "Cotton oxford"."""
    s = path.replace("/", "\\").rsplit("\\", 1)[-1].rsplit(".", 1)[0]
    words = [w for w in _tokens(s) if not re.fullmatch(r"\d+|x\d*|ml|template|mltemplate|default|base|new", w)]
    words = [w for i, w in enumerate(words) if w not in words[:i]][:4]
    return (" ".join(words)[:1].upper() + " ".join(words)[1:])[:40]


def tidy(name: str) -> str:
    """A material's name for people: "black@zip" -> "Zip", "ml_t1_073_ma_shirt__torn_shirt_masksset" -> "Shirt torn"."""
    s = name.split("@", 1)[1] if "@" in name else name
    s = re.sub(r"^ml_|_?masksset", "", s)
    words = _tokens(CODE.sub("", s.lower()))
    words = [w for i, w in enumerate(words) if w not in words[:i] and w not in ("pwa", "pma", "wa", "ma")]
    s = " ".join(words) or name
    return (s[:1].upper() + s[1:])[:60]


def plain(path: str) -> bool:
    """A picture of the game's that is only a colour: placeholders and editor textures."""
    return bool(re.search(r"\\placeholder\\|engine\\textures\\editor\\|(^|\\)(white|black|grey|gray|normal|flat_normal|default_normal|default)(_\w{1,8})?\.(xbm|mlmask)$", path.lower()))


def linear(v) -> np.ndarray:
    x = np.asarray(v, float) / 255
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def shown(v) -> np.ndarray:
    x = np.clip(np.asarray(v, float), 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055) * 255


def up_normals(img: np.ndarray) -> np.ndarray:
    """Two channels, with green down -> RGB with green up."""
    x, y = img[..., 0].astype(np.float32) / 127.5 - 1, 1 - img[..., 1].astype(np.float32) / 127.5
    z = np.sqrt(np.clip(1 - x * x - y * y, 0.0025, 1))
    return ((np.stack([x, y, z], 2) + 1) * 127.5).round().astype(np.uint8)


# --- where it is worn ----------------------------------------------------------------------------------------------------

TOPS = {"Top", "Shirt", "Jacket", "Gilet", "Sweater or hoodie", "Bra or bikini top", "Swimsuit", "Full body", "Body armour", "Necklace", "Bag"}
WORN = {  # the letter in the game's file names -> (usual slot, others that a name may call for)
    "t1": ("Top", TOPS), "t2": ("Jacket", TOPS), "t0": ("Top", TOPS), "l": ("Trousers, shorts or skirt", {"Leggings", "Underwear", "Socks", "Full body", "Swimsuit"}), "s": ("Shoes", {"Socks"}),
    "g": ("Gloves", {"Bracelet", "Watch", "Rings"}), "hh": ("Hair", set()), "h2": ("Hat", {"Mask", "Glasses", "Helmet", "Headphones"}), "h1": (None, {"Mask", "Glasses", "Hat", "Earrings", "Helmet", "Headphones", "Necklace"})}


def place(it: Item, lm) -> slots.Placement:
    """The game's file names say where a garment is worn (t1 a shirt, t2 a jacket, l1 trousers); its name says more."""
    c = it.code
    slot, may = WORN.get(c) or WORN.get(c[:1]) or (None, None)
    words = slots.by_name(it.name)[0]
    words = "Leggings" if re.search(r"legging|tights|stockings?\b|fishnets?\b|pantyhose|hosiery", it.name, re.I) and c[:1] in ("l", "") and np.ptp(it.positions[:, 1]) > 0.55 else words
    words = None if words == "Underwear?" else words
    if may is None:
        p = slots.place(it.name, it.positions, lm, [])
        if words == "Leggings":
            p.slot = words
        return p
    if words in may:
        got, how = words, "its name"
    elif slot:
        got, how = slot, f"the game's own name for it ({c})"
    else:
        got, how = slots.by_body(it.positions, lm)
    p = slots.Placement(it.name, got, how)
    if got:
        p.types = slots.rank_types(it.name, got)
    return p
