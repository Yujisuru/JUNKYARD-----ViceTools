"""What a Cyberpunk 2077 mod calls its clothes, and their pictures: the names and icons that its maker wrote for the game's own inventory.

They lie in several places. A list beside the archive (.yaml, TweakXL's) has one entry for each item: which entity it is, which of its looks, what it is
called and which icon it has. Inside the archive, a table (.csv) says which file an entity is, that file and the one it names (.ent, .app) say which
mesh and which of the mesh's colours it wears, a text file (.json) has the names, and an atlas (.inkatlas) says where on a picture each icon is.
Only the mod's own files are read. Whatever is missing or not understood is passed over: then a garment keeps the name of its file."""
from __future__ import annotations

import os
import re
from collections import Counter, OrderedDict

import numpy as np
from PIL import Image

from . import plainyaml, red

TEXTS = (".yaml", ".yml", ".xl")
RECORDS = 4000  # items of one mod
ICON = 256  # the side of an icon here


# --- the lists beside the archive ------------------------------------------------------------------------------------------

def texts_beside(path: str) -> list[str]:
    """The lists that came with an archive (or with a folder of them): in the same download, nowhere else."""
    if os.path.isdir(path):
        return _walk(path)
    top, stem = os.path.dirname(os.path.abspath(path)), os.path.basename(path)[:-len(".archive")].lower()
    parts = top.replace("\\", "/").lower().split("/")
    if parts[-3:] == ["archive", "pc", "mod"]:
        root = os.path.dirname(os.path.dirname(os.path.dirname(top)))
        if not os.path.isdir(os.path.join(root, "bin")):  # a download that was unpacked, not the game's own folder
            return _walk(root)
    up = top
    for _ in range(5):  # what the app unpacked itself is one download, however its files lie
        if re.fullmatch(r"[0-9a-f]{12}", os.path.basename(up)) and os.path.basename(os.path.dirname(up)) == "imports":
            return _walk(up)
        up = os.path.dirname(up)
    up = top
    for _ in range(4):  # lists in the folder of a download that has the archive somewhere else
        if os.path.isdir(os.path.join(up, "r6")) and not os.path.isdir(os.path.join(up, "bin")):
            return _walk(up)
        up = os.path.dirname(up)
    out = []
    for n in sorted(os.listdir(top)) if os.path.isdir(top) else []:
        if n.lower().endswith(TEXTS) and re.sub(r"(\.archive)?\.\w+$", "", n.lower()) == stem:
            out.append(os.path.join(top, n))
    return out


def _walk(root: str) -> list[str]:
    out = []
    for r, ds, fs in os.walk(root):
        if r.count(os.sep) - root.count(os.sep) > 8:
            ds[:] = []
        out += [os.path.join(r, f) for f in sorted(fs) if f.lower().endswith(TEXTS)]
        if len(out) > 400:
            break
    return out[:400]


def _load(path: str):
    try:
        if os.path.getsize(path) > 8 << 20:
            return {}
        with open(path, "rb") as f:
            return plainyaml.load(f.read().decode("utf-8", "replace"))
    except (OSError, ValueError, RecursionError, IndexError):
        return {}


def fill(s: str, by: dict) -> str:
    """"shirt_$(color)" with an item's own values."""
    return re.sub(r"\$\(\s*([\w.-]+)\s*\)", lambda m: str(by.get(m.group(1), m.group(0))) if isinstance(by.get(m.group(1), ""), str) else m.group(0), s) if "$(" in s else s


