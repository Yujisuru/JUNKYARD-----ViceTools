"""Mod packs (.junkpack): one mod, or a whole look of many, in one file. The idea is that of Penumbra's and TexTools' packs.

A zip with `pack.json` (who made it, what it is, and for each mod: which piece goes on which garment, the fit, colour, sliders, dyes and options),
`pictures/` (replaced pictures), `shots/` (the cover and what the options and pieces look like) and `outfit/<n>/` (a mod's own files). Those files are
left out unless the player asks for them: most Booth terms don't allow passing an outfit on. A mod without them works for everyone who has the same
outfit file, which is known by its fingerprint.

`look` reads what is in a pack and changes nothing; `add` puts the chosen parts of it into the mods. Up to 0.22 a pack held one mod and was called
.v2gmod, with that mod in `mod.json`: those still open."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import zipfile

from PIL import Image

from . import __version__, outfits, project

FORMAT, ENDING = "junkpack", ".junkpack"
OLD, OLD_ENDING = "v2gmod", ".v2gmod"
ENDINGS = (ENDING, OLD_ENDING)
MOST = 6 << 30  # unpacked
MODS = 100
SHOT = re.compile(r"[0-9a-f]{16}\.(?:png|webp)")
KEEP = ("mesh", "model", "who", "garment", "gta", "gta_model", "items", "slot", "piece", "fit", "adjust", "on", "wearers")
SETTINGS = ("on", "priority", "model", "variant", "shapes", "materials", "colours", "options")


class PackError(ValueError):
    pass


# --- writing -----------------------------------------------------------------------------------------------------------

def file_name(name: str) -> str:
    return (re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip()[:80] or "Pack") + ENDING


def shot(path: str, side: int) -> bytes:
    """A picture to look at, small enough to send."""
    with Image.open(path) as im:
        im = im.convert("RGBA")
        im.thumbnail((side, side), Image.LANCZOS)
        b = io.BytesIO()
        im.save(b, "WEBP", quality=88)
    return b.getvalue()


def bundle(to, about: dict, mods: list[dict], pictures: dict, shots: dict, files: list[tuple]) -> None:
    """Write a pack. to: a path or an open file; pictures, shots: {name: a path or the bytes}; files: [(path or bytes, name in the pack)]"""
    info = {"format": FORMAT, "format_version": 1, "made_with": f"JUNKYARD {__version__}", **about, "mods": mods}
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.writestr("pack.json", json.dumps(info, ensure_ascii=False, indent=1))
        rows = [(v, "pictures/" + k, True) for k, v in sorted(pictures.items())] + [(v, "shots/" + k, True) for k, v in sorted(shots.items())]
        for data, name, plain in rows + [(d, n, n.lower().endswith((".unitypackage", ".png", ".jpg", ".jpeg"))) for d, n in files]:
            how = zipfile.ZIP_STORED if plain else zipfile.ZIP_DEFLATED
            z.writestr(name, data, how) if isinstance(data, bytes) else z.write(data, name, how)


def needs(o: dict) -> str:
    """What stands against sending a mod's own files along: "" for the player's own work from ViceTools, "game" for a model that began as Rockstar's,
    "terms" for everything that somebody else may have made, "cyber" for a Cyberpunk 2077 mod, which CD Projekt Red has a say in too."""
    return "game" if o.get("from_game") else "" if o.get("vt") else "cyber" if o.get("game") == "cyber" or str(o.get("path", "")).lower().endswith(".archive") else "terms"


def write(p: project.Project, mods: list[dict], pictures: str, to, about: dict | None = None, shots: dict | None = None) -> dict:
    """Put mods of the collection in use into a pack. mods: [{"id", "files": whether its own files go along}]; about: name, author, note, version,
    cover (a picture's name); shots: {swap id: a picture's name}. -> {"name", "left_out": the outfit files that whoever opens it needs}"""
    if not mods:
        raise PackError("Choose at least one mod for the pack.")
    if len(mods) > MODS:
        raise PackError(f"A pack holds up to {MODS} mods.")
    out, pics, looks, files, left = [], set(), {}, [], []

    def see(name, side) -> str:
        """The name in the pack of a picture to look at."""
        at = os.path.join(pictures, str(name or ""))
        if not SHOT.fullmatch(str(name or "")) or not os.path.isfile(at):
            return ""
        looks.setdefault(name[:16] + ".webp", shot(at, side))
        return name[:16] + ".webp"

    home: dict[str, str] = {}  # an outfit's fingerprint -> where its files are in the pack: two mods of one outfit share them
    for n, row in enumerate(mods):
        o = p.outfit(row["id"])
        if not os.path.exists(o["path"]):
            raise PackError(f"The file of \"{o['name']}\" isn't at {o['path']} any more. Put it back there, or leave that mod out.")
        if not o.get("sha256"):
            o["sha256"] = outfits.fingerprint(o["path"])
            p.save()
        if row.get("files") and o["sha256"] not in home:
            mine, folder, top = outfits.beside(o["path"]), os.path.isdir(o["path"]), os.path.dirname(os.path.abspath(o["path"]))  # a set of Sims packages is a folder
            inside = lambda f: f"outfit/{n}/" + os.path.relpath(f, top).replace(os.sep, "/")  # noqa: B023, E731
            files += [(f, inside(f)) for f in mine]
            home[o["sha256"]] = inside(o["path"] if folder else mine[0]) + ("/" if folder else "")
    for row in mods:
        o, m = p.outfit(row["id"]), p.mod(row["id"])
        groups = project.clean_groups(o.get("groups"))
        pics |= {e["picture"] for r in (m["materials"], *(x["materials"] for g in groups for x in g["options"])) for e in r.values() if e.get("picture")}
        for g in groups:
            for x in g["options"]:
                x["shot"] = see(x.get("shot"), 512)
        swaps = [{**{k: s[k] for k in KEEP if k in s}, "order": i, **({"shot": q} if (q := see((shots or {}).get(s["id"]), 384)) else {})} for i, s in enumerate(p.swaps) if s["outfit"] == o["id"]]
        name = os.path.basename(o["path"])
        out.append({"name": o["name"], "author": o.get("author", ""), "note": o.get("note", ""), "modversion": o.get("modversion", ""), "settings": {k: m[k] for k in SETTINGS}, "swaps": swaps,
                    **({"groups": groups} if groups else {}), **({"hidden": o["hidden"]} if o.get("hidden") else {}), **({"vicetools": o["vt"]} if o.get("vt") else {}), **({"from_game": True} if o.get("from_game") else {}), **({"game": "cyber"} if needs(o) == "cyber" else {}),
                    "outfit": {"file": name, "size": outfits.size(o["path"]), "sha256": o["sha256"], "included": home.get(o["sha256"], "")}})
        if o["sha256"] not in home and name not in left:
            left.append(name)
    about = about or {}
    text = {k: str(about.get(k) or "").strip()[:most] for k, most in (("name", 120), ("author", 80), ("note", 2000), ("version", 20))}
    text["name"] = text["name"] or out[0]["name"]
    bundle(to, {**text, "cover": see(about.get("cover"), 1280)}, out, {k: os.path.join(pictures, k) for k in pics if os.path.isfile(os.path.join(pictures, k))}, looks, files)
    return {"name": file_name(text["name"]), "left_out": left}


# --- reading -----------------------------------------------------------------------------------------------------------

def _open(path: str) -> tuple[zipfile.ZipFile, dict, list[dict]]:
    """(the zip, what it says about itself, its mods), whatever version wrote it."""
    name = os.path.basename(path)
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise PackError(f"{name} isn't a JUNKYARD mod pack, or it is damaged.") from e
    try:
        new = "pack.json" in z.namelist()
        try:
            i = z.getinfo("pack.json" if new else "mod.json")
            info = json.loads(z.read(i).decode("utf-8")) if i.file_size < 64 << 20 else None
        except (KeyError, ValueError, zipfile.BadZipFile, OSError) as e:
            raise PackError(f"{name} isn't a JUNKYARD mod pack, or it is damaged.") from e
        if not isinstance(info, dict) or info.get("format") != (FORMAT if new else OLD):
            raise PackError(f"{name} isn't a JUNKYARD mod pack.")
        v = info.get("format_version" if new else "version")
        if not isinstance(v, int) or v > 1:
            raise PackError("This pack was made with a newer JUNKYARD. Update the app, then open it again.")
        mods = info.get("mods") if new else [info]
        mods = [m for m in mods if isinstance(m, dict) and isinstance(m.get("outfit"), dict)][:MODS] if isinstance(mods, list) else []
        if not mods:
            raise PackError(f"{name} has no mods in it.")
    except PackError:
        z.close()
        raise
    if not new:
        info = {**info, "version": info.get("modversion", "")}
    text = lambda k, most: str(info.get(k) or "").strip()[:most] if isinstance(info.get(k), str) else ""  # noqa: E731
    return z, {"name": text("name", 120) or os.path.splitext(name)[0], "author": text("author", 80), "note": text("note", 2000), "version": text("version", 20), "cover": text("cover", 40)}, mods


def zipped(path: str, new_folder) -> list[str]:
    """The packs inside a .zip, unpacked."""
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            rows = [i for i in z.infolist() if i.filename.lower().endswith(ENDINGS) and not i.is_dir() and "__MACOSX" not in i.filename][:12]
            if sum(i.file_size for i in rows) > MOST:
                raise PackError("this zip unpacks to more than 6 GB")
            folder = new_folder() if rows else ""
            for n, i in enumerate(rows):
                to = os.path.join(folder, str(n), re.sub(r'[<>:"|?*\\/\x00-\x1f]', "_", os.path.basename(i.filename.replace("\\", "/")))[-120:])
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with z.open(i) as src, open(to, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                out.append(to)
    except zipfile.BadZipFile as e:
        raise PackError(f"{os.path.basename(path)} is damaged. Download it again.") from e
    return out


def _list(d: dict, k: str, most: int) -> list[dict]:
    return [x if isinstance(x, dict) else {} for x in d[k][:most]] if isinstance(d.get(k), list) else []


def _home(p: project.Project, m: dict) -> tuple[dict | None, dict | None]:
    """(the mod that ViceTools sent before, a mod with the same outfit file)"""
    vt = m["vicetools"] if isinstance(m.get("vicetools"), str) and re.fullmatch(r"[0-9a-f]{12}", m["vicetools"]) else ""
    src = m["outfit"]
    return (next((o for o in p.outfits if vt and o.get("vt") == vt), None), next((o for o in p.outfits if same_file(p, o, str(src.get("sha256", "")), src.get("size"))), None))


def look(p: project.Project, path: str, paths: dict | None = None) -> dict:
    """What is in a pack, for the page that asks what to add. Nothing is changed. paths: {number of a mod: the player's own copy of its outfit}"""
    z, about, mods = _open(path)
    with z:
        have = set(z.namelist())
    see = lambda n: n if isinstance(n, str) and SHOT.fullmatch(n) and "shots/" + n in have else ""  # noqa: E731
    out = []
    for i, m in enumerate(mods):
        src, (mine, home) = m["outfit"], _home(p, m)
        inside = str(src.get("included") or "")
        groups = project.clean_groups(m.get("groups"))
        for g in groups:
            for x in g["options"]:
                x["shot"] = see(x["shot"])
                e = next((e for e in x["materials"].values() if e.get("picture") or e.get("dye")), {})  # an option without a picture still shows its colour
                x["swatch"] = {k: e[k] for k in ("picture", "dye") if k in e}
                for k in ("materials", "shapes", "off", "variant", "colours"):
                    x.pop(k, None)
        picks = m["settings"].get("options") if isinstance(m.get("settings"), dict) and isinstance(m["settings"].get("options"), dict) else {}
        for g in groups:  # as whoever made the pack had it
            names = [x["name"] for x in g["options"]]
            if isinstance(picks.get(g["name"]), list):
                g["start"] = [n for n in picks[g["name"]] if n in names][: None if g["type"] == "many" else 1] or (names[:1] if g["type"] == "one" else [])
        name = lambda k, most, d=m: d[k][:most] if isinstance(d.get(k), str) else ""  # noqa: E731
        out.append({"name": name("name", 120) or "Mod", "author": name("author", 80), "note": name("note", 2000), "version": name("modversion", 20), "groups": groups,
                    "file": str(src.get("file") or "unknown")[:120], "from": "own" if (paths or {}).get(i) else "here" if home else "pack" if inside else "",
                    "update": mine["name"] if mine else "", "again": bool(home and not mine and any(o["name"] == m.get("name") and o["path"] == home["path"] for o in p.outfits)),
                    "swaps": [{"piece": str(s.get("piece") or s.get("mesh") or "")[:200], "slot": str(s.get("slot") or "")[:60], "gta": str(s.get("gta") or "")[:200], "who": s.get("who") if s.get("who") in project.WHO else "lucia",
                               "shot": see(s.get("shot"))} for s in _list(m, "swaps", 400)]})
    return {**about, "cover": see(about["cover"]), "size": os.path.getsize(path), "mods": out}


def picture(path: str, name: str) -> bytes:
    """A picture of a pack, read and written anew: only a picture gets out."""
    if not SHOT.fullmatch(name):
        raise PackError("not a picture of a pack")
    z, _about, _mods = _open(path)
    with z:
        for at in ("shots/" + name, "pictures/" + name):
            if at in z.namelist() and z.getinfo(at).file_size < 200 << 20:
                with Image.open(io.BytesIO(z.read(at))) as im:
                    im = im.convert("RGBA")
                    im.thumbnail((1280, 1280) if at.startswith("shots") else (256, 256), Image.LANCZOS)
                    b = io.BytesIO()
                    im.save(b, "WEBP", quality=88)
                return b.getvalue()
    raise PackError("that picture isn't in the pack")


def meshes(path: str, i: int) -> tuple[set, dict, list[int]]:
    """(the pieces that a mod of a pack needs, what it says about its outfit's file, which mods are for that same file)"""
    z, _about, mods = _open(path)
    z.close()
    src = mods[i]["outfit"]
    return {str(s.get("mesh")) for s in _list(mods[i], "swaps", 400) if s.get("mesh")}, src, [j for j, m in enumerate(mods) if j == i or src.get("sha256") and m["outfit"].get("sha256") == src["sha256"]]


def add(p: project.Project, path: str, pictures: str, new_folder, pick: list | None = None, paths: dict | None = None, into: str = "") -> dict:
    """Put a pack's mods into the list and into a collection. new_folder(): an empty folder for what comes with it. pick: for each mod None (leave it
    out) or {"off": [numbers of swaps to leave out], "options": {group: [names]}}; without it everything is added. into: "" for the collection in use,
    "new" for one of its own. -> {"outfits", "left_out": swaps that couldn't be read, "skipped": what couldn't be added, "was": files not used any more}"""
    z, about, mods = _open(path)
    out, bad, was, skipped, swaps = [], 0, [], [], []
    with z, p.lock:
        rows, there = [], {}
        for i, m in enumerate(mods):
            want = {} if pick is None else pick[i] if i < len(pick) and isinstance(pick[i], dict) else None
            if want is None:
                continue
            mine, home = _home(p, m)
            at, src = (paths or {}).get(i) or (home["path"] if home else None), m["outfit"]
            if at is None and src.get("included"):
                at = there.get(src["included"]) or _outfit(z, str(src["included"]), new_folder())
                there[src["included"]] = at
            if at is None:
                skipped.append(f"\"{str(m.get('name') or 'A mod')[:120]}\" is for the outfit file \"{str(src.get('file', 'unknown'))[:120]}\", which doesn't come with it. Import your own copy of that file first, then open the pack again.")
                continue
            rows.append((m, want, mine, at))
        if not rows:
            raise PackError(" ".join(skipped) or "Choose at least one mod to add.")
        if into == "new":
            p.change_collection("new", name=about["name"])
        kept: dict[str, str] = {}
        for m, want, mine, at in rows:
            o, old, n = _one(p, z, m, want, mine, at, pictures, new_folder, len(rows) > 1 or into == "new", kept, bool((paths or {}).get(mods.index(m))))
            out.append(o)
            bad += n[1]
            was += [old] if old else []
            swaps += [(s, o["id"]) for s in n[0]]
        for s, oid in sorted(swaps, key=lambda x: x[0].get("order") if isinstance(x[0].get("order"), int) else 0):  # the last one placed wins, as it did there
            try:
                p.put_swap({**{k: v for k, v in s.items() if k != "id"}, "outfit": oid})
            except (ValueError, KeyError, TypeError, AttributeError):
                bad += 1
        p.save()
    return {"outfits": out, "left_out": bad, "skipped": skipped, "was": was}


def _one(p, z, m: dict, want: dict, mine: dict | None, at: str, pictures: str, new_folder, many: bool, kept: dict, theirs: bool):
    """One mod of a pack into the list. -> (the mod, the file it had before, (swaps still to be placed, swaps that failed))"""
    groups = project.clean_groups(m.get("groups"))
    settings = m["settings"] if isinstance(m.get("settings"), dict) else {}
    tables = (settings.get("materials") if isinstance(settings.get("materials"), dict) else {}, *(x["materials"] for g in groups for x in g["options"]))
    asked = [(e, "picture", "pictures/") for r in tables for e in r.values() if isinstance(e, dict)] + [(x, "shot", "shots/") for g in groups for x in g["options"]]
    for e, k, where in asked:
        name = e.get(k)
        if not isinstance(name, str) or not SHOT.fullmatch(name):
            continue
        if where + name not in kept:
            kept[where + name] = _keep(z, where + name, pictures, new_folder)
        e[k] = kept[where + name]
        if not e[k]:
            e.pop(k)
    src, vt = m["outfit"], m.get("vicetools") if isinstance(m.get("vicetools"), str) and re.fullmatch(r"[0-9a-f]{12}", m["vicetools"]) else ""
    sha = str(src.get("sha256", "")) if re.fullmatch(r"[0-9a-f]{64}", str(src.get("sha256", ""))) and not theirs else ""
    old = None
    if mine is not None:
        o = mine
        old, o["path"], o["sha256"] = o["path"], os.path.abspath(at), sha
    else:
        o = p.add_outfit(at, again=True, sha256=sha)
    o["groups"] = project.clean_groups(groups)
    o["hidden"] = [str(x)[:200] for x in m["hidden"][:200]] if isinstance(m.get("hidden"), list) else []
    if m.get("from_game") is True:
        o["from_game"] = True
    if m.get("game") == "cyber":
        o["game"] = "cyber"
    if vt:
        o["vt"], o["made"] = vt, int(o.get("made") or 0) + 1
    p.set_mod(o["id"], {k: m.get(k) for k in ("name", "note", "author", "modversion") if isinstance(m.get(k), str)})
    have, n, name = {x["name"] for x in p.outfits if x["id"] != o["id"]}, 2, o["name"]
    while o["name"] in have:
        o["name"], n = f"{name} ({n})", n + 1
    off = {int(j) for j in want["off"] if isinstance(j, int)} if isinstance(want.get("off"), list) else set()
    swaps = [s for j, s in enumerate(_list(m, "swaps", 400)) if j not in off]
    picks = {k: v for k, v in want["options"].items() if isinstance(k, str) and isinstance(v, list)} if isinstance(want.get("options"), dict) else {}
    if mine is not None:
        failed = _again(p, o, {**m, "swaps": swaps})
        if picks:
            p.set_mod(o["id"], {"settings": {"options": picks}})
        return o, old, ([], failed)
    s = project.clean_settings(settings)
    p.collection["mods"][o["id"]] = {**s, "on": True, "priority": s["priority"] if many else 0}
    if picks:
        p.set_mod(o["id"], {"settings": {"options": picks}})
    return o, old, (swaps, 0)


def _keep(z: zipfile.ZipFile, at: str, pictures: str, new_folder) -> str:
    """A picture of the pack among the player's own; its name there."""
    try:
        i = z.getinfo(at)
    except KeyError:
        return ""
    if i.file_size > 200 << 20:
        return ""
    folder = new_folder()
    os.makedirs(folder, exist_ok=True)
    t = os.path.join(folder, os.path.basename(at))
    try:
        with open(t, "wb") as f:
            f.write(z.read(i))
        return outfits.keep_picture(t, pictures)  # read and written anew: only a picture gets in
    except outfits.OutfitError:
        return ""
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _again(p: project.Project, o: dict, info: dict) -> int:
    """A mod that ViceTools sends again: the player's own choices for it stay (whether it is on, options, dyes, and which garments its
    pieces are on); a piece that was placed in ViceTools goes where it is placed there now."""
    bad, names = 0, set()
    p.mod(o["id"])
    for s in info["swaps"]:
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


def _outfit(z: zipfile.ZipFile, inside: str, folder: str) -> str | None:
    """Unpack a mod's own files into a new folder. -> where its outfit is now"""
    total, main = 0, None
    root, head = os.path.realpath(folder), "outfit/" + inside.split("/")[1] + "/" if "pack.json" in z.namelist() and inside.count("/") > 1 else "outfit/"
    for i in z.infolist():
        if not i.filename.startswith(head) or i.is_dir() or not i.filename.lower().endswith(outfits.OUTFIT_EXT + outfits.BESIDE_EXT):
            continue
        parts = [re.sub(r'[<>:"|?*\\\x00-\x1f]', "_", x).rstrip(". ") for x in i.filename[len(head):].split("/")]
        parts = [x for x in parts if x and set(x) != {"."}]
        if not parts:
            continue
        total += i.file_size
        if total > MOST:
            raise PackError("this pack unpacks to more than 6 GB")
        to = os.path.join(root, *parts)
        if not os.path.realpath(to).startswith(root + os.sep):
            continue
        os.makedirs(os.path.dirname(to), exist_ok=True)
        with z.open(i) as src, open(to, "wb") as dst:
            while b := src.read(1 << 20):
                dst.write(b)
        if i.filename == inside:
            main = to
        elif inside.endswith("/") and i.filename.startswith(inside) and main is None:  # a set of Sims packages is a folder
            main = os.path.join(root, parts[0])
    return main
