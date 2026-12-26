"""3D models and pictures of every character and every hairstyle of the player's own game, made in one long run.

"Render characters.bat" and "Render hairstyles.bat" start this. SixNG (the player's own download) reads packs.rpf; each model is made small,
photographed (studio.py) and put into the Renders folder with a list: names, hashes, and where each thing lies in packs.rpf.
A run begins with one character it can check (Mandy), then a few of other kinds, and only then does everyone. It says how long that takes, ends
when its time is over, and goes on from there the next time. Nothing of it leaves the PC.
"""
from __future__ import annotations

import csv
import html
import json
import mmap
import os
import re
import shutil
import statistics
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from PIL import Image

from . import __version__, game, gltf, people, project, six, studio, system

FIRST = "cs_mandy"
HOURS = 12.0
MAKER = 6  # goes up when the pictures or models get better: what an earlier one made is made anew
CARDS = (0, 55)  # the first SixNG that joins the strands of a clump into one flat piece
UPPER = re.compile(r"^(?:bra|bikini|swim|lingerie|basetop|crop|bandeau|corset|vest|apron)")
LOWER = re.compile(r"^(?:bikinibottom|swim|underwear|pant|short|skirt|brief|boxer|thong|basebottom|trunk|legging|lingerie)")
BARE = {"nipples", "genitals"}
HEAD = {"head", "eyes", "eyecaps", "teeth", "teeth accessory", "hair", "brows", "lashes", "beard"}
LEVELS = {  # what "medium" and "light" mean. bake: SixNG's own size for pictures; side: the pictures inside the .glb
    "high": {"bake": "2k", "side": 1024, "whole": (800, 1200), "face": (640, 640), "cards": 900, "points": 10, "lod": 0},
    "medium": {"bake": "1k", "side": 512, "whole": (560, 840), "face": (448, 448), "cards": 600, "points": 8, "lod": 0},
    "light": {"bake": "1k", "side": 256, "whole": (400, 600), "face": (320, 320), "cards": 350, "points": 6, "lod": 1},
}
ORDER = tuple(LEVELS)  # the best first


class Halt(Exception):
    """The run can't go on; its text says why."""


def say(text: str = "", end: str = "\n") -> None:
    print(text, end=end, flush=True)


def clock(s: float) -> str:
    s = int(max(s, 0))
    return f"{s // 3600} h {s % 3600 // 60:02d} min" if s >= 3600 else f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


# --- what a look wears ---------------------------------------------------------------------------------------------------

def _word(drawable: str) -> str:
    g = people.GARMENT.match(drawable)
    return g.group(1).split("_")[0] if g else drawable.split("_")[0]


def child(parts: list) -> bool:
    return any(people.CHILD.search(p[1]) for p in parts)


def dressed(parts: list) -> bool:
    """Whether a look covers the body, so that it can be shown from head to feet. A man may be without a shirt."""
    slots = {p[0] for p in parts}
    if slots & BARE:
        return False
    worn = [(p[0], _word(p[1])) for p in parts if not six.is_skin(p)]
    man = any(re.search(r"_mr?\d", p[1]) for p in parts if p[0] in ("body upper", "head"))
    up = man or any(s in ("full", "top", "outer") or UPPER.match(w) for s, w in worn)
    low = any(s in ("full", "bottom") or LOWER.match(w) for s, w in worn)
    return up and low


# --- the player's game and SixNG -----------------------------------------------------------------------------------------

def _asked(question: str) -> str:
    try:
        return input(question).strip().strip('"')
    except EOFError:
        return ""


def _tools(here: project.Project, ask=_asked) -> six.Six:
    s = here.settings
    game = s["game"]
    for _ in range(3):
        if os.path.isfile(os.path.join(game or "", "packs.rpf")):
            break
        game = ask("Where is GTA VI? Drag its folder (the one with packs.rpf) into this window, then press Enter: ")
        game = game if os.path.isdir(game) else os.path.dirname(game)
    if not os.path.isfile(os.path.join(game or "", "packs.rpf")):
        raise Halt("packs.rpf wasn't found. Choose your game's folder in JUNKYARD, under Setup, and start this again.")
    exe = s["six"] if os.path.isfile(s["six"]) else ""
    for _ in range(3):
        if exe:
            break
        got = ask(f"Where is SixNG? Drag {system.program('sixng')} into this window, then press Enter\n(free: https://github.com/holdmysocks/SixNG/releases): ")
        exe = six.find_six(got) if got else ""
    if not exe:
        raise Halt("SixNG wasn't found. It is a free tool that reads the game: https://github.com/holdmysocks/SixNG/releases\nUnzip it, choose it in JUNKYARD under Setup, and start this again.")
    if (game, exe) != (s["game"], s["six"]):
        s["game"], s["six"] = game, exe
        here.save_settings()
    return six.Six(game, exe, os.path.join(here.folder, "sixng"), tidy=False)


def _ready(x: six.Six) -> None:
    if x.ready():
        return
    say("SixNG reads your game first. That is needed once, takes a while and needs up to 3 GB.")
    last = [""]

    def told(share, text):
        if text != last[0]:
            last[0] = text
            say(f"\r  {share:4.0%}  {text:<78.78}", "")
    x.prepare(told)
    say("\n  Done.\n")


def _again(x: six.Six, ask):
    """The answer, after SixNG has read the game once more when its index is from another version."""
    try:
        return ask()
    except six.SixError as e:
        if "hasn't read" not in str(e):
            raise
    say("This SixNG is another version than the one that read your game, so it reads it again.")
    shutil.rmtree(os.path.join(x.data, "work", "index"), ignore_errors=True)
    _ready(x)
    return ask()