def records(docs: list) -> list[dict]:
    """The items of TweakXL's lists: [{"id", "entity", "look", "title", "atlas", "part"}]"""
    rows = {k: v for d in docs if isinstance(d, dict) for k, v in d.items() if isinstance(v, dict) and k not in ("factories", "localization", "resource")}
    plain = {k: v for k, v in rows.items() if "$(" not in k}

    def of(v: dict, key: str, deep: int = 0):
        if key in v or deep > 6:
            return v.get(key, "")
        up = plain.get(str(v.get("$base", "")))
        return of(up, key, deep + 1) if up is not None and up is not v else ""

    out = []
    for k, v in rows.items():
        many = v.get("$instances")
        many = [x for x in many if isinstance(x, dict)] if isinstance(many, list) else [{}]
        entity, look, title, icon = (of(v, n) for n in ("entityName", "appearanceName", "displayName", "icon"))
        if not isinstance(entity, str) or not entity or not isinstance(look, str):
            continue
        for by in many:
            pic = icon
            if isinstance(pic, str) and pic:
                pic = plain.get(fill(pic, by)) or rows.get(pic) or {}
            pic = pic if isinstance(pic, dict) else {}
            text = lambda x: fill(x, by).strip() if isinstance(x, str) else ""  # noqa: E731
            out.append({"id": fill(k, by), "entity": text(entity), "look": text(look), "title": text(title), "atlas": text(pic.get("atlasResourcePath")), "part": text(pic.get("atlasPartName"))})
            if len(out) >= RECORDS:
                return out
    return out


# --- the tables and texts in it --------------------------------------------------------------------------------------------

def _tables(lk) -> dict[str, str]:
    """Which file each entity is."""
    out: dict[str, str] = {}
    for _a, f in lk.of_kind("C2dArray"):
        rows = f.root.get("data") if isinstance(f.root.get("data"), list) else []
        for r in rows or _rows_after(f):
            if isinstance(r, list) and len(r) > 1 and all(isinstance(x, str) for x in r[:2]) and r[1].lower().endswith(".ent"):
                out.setdefault(r[0].strip(), red.clean(r[1]))
    return out


def _rows_after(f: red.File) -> list:
    """The game's own copy of a table lies after the object's fields: the headers, then the rows."""
    at, end = f.root.get("\0rest", (0, 0))
    if end - at < 2:
        return []
    r = red.Reader(f, at, end)
    try:
        for _ in range(min(r.count(), 64)):
            r.string()
        return [[r.string() for _ in range(min(r.count(), 64))] for _ in range(min(r.count(), 20000))]
    except (IndexError, ValueError, ArithmeticError):
        return []


def _words(lk, lists: list) -> dict[str, str]:
    """The mod's texts in English, else in the first language that it has."""
    first: list[str] = []
    for d in lists:
        on = d.get("localization", {}) if isinstance(d, dict) else {}
        on = on.get("onscreens", {}) if isinstance(on, dict) else {}
        for lang, files in sorted(on.items(), key=lambda x: not str(x[0]).lower().startswith("en")) if isinstance(on, dict) else []:
            first += [red.clean(x) for x in (files if isinstance(files, list) else [files]) if isinstance(x, str)]
    found = []
    for a, f, h in lk.of_kind("JsonResource", True):
        o = f.get(f.root.get("root"))
        rows = o.get("entries")
        if isinstance(rows, list) and "OnScreen" in str(o.get("", "")):
            p = a.names.get(h, "")
            found.append((first.index(p) if p in first else 99 if re.search(r"en[-_]us|english|(^|[\\_.-])en([\\_.-]|$)", p) else 100 + bool(re.search(r"[\\_.-][a-z]{2}[-_][a-z]{2}\b", p)), len(found), rows))
    out: dict[str, str] = {}
    for _n, _i, rows in sorted(found, key=lambda x: x[:2]):
        for r in rows:
            if isinstance(r, dict):
                t = r.get("femaleVariant") or r.get("maleVariant")
                for k in (r.get("secondaryKey"), str(r.get("primaryKey") or "")):
                    if isinstance(t, str) and t.strip() and isinstance(k, str) and k and k != "0":
                        out.setdefault(k.lower(), t)
    return out


def _said(title: str, words: dict[str, str]) -> str:
    """An item's name from what its list says: the key of a text, or the name itself."""
    t = title.strip()
    m = re.fullmatch(r"(?:LocKey\s*#|l\")(.+?)\"?", t) or re.fullmatch(r"LocKey\(\"?(.+?)\"?\)", t)
    key = (m.group(1) if m else t).strip()
    got = words.get(key.lower())
    if got is None and not m and " " in t:
        got = t
    return re.sub(r"\s+", " ", re.sub(r"<[^>]{1,60}>|[\x00-\x1f\x7f]", " ", got or "")).strip()[:90]


# --- which mesh, in which colour -------------------------------------------------------------------------------------------

