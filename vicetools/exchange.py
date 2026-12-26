"""Models in and out: .glb with bones and weights for Blender (alone, or with the lead's body to work on), .obj for sculpting programs, and any
of the kinds that JUNKYARD reads coming back in."""
from __future__ import annotations

import base64
import os
import re
import subprocess

import numpy as np

from junkyard import body as bodies, fitting, gltf, outfits, source, system

from . import cloth, store
from .mesh import Mesh, dressed, normals

FROM_BLENDER = "from Blender.glb"  # what the add-on writes into the project's folder
BONES = 4  # a vertex, as every program reads them


class ExchangeError(ValueError):
    pass


def glb(rows: list[dict], body, about: dict, lead: bool = False, dyed: bool = True, one: str = "") -> bytes:
    """rows: [{"name", "mesh": Mesh, "picture": rgba, "bump": rgb or None, "look", "slot"}]. lead: the body too, to work on.
    about: goes into the file (asset.extras). one: the rows are the materials of one mesh of this name, so that it comes back as one piece."""
    w = gltf.Writer()
    w.doc["asset"].update(generator="ViceTools", extras={"vicetools": 1, "who": body.who, "body": "real" if body.real else "stand-in", **about})
    bones = {b.name: b for b in body.bones}
    names, first = list(bones), 0
    for n in names:
        b = bones[n]
        up = bones[b.parent].head if b.parent in bones else np.zeros(3)
        w.doc["nodes"].append({"name": n, "translation": [float(v) for v in np.asarray(b.head, float) - up]})
    for i, n in enumerate(names):
        if bones[n].parent in bones:
            w.doc["nodes"][first + names.index(bones[n].parent)].setdefault("children", []).append(first + i)
        else:
            w.doc["scenes"][0]["nodes"].append(first + i)
    inv = np.repeat(np.eye(4, dtype=np.float32)[None], len(names), 0)
    inv[:, 3, :3] = -np.array([bones[n].head for n in names], np.float32)
    w.doc["skins"] = [{"name": body.who.title(), "joints": list(range(first, first + len(names))), "inverseBindMatrices": w._acc(inv.reshape(-1, 16), "MAT4", 5126, None)}]
    if lead and body.positions is not None:
        m = Mesh(body.positions, body.faces, np.zeros((len(body.positions), 2)), body.bone_names, np.pad(body.bone_index, ((0, 0), (0, max(8 - body.bone_index.shape[1], 0)))),
                 np.pad(body.bone_weight, ((0, 0), (0, max(8 - body.bone_weight.shape[1], 0)))))
        w.doc["materials"].append({"name": "Skin", "doubleSided": True, "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": 0.8, "baseColorFactor": [0.55, 0.40, 0.33, 1]}})
        _put(w, f"{body.who.title()} (body, not part of the piece)", m, names, {"vicetools_body": 1})
    at = None
    for r in rows:
        m, look = r["mesh"], {**store.LOOK, **r.get("look", {})}
        pic = cloth.shown(r["picture"], look) if dyed else r["picture"]
        mat = {"name": r["name"], "doubleSided": bool(look["inside"]), "alphaMode": "MASK" if look["holes"] else "OPAQUE", "extras": {"inside": bool(look["inside"]), "holes": bool(look["holes"])},
               "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.9, "baseColorTexture": {"index": w._image(cloth.png(pic))}}}
        if r.get("bump") is not None:
            mat["normalTexture"] = {"index": w._image(cloth.png(r["bump"]))}
        w.doc["materials"].append(mat)
        at = _put(w, one or r["name"], m, names, {"slot": r.get("slot") or ""}, at if one else None)
    return w.bytes()


def _put(w: gltf.Writer, name: str, m: Mesh, names: list[str], extras: dict, into: dict | None = None) -> dict:
    """into: a mesh from before, which gets this as one more material. -> the mesh"""
    n = normals(m.p, m.f).astype(np.float32)
    place = {b: i for i, b in enumerate(names)}
    col = np.array([place.get(b, place.get("SKEL_Pelvis", 0)) for b in m.names])
    top = np.argsort(-m.bw, axis=1, kind="stable")[:, :BONES]
    bw = np.take_along_axis(m.bw, top, 1)
    bi = col[np.take_along_axis(m.bi, top, 1)]
    bw = bw / np.maximum(bw.sum(1, keepdims=True), 1e-9)
    at = {"POSITION": w._acc(m.p.astype(np.float32), "VEC3", 5126, 34962, True), "NORMAL": w._acc(n, "VEC3", 5126, 34962), "TEXCOORD_0": w._acc(m.uv.astype(np.float32), "VEC2", 5126, 34962),
          "JOINTS_0": w._acc(np.where(bw > 0, bi, 0).astype(np.uint16), "VEC4", 5123, 34962), "WEIGHTS_0": w._acc(bw.astype(np.float32), "VEC4", 5126, 34962)}
    part = {"attributes": at, "indices": w._acc(m.f.reshape(-1, 1).astype(np.uint32), "SCALAR", 5125, 34963), "material": len(w.doc["materials"]) - 1}
    if into is not None:
        into["primitives"].append(part)
        return into
    mesh = {"name": name, "extras": extras, "primitives": [part]}
    w.doc["meshes"].append(mesh)
    w.doc["nodes"].append({"name": name, "mesh": len(w.doc["meshes"]) - 1, "skin": 0})
    w.doc["scenes"][0]["nodes"].append(len(w.doc["nodes"]) - 1)
    return mesh


def obj(rows: list[dict]) -> str:
    """Plain shapes for ZBrush, Marvelous Designer and others. No bones: they are taken from the body when it comes back."""
    out, off = ["# made in ViceTools, metres"], 1
    for r in rows:
        m = r["mesh"]
        n = normals(m.p, m.f)
        out.append(f"o {re.sub(r'[^A-Za-z0-9_-]+', '_', r['name'])}")
        out += [f"v {a:.6f} {b:.6f} {c:.6f}" for a, b, c in m.p.tolist()]
        out += [f"vt {a:.6f} {1 - b:.6f}" for a, b in m.uv.tolist()]
        out += [f"vn {a:.4f} {b:.4f} {c:.4f}" for a, b, c in n.tolist()]
        out += ["f " + " ".join(f"{v}/{v}/{v}" for v in f) for f in (m.f + off).tolist()]
        off += len(m.p)
    return "\n".join(out) + "\n"


# --- coming in -------------------------------------------------------------------------------------------------------

def _game_bones(bones: list) -> bool:
    return sum(b.name.startswith("SKEL_") for b in bones) >= 8


def _model(o: outfits.OpenOutfit, who: str) -> str:
    """The model in a file that is meant for this lead, where it has one for women and one for men; else the first."""
    ids = [m["id"] for m in o.models()]
    return "m" if who == "jason" and ids == ["f", "m"] else ids[0]


def meshes_in(path: str, who: str = "") -> list[dict]:
    """The pieces in a file, for the player to choose from. "variants": the colours that a piece comes in."""
    o = outfits.OpenOutfit(path)
    shot = lambda p: "data:image/webp;base64," + base64.b64encode(i).decode() if p.get("icon") and (i := o.icon(p["mesh"])) else ""  # noqa: E731
    return [{"mesh": p["mesh"], "name": p["name"], "slot": p.get("slot") or "", "triangles": p["triangles"], "body": p["body"], "variants": p.get("variants") or [], "icon": shot(p)} for p in o.pieces(_model(o, who))]


def load(path: str, meshes: list[str], body, how: str = "auto", slot: str | None = None, colours: dict | None = None) -> list[dict]:
    """The pieces of a file on the lead. how: "auto", "there" (it was made on this body: leave it where it is) or "fit" (it was made for another
    one: fit it as JUNKYARD does). colours: which of its colours, by mesh. -> [{"name", "mesh", "picture", "bump", "look", "how", "layers"}]"""
    o, out = outfits.OpenOutfit(path), []
    model = _model(o, body.who)
    called = {p["mesh"]: p["name"] for p in o.pieces(model)} if o.kind == "cyber" else {}
    if how not in ("auto", "there", "fit"):
        how = "auto"
    for name in meshes:
        colour = (colours or {}).get(name)
        x = o.load(name, model, colour if isinstance(colour, str) else None)
        home = fitting.made_on(x)
        here = how == "there" or how == "auto" and (home == (body.who, body.real) or home is None and _on_the_body(x, body))
        if here:
            out += _as_it_is(x, body, slot, called.get(name) or outfits.tidy(name), o.layers(name, colour if isinstance(colour, str) else None))
        else:
            p = fitting.prepare(x, body, slot, mates=[x, *o.mates(name, model)])
            out += _pieces_of(p, called.get(name) or outfits.tidy(name), o.layers(name, colour if isinstance(colour, str) else None))
    if not out:
        raise ExchangeError("There is no mesh in that file to bring in.")
    return out


def _on_the_body(x: source.Outfit, body) -> bool:
    """A file that came back from another program without its label: on the game's bones, at the places of this lead's."""
    if x.bones and _game_bones(x.bones):
        at = {b.name: np.asarray(b.head, float) for b in body.bones}
        d = [np.linalg.norm(np.asarray(b.head, float) - at[b.name]) for b in x.bones if b.name in at]
        return len(d) > 5 and float(np.median(d)) < 0.02
    if x.bones:
        return False
    # no bones at all (an .obj): it is here when it lies round the body
    q = np.asarray(x.positions, float)[:: max(len(x.positions) // 3000, 1)]
    far = np.abs(fitting.surface_of(body).closest(q)[2])
    return float(np.median(far)) < 0.06


def _as_it_is(x: source.Outfit, body, slot, name: str, layers: dict) -> list[dict]:
    src, vt, faces, face_tex, uvs = fitting._weld(x)
    m = Mesh.bare(np.asarray(x.positions, float)[src], faces, uvs)
    have = {b.name for b in body.bones}
    skin = {n: w for n, w in x.skin.items() if n in have} if x.bones and _game_bones(x.bones) else {}
    if skin:
        cols = np.stack([w[src] for w in skin.values()], 1).astype(float)
        lost = cols.sum(1) < 0.2
        m = m.with_columns(list(skin), cols)
        if lost.any():  # points added in Blender without any weight
            d = dressed(m, body, slot)
            names = sorted(set(m.names) | set(d.names))
            a, b = np.zeros((len(m.p), len(names))), np.zeros((len(m.p), len(names)))
            a[:, [names.index(n) for n in m.names]], b[:, [names.index(n) for n in d.names]] = m.columns(), d.columns()
            m = m.with_columns(names, np.where(lost[:, None], b, a))
    else:
        m = dressed(m, body, slot)
    out, several = [], len(np.unique(face_tex)) > 1
    for t in np.unique(face_tex):
        one = Mesh(m.p, m.f[face_tex == t], m.uv, m.names, m.bi, m.bw).compact()
        one.uv = store.whole(one)
        look = x.look[t] if t < len(x.look) and x.look[t] is not None else source.MaterialLook(double_sided=True)
        label = next((x.materials[i] for i in np.unique(x.face_material[x.face_tex == t])), "") if several and x.face_material is not None and x.materials else ""
        out.append({"name": label or name, "mesh": one, "picture": x.textures[t], "bump": look.normal, "look": {"inside": look.double_sided, "holes": look.see_through, "bump": 1.0 if look.normal is not None else 0.0}, "how": "there",
                    "layers": layers.get(x.texture_names[t]) if t < len(x.texture_names) else None})
    return out


def _pieces_of(p, name: str, layers: dict | None = None) -> list[dict]:
    out = []
    several = len(np.unique(p.face_tex)) > 1
    for t in np.unique(p.face_tex):
        one = Mesh(p.positions, p.faces[p.face_tex == t], p.uvs, list(p.bones), p.bone_index, p.bone_weight).compact()
        one.uv = store.whole(one)
        look = p.looks[t] if p.looks[t] is not None else source.MaterialLook()
        label = store.label_of(p.texture_names[t]) if t < len(p.texture_names) and p.texture_names[t] in (layers or {}) or several and str(p.texture_names[t]).count("/") > 2 else ""
        more = label.rsplit(", ", 1)[1] if ", " in label else ""  # "zip", "glass": what it is of the garment
        out.append({"name": f"{name}, {more}" if more else name if label or not several else f"{name} {len(out) + 1}", "mesh": one, "picture": p.textures[t], "bump": look.normal,
                    "look": {"inside": bool(p.two_sided[p.face_tex == t].mean() > 0.5), "holes": look.see_through, "bump": 1.0 if look.normal is not None else 0.0}, "how": "fit",
                    "layers": (layers or {}).get(p.texture_names[t]) if t < len(p.texture_names) else None})
    return out


def other_lead(m: Mesh, picture: np.ndarray, here, there, slot: str | None, name: str) -> Mesh:
    """A part that was made on one lead's body, on the other's."""
    x = source.Outfit(name, m.p, m.f, m.uv, np.zeros(len(m.f), int), [picture], [name], bones=here.bones, skin=m.skin(), made_for=f"gta:{here.who}" + ("" if here.real else ":stand-in"))
    p = fitting.prepare(x, there, slot, cut_on=here)
    return Mesh(p.positions, p.faces, p.uvs, list(p.bones), p.bone_index, p.bone_weight)


# --- Blender ---------------------------------------------------------------------------------------------------------

def find_blender(said: str = "") -> str:
    """Blender's program: the one the player chose, else the newest that is installed."""
    if said and os.path.isfile(said):
        return said
    return system.blender()


SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_vicetools.py")


def open_blender(exe: str, folder: str, data: bytes) -> str:
    """Blender with the piece on the lead's body, and a button there that sends it back. -> the file it opened"""
    at = os.path.join(folder, "for Blender.glb")
    with open(at, "wb") as f:
        f.write(data)
    subprocess.Popen([exe, "--python", SCRIPT, "--", at, os.path.join(folder, FROM_BLENDER)], cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return at


__all__ = ["ExchangeError", "bodies"]
