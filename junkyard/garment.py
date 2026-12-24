"""A GTA VI garment as SixNG exports it: a folder with model.glb (or model_lodN.glb) and model.json.

model.json (SixNG's export.rs) lists `meshes` (name, shader_index, uv_sets, ...) and `materials`
(shader_name, textures: param_name, hash64, store, stored_as, width, height, format, png ...).
Clothing uses the `ped_standard_muv*` shaders, whose colour comes from the garment's material preset,
not from a colour texture (SixNG matlib.rs). The preset's pattern layer (`tintablepatternmap`) is sampled
on the tiling UV set, the second one (TEXCOORD_1).
"""
from __future__ import annotations

import glob
import json
import os
import re
from dataclasses import dataclass, field

import numpy as np

from . import gltf


class GarmentError(Exception):
    pass


@dataclass
class Garment:
    glb: str
    model_json: dict | None
    prims: list[gltf.Primitive]
    shader_of: dict[str, int | None]
    shader_names: dict[int, str]
    presets: dict[int, str] = field(default_factory=dict)  # shader index -> preset (8 hex digits)
    stores: list[str] = field(default_factory=list)  # texture stores the garment's own textures are in
    notes: list[str] = field(default_factory=list)
    bones: list = field(default_factory=list)  # the ped skeleton, when the export has one

    def positions_faces(self) -> tuple[np.ndarray, np.ndarray]:
        pos, faces, off = [], [], 0
        for p in self.prims:
            pos.append(p.positions)
            faces.append(p.faces + off)
            off += len(p.positions)
        return np.concatenate(pos), np.concatenate(faces)

    def uv(self, uv_set: int) -> np.ndarray:
        out = []
        for p in self.prims:
            if uv_set not in p.uvs:
                have = sorted(p.uvs)
                raise GarmentError(f"mesh {p.mesh_name} has no UV set {uv_set} (it has {have})")
            out.append(p.uvs[uv_set])
        return np.concatenate(out)


def _find_glb(path: str) -> tuple[str, str | None]:
    if os.path.isdir(path):
        for name in ("model.glb", "model_lod0.glb"):
            if os.path.exists(os.path.join(path, name)):
                glb = os.path.join(path, name)
                break
        else:
            glbs = sorted(glob.glob(os.path.join(path, "*.glb")))
            if not glbs:
                raise GarmentError(f"no .glb in {path}")
            glb = glbs[0]
        mj = os.path.join(path, "model.json")
        return glb, mj if os.path.exists(mj) else None
    if path.lower().endswith(".glb"):
        mj = os.path.join(os.path.dirname(path), "model.json")
        return path, mj if os.path.exists(mj) else None
    raise GarmentError("give SixNG's export folder or its .glb file")


def _walk(o, fn):
    if isinstance(o, dict):
        fn(o)
        for v in o.values():
            _walk(v, fn)
    elif isinstance(o, list):
        for v in o:
            _walk(v, fn)


def load(path: str, shaders: list[int] | None = None, all_meshes: bool = False,
         mesh_name: str | None = None) -> Garment:
    glb, mjp = _find_glb(path)
    prims = gltf.read(glb)
    if not prims:
        raise GarmentError(f"{glb} has no triangle meshes")
    mj = None
    if mjp:
        with open(mjp, encoding="utf-8") as f:
            mj = json.load(f)
    shader_of: dict[str, int | None] = {}
    shader_names: dict[int, str] = {}
    if mj:
        for m in mj.get("meshes", []) or []:
            if isinstance(m, dict) and "name" in m:
                shader_of[m["name"]] = m.get("shader_index")
        for i, m in enumerate(mj.get("materials", []) or []):
            if isinstance(m, dict):
                si = m.get("shader", i)
                shader_names[si if isinstance(si, int) else i] = m.get("shader_name") or ""
    for p in prims:
        if p.mesh_name not in shader_of:
            mm = re.match(r"shader(\d+)", p.material_name or "")
            shader_of[p.mesh_name] = int(mm.group(1)) if mm else None
        # SixNG's outfit exports (one .glb, no model.json) keep the shader and preset in material extras
        sn = p.material_extras.get("shader_name")
        if isinstance(sn, str) and shader_of.get(p.mesh_name) is None:
            key = 1000 + (p.material or 0)
            shader_of[p.mesh_name] = key
            shader_names[key] = sn
    g = Garment(glb, mj, [], shader_of, shader_names)
    sel = []
    pat = re.compile(mesh_name, re.I) if mesh_name else None
    for p in prims:
        si = shader_of.get(p.mesh_name)
        name = shader_names.get(si, "") if si is not None else ""
        if pat is not None:
            if pat.search(p.mesh_name) or pat.search(p.material_name or ""):
                sel.append(p)
        elif shaders is not None:
            if si in shaders:
                sel.append(p)
        elif all_meshes or not shader_names or name.startswith("ped_standard_muv"):
            sel.append(p)
    if not sel and pat is not None:
        raise GarmentError(f"no mesh name matches '{mesh_name}'; meshes here: "
                           + ", ".join(sorted({p.mesh_name for p in prims}))[:600])
    if not sel:
        names = sorted({shader_names.get(shader_of.get(p.mesh_name), "?") for p in prims})
        raise GarmentError("no clothing meshes (ped_standard_muv shaders) found; shaders here: "
                           + ", ".join(names) + ". Use --all-meshes or --shader to choose.")
    g.prims = sel
    for p in sel:
        pt = p.material_extras.get("ped_tint")
        if isinstance(pt, dict) and isinstance(pt.get("preset"), str):
            g.presets.setdefault(shader_of.get(p.mesh_name) or 0, pt["preset"].lower().zfill(8))
    g.bones = gltf.read_skeleton(glb)
    if mj:
        def grab(d: dict) -> None:
            if "preset" in d and "shader" in d and isinstance(d["shader"], int):
                pv = d["preset"]
                if isinstance(pv, int):
                    pv = f"{pv:08x}"
                if isinstance(pv, str) and re.fullmatch(r"[0-9a-fA-F]{1,8}", pv):
                    g.presets.setdefault(d["shader"], pv.lower().zfill(8))
            if "cloth_preset" in d and isinstance(d["cloth_preset"], int):
                g.presets.setdefault(-1, f"{d['cloth_preset']:08x}")
            if "store" in d and isinstance(d["store"], str) and d["store"] not in g.stores:
                g.stores.append(d["store"])
        _walk(mj, grab)
    elif not g.presets:
        g.notes.append("no model.json beside the .glb: presets and stores are unknown")
    return g