GENDER = {"m": "m", "w": "f"}


def _strings(data: bytes) -> set[str]:
    return {s.decode("latin-1") for s in re.findall(rb"[\x20-\x7e]{3,260}", data)}


class _Finder:
    """Follows an entity to the garments it wears."""

    def __init__(self, lk):
        self.lk = lk
        self.known = {h: i for i, it in enumerate(lk.items) for _a, h in it.meshes}
        self.paths = {a.names[h]: i for i, it in enumerate(lk.items) for a, h in it.meshes if h in a.names}
        self.seen: dict = {}

    def _in(self, data: bytes) -> tuple[set[int], set[str]]:
        """(garments, words) that a piece of a file names: by their paths, or by the hashes of those."""
        got = {i for h, i in self.known.items() if h.to_bytes(8, "little") in data}
        words = _strings(data)
        for s in words:
            if ".mesh" in s.lower():
                got |= self._path(s[:s.lower().rindex(".mesh") + 5])
        return got, words

    def _path(self, p: str) -> set[int]:
        p = red.clean(p.lstrip("*"))
        if "{" not in p:
            return {self.paths[p]} if p in self.paths else {self.known[h]} if (h := red.path_hash(p)) in self.known else set()
        rx = re.compile("".join(".{0,40}" if x[:1] == "{" else re.escape(x) for x in re.split(r"(\{[\w.]+\})", p)))
        return {i for q, i in self.paths.items() if rx.fullmatch(q)}

    def reach(self, path: str, deep: int = 0) -> tuple[set[int], set[str]]:
        """(garments, words) of an entity's own file."""
        path = red.clean(path.lstrip("*"))
        if path in self.seen:
            return self.seen[path]
        self.seen[path] = set(), set()
        got, words = set(), set()
        for p in [path] if "{" not in path else {re.sub(r"\{gender\}", g, path) for g in "mw"}:
            f = self.lk.by_path(p)
            if f is None:
                continue
            for r in f.imports:
                if r.lower().endswith(".mesh"):
                    got |= self._path(r)
                elif r.lower().endswith(".ent") and deep < 3:
                    a, b = self.reach(r, deep + 1)
                    got, words = got | a, words | b
            for i in range(max(len(f.extra), len(f.buffers))):
                try:
                    a, b = self._in(f.buffer(i))
                except (red.RedError, ValueError, IndexError):
                    continue
                got, words = got | a, words | b
        self.seen[path] = got, words
        return got, words

    def worn(self, entity: str, look: str) -> list[tuple[int, str]]:
        """[(which garment, which of its colours or "")] that an item shows."""
        base, _, variant = re.split(r"&", look)[0].partition("!")
        f = self.lk.by_path(entity)
        if f is None:
            return []
        rows = [a for a in f.root.get("appearances", []) if isinstance(a, dict)] if isinstance(f.root.get("appearances"), list) else []
        plain = lambda a, k: str(a.get(k) or "").split("&")[0].split("!")[0]  # noqa: E731
        mine = [a for a in rows if plain(a, "name") == base] or [a for a in rows if plain(a, "name").rstrip("_") == base.rstrip("_")] or (rows if len(rows) == 1 or not base else [])
        out: OrderedDict = OrderedDict()
        for a in mine[:8]:
            app = self.lk.by_path(str(a.get("appearanceResource") or ""))
            if app is None:
                continue
            defs = [app.get(d) for d in app.root.get("appearances", [])] if isinstance(app.root.get("appearances"), list) else []
            want = plain(a, "appearanceName") or plain(a, "name")
            d = [x for x in defs if str(x.get("name")) == str(a.get("appearanceName"))] or [x for x in defs if plain(x, "name") == want] or (defs if len(defs) == 1 else [])
            for x in d[:2]:
                self._one(app, x, variant, out)
        if not rows or not out:  # it has its meshes in itself
            got, words = self.reach(entity)
            for i in got:
                out.setdefault(i, self._colour(i, set(), words, variant or base))
        return list(out.items())

    def _one(self, app: red.File, d: dict, variant: str, out: OrderedDict) -> None:
        over: set[str] = set()
        for p in d.get("partsOverrides", []) if isinstance(d.get("partsOverrides"), list) else []:
            for c in p.get("componentsOverrides", []) if isinstance(p, dict) and isinstance(p.get("componentsOverrides"), list) else []:
                if isinstance(c, dict) and c.get("meshAppearance"):
                    over.add(str(c["meshAppearance"]))
        got: dict[int, set[str]] = {}
        for p in d.get("partsValues", []) if isinstance(d.get("partsValues"), list) else []:
            here, words = self.reach(str(p.get("resource") or "")) if isinstance(p, dict) else (set(), set())
            for i in here:
                got.setdefault(i, set()).update(words)
        try:
            here, words = self._in(app.buffer(d.get("compiledData", -1)))
            for i in here:
                got.setdefault(i, set()).update(words)
        except (red.RedError, ValueError, IndexError, TypeError):
            pass
        for i, words in got.items():
            c = self._colour(i, over, words, variant or str(d.get("name") or ""))
            if not out.get(i):
                out[i] = c

    def _colour(self, i: int, over: set[str], words: set[str], variant: str) -> str:
        """Which of a garment's colours: what the item says, else what its entity says, else the one that is called alike."""
        looks = [s.id for s in self.lk.items[i].swatches]
        if len(looks) == 1:
            return looks[0]
        bits = variant.split("+")
        by = {"variant": variant, **{f"variant.{k}": b for k, b in enumerate(bits, 1)}}
        put = lambda s: re.sub(r"\{([\w.]+)\}", lambda m: by.get(m.group(1), m.group(0)), s.lstrip("*"))  # noqa: E731
        for some in (over, {w for w in words if "{variant" in w}):
            hit = [x for x in looks if x in {put(s) for s in some}]
            if len(hit) == 1:
                return hit[0]
        same = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
        hit = [x for x in looks if same(x) == same(variant)]
        if len(hit) == 1:
            return hit[0]
        hit = [x for x in looks if x in words and x != "default"]
        if len(hit) == 1:
            return hit[0]
        want = [w for w in re.split(r"[^a-z0-9]+", variant.lower()) if w]
        hit = [x for x in looks if x != "default" and set(re.split(r"[^a-z0-9]+", x.lower())) <= set(want)]
        most = max((len(same(x)) for x in hit), default=0)
        hit = [x for x in hit if len(same(x)) == most]
        return hit[0] if len(hit) == 1 else ""


