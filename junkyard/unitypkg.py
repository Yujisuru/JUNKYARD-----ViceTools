"""Unity packages (.unitypackage): how VRChat clothing is usually sold (Booth, Gumroad, Jinxxy).

A .unitypackage is a gzipped tar: one folder per asset, named by its GUID, holding `pathname` (the
asset's path in the project, first line), `asset` (its bytes) and `asset.meta` (Unity's import settings,
YAML). Materials (.mat) are YAML too; their main texture is `_MainTex` (Standard, lilToon, Poiyomi) or
`_BaseMap` / `_BaseColorMap` (URP / HDRP), named by GUID. An FBX's .meta may remap its materials to .mat
files (`externalObjects`); otherwise Unity finds them by name.
"""
from __future__ import annotations

import io
import os
import re
import tarfile
from dataclasses import dataclass


class UnityPackageError(Exception):
    pass


@dataclass
class Asset:
    guid: str
    path: str
    data: bytes | None
    meta: str | None

    @property
    def ext(self) -> str:
        return os.path.splitext(self.path)[1].lower()

    @property
    def stem(self) -> str:
        return os.path.splitext(os.path.basename(self.path))[0]


IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tga", ".psd", ".bmp", ".tif", ".tiff"}
MESH_EXT = {".fbx", ".obj", ".glb", ".gltf"}
MAIN_TEX = ("_MainTex", "_BaseMap", "_BaseColorMap", "_MainTexture", "_Albedo", "_BaseColor_Map")


