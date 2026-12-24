"""The game's wardrobe data: which models an item draws, and the change that makes them show a plain picture.

The file is packs.rpf/packs/base/data/character_kits_streamed.zmt, which vicerpf writes as XML; Lucia's and Jason's own
outfit files (.zkit) hold copies of the kits they use in the same form. It has two kinds of records:

- items (what the wardrobe sells; Save Garage's item codes): no models of their own, a parent kit (_0x080EEC39) and a
  look (_0xE13EBAF8: colour and pattern);
- base kits: variants, each naming a model (_0x41ACF8EB) and its colour, surface and shine pictures.

Cloth has no picture of its own: the game makes one from the look. A kit whose colour field names a picture in the
texture stores shows that picture instead, as Jason's boots do. The recipe below is VicePeds' (tools/zdd/NOTES.md and
wardrobe.py, MIT, FrosttysBots), confirmed by them in the game: the colour, surface and shine fields, the wear list's
kind, and a look of 0 on every item. The spare pair of pictures is a baseball glove's that no garment names.

Only values change and nothing changes size, which is what vicerpf puts back.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .vicemod import joaat

KITS_ENTRY = "packs.rpf/packs/base/data/character_kits_streamed.zmt"
OUTFITS = "packs.rpf/packs/base/data/character_kits_streamed.rpf"
OWN_OUTFIT = {"lucia": "player_story000_00.zkit", "jason": "player_story000_01.zkit"}

STORE = "data/ttdb/peds/ttdb_peds_3_3.ttpf"
COLOUR, SURFACE = "120d713e5b4bc26b", "f912ffb0fec5ccd3"  # 2048 x 2048, both in STORE
SHINE = "535e13f28ae835fe"  # plain cloth
WEAR = "b46fb7c500240862"
WEAR_CLOTH, WEAR_PLAIN = "0x1A271DE4", "0x1D543995"

F_ID, F_PARENT, F_LOOK = "_0x65121749", "_0x080EEC39", "_0xE13EBAF8"
F_VARIANT, F_MODEL = "_0x3EADDCD7", "_0x41ACF8EB"
F_COLOUR, F_SURFACE, F_SHINE, F_WEAR = "_0xEAD733FC", "_0xD689B17F", "_0x9D1000D8", "_0x7DEBA6F8"
F_KIND, F_LAYER_BITS, F_HIDES = "_0x6098A50E", "_0x063FA3F2", "_0x35FF19D7"
F_HIDES_FAR = "_0x3B7601DE"  # more of the same for the lower levels of detail: layer -> level -> bits
SKIN_LAYERS = {"0xB4D9D470": "body", "0xE0622B84": "legs and feet", "0xC31870ED": "head"}
F_ASKS = "_0x83698D93"  # names variants that the other worn pieces switch to (VicePeds' notes)
NO_HAIR = "0x612D31EA"  # what the full-head masks name: hair and beards draw nothing, strands too
NO_FACE = {"0xB7D41D28", "0x337B1E77"}  # lashes and brows; teeth and eyes
# pieces that draw nothing on purpose (what hair and bodies switch to under masks and trousers)
NOTHING_PIECES = {"f1f972a2338a2a96", "1a49a1c5bbda07a2"}

RECORD = '<Item type="_0xF795E8BA">'


class KitError(ValueError):
    pass


def key(value: str) -> str:
    """A hash of the file as 0x and 8 digits. vicerpf writes a name in its place where it knows one."""
    return "0x" + value[2:].upper().rjust(8, "0") if re.fullmatch(r"0x[0-9A-Fa-f]{1,8}", value) else f"0x{joaat(value):08X}" if value else "0x00000000"


def swap_hex(h: str) -> str:
    """A name64 as the XML's bytes (low byte first), and back."""
    return bytes.fromhex(h)[::-1].hex()