# --- all of it together ----------------------------------------------------------------------------------------------------

def common(names: list[str]) -> str:
    """What several items are called together: "Bomber (Red)", "Bomber (Black)" -> "Bomber"; "Red bomber", "Black bomber" -> "bomber"."""
    words = [re.findall(r"[^\s\-–—:|/,()\[\]]+", n) for n in names]
    low = [[w.lower() for w in x] for x in words]
    n = 0
    while all(len(x) > n for x in low) and len({x[n] for x in low}) == 1:
        n += 1
    if n and not (n == 1 and words[0][0].lower() in ("the", "a", "an")):
        i, at = 0, 0
        for m in re.finditer(r"[^\s\-–—:|/,()\[\]]+", names[0]):
            i, at = i + 1, m.end()
            if i == n:
                break
        return names[0][:at].strip(" -–—:|/,([")
    k = 0
    while all(len(x) > k for x in low) and len({x[-1 - k] for x in low}) == 1:
        k += 1
    if k:
        t = " ".join(words[0][len(words[0]) - k:])
        return t[:1].upper() + t[1:]
    return ""


def rest(name: str, whole: str) -> str:
    """What is left of an item's name without what they are all called: "Bomber (Red)" -> "Red"."""
    i = name.lower().find(whole.lower())
    t = (name[:i] + " " + name[i + len(whole):]) if whole and i >= 0 else name
    t = re.sub(r"\s+", " ", re.sub(r"[()\[\]]", " ", t)).strip(" -–—:|/,.")
    return (t[:1].upper() + t[1:])[:60]