def _names() -> dict:
    """The names the app knows people by: model -> (name, kind)."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "characters.json"), encoding="utf-8") as f:
        rows = json.load(f)["people"]
    out: dict = {}
    for p in rows:
        m = six.named(p["m"])
        if m not in out or (p["k"] == "cast" and out[m][1] != "cast"):
            out[m] = (p["n"], p["k"])
    out.update({"player_story000_00": ("Lucia", "cast"), "player_story000_01": ("Jason", "cast")})
    return {**{"0x" + hash_of(m): v for m, v in out.items()}, **out}  # SixNG lists many of them by their number alone


def joaat(name: str) -> str:
    h = 0
    for c in name.lower().encode():
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return f"{(h + (h << 15)) & 0xFFFFFFFF:08x}"


def hash_of(model: str) -> str:
    return model[2:] if re.fullmatch(r"0x[0-9a-f]{8}", model) else joaat(model)


def places(work: str, names: set[str], archive: str = "packs") -> dict[str, str]:
    """Where these models lie: name -> "packs.rpf@offset", out of SixNG's index. The most detailed copy of each."""
    out: dict[str, tuple[int, str]] = {}
    try:
        with open(os.path.join(work, "index", archive + ".json"), "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            hits = re.finditer(rb'"id"\s*:\s*"([^"]{3,60}@[^"]{1,20})"', m)
            here = next(hits, None)
            while here:
                after = next(hits, None)
                row = m[here.start():after.start() if after else min(len(m), here.end() + 4000)]
                n = re.search(rb'"name"\s*:\s*"([^"]{2,120})"', row)
                if n and (name := n.group(1).decode("utf-8", "replace").lower()) in names:
                    u = re.search(rb'"usize"\s*:\s*(\d+)', row)
                    size = int(u.group(1)) if u else 0
                    if size > out.get(name, (-1, ""))[0]:
                        out[name] = (size, here.group(1).decode())
                here = after
    except (OSError, ValueError):
        pass
    return {n: p for n, (_s, p) in out.items()}


# --- the list of what was made -------------------------------------------------------------------------------------------

class Book:
    """list.json in the Renders folder: one row for each thing that was made or can't be. It is what a later run goes on from."""

    def __init__(self, folder: str, what: str, game_size: int):
        self.folder, self.what = os.path.join(folder, what), what
        self.lock = threading.Lock()
        os.makedirs(self.folder, exist_ok=True)
        try:
            with open(self.at("list.json"), encoding="utf-8") as f:
                d = json.load(f)
            self.rows = d["rows"] if d.get("game") == game_size and isinstance(d.get("rows"), dict) else {}
        except (OSError, ValueError, KeyError, AttributeError):
            self.rows = {}
        self.game, self.saved = game_size, 0.0
        self.level = "light"  # what is asked for now: what was made in a lighter quality is made anew
        self.cards = False  # whether the SixNG in use joins strands: then what an older one made is made anew

    def at(self, *n: str) -> str:
        return os.path.join(self.folder, *n)

    def done(self, key: str) -> bool:
        r = self.rows.get(key)
        return bool(r) and (r.get("state") in ("child", "none") or r.get("state") == "ok" and r.get("v", 1) >= MAKER and (r.get("cards", True) or not self.cards) and all(os.path.isfile(self.at(f)) for f in r.get("files", {}).values()) and ORDER.index(self._level(r)) <= ORDER.index(self.level))

    def _level(self, r: dict) -> str:
        """The quality it was made in, by the size of its portrait where the list doesn't say."""
        if r.get("level") not in LEVELS:
            try:
                with Image.open(self.at(next(r["files"][k] for k in ("face", "front") if k in r["files"]))) as im:
                    r["level"] = next((n for n in ORDER if im.width >= LEVELS[n]["face"][0]), "light")
            except (OSError, StopIteration, KeyError):
                r["level"] = self.level
        return r["level"]

    def put(self, key: str, row: dict) -> None:
        with self.lock:
            self.rows[key] = row
            if time.monotonic() - self.saved > 20:
                self._save()

    def _save(self) -> None:
        with open(self.at("list.json.new"), "w", encoding="utf-8") as f:
            json.dump({"version": __version__, "game": self.game, "what": self.what, "rows": self.rows}, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(self.at("list.json.new"), self.at("list.json"))
        self.saved = time.monotonic()

    def close(self, columns: list[tuple[str, str]], title: str) -> None:
        with self.lock:
            self._save()
        ok = sorted((r for r in self.rows.values() if r.get("state") == "ok"), key=lambda r: (r.get("kind") != "Story", str(r.get("name", "")).lower()))
        try:
            with open(self.at(f"{self.what}.csv"), "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow([c for c, _k in columns])
                w.writerows([_cell(r, k) for _c, k in columns] for r in ok)
        except PermissionError:
            say(f"{self.what}.csv is open in another program, so it wasn't written anew.")
        with open(self.at(f"{self.what}.html"), "w", encoding="utf-8") as f:
            f.write(page(title, ok))


def _cell(r: dict, k: str):
    v = r.get("files", {}).get(k[5:], "") if k.startswith("file:") else r.get(k, "")
    v = " ".join(map(str, v)) if isinstance(v, list) else v
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v  # a spreadsheet takes those for a formula


def page(title: str, rows: list[dict]) -> str:
    """The gallery: a page that opens with a double-click, without the app and without the internet."""
    e = lambda v: html.escape(str(v), True)  # noqa: E731
    cards = "\n".join(
        f'<article data-k="{e(r.get("kind", ""))}" data-q="{e(" ".join(str(r.get(k, "")) for k in ("name", "model", "hash", "guid")).lower())}">'
        + "".join(f'<a href="{e(f)}"><img loading="lazy" src="{e(f)}" alt=""></a>' for k, f in r.get("files", {}).items() if f.endswith(".webp"))
        + f'<h2>{e(r.get("name", ""))}</h2><p>{e(r.get("model", ""))}</p><p><button data-c="{e(r.get("hash") or r.get("guid", ""))}">{e(r.get("hash") or r.get("guid", ""))}</button> {e(r.get("note", ""))}</p>'
        + (f'<p class="w">{e(r["where"])}</p>' if r.get("where") else "") + (f'<p><a href="{e(r["files"]["model"])}" download>3D model (.glb)</a></p>' if r.get("files", {}).get("model") else "") + "</article>" for r in rows)
    kinds = sorted({r.get("kind", "") for r in rows} - {""})
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(title)}</title><style>
body{{margin:0;background:#0c0a13;color:#ece9f6;font:15px/1.4 system-ui,sans-serif}}header{{position:sticky;top:0;background:#0c0a13ee;padding:14px 20px;display:flex;gap:10px;flex-wrap:wrap;align-items:center;z-index:1;border-bottom:1px solid #2a2540}}
h1{{font-size:20px;margin:0 12px 0 0}}input,button{{font:inherit;color:inherit;background:#1c182b;border:1px solid #3a3357;border-radius:8px;padding:7px 11px}}button{{cursor:pointer}}button[aria-pressed=true]{{background:#ff3d8b;border-color:#ff3d8b;color:#14060d}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px;padding:20px}}article{{background:#151221;border:1px solid #2a2540;border-radius:14px;padding:10px;overflow-wrap:anywhere}}article[hidden]{{display:none}}
img{{width:100%;border-radius:9px;display:block;margin-bottom:6px}}h2{{font-size:16px;margin:4px 0}}p{{margin:3px 0;color:#a9a2c4;font-size:13px}}article button{{padding:2px 7px;font:13px ui-monospace,monospace;color:#5fe0ea}}.w{{font-family:ui-monospace,monospace;font-size:11px}}a{{color:#5fe0ea}}</style>
<header><h1>{e(title)}</h1><input id="q" type="search" placeholder="Name, model or hash" aria-label="Search">{"".join(f'<button class="k" aria-pressed="false" data-k="{e(k)}">{e(k)}</button>' for k in kinds)}<span id="n"></span></header><main>
{cards}
</main><script>
const all=[...document.querySelectorAll('article')],q=document.getElementById('q'),n=document.getElementById('n');let kind='';
const show=()=>{{const t=q.value.toLowerCase().split(/\\s+/).filter(Boolean);let c=0;for(const a of all){{const ok=(!kind||a.dataset.k===kind)&&t.every(x=>a.dataset.q.includes(x));a.hidden=!ok;c+=ok}}n.textContent=c+' of '+all.length}};
q.oninput=show;document.onclick=e=>{{const k=e.target.closest('.k'),c=e.target.closest('[data-c]');if(k){{kind=kind===k.dataset.k?'':k.dataset.k;for(const b of document.querySelectorAll('.k'))b.setAttribute('aria-pressed',b.dataset.k===kind);show()}}if(c)navigator.clipboard?.writeText(c.dataset.c).then(()=>{{const o=c.textContent;c.textContent='copied';setTimeout(()=>c.textContent=o,900)}},()=>0)}};show();
</script></html>"""


# --- making one ----------------------------------------------------------------------------------------------------------

class Maker:
    def __init__(self, x: six.Six, folder: str, level: str):
        self.six, self.folder, self.level = x, folder, level
        self.cards = True  # an older SixNG (see CARDS) gives crossed ribbons
        self.plain = True  # without the finest detail

    def export(self, model: str, look: int, tmp: str, hair_only: bool = False) -> tuple[str, str]:
        """SixNG's files of one look: the body with its clothes, and the hair ('' when there is none)."""
        v = LEVELS[self.level]
        out = os.path.join(tmp, "one.glb")
        lod = ("--lod", v["lod"]) if v["lod"] else ()
        ways = [(self.cards, self.plain), (False, self.plain), (False, False)]  # an older SixNG doesn't know all of it
        for n, (cards, plain) in enumerate(ways):
            if (cards, plain) in ways[:n]:
                continue
            shape = ("--hair-mesh", "cards", "--hair-max", v["cards"]) if cards else ("--hair-mesh", "crossed", "--hair-max", v["cards"] * 4)
            more = (("--hair-slots", "hair") if hair_only else ()) + (("--no-bake-detail",) if plain and self.level != "high" else ())  # pores and weave take a third of the time and aren't seen at this size
            try:
                self.six.run("outfit", model, "--look", look, "--out", out, "--bake-res", v["bake"], *shape, "--hair-points", v["points"], *more, *lod, aside=True)
                self.cards, self.plain = cards, plain
                break
            except six.SixError as e:
                if "too old" not in str(e) or (cards, plain) == ways[-1]:
                    raise
        if not os.path.isfile(out):
            raise six.SixError("SixNG wrote no model.")
        hair = out[:-4] + ".hair.glb"
        return out, hair if os.path.isfile(hair) else ""

    def light(self, path: str, side: int) -> bytes:
        return gltf.slim(path, side) if path else b""


def _front(meshes: list) -> bool:
    """Whether they look towards -Z: the eyes are on the side of the head that is the front."""
    z = lambda ms: sum(float(m.points[:, 2].mean()) for m in ms) / len(ms)  # noqa: E731
    eyes, head = [m for m in meshes if "eyes" in m.part], [m for m in meshes if re.search(r"(?:^|_)head_", m.part)]
    if eyes and head:
        return z(eyes) < z(head)
    feet = [m for m in meshes if re.search(r"(?:^|_)(?:feet|shoes)", m.part)]
    return z(feet) < z(meshes) if feet else True


def _turn(meshes: list) -> None:
    for m in meshes:
        m.points, m.normals = (m.points * [-1, 1, -1]).astype("f4"), (m.normals * [-1, 1, -1]).astype("f4")


def is_head(m) -> bool:
    return bool(re.search(r"(?:^|_)(?:head|eyes|eyecaps|teeth|brows|lashes|beard)", m.part))


def _empty(im) -> bool:
    """A picture on which nothing is to be seen."""
    import numpy as np
    a = np.asarray(im.convert("L"), np.int16)
    b = np.asarray(studio.backdrop(im.width, im.height).mean(-1) * 255, np.int16)
    return float((abs(a - b) > 14).mean()) < 0.02


def _webp(im, path: str) -> None:
    im.save(path + ".new", "WEBP", quality=84, method=4)
    os.replace(path + ".new", path)


def character(mk: Maker, book: Book, model: str, known: tuple[str, str] | None, where: dict, ask: str = "") -> dict:
    """One character: a picture from head to feet, one of the face, and the 3D model. ask: what SixNG knows them by, when that is a number."""
    ask = ask or model
    looks = mk.six.looks(ask)
    if not looks:
        return {"state": "none", "model": model, "why": "it has no outfit"}
    if any(child(o["parts"]) for o in looks):
        return {"state": "child", "model": model}
    k = next((i for i, o in enumerate(looks) if dressed(o["parts"])), None)
    clothed, k = k is not None, k or 0
    v, parts = LEVELS[mk.level], looks[k]["parts"]
    name, kind = known or (model, "people")
    stem = re.sub(r"[^a-z0-9_]", "_", model)
    tmp = os.path.join(mk.folder, ".work", stem)
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    files: dict = {}
    try:
        body, hair = mk.export(ask, k, tmp)
        big = max(v["side"], 1024)
        meshes = studio.load(mk.light(body, big))
        try:
            strands = studio.load(mk.light(hair, big)) if hair else []
        except gltf.GltfError:
            strands = []
        if any(people.CHILD.search(m.part) for m in meshes):
            return {"state": "child", "model": model}
        heads = [m for m in meshes if is_head(m)]
        if not clothed:
            meshes = heads
        if not meshes:
            return {"state": "none", "model": model, "why": "nothing to show"}
        both = meshes + strands
        if not _front(meshes):
            _turn(both)
        skull = [m for m in heads if re.search(r"(?:^|_)head_", m.part)]
        studio.softer(strands, skull)
        if clothed:
            im = studio.whole(both, v["whole"])
            if _empty(im):
                raise six.SixError("its picture came out empty")
            _webp(im, book.at(files.setdefault("whole", stem + ".webp")))
        if skull:
            _webp(studio.face(both, v["face"], on=skull), book.at(files.setdefault("face", stem + ".face.webp")))
        glb = [mk.light(body, v["side"])] + ([mk.light(hair, v["side"])] if strands else [])
        only = None if clothed else is_head
        with open(book.at(stem + ".glb.new"), "wb") as f:
            f.write(gltf.join(glb, only, lean=True, paint={m.part: m.extra["scalp"] for m in skull if "scalp" in m.extra}))
        os.replace(book.at(stem + ".glb.new"), book.at(files.setdefault("model", stem + ".glb")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    head = next((p[1] for p in parts if p[0] == "head"), "")
    return {"state": "ok", "v": MAKER, "cards": mk.cards, "level": mk.level, "model": model, "name": name, "kind": "Story" if kind in ("cast", "monster") else "People", "hash": hash_of(model), "look": k, "looks": len(looks), "note": "" if clothed else "portrait only",
            "head": head, "where": where.get(head, ""), "clothes": [p[1] for p in parts if not six.is_skin(p) and p[1]], "codes": [p[2] for p in parts if p[2] and p[2] != "0" and not six.is_skin(p)],
            "hair": next((p[1] for p in parts if p[0] == "hair"), ""), "files": files}


def hairstyle(mk: Maker, book: Book, guid: str, worn: dict, where: dict) -> dict:
    """One hairstyle on the head of somebody who wears it, and the hair alone as a 3D model."""
    v = LEVELS[mk.level]
    stem = re.sub(r"[^a-z0-9_]", "_", guid)
    tmp = os.path.join(mk.folder, ".work", "hair-" + stem)
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    try:
        body, hair = mk.export(worn["model"], worn["look"], tmp, hair_only=True)
        if not hair:
            return {"state": "none", "guid": guid, "why": "SixNG wrote no hair"}
        meshes = studio.load(mk.light(body, 512))
        if any(people.CHILD.search(m.part) for m in meshes):
            return {"state": "child", "guid": guid}
        try:
            data = mk.light(hair, v["side"])
        except gltf.GltfError:
            return {"state": "none", "guid": guid, "why": "SixNG wrote no hair"}
        strands = studio.load(data)
        heads = [m for m in meshes if is_head(m)]
        skull = [m for m in heads if re.search(r"(?:^|_)head_", m.part)]
        if heads and not _front(meshes):
            _turn(heads + strands)
        studio.softer(strands, skull)
        files = {"front": stem + ".webp", "back": stem + ".back.webp", "model": stem + ".glb"}
        size = v["face"]
        front = studio.face(heads + strands, size, on=skull) if skull else studio.around(strands, size)
        if _empty(front):
            raise six.SixError("its picture came out empty")
        _webp(front, book.at(files["front"]))
        _webp(studio.around(heads + strands, size, 158), book.at(files["back"]))
        with open(book.at(files["model"] + ".new"), "wb") as f:
            f.write(gltf.join([data], lean=True))
        os.replace(book.at(files["model"] + ".new"), book.at(files["model"]))
        n = sum(len(m.faces) for m in strands)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"state": "ok", "v": MAKER, "cards": mk.cards, "level": mk.level, "guid": guid, "name": worn["name"], "model": worn["part"], "hash": worn["item"], "kind": worn["kind"], "who": worn["who"], "wearers": worn["wearers"], "note": f"{n:,} triangles", "triangles": n,
            "where": where.get(worn["part"], ""), "files": files}


# --- the whole run -------------------------------------------------------------------------------------------------------

class Run:
    def __init__(self, what: str, folder: str, x: six.Six, hours: float, level: str, workers: int, again: bool):
        self.six, self.folder, self.what = x, folder, what
        self.end = time.monotonic() + hours * 3600
        self.hours = hours
        self.book = Book(folder, what, os.path.getsize(os.path.join(x.game, "packs.rpf")))
        if again:
            self.book.rows = {}
        shutil.rmtree(self.book.at(".work"), ignore_errors=True)  # left by a run that was cut off
        self.mk = Maker(x, self.book.folder, level)
        self.book.level = level
        v = x.version()
        self.mk.cards = self.book.cards = not v or v >= CARDS
        cores = os.cpu_count() or 1
        self.most = workers or max(1, min(cores // 4, 6))  # at once; begins with two, and goes up and down with the free memory
        self.workers = workers or min(self.most, 2)
        self.steady = bool(workers)
        self.times: list[float] = [r["seconds"] for r in self.book.rows.values() if r.get("state") == "ok" and isinstance(r.get("seconds"), (int, float))][-20:]  # what an earlier run needed
        self.bad: list[tuple[str, str]] = []
        self.changed = time.monotonic()
        self.stop = threading.Event()

    def one(self, key: str, make) -> dict:
        t = time.monotonic()
        try:
            row = make()
        except six.SixError as e:
            row = {"state": "failed", "why": str(e)}
        except (gltf.GltfError, ValueError, KeyError, IndexError, OSError, MemoryError) as e:
            row = {"state": "failed", "why": f"{type(e).__name__}: {e}"}
        if self.stop.is_set() and row["state"] == "failed":
            return row
        took = time.monotonic() - t
        if row["state"] == "ok":
            row["seconds"] = round(took, 1)
            self.times.append(took)
        if row["state"] == "failed":
            self.bad.append((key, row["why"]))
        self.book.put(key, row)
        return row

    def pace(self, lanes: int) -> float:
        return (statistics.median if len(self.times) < 20 else statistics.mean)(self.times[-60:]) / lanes if self.times else 0.0

    def all(self, jobs: list[tuple[str, str, object]]) -> None:
        """jobs: (key, its name for the player, a function that makes it)."""
        todo = [j for j in jobs if not self.book.done(j[0])]
        at, began = [0], time.monotonic()
        lock = threading.Lock()
        first = len(jobs) - len(todo)
        if not todo:
            return

        def work(which):
            while not self.stop.is_set() and time.monotonic() + 1.5 * (statistics.mean(self.times[-20:]) if self.times else 0) < self.end:
                if which >= self.workers:  # not its turn: another one would need more memory than there is
                    if at[0] >= len(todo):
                        return
                    time.sleep(0.5)
                    continue
                with lock:
                    if at[0] >= len(todo):
                        return
                    key, name, make = todo[at[0]]
                    at[0] += 1
                    n = at[0]
                row = self.one(key, make)
                with lock:
                    mark = {"ok": "ok", "child": "left out", "none": "nothing to show"}.get(row["state"], "failed")
                    say(f"\r  {first + n:>5} of {len(jobs)}  {name[:34]:<34} {mark:<15} about {clock(min(self.pace(self.workers) * (len(todo) - n), max(self.end - time.monotonic(), 0)))} left ({self.workers} at once)      ", "" if row["state"] == "ok" else "\n")

        threads = [threading.Thread(target=work, args=(i,), daemon=True) for i in range(min(self.most, len(todo)))]
        for t in threads:
            t.start()
        self.changed = time.monotonic()
        try:
            while any(t.is_alive() for t in threads):
                time.sleep(0.2)
                self.balance()
        except KeyboardInterrupt:
            self.halt()
            for t in threads:
                t.join(20)
            raise
        say(f"\n  {at[0]} done in {clock(time.monotonic() - began)}.")

    def balance(self) -> None:
        """One more at a time while memory is plenty, one less when it runs short. Each change is given a minute, to see what it needs."""
        if self.steady or time.monotonic() - self.changed < 60:
            return
        free = game.free_memory()
        if free > 5 << 30 and self.workers < self.most:
            self.workers += 1
        elif 0 < free < 3 << 29 and self.workers > 1:
            self.workers -= 1
        else:
            return
        self.changed = time.monotonic()

    def halt(self) -> None:
        self.stop.set()
        self.six.stop()

    def untried(self, keys) -> list[str]:
        """Which of these are worth a test run: not made yet, and none that failed in an earlier run that went well otherwise."""
        states = [r.get("state") for r in self.book.rows.values()]
        well = states.count("ok") > states.count("failed")
        return [k for k in dict.fromkeys(keys) if k and not self.book.done(k) and not (well and self.book.rows.get(k, {}).get("state") == "failed")]

    def tests(self, rows: list[tuple[str, str, object]]) -> None:
        """One after the other, each looked at: the first has to come out right, and most of the others."""
        fine = 0
        for i, (key, name, make) in enumerate(rows):
            say(f"  Test {i + 1} of {len(rows)}: {name} ... ", "")
            t = time.monotonic()
            row = self.one(key, make)
            say({"ok": f"ok ({clock(time.monotonic() - t)}, {sum(os.path.getsize(self.book.at(f)) for f in row.get('files', {}).values()) / 1e6:.1f} MB)", "child": "left out", "none": "nothing to show (" + row.get("why", "") + ")"}.get(row["state"], "FAILED: " + row.get("why", "")))
            fine += row["state"] != "failed"
            if i == 0 and row["state"] != "ok":
                raise Halt("The first test didn't work, so nothing else was started. " + row.get("why", ""))
        if fine * 2 < len(rows):
            raise Halt("Most of the tests failed, so the long run wasn't started. Send the lines above to the Discord or as a GitHub issue.")

    def plan(self, left: int) -> None:
        """How long the rest takes. The quality stays what was asked for: SixNG needs most of the time, whatever it is."""
        room, need = self.end - time.monotonic(), self.pace(self.workers if self.steady else min(self.most, 3)) * left
        say(f"\n{left} to go, in {self.mk.level} quality: about {clock(need)}.")
        if need > room:
            say(f"It stops after {self.hours:g} hours, with the most important ones done. Start it again then: it goes on where it stopped.")
        size = [sum(os.path.getsize(self.book.at(f)) for f in r["files"].values() if os.path.isfile(self.book.at(f))) for r in self.book.rows.values() if r.get("state") == "ok"]
        want = (statistics.mean(size) if size else 0) * left
        free = shutil.disk_usage(self.book.folder).free
        say(f"They need about {max(want, 1e8) / 1e9:.1f} GB; {free / 1e9:.0f} GB are free here.")
        if want > free - 2e9:
            raise Halt("Free some space on this drive first, or move the JUNKYARD folder to a larger one.")
        say("You can use the PC meanwhile. Ctrl+C or closing this window stops it; what is done stays.\n")


# all names there can be, in parts of about the same size
NAMES = ("^cs_[a-l]", "^cs_[^a-l]", "^ped_0x[0-3]", "^ped_0x[4-7]", "^ped_0x[89ab]", "^ped_0x[^0-9ab]", "^([^cp]|c[^s]|cs[^_]|p[^e]|pe[^d]|ped[^_]|ped_[^0]|ped_0[^x])")


def everyone(x: six.Six, folder: str) -> list[dict]:
    """Every person of the game with their hair, as SixNG lists them. That takes minutes, so it is kept."""
    st = os.stat(x.exe)
    key = [3, os.path.getsize(os.path.join(x.game, "packs.rpf")), st.st_size, int(st.st_mtime)]
    at = os.path.join(folder, "people.json")
    try:
        with open(at, encoding="utf-8") as f:
            d = json.load(f)
        if d["key"] == key:
            return d["rows"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    say("Finding every character in packs.rpf. This takes some minutes, once.")
    rows, had, got, t = [], set(), [], time.monotonic()
    line = lambda: say(f"\r  {len(got)} of {len(NAMES)} parts read, {sum(map(len, got))} characters so far ({clock(time.monotonic() - t)})   ", "")  # noqa: E731
    line()
    with ThreadPoolExecutor(3 if (os.cpu_count() or 1) >= 12 and game.free_memory() > 10 << 30 else 2 if (os.cpu_count() or 1) >= 8 else 1) as pool:  # SixNG reads them one after another: several of it, each with some of the names
        jobs = [pool.submit(lambda n=n: x.run("ped-look", n).get("characters", [])) for n in NAMES]
        try:
            waiting = set(jobs)
            while waiting:
                done, waiting = wait(waiting, timeout=5, return_when=FIRST_COMPLETED)
                got += [j.result() for j in done]
                line()
        except BaseException:
            for j in jobs:
                j.cancel()
            x.stop()
            raise
    say("")
    for r in (r for j in jobs for r in j.result()):
        if isinstance(r, dict) and isinstance(r.get("model"), str) and "error" not in r and (m := six.named(r["model"])) not in had:  # ped_0x1154cd7a is 0x1154cd7a everywhere else
            had.add(m)
            rows.append({**r, "model": m})
    os.makedirs(folder, exist_ok=True)
    with open(at, "w", encoding="utf-8") as f:
        json.dump({"key": key, "rows": rows}, f, separators=(",", ":"))
    return rows


def grown(rows: list[dict]) -> list[dict]:
    """Without the children: their bodies are marked mk and mi in the game."""
    return [r for r in rows if not re.fullmatch(r"[mf][ki]\d", str(r.get("fit") or ""))]


def characters(run: Run, only: str = "", test: bool = False) -> None:
    names = _names()
    x = run.six
    say("Looking for Mandy first: if she comes out right, the others are found in the same way.")
    where: dict = {}
    by: dict = {}
    job = lambda m: (m, names.get(m, (m, ""))[0], lambda: character(run.mk, run.book, m, names.get(m), where, by.get(m, {}).get("ask", "")))  # noqa: E731
    first = _again(x, lambda: x.looks(FIRST))
    where.update(places(x.work, {p[1] for o in first for p in o["parts"]}))
    head = next((p[1] for o in first for p in o["parts"] if p[0] == "head"), "")
    say(f"  Found {FIRST} (hash {hash_of(FIRST)}): {len(first)} outfits, head {head or '?'}" + (f" at {where[head]}" if head in where else ""))
    if not run.book.done(FIRST):
        run.tests([job(FIRST)])
    rows = grown(everyone(x, run.folder))
    called = {"0x" + hash_of(m): m for m in names if not m.startswith("0x")}
    by.update({called.get(r["model"], r["model"]): {**r, "ask": r["model"]} for r in rows})
    models = list(by)
    if only:
        models = [m for m in models if re.search(only, m, re.I) or m in names and re.search(only, names[m][0], re.I)]
    kind = {"cast": 0, "monster": 1}
    order = sorted(models, key=lambda m: (kind.get(names.get(m, ("", ""))[1], 2 if m.startswith("cs") else 3), m not in names, m.startswith("0x"), names.get(m, (m,))[0].lower()))
    say(f"  {len(rows)} characters are in the game's list, {sum(names.get(m, ('', ''))[1] in kind for m in order)} of them from the story.\n")
    # one of each kind: a man and a woman of the story, passers-by, one that has no name, and the one with the most outfits
    most = max(by, key=lambda m: by[m].get("outfits") or 0, default="")
    pick = lambda f: next((m for m in order if m != FIRST and f(m)), None)  # noqa: E731
    trial = [*(pick(lambda m, s=s: names.get(m, ("", ""))[1] == "cast" and str(by[m].get("fit"))[:1] == s) for s in "mf"),
             pick(lambda m: names.get(m, ("", "people"))[1] == "people" and not m.startswith("0x")), pick(lambda m: m.startswith("0x")), most if most in order else None]
    trial = run.untried(trial)
    if trial:
        say("Test runs with characters of other kinds:")
        run.tests([job(m) for m in trial])
    if test:
        return
    left = sum(not run.book.done(m) for m in order)
    if left:
        run.plan(left)
        run.all([job(m) for m in order])


def _places(run: Run) -> None:
    """Writes down where each head lies, for the characters that don't say it yet."""
    rows = [r for r in run.book.rows.values() if r.get("head") and not r.get("where")]
    if rows:
        found = places(run.six.work, {r["head"] for r in rows})
        for r in rows:
            r["where"] = found.get(r["head"], "")


def hairstyles(run: Run, only: str = "", test: bool = False) -> None:
    names, x = _names(), run.six
    rows = grown(_again(x, lambda: everyone(x, run.folder)))
    found = _hairs(run, rows, names)
    if only:
        found = {g: w for g, w in found.items() if re.search(only, " ".join((g, w["name"], w["part"], w["who"])), re.I)}
    if not found:
        raise Halt("SixNG named no hairstyles. Get its newest version: https://github.com/holdmysocks/SixNG/releases")
    where = places(x.work, {w["part"] for w in found.values()})
    order = sorted(found, key=lambda g: (found[g]["kind"] != "Story", -found[g]["wearers"], found[g]["name"].lower()))
    say(f"  {len(order)} different hairstyles, worn by {sum(w['wearers'] for w in found.values())} looks.\n")
    job = lambda g: (g, found[g]["name"], lambda: hairstyle(run.mk, run.book, g, found[g], where))  # noqa: E731
    mandy = next((g for g in order if found[g]["model"] == FIRST), None)
    trial = run.untried([mandy, *order[:2], *order[len(order) // 2:len(order) // 2 + 2], order[-1]])
    if trial:
        say("Test runs:")
        run.tests([job(g) for g in trial])
    if test:
        return
    left = sum(not run.book.done(g) for g in order)
    if left:
        run.plan(left)
        run.all([job(g) for g in order])


def _hairs(run: Run, rows: list[dict], names: dict) -> dict[str, dict]:
    """Each hairstyle once: its asset in packs.rpf -> who wears it. The looks of every character are read for it, once."""
    at = os.path.join(run.folder, "hair-looks.json")
    key = [run.book.game, len(rows)]
    try:
        with open(at, encoding="utf-8") as f:
            d = json.load(f)
        seen = d["rows"] if d["key"] == key else {}
    except (OSError, ValueError, KeyError, TypeError):
        seen = {}

    def keep():
        with open(at + ".new", "w", encoding="utf-8") as f:
            json.dump({"key": key, "rows": seen}, f, separators=(",", ":"))
        os.replace(at + ".new", at)

    todo = [r["model"].lower() for r in rows if r["model"].lower() not in seen]
    if todo:
        say("Reading which hair each character wears, look by look ...")
        lock, it = threading.Lock(), iter(todo)
        n, began = [0], time.monotonic()

        def work():
            while not run.stop.is_set() and time.monotonic() < run.end:
                with lock:
                    m = next(it, None)
                if m is None:
                    return
                try:
                    outfits = run.six.run("ped-look", m, aside=True)["look"].get("outfits", [])
                    parts = [[(str(p.get("slot", "")), str(p.get("drawable", "")).lower(), str(p.get("item", "")).lower(), str(p.get("guid") or "").lower()) for p in o.get("parts", [])] for o in outfits]
                    got = [] if any(child(o) for o in parts) else [[k, p[1], p[2], p[3]] for k, o in enumerate(parts) for p in o if p[0] == "hair"]
                except (six.SixError, KeyError, AttributeError, TypeError):
                    if run.stop.is_set():
                        return
                    got = []
                with lock:
                    seen[m] = got
                    n[0] += 1
                    if n[0] % 100 == 0:
                        keep()
                    each = (time.monotonic() - began) / n[0]
                    say(f"\r  {n[0]} of {len(todo)}, about {clock(each * (len(todo) - n[0]))} left        ", "")
        threads = [threading.Thread(target=work, daemon=True) for _ in range(run.workers)]
        for t in threads:
            t.start()
        try:
            while any(t.is_alive() for t in threads):
                time.sleep(0.2)
        except KeyboardInterrupt:
            run.halt()
            raise
        finally:
            with lock:
                keep()
        say()
    known = _hair_names()
    out: dict[str, dict] = {}
    for m in sorted(seen, key=lambda m: (m != FIRST, names.get(m, ("", "people"))[1] == "people", m)):
        for k, part, item, guid in seen[m]:
            g = guid or part
            if not g:
                continue
            w = out.get(g)
            if w is None:
                who, kind = names.get(m, (m, "people"))
                nice = known.get(item) or known.get(part) or re.sub(r"_(?:full|[mf]r\d)(?=_|$)", "", part).replace("_", " ").strip().capitalize() or "Hair"
                out[g] = w = {"model": m, "look": k, "part": part, "item": item, "who": who, "name": nice, "kind": "Story" if kind in ("cast", "monster") else "People", "wearers": 0}
            w["wearers"] += 1
    return out


def _hair_names() -> dict:
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "library.json"), encoding="utf-8") as f:
            return {r["h"]: r["n"] for r in json.load(f).get("hair", [])}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


COLUMNS = {"characters": [("Name", "name"), ("Kind", "kind"), ("Model", "model"), ("Hash", "hash"), ("Outfits", "looks"), ("Outfit shown", "look"), ("Head", "head"), ("Where the head is", "where"), ("Hair", "hair"), ("Clothes", "clothes"), ("Item codes", "codes"),
                          ("Picture", "file:whole"), ("Face", "file:face"), ("3D model", "file:model")],
           "hairstyles": [("Name", "name"), ("Kind", "kind"), ("Part", "model"), ("Hash", "hash"), ("Hair asset", "guid"), ("Worn by", "who"), ("Looks that wear it", "wearers"), ("Where", "where"), ("Triangles", "triangles"), ("Front", "file:front"),
                          ("Back", "file:back"), ("3D model", "file:model")]}


def home(here: project.Project, given: str = "") -> str:
    """The Renders folder: beside the .bat that started this, else in the app's own folder. The app looks there for its pictures."""
    if given:
        return os.path.abspath(given)
    top = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    if os.path.isfile(os.path.join(top, "Render characters.bat")) or os.path.isfile(os.path.join(top, "Render characters")):
        try:
            os.makedirs(os.path.join(top, "Renders"), exist_ok=True)
            return os.path.join(top, "Renders")
        except OSError:
            pass
    return os.path.join(here.folder, "Renders")


def _closing(x: six.Six) -> None:
    """Windows: closing this window ends SixNG too. It has no window of its own, so it would go on unseen."""
    if os.name != "nt":
        return
    import ctypes
    kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint32)

    def told(what):
        if what in (2, 5, 6):  # the window is closed, the player signs out, the PC shuts down
            x.stop()
        return 0
    _closing.kept = kind(told)  # Windows calls it later, so it has to stay
    ctypes.windll.kernel32.SetConsoleCtrlHandler(_closing.kept, 1)


def main(a) -> int:
    here = project.Project(project.data_folder())
    try:
        say(f"JUNKYARD {__version__}: {'every character' if a.what == 'characters' else 'every hairstyle'} of your game in 3D\n")
        x = _tools(here)
        _closing(x)
        _ready(x)
        folder = home(here, a.out)
        os.makedirs(folder, exist_ok=True)
        here.note_renders(folder)
        run = Run(a.what, folder, x, min(max(a.hours, 0.02), 48), "light" if a.quality == "low" else a.quality, max(0, min(a.workers, 12)), a.again)
        ended = ""
        try:
            (characters if a.what == "characters" else hairstyles)(run, a.only, a.test)
        except KeyboardInterrupt:
            run.halt()
            ended = "Stopped. Start it again to go on from here."
        finally:
            shutil.rmtree(os.path.join(run.book.folder, ".work"), ignore_errors=True)
            _places(run)
            run.book.close(COLUMNS[a.what], "Every character" if a.what == "characters" else "Every hairstyle")
        ok = sum(r.get("state") == "ok" for r in run.book.rows.values())
        kids = sum(r.get("state") == "child" for r in run.book.rows.values())
        say(f"\n{ended or 'Finished.'} {ok} are in {run.book.folder}" + (f". Child characters are left out ({kids})." if kids else ""))
        if run.bad:
            say(f"{len(run.bad)} didn't work and are tried again next time. The first: {run.bad[0][0]}: {run.bad[0][1]}")
        if not ended and time.monotonic() > run.end - 60:
            say(f"The {run.hours:g} hours are over. Start it again to go on from here.")
        say(f"Look at them: open {run.book.what}.html there. JUNKYARD and ViceTools show the pictures too, from version 0.25 on.")
        if a.open:
            system.show(run.book.at(run.book.what + ".html"))
        return 0
    except (Halt, six.SixError) as e:
        say(f"\n{e}")
        return 1
    except KeyboardInterrupt:
        say("\nStopped.")
        return 1


def command(sub) -> None:
    s = sub.add_parser("render", help="3D models and pictures of every character, or every hairstyle, of your game (with SixNG)")
    s.add_argument("what", choices=("characters", "hairstyles"))
    s.add_argument("--out", default="", help="the folder for them (else Renders, beside the app)")
    s.add_argument("--hours", type=float, default=HOURS, help="stop after so many hours (12); starting it again goes on")
    s.add_argument("--quality", choices=(*LEVELS, "low"), default="medium", help="low is the same as light")
    s.add_argument("--only", default="", help="only those whose name or model fits this pattern, such as mandy")
    s.add_argument("--test", action="store_true", help="only the test runs")
    s.add_argument("--workers", type=int, default=0, help="how many at once (else it begins with 2 and goes by the free memory)")
    s.add_argument("--again", action="store_true", help="make everything anew")
    s.add_argument("--open", action="store_true", help="open the gallery at the end")
    s.set_defaults(fn=main)