@dataclass
class Kit:
    id: str  # 8 hex digits, lower case
    first: int  # line numbers
    last: int
    parent: str = "00000000"
    parent_line: int = -1
    look: str | None = None
    look_line: int = -1
    models: list = field(default_factory=list)  # (variant name, piece name64, line)


class Kits:
    """The XML, read once; edits change its lines."""

    def __init__(self, xml: str, high_first: bool = False):
        self.high_first = high_first
        self._hex = (lambda h: h) if high_first else swap_hex  # how a name64 stands in this file
        self.lines = xml.split("\n")
        self.kits: dict[str, Kit] = {}
        cur, indent, variant = None, "", None
        tag = re.compile(r"<(_0x[0-9A-F]{8})(?: hex=\"1\")?>([^<]*)<")
        for i, line in enumerate(self.lines):
            s = line.strip()
            if s == RECORD:
                cur, indent, variant = Kit("", i, i), line[:len(line) - len(line.lstrip())], None
                continue
            if cur is None:
                continue
            if s == "</Item>" and line.startswith(indent + "<"):
                cur.last = i
                if cur.id:
                    self.kits[cur.id] = cur
                cur = None
                continue
            m = tag.match(s)
            if not m:
                continue
            name, value = m.groups()
            own = line.startswith(indent + "  <")  # a field of the record itself, not of something in it
            if name == F_ID and own and not cur.id:
                cur.id = key(value)[2:].lower()
            elif name == F_PARENT and own:
                cur.parent, cur.parent_line = key(value)[2:].lower(), i
            elif name == F_LOOK and own:
                cur.look, cur.look_line = key(value)[2:].lower(), i
            elif name == F_VARIANT:
                variant = value
            elif name == F_MODEL and set(value) != {"0"} and len(value) == 16:
                cur.models.append((variant, self._hex(value.lower()), i))
        if not self.kits:
            raise KitError("no wardrobe records found in the game's kit file: it isn't laid out as expected")

    @classmethod
    def of(cls, xml: str, pieces) -> "Kits":
        """The file read in the byte order it is written in, told by the pieces it must hold: the leads' own outfit
        files are other files than the main one, and a wrong guess would change nothing and say nothing."""
        known = set(pieces) | {next(iter(sorted(NOTHING_PIECES)))}
        there: dict[str, int] = {}
        for h in re.findall(r">([0-9a-fA-F]{16})<", xml):  # once through the file, however many pieces are asked for
            h = h.lower()
            there[h] = there.get(h, 0) + 1
        a, b = sum(there.get(swap_hex(p), 0) for p in known), sum(there.get(p, 0) for p in known)
        return cls(xml, high_first=b > a)

    @property
    def xml(self) -> str:
        return "\n".join(self.lines)

    def base(self, item: str) -> Kit | None:
        """The kit that names the item's models: the item itself or the nearest parent that does."""
        k, seen = self.kits.get(item.lower()), set()
        while k is not None and not k.models and k.id not in seen:
            seen.add(k.id)
            k = self.kits.get(k.parent)
        return k if k is not None and k.models else None

    def pieces(self, items: list[str]) -> list[str]:
        """The models (name64) the items draw, without the game's invisible ones, in the kits' order."""
        out: dict[str, None] = {}
        for it in items:
            k = self.base(it)
            for _v, p, _l in (k.models if k else []):
                if p not in NOTHING_PIECES:
                    out.setdefault(p)
        return list(out)

    def wearers(self, pieces) -> list[Kit]:
        """Every base kit that draws one of the pieces: the garment's other colours use kits of their own."""
        want = set(pieces)
        return [k for k in self.kits.values() if any(p in want for _v, p, _l in k.models)]

    def items_of(self, kits: list[Kit]) -> list[Kit]:
        ids = {k.id for k in kits}
        out = []
        for k in self.kits.values():
            if not k.models:
                b = self.base(k.id)
                if b is not None and b.id in ids:
                    out.append(k)
        return out

    def _spans(self, k: Kit) -> list[tuple[int, int]]:
        """(first, last) line of every element of the record that spans lines, outermost first."""
        out, stack = [], []
        for i in range(k.first, k.last + 1):
            s = self.lines[i].strip()
            if s.startswith("</"):
                if stack:
                    out.append((stack.pop(), i))
            elif s.startswith("<") and not s.endswith("/>") and "</" not in s:
                stack.append(i)
        return sorted(out)

    def _holding(self, around: list[tuple[int, int]], name: str) -> tuple[int, int] | None:
        """The innermost of these elements that holds the field."""
        for a, b in reversed(around):
            if any(f"<{name}" in self.lines[i] for i in range(a, b + 1)):
                return a, b
        return None

    # --- edits -----------------------------------------------------------------------------------------------------

    def lists(self) -> list[tuple[str, str]]:
        """(layer, 64 hex digits) of every list of hidden regions in the file."""
        out, layer = [], None
        for s in self.lines:
            if f"<{F_KIND}>" in s:
                layer = key(re.search(rf"<{F_KIND}>([^<]*)<", s).group(1))
            elif f"<{F_LAYER_BITS} hex=\"1\">" in s and layer:
                m = re.search(r">([0-9a-f]{64})<", s)
                if m:
                    out.append((layer, m.group(1)))
        return out

    def show_picture(self, pieces, bare_skin: bool = True, hides: dict | None = None) -> dict:
        """Every variant that draws one of `pieces` shows the spare picture pair instead of made cloth; every item that
        draws it gets look 0. bare_skin: the garment no longer hides the body under it (a VRChat piece covers other
        parts of the body than the garment it replaces). hides: what the new piece hides instead: layer -> 64 hex digits, as this file
        writes them; None when that isn't known. Returns what changed."""
        want = set(pieces)
        kits = self.wearers(want)
        done = {"kits": len(kits), "variants": 0, "items": 0, "skin_lists": 0, "skin_inherited": 0, "wear": 0, "hidden": 0}
        new = {F_COLOUR: COLOUR, F_SURFACE: SURFACE, F_SHINE: SHINE}
        for k in kits:
            spans = self._spans(k)
            for _v, piece, line in k.models:
                if piece not in want:
                    continue
                # the element round the model that also holds its colour, and the one that is the whole variant: found
                # by nesting, so the order of the fields doesn't matter
                around = [x for x in spans if x[0] < line < x[1]]  # outermost first
                part = self._holding(around, F_COLOUR)
                variant = self._holding(around, F_VARIANT) or part
                if part is None:
                    raise KitError(f"kit {k.id} has no colour field where one was expected")
                for i in range(part[0], part[1] + 1):
                    for f, value in new.items():
                        if f"<{f} hex=\"1\">" in self.lines[i]:
                            self.lines[i] = re.sub(r">[0-9a-f]{16}<", f">{self._hex(value)}<", self.lines[i])
                for i in range(variant[0], variant[1] + 1):
                    kind = re.search(rf"<{F_KIND}>([^<]+)<", self.lines[i])
                    if kind and key(kind.group(1)) == WEAR_CLOTH:
                        self.lines[i] = self.lines[i].replace(f">{kind.group(1)}<", f">{WEAR_PLAIN}<")
                        done["wear"] += 1
                        inner = self._holding([x for x in spans if x[0] < i < x[1]], F_WEAR)
                        for j in range(inner[0], inner[1] + 1) if inner else ():
                            if f"<{F_WEAR} hex=\"1\">" in self.lines[j]:
                                self.lines[j] = re.sub(r">[0-9a-f]{16}<", f">{self._hex(WEAR)}<", self.lines[j])
                done["variants"] += 1
                if bare_skin:
                    lists, skin, hid = self._bare(variant[0], variant[1] + 1, hides)
                    done["skin_lists"] += skin
                    done["hidden"] += hid
                    if not lists and k.parent != "00000000":
                        done["skin_inherited"] += 1
        for it in self.items_of(kits):
            if it.look_line >= 0 and it.look != "00000000":
                self.lines[it.look_line] = re.sub(r">[^<]+<", ">0x00000000<", self.lines[it.look_line], count=1)
                it.look = "00000000"
                done["items"] += 1
        return done

    def hide_hair(self, pieces) -> dict:
        """Wearing one of `pieces` hides the wearer's own hair, as under a full-head mask, and nothing of the face. Values only: a variant that
        names nothing can't be changed. Returns how many variants ask for it now, and how many can't."""
        want, done = set(pieces), {"asked": 0, "silent": 0}
        for k in self.wearers(want):
            spans = self._spans(k)
            for _v, piece, line in k.models:
                if piece not in want:
                    continue
                around = [x for x in spans if x[0] < line < x[1]]
                variant = self._holding(around, F_VARIANT) or self._holding(around, F_COLOUR)
                rows, inside = [], False
                for i in range(variant[0], variant[1] + 1) if variant else ():
                    s = self.lines[i].strip()
                    if s.startswith(f"<{F_ASKS} ") and not s.endswith("/>"):
                        inside = True
                    elif s.startswith(f"</{F_ASKS}>"):
                        inside = False
                    elif inside:
                        m = re.fullmatch(r"<Item>([^<]+)</Item>", s)
                        if m:
                            rows.append((i, key(m.group(1))))
                if not rows:
                    done["silent"] += 1
                    continue
                now = [NO_HAIR if t in NO_FACE else t for _i, t in rows]
                if NO_HAIR not in now:
                    now[-1] = NO_HAIR
                for (i, old), new in zip(rows, now):
                    if new != old:
                        self.lines[i] = re.sub(r"<Item>[^<]+<", f"<Item>{new}<", self.lines[i])
                done["asked"] += 1
        return done

    def _bare(self, first: int, stop: int, hides: dict | None) -> tuple[int, int, int]:
        """Clear the body's and the legs' bits in a variant's hide lists, or set them to the new piece's: (entries there, changed, set). The lists
        for the lower levels of detail come on top of these (SixNG's reading), so they are emptied. A garment also hides parts of what is worn
        under it, as trousers do with boots: where the new piece leaves open much of what the old one covered, that is shown again too."""
        rows, layer, block = [], None, None  # (line, layer, for a lower level of detail)
        for i in range(first, stop):
            s = self.lines[i]
            opens = next((f for f in (F_HIDES, F_HIDES_FAR) if f"<{f} " in s and "/>" not in s), None)
            if opens:
                block, layer = opens, None
            elif block and f"</{block}>" in s:
                block = None
            elif block:
                m = re.search(rf"<{F_KIND}>([^<]+)<", s)
                if m and not re.fullmatch(r"\d|0x0{0,7}\d", m.group(1)):  # else the number of a level of detail
                    layer = key(m.group(1))
                elif layer and f"<{F_LAYER_BITS} hex=\"1\">" in s:
                    bits = re.search(r">([0-9a-f]{64})<", s)
                    if bits:
                        rows.append((i, layer, block == F_HIDES_FAR, bits.group(1)))
        old = [(int(h, 16), int((hides or {}).get(at, "0"), 16)) for _i, at, far, h in rows if at in SKIN_LAYERS and not far]
        was, still = sum(a.bit_count() for a, _b in old), sum((a & b).bit_count() for a, b in old)
        opened = hides is not None and was >= 4 and still < 0.7 * was
        cleared = hid = 0
        for i, at, far, h in rows:
            if at not in SKIN_LAYERS and not opened:
                continue
            now = "0" * 64 if far or at not in SKIN_LAYERS else (hides or {}).get(at, "0" * 64)
            cleared += now != h
            hid += now != "0" * 64
            self.lines[i] = self.lines[i].replace(f">{h}<", f">{now}<")
        return sum(not far for _i, _at, far, _h in rows), cleared, hid