def put_on(lk) -> int:
    """Give a locker's garments and their colours the names and icons that the mod has for them. -> how many garments got a name"""
    lists = [_load(p) for p in texts_beside(lk.path)]
    items = records(lists)
    if not items:
        return 0
    where, words = _tables(lk), _words(lk, lists)
    find = _Finder(lk)
    of: dict[int, list[tuple[str, str, dict]]] = {}
    for r in items:
        ent = where.get(r["entity"]) or (red.clean(r["entity"]) if r["entity"].lower().endswith(".ent") else "")
        if not ent:
            continue
        r["name"] = _said(r["title"], words)
        for i, look in find.worn(ent, r["look"]):
            r.setdefault("on", set()).add(i)
            of.setdefault(i, []).append((look, r["name"], r))
    atlases: dict[str, set[str]] = {}

    def there(r: dict) -> bool:
        """Whether the mod has an item's icon."""
        if r["atlas"] not in atlases:
            atlases[r["atlas"]] = {str(p.get("partName", "")).lower() for s in _slots(lk.by_path(r["atlas"])) if lk.by_path(str(s.get("texture") or "")) for p in s["parts"] if isinstance(p, dict)} if r["atlas"] else set()
        return r["part"].lower() in atlases[r["atlas"]] and bool(r["part"])

    done = 0
    for i, rows in of.items():
        it = lk.items[i]
        alone = [x for x in rows if x[1] and len({lk.items[k].name for k in x[2]["on"]}) == 1]  # an item of several garments is called after all of them
        names = list(OrderedDict.fromkeys(x[1] for x in alone or [x for x in rows if x[1]]))
        whole = names[0] if len(names) == 1 else common(names) if names else ""
        if whole and not alone:
            whole = f"{whole}: {it.name[:1].lower() + it.name[1:]}"
        if whole:
            it.title = whole[:90]
            done += 1
        by_look: dict[str, tuple] = {}
        for look, name, r in rows:
            if look and look not in by_look:
                by_look[look] = (name, r)
        used: Counter = Counter()
        for s in it.swatches:
            name, r = by_look.get(s.id, ("", None))
            if r is None:
                continue
            if name and len(names) > 1:
                left = rest(name, common(names)) or name
                used[left] += 1
                s.name = left if used[left] == 1 else f"{left} ({used[left]})"
            if there(r):
                s.icon = (r["atlas"], r["part"])
        first = next((s.icon for s in it.swatches if s.icon), None) or next(((r["atlas"], r["part"]) for _l, _n, r in rows if there(r)), None)
        it.icon = first
    return done


def _slots(f: red.File | None) -> list[dict]:
    """The pictures of an atlas, each with its parts."""
    if f is None or f.root_name != "inkTextureAtlas":
        return []
    return [s for s in [*(f.root["slots"] if isinstance(f.root.get("slots"), list) else []), f.root] if isinstance(s, dict) and isinstance(s.get("parts"), list)]


def icon(lk, atlas: str, part: str) -> np.ndarray | None:
    """A picture out of an atlas (RGBA), or None."""
    for s in _slots(lk.by_path(atlas)):
        tex = str(s.get("texture") or "")
        p = next((p for p in s["parts"] if isinstance(p, dict) and str(p.get("partName", "")).lower() == part.lower()), None)
        t = lk.by_path(tex) if p is not None and tex else None
        if t is None:
            continue
        img = red.texture(t, 4096)
        h, w = img.shape[:2]
        r = p.get("clippingRectInUVCoords") if isinstance(p.get("clippingRectInUVCoords"), dict) else {}
        x0, y0, x1, y1 = (float(r.get(k, d) or 0) for k, d in (("Left", 0), ("Top", 0), ("Right", 0), ("Bottom", 0)))
        if not (0 <= x0 < x1 <= 1.001 and 0 <= y0 < y1 <= 1.001):
            continue
        a = img[int(round(y0 * h)):max(int(round(y1 * h)), int(y0 * h) + 1), int(round(x0 * w)):max(int(round(x1 * w)), int(x0 * w) + 1)]
        if min(a.shape[:2]) < 4 or a[..., 3].max() < 8:
            continue
        im = Image.fromarray(a.copy())
        box = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
        if box and a[..., 3].min() < 8:  # without its empty rim
            im = im.crop(box)
        im.thumbnail((ICON, ICON), Image.LANCZOS)
        return np.asarray(im)
    return None
