"""Write the result as a vicerpf mod folder.

Two parts (vicerpf docs/REFERENCE.md, "Mods" and "Patches"):
1. The print, as a texture added to a texture store: `<store path>.ttpf/<texture name>.png`. The store
   keys it by name64 (the low 64 bits of MurmurHash3 x64_128, seed 0, of the lower-case name: vicerpf
   core/src/hash.rs), and that hash is what the garment's preset names.
2. The preset edit, as `<library entry>.patch.json`: for each sub-material, the pattern layer
   (`tintablepatternmap` and its opacity, scale, rotation, translation) set to the print, and its first
   tint's alpha to 0, which makes it a full-colour print (SixNG matlib.rs / fabric.rs). The patch is
   built from the XML that `vicerpf convert` writes of the clothing library, so its paths and items are
   the ones vicerpf reads back.
"""
from __future__ import annotations

import copy
import json
import os
import re
import xml.etree.ElementTree as ET

import mmh3


def name64(s: str) -> int:
    return mmh3.hash64(s.lower().encode("utf-8"), signed=False)[0]


def joaat(s: str) -> int:
    h = 0
    for c in s.lower().encode("utf-8"):
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


# record lists and member names (SixNG matlib.rs)
L_FLOATS, L_TEXTURES, L_COLOURS, L_INTS = 0x1652FCE8, 0x0F208402, 0xFC24D9C5, 0x9F6B5B03
M_SUB = 0xAADEB53E
M_BASES = 0x4A1EBC36
PRESET_MAP = 0xFD540657
ENTRY_LIST = 0x93C495AF


