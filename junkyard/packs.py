"""Mod packs (.v2gmod): a mod's choices in one file, as Penumbra's and TexTools' packs do it.

A zip with `mod.json` (which piece goes on which garment, the fit, colour, sliders, dyes) and `pictures/` (replaced
pictures). The outfit itself is left out unless the player asks for it: most Booth terms don't allow passing it on. A
pack without it works for everyone who has the same outfit file, which is known by its fingerprint.
"""
from __future__ import annotations

import io
import json
import os
import re
import zipfile

from . import __version__, outfits, project

FORMAT = "v2gmod"
MOST = 6 << 30  # unpacked


class PackError(ValueError):
    pass


def write(p: project.Project, oid: str, pictures: str, with_files: bool = False) -> tuple[str, bytes]:
    """(file name, the pack) of a mod as it is in the collection in use."""
    o, m = p.outfit(oid), p.mod(oid)
    if not o.get("sha256"):
        o["sha256"] = outfits.fingerprint(o["path"])
        p.save()
    keep = ("mesh", "model", "who", "garment", "gta", "gta_model", "items", "slot", "piece", "fit", "adjust", "on", "wearers")
    files = outfits.beside(o["path"]) if with_files else []
    top = os.path.dirname(os.path.abspath(o["path"]))
    main = o["path"] if os.path.isdir(o["path"]) else files[0] if files else ""  # a set of Sims packages is a folder
    info = {"format": FORMAT, "version": 1, "made_with": f"JUNKYARD {__version__}", "name": o["name"], "author": o.get("author", ""), "note": o.get("note", ""),
            "modversion": o.get("modversion", ""), "settings": {k: m[k] for k in ("model", "variant", "shapes", "materials", "colours", "options")},
            "swaps": [{k: s[k] for k in keep if k in s} for s in p.swaps if s["outfit"] == oid],
            **{k: o[k] for k in ("groups", "hidden") if o.get(k)}, **({"vicetools": o["vt"]} if o.get("vt") else {}),
            "outfit": {"file": os.path.basename(o["path"]), "size": outfits.size(o["path"]), "sha256": o["sha256"],
                       "included": "outfit/" + os.path.relpath(main, top).replace(os.sep, "/") + ("/" if os.path.isdir(o["path"]) else "") if files else ""}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mod.json", json.dumps(info, ensure_ascii=False, indent=1))
        for name in sorted({e["picture"] for r in (m["materials"], *(x["materials"] for g in o.get("groups") or [] for x in g["options"])) for e in r.values() if e.get("picture")}):
            z.write(os.path.join(pictures, name), "pictures/" + name)
        for f in files:
            z.write(f, "outfit/" + os.path.relpath(f, top).replace(os.sep, "/"), zipfile.ZIP_STORED if f.lower().endswith((".unitypackage", ".png", ".jpg")) else None)
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", o["name"]).strip()[:80] + ".v2gmod", buf.getvalue()


def read(p: project.Project, path: str, pictures: str, imports: str) -> dict:
    """Add a pack to the mods and to the collection in use. imports: a new folder for an outfit that comes with it."""
    try:
        z = zipfile.ZipFile(path)
        info = json.loads(z.read("mod.json").decode("utf-8"))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
        raise PackError(f"{os.path.basename(path)} isn't a JUNKYARD mod pack, or it is damaged.") from e
    with z:
        if not isinstance(info, dict) or info.get("format") != FORMAT or not isinstance(info.get("outfit"), dict):
            raise PackError(f"{os.path.basename(path)} isn't a JUNKYARD mod pack.")
        if not isinstance(info.get("version"), int) or info["version"] > 1:
            raise PackError("This pack was made with a newer JUNKYARD. Update the app, then open it again.")
        src = info["outfit"]
        sha, inside = str(src.get("sha256", "")), str(src.get("included") or "")
        vt = info["vicetools"] if isinstance(info.get("vicetools"), str) and re.fullmatch(r"[0-9a-f]{12}", info["vicetools"]) else ""
        mine = next((o for o in p.outfits if vt and o.get("vt") == vt), None)  # sent by ViceTools before: the same mod, changed
        home = next((o for o in p.outfits if same_file(p, o, sha, src.get("size"))), None)
        at = home["path"] if home else None
        if at is None and inside:
            at = _outfit(z, inside, imports)
        if at is None:
            raise PackError(f"This pack is for the outfit file \"{str(src.get('file', 'unknown'))[:120]}\", which doesn't come with it. Import your own copy of that file first, then open the pack again.")
        groups = project.clean_groups(info.get("groups"))
        for i in z.infolist():
            if re.fullmatch(r"pictures/[0-9a-f]{16}\.png", i.filename) and i.file_size < 200 << 20:
                os.makedirs(imports, exist_ok=True)
                t = os.path.join(imports, os.path.basename(i.filename))
                with open(t, "wb") as f:
                    f.write(z.read(i))
                new = outfits.keep_picture(t, pictures)  # read and written anew: only a picture gets in
                os.remove(t)
                for e in (e for r in ((info.get("settings") or {}).get("materials", {}), *(x["materials"] for g in groups for x in g["options"])) for e in r.values()):
                    if isinstance(e, dict) and e.get("picture") == os.path.basename(i.filename):
                        e["picture"] = new
    sha = sha if re.fullmatch(r"[0-9a-f]{64}", sha) else ""
    if mine is not None:
        old, mine["path"], mine["sha256"] = mine["path"], os.path.abspath(at), sha
        o = mine
    else:
        old, o = None, p.add_outfit(at, again=True, sha256=sha)
    o["groups"] = groups
    o["hidden"] = [str(x)[:200] for x in info["hidden"][:200]] if isinstance(info.get("hidden"), list) else []
    if vt:
        o["vt"], o["made"] = vt, int(o.get("made") or 0) + 1
    p.set_mod(o["id"], {k: info.get(k) for k in ("name", "note", "author", "modversion") if isinstance(info.get(k), str)})
    have, n, name = {x["name"] for x in p.outfits if x["id"] != o["id"]}, 2, o["name"]
    while o["name"] in have:
        o["name"], n = f"{name} ({n})", n + 1
    if mine is not None:
        return {"outfit": o, "left_out": _again(p, o, info), "was": old}
    p.collection["mods"][o["id"]] = project.clean_settings({**(info.get("settings") if isinstance(info.get("settings"), dict) else {}), "on": True, "priority": 0})
    bad = 0
    for s in info.get("swaps", [])[:400] if isinstance(info.get("swaps"), list) else []:
        try:
            p.put_swap({**{k: v for k, v in s.items() if k != "id"}, "outfit": o["id"]})
        except (ValueError, KeyError, TypeError, AttributeError):
            bad += 1
    p.save()
    return {"outfit": o, "left_out": bad}


def _again(p: project.Project, o: dict, info: dict) -> int:
    """A mod that ViceTools sends again: the player's own choices for it stay (whether it is on, options, dyes, and which garments its
    pieces are on); a piece that was placed in ViceTools goes where it is placed there now."""
    bad, names = 0, set()
    for s in info.get("swaps", [])[:400] if isinstance(info.get("swaps"), list) else []:
        try:
            old = next((x for x in p.swaps if x["outfit"] == o["id"] and x["mesh"] == s["mesh"] and x["who"] == s["who"]), None)
            new = {k: v for k, v in s.items() if k not in ("id", "on")}
            p.put_swap({**new, "outfit": o["id"], **({"id": old["id"]} if old else {})})
            names.add(s["mesh"])
        except (ValueError, KeyError, TypeError, AttributeError):
            bad += 1
    there = info.get("pieces")
    if isinstance(there, list):  # pieces that aren't in it any more
        for c in p.collections:
            c["swaps"] = [s for s in c["swaps"] if s["outfit"] != o["id"] or s["mesh"] in there]
    p.save()
    return bad


def same_file(p: project.Project, o: dict, sha: str, size) -> bool:
    try:
        if not sha or outfits.size(o["path"]) != size:
            return False
        if not o.get("sha256"):
            o["sha256"] = outfits.fingerprint(o["path"])
        return o["sha256"] == sha
    except OSError:
        return False


def _outfit(z: zipfile.ZipFile, inside: str, folder: str) -> str:
    total, main = 0, None
    root = os.path.realpath(folder)
    for i in z.infolist():
        if not i.filename.startswith("outfit/") or i.is_dir() or not i.filename.lower().endswith(outfits.OUTFIT_EXT + outfits.BESIDE_EXT):
            continue
        parts = [re.sub(r'[<>:"|?*\\\x00-\x1f]', "_", x).rstrip(". ") for x in i.filename.split("/")[1:]]
        parts = [x for x in parts if x and set(x) != {"."}]
        total += i.file_size
        if total > MOST:
            raise PackError("This pack unpacks to more than 6 GB.")
        to = os.path.join(root, *parts)
        if not parts or not os.path.realpath(to).startswith(root + os.sep):
            continue
        os.makedirs(os.path.dirname(to), exist_ok=True)
        with z.open(i) as a, open(to, "wb") as b:
            while chunk := a.read(1 << 20):
                b.write(chunk)
        if i.filename == inside:
            main = to
        elif inside.endswith("/") and inside.count("/") == 2 and i.filename.startswith(inside):
            main = os.path.join(root, parts[0])
    return main