class Package:
    def __init__(self, path: str):
        self.path = path
        self.assets: dict[str, Asset] = {}
        try:
            tf = tarfile.open(path, "r:*")
        except tarfile.TarError as e:
            raise UnityPackageError(f"not a .unitypackage (tar.gz): {e}") from e
        parts: dict[str, dict[str, bytes]] = {}
        with tf:
            for m in tf.getmembers():
                if not m.isfile():
                    continue
                name = m.name.lstrip("./")
                if "/" not in name:
                    continue
                guid, leaf = name.split("/", 1)
                if leaf not in ("pathname", "asset", "asset.meta"):
                    continue
                f = tf.extractfile(m)
                if f is not None:
                    parts.setdefault(guid, {})[leaf] = f.read()
        for guid, p in parts.items():
            if "pathname" not in p:
                continue
            path_text = p["pathname"].decode("utf-8", "replace").splitlines()[0].strip()
            meta = p.get("asset.meta")
            self.assets[guid] = Asset(guid, path_text, p.get("asset"), meta.decode("utf-8", "replace") if meta else None)
        if not self.assets:
            raise UnityPackageError("the package holds no assets")

    def by_ext(self, exts) -> list[Asset]:
        return sorted((a for a in self.assets.values() if a.ext in exts and a.data is not None), key=lambda a: a.path)

    def meshes(self) -> list[Asset]:
        return self.by_ext(MESH_EXT)

    def images(self) -> list[Asset]:
        return self.by_ext(IMAGE_EXT)

    def materials(self) -> list[Asset]:
        return self.by_ext({".mat"})

    def find(self, text: str, exts=None) -> list[Asset]:
        """Assets whose path ends with `text` (or whose GUID is it), else whose path contains it."""
        t = text.replace("\\", "/").lower()
        pool = [a for a in self.assets.values() if a.data is not None and (exts is None or a.ext in exts)]
        exact = [a for a in pool if a.path.lower().endswith(t) or a.guid == t]
        return exact or [a for a in pool if t in a.path.lower()]

    # --- materials ---------------------------------------------------------------------------------
    def material_matcap(self, mat: Asset) -> Asset | None:
        text = (mat.data or b"").decode("utf-8", "replace")
        m = re.search(r"- _UseMatCap: ([-\d.e]+)", text)
        return self.material_texture(mat, ("_MatCapTex", "_MatCap", "_Matcap")) if not m or float(m.group(1)) else None

    def material_texture(self, mat: Asset, names=MAIN_TEX) -> Asset | None:
        text = (mat.data or b"").decode("utf-8", "replace")
        for name in names:
            m = re.search(r"-\s*" + re.escape(name) + r":\s*\n\s*m_Texture:\s*\{[^}]*guid:\s*([0-9a-f]{32})", text)
            if m and m.group(1) in self.assets and self.assets[m.group(1)].data is not None:
                return self.assets[m.group(1)]
        return None

    def material_name(self, mat: Asset) -> str:
        m = re.search(r"m_Name:\s*(.+)", (mat.data or b"").decode("utf-8", "replace"))
        return m.group(1).strip() if m else mat.stem

    def remapped_materials(self, mesh: Asset) -> dict[str, Asset]:
        """FBX material name -> .mat asset, from the FBX's import settings."""
        out = {}
        meta = mesh.meta or ""
        for m in re.finditer(r"type:\s*UnityEngine:Material\s*\n\s*assembly:[^\n]*\n\s*name:\s*([^\n]+)\n\s*second:\s*\{[^}]*"
                             r"guid:\s*([0-9a-f]{32})", meta):
            a = self.assets.get(m.group(2))
            if a is not None:
                out[m.group(1).strip()] = a
        return out

    def texture_for(self, mesh: Asset, material_name: str, fbx_texture_file: str | None) -> tuple[Asset | None, str]:
        """The image a mesh material shows, and how it was found."""
        remap = self.remapped_materials(mesh)
        if material_name in remap:
            t = self.material_texture(remap[material_name])
            if t:
                return t, f"material {remap[material_name].path} (the FBX's import settings)"
        folder = os.path.dirname(mesh.path).lower()
        named = [a for a in self.materials() if a.stem == material_name or self.material_name(a) == material_name]
        named.sort(key=lambda a: (not os.path.dirname(a.path).lower().startswith(folder), len(a.path)))
        for mat in named:
            t = self.material_texture(mat)
            if t:
                return t, f"material {mat.path} (same name)"
        if fbx_texture_file:
            base = os.path.basename(fbx_texture_file.replace("\\", "/")).lower()
            hits = [a for a in self.images() if os.path.basename(a.path).lower() == base]
            if hits:
                return hits[0], "the texture file the FBX names"
        return None, "not found"

    # --- prefabs: the outfit as set up for Unity, one per colour variant ---------------------------
    def prefabs(self) -> list[Asset]:
        return sorted(self.by_ext({".prefab"}), key=lambda a: a.path)

    def prefab_renderers(self, prefab: Asset) -> dict[str, list[str | None]]:
        """Object name -> its renderer's material GUIDs, slot by slot (None for an empty slot)."""
        text = (prefab.data or b"").decode("utf-8", "replace")
        parts = re.split(r"(?m)^--- !u!(\d+) &(-?\d+).*\n", text)
        names, rends = {}, []
        for i in range(1, len(parts) - 2, 3):
            cls, fid, body = parts[i], parts[i + 1], parts[i + 2]
            if cls == "1":
                m = re.search(r"m_Name: ?(.*)", body)
                names[fid] = m.group(1).strip() if m else ""
            elif cls in ("137", "23"):  # SkinnedMeshRenderer, MeshRenderer
                go = re.search(r"m_GameObject: \{fileID: (-?\d+)\}", body)
                block = re.search(r"m_Materials:\s*\n((?:\s*- \{[^}]*\}\s*\n)+)", body)
                mats = []
                if block:
                    for e in re.findall(r"- \{([^}]*)\}", block.group(1)):
                        g = re.search(r"guid: ([0-9a-f]{32})", e)
                        mats.append(g.group(1) if g else None)
                if go:
                    rends.append((go.group(1), mats))
        return {names.get(g, ""): mats for g, mats in rends if names.get(g)}

    def prefab_shapes(self, prefab: Asset) -> dict[str, list[float]]:
        """Object name -> its shape keys' weights (0 to 100), in the mesh's order."""
        text = (prefab.data or b"").decode("utf-8", "replace")
        parts = re.split(r"(?m)^--- !u!(\d+) &(-?\d+).*\n", text)
        names, out = {}, {}
        for i in range(1, len(parts) - 2, 3):
            if parts[i] == "1":
                m = re.search(r"m_Name: ?(.*)", parts[i + 2])
                names[parts[i + 1]] = m.group(1).strip() if m else ""
        for i in range(1, len(parts) - 2, 3):
            if parts[i] == "137":
                go = re.search(r"m_GameObject: \{fileID: (-?\d+)\}", parts[i + 2])
                b = re.search(r"m_BlendShapeWeights:\s*\n((?:\s*- [-\d.e]+\s*\n)+)", parts[i + 2])
                if go and b and names.get(go.group(1)):
                    out[names[go.group(1)]] = [float(x) for x in re.findall(r"- ([-\d.e]+)", b.group(1))]
        return out

    def variant(self, text: str | None, mesh_names: list[str]) -> Asset | None:
        """The prefab to take materials from: the one --variant names, else the first that dresses these meshes."""
        pool = [p for p in self.prefabs() if set(self.prefab_renderers(p)) & set(mesh_names)]
        if text:
            t = text.lower()
            hits = [p for p in pool if t == p.path.lower()] or [p for p in pool if t in os.path.basename(p.path).lower()]
            if not hits:
                raise UnityPackageError(f"no prefab matches '{text}'. Variants: " +
                                        ", ".join(os.path.basename(p.path) for p in pool))
            return hits[0]
        return pool[0] if pool else None

    def material_color(self, mat: Asset) -> tuple[float, float, float, float] | None:
        text = (mat.data or b"").decode("utf-8", "replace")
        for name in ("_Color", "_BaseColor", "_MainColor"):
            m = re.search(r"- " + re.escape(name) + r": \{r: ([-\d.e]+), g: ([-\d.e]+), b: ([-\d.e]+), a: ([-\d.e]+)\}", text)
            if m:
                return tuple(float(x) for x in m.groups())
        return None

    def summary(self) -> str:
        lines = [f"{len(self.assets)} assets"]
        for title, items in (("Meshes", self.meshes()), ("Materials", self.materials()), ("Images", self.images())):
            lines.append(f"{title}: {len(items)}")
            for a in items[:60]:
                extra = ""
                if a.ext == ".mat":
                    t = self.material_texture(a)
                    extra = f"  -> {t.path}" if t else ""
                lines.append(f"  {a.path}{extra}")
            if len(items) > 60:
                lines.append(f"  ... and {len(items) - 60} more")
        return "\n".join(lines)


def image_bytes_to_rgba(data: bytes):
    import numpy as np
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    im.load()
    return np.asarray(im.convert("RGBA"))