def texture_name(label: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", label.lower()).strip("_")[:40] or "print"
    return f"v2g_{slug}"


def pattern_params(texture_hash: int, scale, translation, subs, opacity: float = 1.0,
                   clear_layers: bool = False) -> list[tuple[int, int, int, int, object]]:
    """(list, name hash, index, sub-material, value) for every parameter the patch sets."""
    out = []
    for s in subs:
        out.append((L_TEXTURES, joaat("tintablepatternmap"), 255, s, texture_hash))
        out.append((L_FLOATS, joaat("tintablepatternopacity"), 255, s, float(opacity)))
        out.append((L_FLOATS, joaat("tintablepatternscale"), 0, s, float(scale[0])))
        out.append((L_FLOATS, joaat("tintablepatternscale"), 1, s, float(scale[1])))
        out.append((L_FLOATS, joaat("tintablepatternrotation"), 255, s, 0.0))
        out.append((L_FLOATS, joaat("tintablepatterntranslation"), 0, s, float(translation[0])))
        out.append((L_FLOATS, joaat("tintablepatterntranslation"), 1, s, float(translation[1])))
        out.append((L_COLOURS, joaat("tintablepatterntint"), 0, s, 0))  # alpha 0: full colour
        if clear_layers:
            for layer in range(4):
                out.append((L_FLOATS, joaat("tintmaskopacity"), layer, s, 0.0))
    return out


class PatchError(Exception):
    pass


def _is(tag: str, h: int) -> bool:
    if tag.startswith("_0x"):
        try:
            return int(tag[3:], 16) == h
        except ValueError:
            return False
    return joaat(tag) == h


def _hash_text(t: str | None) -> int | None:
    if t is None:
        return None
    t = t.strip()
    if not t:
        return None
    if t.lower().startswith("0x"):
        try:
            return int(t, 16)
        except ValueError:
            return None
    if t.isdigit():
        return int(t)
    return joaat(t)


def _child(el: ET.Element, h: int) -> ET.Element | None:
    for c in el:
        if _is(c.tag, h):
            return c
    return None


def _member_by_name(item: ET.Element, name: str) -> ET.Element | None:
    return _child(item, joaat(name))


def _text(el: ET.Element | None) -> str | None:
    return None if el is None else el.text


def _fmt_float(v: float) -> str:
    s = f"{v:.9g}"
    return s


def _fmt(list_hash: int, v) -> str:
    if list_hash == L_FLOATS:
        return _fmt_float(v)
    return str(int(v))


class _Found:
    def __init__(self):
        self.record = None  # Element
        self.path: list[str] = []
        self.templates: dict[int, ET.Element] = {}  # list hash -> a complete item


def _scan(xml_path: str, preset: int) -> _Found:
    """Stream the (large) library XML: keep the preset's record whole, one item of each parameter list
    as a layout to copy, and drop the children of everything else once it is read."""
    found = _Found()
    stack: list[tuple[ET.Element, dict]] = []  # (element, child counters by tag)
    steps: list[str] = []
    mark = 0  # depth of the record's root element while inside it
    for ev, el in ET.iterparse(xml_path, events=("start", "end")):
        if ev == "start":
            parent_counts = stack[-1][1] if stack else {}
            n = parent_counts.get(el.tag, 0) + 1
            parent_counts[el.tag] = n
            if "key" in el.attrib:
                step = f"{el.tag}[@key='{el.attrib['key']}']"
            elif stack:
                step = f"{el.tag}[{n}]"
            else:
                step = el.tag
            steps.append(step)
            parent = stack[-1][0] if stack else None
            stack.append((el, {}))
            if found.record is None and not mark:
                # a hash map item <Item key="..."> (vicerpf, type 117) ...
                if "key" in el.attrib and _hash_text(el.attrib["key"]) == preset:
                    mark = len(stack)
                # ... or a bucket entry {Key, Item} whose Key, read already, is the preset
                elif parent is not None and _is(el.tag, joaat("Item")):
                    k = _member_by_name(parent, "Key")
                    if k is not None and _hash_text(k.text) == preset:
                        mark = len(stack)
            continue
        depth = len(stack)
        elem = stack[-1][0]
        parent = stack[-2][0] if depth >= 2 else None
        # a layout to copy: a complete item of one of the four lists
        if parent is not None and not mark:
            for lh in (L_FLOATS, L_TEXTURES, L_COLOURS, L_INTS):
                if lh not in found.templates and _is(parent.tag, lh):
                    if _member_by_name(elem, "Name") is not None and _member_by_name(elem, "Value") is not None:
                        found.templates[lh] = copy.deepcopy(elem)
        if mark and depth == mark:
            holder = elem if any(_is(g.tag, L_FLOATS) for g in elem) else None
            if holder is None:
                for i, c in enumerate(elem):
                    if any(_is(g.tag, L_FLOATS) for g in c):
                        same = sum(1 for x in list(elem)[:i + 1] if x.tag == c.tag)
                        holder = c
                        found.path = steps[:] + [f"{c.tag}[{same}]"]
                        break
            else:
                found.path = steps[:]
            if holder is not None:
                found.record = holder
                for lh in (L_FLOATS, L_TEXTURES, L_COLOURS, L_INTS):
                    lst = _child(holder, lh)
                    if lst is not None and len(lst) and lh not in found.templates:
                        found.templates[lh] = copy.deepcopy(lst[0])
            mark = 0
        steps.pop()
        stack.pop()
        if not mark and elem is not found.record and found.record is None:
            del elem[:]  # keep its own text (a Key's), drop what is below
        elif not mark and found.record is not None and elem is not found.record and not _holds(elem, found.record):
            del elem[:]
    return found


def _holds(elem: ET.Element, rec: ET.Element) -> bool:
    return any(x is rec for x in elem.iter())


def preset_patch(xml_path: str, preset: str, params: list, subs_from_xml: bool = False) -> tuple[dict, dict]:
    """The patch JSON for one preset of the converted clothing library, and a report."""
    ph = int(preset, 16)
    found = _scan(xml_path, ph)
    if found.record is None:
        raise PatchError(f"preset {preset} is not in {xml_path}: is it the clothing library "
                         "(the PSO with root struct 8419ab01) as `vicerpf convert` writes it?")
    rec = found.record
    base_path = "/" + "/".join(found.path)
    patches = []
    report = {"preset": preset, "record_path": base_path, "set": 0, "added": 0, "subs": []}
    bases = _child(rec, M_BASES)
    if bases is not None:
        report["subs"] = [i for i, c in enumerate(bases) if (_hash_text(c.text) or 0) != 0]
    for lh, name_h, index, sub, value in params:
        lst = _child(rec, lh)
        if lst is None:
            raise PatchError(f"the preset record has no list _0x{lh:08X}")
        list_step = lst.tag
        existing = None
        for i, it in enumerate(lst, 1):
            n = _hash_text(_text(_member_by_name(it, "Name")))
            ix = _hash_text(_text(_member_by_name(it, "Index")))
            sb = _hash_text(_text(_child(it, M_SUB)))
            if n == name_h and ix == index and sb == sub:
                existing = (i, it)
                break
        if existing:
            i, it = existing
            v = _member_by_name(it, "Value")
            patches.append({"xpath": f"{base_path}/{list_step}/{it.tag}[{i}]/{v.tag}", "set": _fmt(lh, value),
                            "expect": (v.text or "").strip()})
            report["set"] += 1
        else:
            tpl = found.templates.get(lh)
            if tpl is None:
                raise PatchError(f"no item of list _0x{lh:08X} anywhere in the file to copy the layout from")
            it = copy.deepcopy(tpl)
            nm = _member_by_name(it, "Name")
            nm.text = f"0x{name_h:08X}"
            _member_by_name(it, "Index").text = str(index)
            sbe = _child(it, M_SUB)
            if sbe is None:
                raise PatchError("list items have no sub-material member (aadeb53e)")
            sbe.text = str(sub)
            _member_by_name(it, "Value").text = _fmt(lh, value)
            for e in it.iter():
                e.tail = None
            xml = ET.tostring(it, encoding="unicode", short_empty_elements=True)
            patches.append({"xpath": f"{base_path}/{list_step}", "add": xml})
            report["added"] += 1
    return {"patches": patches}, report


def write_manifest(root: str, mod_name: str, files: list[str], build: str, description: str) -> str:
    """vicerpf-mod.json for the mod folder: its files are these plus those an earlier run listed that are still
    there (so `swap` and `mod` can write the model and the print of one garment into one mod)."""
    mp = os.path.join(root, "vicerpf-mod.json")
    rel = [os.path.relpath(f, root).replace(os.sep, "/") for f in files]
    old = {}
    if os.path.exists(mp):
        try:
            with open(mp, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = {}
    keep = [r for r in old.get("files", []) if r not in rel and os.path.exists(os.path.join(root, *r.split("/")))]
    descs = [d for d in (old.get("description"), description) if d]
    manifest = {"name": mod_name, "version": old.get("version", "1.0"), "author": old.get("author", ""),
                "description": descs[0] if len(set(descs)) == 1 else "; ".join(dict.fromkeys(descs)),
                "build": build, "files": keep + rel}
    os.makedirs(root, exist_ok=True)
    with open(mp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return mp


def mod_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "junkyard-mod"


def write_mod(out_dir: str, mod_name: str, store_path: str, tex_name: str, png: bytes, info: dict,
              patch: dict | None = None, library_entry: str | None = None, build: str = "1.0.2.1",
              description: str = "") -> list[str]:
    mod_name = mod_slug(mod_name)
    root = os.path.join(out_dir, mod_name)
    store_path = store_path.replace("\\", "/").strip("/")
    if not store_path.lower().endswith(".ttpf"):
        raise ValueError("the store path must end in .ttpf, as it is in the game folder (data/ttdb/...)")
    tdir = os.path.join(root, *store_path.split("/"))
    os.makedirs(tdir, exist_ok=True)
    files = []
    p = os.path.join(tdir, f"{tex_name}.png")
    with open(p, "wb") as f:
        f.write(png)
    files.append(p)
    if patch is not None and library_entry:
        entry = library_entry.replace("\\", "/").strip("/")
        pp = os.path.join(root, *entry.split("/")) + ".patch.json"
        os.makedirs(os.path.dirname(pp), exist_ok=True)
        with open(pp, "w", encoding="utf-8") as f:
            json.dump(patch, f, indent=2)
        files.append(pp)
    files.append(write_manifest(root, mod_name, files, build, description or
                                "A print on a GTA VI garment (made with junkyard)"))
    ip = os.path.join(out_dir, f"{mod_name}.junkyard.json")
    with open(ip, "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
    files.append(ip)
    return files
