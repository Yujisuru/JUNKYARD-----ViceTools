"""The outfits (CAS parts) of Sims 4 packages: list them, and load one's mesh and diffuse texture."""
from __future__ import annotations

import io
import json
import os
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from . import casp as casp_mod
from . import dbpf, geom, gltf, s4images


class PartError(Exception):
    pass


@dataclass
class PartInfo:
    number: int
    key: dbpf.Key
    part: casp_mod.CasPart | None
    error: str = ""
    meshes: list = field(default_factory=list)  # (lod, key, found)
    diffuse: tuple | None = None  # (key, found)

    def label(self) -> str:
        if self.part is None:
            return f"#{self.number} {self.key}  (not readable: {self.error})"
        p = self.part
        mesh = "mesh here" if any(f for _l, _k, f in self.meshes) else "mesh NOT in these packages"
        tex = "texture here" if self.diffuse and self.diffuse[1] else "texture NOT in these packages"
        name = p.name or "(no name)"
        return f"#{self.number} {name}  [{p.body_name}; {p.who}]  {mesh}, {tex}"


def _present(pkgs: list[dbpf.Package], key: dbpf.Key) -> tuple[dbpf.Package, dbpf.Entry] | None:
    for pk in pkgs:
        e = pk.find(key)
        if e is not None:
            return pk, e
    return None


def list_parts(pkgs: list[dbpf.Package]) -> list[PartInfo]:
    out = []
    n = 0
    for pk in pkgs:
        for e in pk.of_type(dbpf.CASP):
            n += 1
            try:
                part = casp_mod.parse(pk.read(e))
            except Exception as x:  # noqa: BLE001
                out.append(PartInfo(n, e.key, None, str(x)))
                continue
            info = PartInfo(n, e.key, part)
            info.meshes = [(lod, k, _present(pkgs, k) is not None) for lod, k in part.mesh_keys()]
            dk = part.diffuse_key()
            info.diffuse = (dk, _present(pkgs, dk) is not None) if dk else None
            out.append(info)
    return out


def loose_resources(pkgs: list[dbpf.Package]) -> dict[str, list[dbpf.Key]]:
    """Meshes and images by kind, for packages that hold a mesh without a CAS part."""
    res: dict[str, list[dbpf.Key]] = {"meshes": [], "images": []}
    for pk in pkgs:
        for e in pk.live():
            if e.key.type == dbpf.GEOM:
                res["meshes"].append(e.key)
            elif e.key.type in dbpf.IMAGE_TYPES:
                res["images"].append(e.key)
    return res


@dataclass
class LoadedPart:
    name: str
    mesh: geom.Mesh
    texture: np.ndarray  # RGBA
    mesh_key: dbpf.Key
    texture_key: dbpf.Key
    lod: int
    notes: list[str]
    body: str = "?"  # Top, Bottom, Full body, Shoes ...


def pick(infos: list[PartInfo], which: str | None) -> PartInfo:
    usable = [i for i in infos if i.part is not None]
    if not usable:
        raise PartError("no readable CAS part in these packages (give --mesh and --texture instead)")
    if which is None:
        if len(usable) == 1:
            return usable[0]
        raise PartError("these packages hold several outfits: pick one with --part (number, name or instance)")
    w = which.strip().lower().lstrip("#")
    for i in usable:
        if w == str(i.number) or w == f"{i.key.instance:016x}" or w == f"0x{i.key.instance:016x}":
            return i
    hits = [i for i in usable if w in (i.part.name or "").lower()]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise PartError(f"'{which}' matches {len(hits)} outfits: " + "; ".join(h.part.name for h in hits[:6]))
    raise PartError(f"no outfit '{which}'")


def _parse_key(text: str, default_type: int) -> dbpf.Key:
    parts = text.replace("-", ":").split(":")
    if len(parts) == 3:
        return dbpf.Key(int(parts[0], 16), int(parts[1], 16), int(parts[2], 16))
    return dbpf.Key(default_type, 0, int(parts[-1], 16))


def load(pkgs: list[dbpf.Package], which: str | None = None, lod: int | None = None,
         mesh_key: str | None = None, texture_key: str | None = None) -> LoadedPart:
    notes: list[str] = []
    name = "sims outfit"
    body = "?"
    mk = tk = None
    chosen_lod = 0
    if mesh_key:
        mk = _parse_key(mesh_key, dbpf.GEOM)
    if texture_key:
        tk = _parse_key(texture_key, dbpf.LRLE)
        if not _present(pkgs, tk):  # the type may differ: match the instance alone
            for pk in pkgs:
                for e in pk.live():
                    if e.key.instance == tk.instance and e.key.type in dbpf.IMAGE_TYPES:
                        tk = e.key
    if mk is None or tk is None:
        info = pick(list_parts(pkgs), which)
        name = info.part.name or name
        body = info.part.body_name
        if info.part.note:
            notes.append(info.part.note)
        if mk is None:
            have = [(l, k) for l, k, f in info.meshes if f]
            if not have:
                raise PartError(f"the mesh of '{name}' is not in these packages: it is probably a recolour; "
                                "add the package of the original mesh with another --package")
            if lod is not None:
                sel = [x for x in have if x[0] == lod]
                if not sel:
                    raise PartError(f"no LOD {lod} mesh; the package has LODs {sorted({l for l, _ in have})}")
                chosen_lod, mk = sel[0]
            else:
                chosen_lod, mk = have[0]
        if tk is None:
            if not info.diffuse:
                raise PartError(f"'{name}' names no diffuse texture")
            if not info.diffuse[1]:
                raise PartError(f"the texture of '{name}' is not in these packages; add its package with --package")
            tk = info.diffuse[0]
    hm = _present(pkgs, mk)
    if not hm:
        raise PartError(f"mesh {mk} not found")
    mesh = geom.parse(hm[0].read(hm[1]))
    if not mesh.uvs:
        raise PartError("the mesh has no UV coordinates")
    ht = _present(pkgs, tk)
    if not ht:
        raise PartError(f"texture {tk} not found")
    tex = s4images.decode(tk.type, ht[0].read(ht[1]))
    return LoadedPart(name, mesh, tex, mk, tk, chosen_lod, notes, body)


def png_bytes(rgba: np.ndarray) -> bytes:
    b = io.BytesIO()
    Image.fromarray(rgba).save(b, "PNG")
    return b.getvalue()


def export(part: LoadedPart, out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in part.name).strip() or "outfit"
    png = png_bytes(part.texture)
    with open(os.path.join(out_dir, f"{safe}_diffuse.png"), "wb") as f:
        f.write(png)
    w = gltf.Writer()
    w.add_mesh(safe, part.mesh.positions, part.mesh.faces, [part.mesh.uvs[0]], part.mesh.normals, png=png)
    glb = os.path.join(out_dir, f"{safe}.glb")
    w.save(glb)
    info = {
        "name": part.name, "body": part.body, "made_for": "sims4", "mesh": str(part.mesh_key),
        "texture": str(part.texture_key), "lod": part.lod,
        "vertices": part.mesh.vertex_count, "triangles": int(len(part.mesh.faces)),
        "texture_size": [int(part.texture.shape[1]), int(part.texture.shape[0])],
        "bounds": [part.mesh.positions.min(0).tolist(), part.mesh.positions.max(0).tolist()],
        "notes": part.notes,
    }
    with open(os.path.join(out_dir, f"{safe}.json"), "w") as f:
        json.dump(info, f, indent=2)
    info["files"] = [glb, os.path.join(out_dir, f"{safe}_diffuse.png")]
    return info
