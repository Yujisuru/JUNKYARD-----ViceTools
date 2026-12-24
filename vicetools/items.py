"""The game's own clothes as models to look at and to change, read from the player's own game through vicerpf, with the real colours through SixNG
where it is set up."""
from __future__ import annotations

import os
import re
import shutil
import tempfile

import numpy as np
from PIL import Image

from junkyard import game, garments, gltf, people, six

from . import store
from .mesh import Mesh, dressed, onto

import io


class ItemError(ValueError):
    pass


def _best(g: game.Game, name: str) -> tuple[str, str] | None:
    """(archive, file) of a model in the most detail there is."""
    have = g.index()["by_name"]
    return next(((have[name + e][0], f"{name}{e}.zdd") for e in ("+hi", "", "+lo") if name + e in have), None)


def _refuse_children(names) -> None:
    if any(people.CHILD.search(n) for n in names):
        raise ItemError("That model isn't available here.")


def read(g: game.Game, names: list[str], body, work: str) -> list[dict]:
    """The models by these names on the lead's bones: [{"name", "mesh", "picture"}]."""
    _refuse_children(names)
    files = [(n, f) for n in names if (f := _best(g, n))]
    if not files:
        raise ItemError("This version of the game has no model of it.")
    os.makedirs(work, exist_ok=True)
    out = []

    def run(*args) -> None:
        tmp = tempfile.mkdtemp(prefix="reading-", dir=work)
        try:
            g.run("convert", *args, "-o", tmp)
            for h in sorted(os.path.join(r, f) for r, _, fs in os.walk(tmp) for f in fs if f.lower().endswith(".glb")):
                pics = gltf.material_images(h)
                for p in gltf.read(h):
                    if len(p.faces) and len(p.positions) > 3:
                        out.append({"name": p.mesh_name, "mesh": _mesh(p, body), "picture": _picture(pics.get(p.material)), "own": bool(p.skin)})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    try:
        run(files[0][1][0], *[a for _, f in files for a in ("--join", "/".join(f))], "--skeleton", game.SKELETONS.format("female" if body.who == "lucia" else "male"))
    except (game.GameError, gltf.GltfError, ValueError, KeyError):
        out = []
    if not out:
        for _, f in files:
            run("/".join(f))
    if not out:
        raise ItemError("vicerpf couldn't read this model.")
    return out


def _mesh(p, body) -> Mesh:
    m = Mesh.bare(p.positions, p.faces, p.uvs.get(0))
    have = {b.name for b in body.bones}
    skin = {n: w for n, w in p.skin.items() if n in have}
    return m.with_columns(list(skin), np.stack(list(skin.values()), 1).astype(float)) if skin else dressed(m.compact(), body)


def _picture(data: bytes | None) -> np.ndarray | None:
    if not data:
        return None
    with Image.open(io.BytesIO(data)) as im:
        return np.asarray(im.convert("RGBA"))


def real(x: six.Six, code: str, plain: list[dict], side: str = "2k") -> list[dict]:
    """The garment of an item code with the colours, patterns and prints the game gives it, on the weights of the plain one."""
    tmp = tempfile.mkdtemp(prefix="taking-", dir=x.data)
    try:
        x.run("extract", "packs", "--shop-item", code, "--out", tmp, "--lod", 0, "--bake-res", side, aside=True)
        got = sorted(os.path.join(r, f) for r, _, fs in os.walk(tmp) for f in fs if f == "model.glb")
        if not got:
            raise ItemError("SixNG has no model of it.")
        at = os.path.join(tmp, "one.glb")
        with open(at, "wb") as f:
            f.write(gltf.slim(got[0], side=store.SIDE, root=tmp))
        pics, bumps, out = gltf.material_images(at), gltf.material_images(at, "normalTexture"), []
        from .mesh import join
        source = join([p["mesh"] for p in plain])
        for p in gltf.read(at):
            if len(p.faces):
                m = onto(Mesh.bare(p.positions, p.faces, p.uvs.get(0)), source)
                b = _picture(bumps.get(p.material))
                out.append({"name": p.mesh_name, "mesh": m, "picture": _picture(pics.get(p.material)), "bump": None if b is None else b[..., :3], "own": True})
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def garment(app, d: dict) -> tuple[list[dict], str, bool]:
    """(parts, the lead, whether the colours are the game's own) of a garment of the wardrobe. d: {"code", "items", "m", "who", "colour"}."""
    who = d["who"] if d.get("who") in store.WHO else "lucia"
    items = [i.lower() for i in d.get("items") or [] if isinstance(i, str) and re.fullmatch(r"[0-9a-fA-F]{8}", i)]
    code = str(d.get("code") or "").lower()
    if re.fullmatch(r"[0-9a-f]{8}", code):
        items = [code] + [i for i in items if i != code]
    m = d.get("m") if isinstance(d.get("m"), str) and re.fullmatch(r"[a-z0-9_]{3,120}", d["m"]) else ""
    g, body = app.game(), app.body(who)
    names = app.pictured().shelf.models(items, m or "")
    if not names:
        raise ItemError("This garment has no model of its own in this version of the game.")
    parts, seen = read(g, names, body, app.work), False
    x = app.sixng()
    if x is not None and x.ready() and code:
        try:
            parts, seen = real(x, code, parts), True
        except (six.SixError, gltf.GltfError, ValueError, OSError) as e:
            app.log(f"SixNG, {code}: {e}")
    colour = d.get("colour") if isinstance(d.get("colour"), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", d["colour"]) else None
    if not seen:
        for p in parts:
            if p["picture"] is None:
                c = colour or "#b0aca6"
                p["picture"] = np.full((64, 64, 4), [*(int(c[i:i + 2], 16) for i in (1, 3, 5)), 255], np.uint8)
            elif colour:
                p["picture"] = garments.coloured(p["picture"], p["mesh"].uv, p["mesh"].f, p["mesh"].p, colour)
    return parts, who, seen


def files(g: game.Game, words: str, most: int = 300) -> dict:
    """Every model file of people's clothes and parts, by name."""
    have = g.index()["by_name"]
    ws = words.lower().split()
    rows = sorted(n for n in {re.sub(r"\+(hi|lo)$", "", n) for n in have} if all(w in n for w in ws) and not people.CHILD.search(n))
    return {"rows": rows[:most], "all": len(rows)}


def raw(g: game.Game, name: str) -> tuple[str, bytes]:
    """A model's own file, as it is in the game."""
    _refuse_children([name])
    f = _best(g, name)
    if f is None:
        raise ItemError("That file isn't in this game.")
    return f[1], g.run("cat", "/".join(f), binary=True)
