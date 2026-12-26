"""Any outfit as one thing to bake from: Sims 4 packages, VRChat clothing (FBX or .unitypackage), or a
.glb / .obj from anywhere. Positions in metres, glTF axes (Y up, facing +Z); UVs top-down; one texture
per material."""
from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from . import dbpf, dress, fbx, gltf, simspart, skeleton, unitypkg


class SourceError(Exception):
    pass


@dataclass
class MaterialLook:
    """What a Unity material says beyond its colour."""
    normal: np.ndarray | None = None  # its normal map (RGB, green up, as Unity has them)
    normal_scale: float = 1.0
    double_sided: bool = False  # Cull Off: the inside shows too
    see_through: bool = False  # cut-out or transparent: pixels without alpha are holes


@dataclass
class Outfit:
    name: str
    positions: np.ndarray
    faces: np.ndarray
    uvs: np.ndarray
    face_tex: np.ndarray  # (m,) index into textures
    textures: list[np.ndarray]  # RGBA
    texture_names: list[str]
    facing: str = "+Z"  # where the outfit's front is, before alignment
    notes: list[str] = field(default_factory=list)
    bones: list = field(default_factory=list)  # skeleton.Bone list (VRChat outfits carry their avatar's)
    skin: dict = field(default_factory=dict)  # bone name -> (n,) weight of each vertex
    made_for: str = ""  # "sims4" for Sims outfits (their body's landmarks are known), "cp77" for Cyberpunk 2077's
    look: list = field(default_factory=list)  # per texture: MaterialLook, or None where nothing is known
    materials: list[str] = field(default_factory=list)  # the file's materials, and which one each face has
    face_material: np.ndarray | None = None
    shapes: dict = field(default_factory=dict)  # shape key -> (vertices, (k, 3) how far each moves at 100 %)
    shape_start: dict = field(default_factory=dict)  # shape key -> 0..1, as the outfit sets it
    paints: dict = field(default_factory=dict)  # material -> its paints, where it is painted in layers (locker.Paint)

    def landmarks(self):
        if self.made_for == "sims4" and not self.bones:
            return skeleton.sims_landmarks()
        return skeleton.landmarks(self.bones)


def _rgba(data: bytes) -> np.ndarray:
    im = Image.open(io.BytesIO(data))
    im.load()
    return np.asarray(im.convert("RGBA"))


def _blank() -> np.ndarray:
    a = np.full((4, 4, 4), 200, np.uint8)
    a[..., 3] = 255
    return a


def from_sims(part: simspart.LoadedPart) -> Outfit:
    from . import simsrig
    m = part.mesh
    skin, strange = simsrig.skin(m.bone_index, m.bone_weight, m.bone_hashes) if m.bone_index is not None else ({}, 0)
    known = bool(skin) and strange < len(m.bone_hashes)
    return Outfit(part.name, m.positions, m.faces, m.uvs[0], np.zeros(len(m.faces), np.int32), [part.texture],
                  [str(part.texture_key)], "+Z", list(part.notes), simsrig.bones() if known else [], skin if known else {}, "sims4")


def kind(path: str) -> str:
    low = path.lower()
    if low.endswith(".archive") or os.path.isdir(path) and any(f.lower().endswith(".archive") for _r, _d, fs in os.walk(path) for f in fs):
        return "cyber"
    if os.path.isdir(path) or low.endswith(".package"):
        return "sims"
    for ext, k in ((".unitypackage", "unity"), (".fbx", "fbx"), (".glb", "gltf"), (".vrm", "gltf"), (".gltf", "gltf"), (".obj", "obj")):
        if low.endswith(ext):
            return k
    raise SourceError(f"{path}: give a .package, .archive, .unitypackage, .fbx, .glb, .gltf or .obj file")


def _pick_meshes(names: list[str], pattern: str | None, what: str) -> list[int]:
    if pattern:
        rx = re.compile(pattern, re.I)
        sel = [i for i, n in enumerate(names) if rx.search(n)]
        if not sel:
            raise SourceError(f"no {what} matches '{pattern}'. Here: " + ", ".join(names))
        return sel
    if len(names) == 1:
        return [0]
    raise SourceError(f"this file has {len(names)} {what}es: pick the clothing with --object "
                      "(a name or pattern, e.g. \"Top|Skirt\"). Here: " + ", ".join(names))


def _combine(name: str, parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
             textures: list[np.ndarray], tex_names: list[str], notes: list[str]) -> Outfit:
    pos, faces, uvs, ftex, off = [], [], [], [], 0
    for p, f, uv, ft in parts:
        pos.append(p)
        faces.append(f + off)
        uvs.append(uv)
        ftex.append(ft)
        off += len(p)
    return Outfit(name, np.concatenate(pos).astype(np.float32), np.concatenate(faces).astype(np.uint32),
                  np.concatenate(uvs).astype(np.float32), np.concatenate(ftex).astype(np.int32), textures, tex_names,
                  "+Z", notes)


HARDWARE_WORDS = {"metal", "metallic", "silver", "gold", "pinkgold", "chrome", "steel", "zip", "zipper", "zips",
                  "chain", "chains", "button", "buttons", "buckle", "buckles", "rivet", "rivets", "eyelet",
                  "eyelets", "grommet", "grommets", "hardware", "aglet", "aglets", "stud", "studs", "pierce",
                  "piercing"}


def is_hardware(*names: str) -> bool:
    """Metal trims (zips, chains, buttons) that Unity draws as chrome: in a print they only show as flat
    white or grey, so they are left out of the bake unless asked for."""
    for n in names:
        if not n:
            continue
        words = set(re.split(r"[^a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", n).lower()))
        if words & HARDWARE_WORDS:
            return True
    return False


def _tokens(name: str) -> set[str]:
    n = re.sub(r"\(.*?\)", " ", name.lower())
    return {t for t in re.split(r"[^a-z0-9]+", n) if t and not t.isdigit() and len(t) > 1 or t in ("n",)}


def match_slots(fbx_names: list[str], unity_names: list[str]) -> list[int | None]:
    """For each FBX material, the index of the Unity material in the renderer's slots that it most likely
    is: by shared words ("Metal PinkGold" -> "Gold"), then by slot order. Unity's slot order can differ
    from the FBX's, so position alone is not enough."""
    from scipy import sparse
    from scipy.sparse.csgraph import min_weight_full_bipartite_matching
    n, m = len(fbx_names), len(unity_names)
    if not n or not m:
        return [None] * n
    score = np.zeros((n, m))
    for i, a in enumerate(fbx_names):
        ta = _tokens(a)
        for j, b in enumerate(unity_names):
            tb = _tokens(b)
            hit = sum(1 for x in ta if any(x in y or y in x for y in tb if len(y) > 2 or x == y))
            score[i, j] = hit + (0.01 if i == j else 0) - 0.001 * abs(i - j)
    rows, cols = min_weight_full_bipartite_matching(sparse.csr_array(score.max() + 1 - score))  # above 0: a 0 would be no pair at all
    out: list[int | None] = [None] * n
    for r, c in zip(rows, cols):
        out[r] = int(c)
    return out


def _texture_lookup(images: dict[str, bytes]):
    """name -> bytes, by file name or stem, case-insensitive."""
    by = {}
    for k, v in images.items():
        b = os.path.basename(k.replace("\\", "/")).lower()
        by.setdefault(b, v)
        by.setdefault(os.path.splitext(b)[0], v)
    return by


def load_fbx_bytes(data: bytes, label: str, object_pattern: str | None, find_texture, image_override=None,
                   resolve_mesh=None, skip=None, scene=None) -> Outfit:
    """find_texture(material name, FBX texture file) -> (key, RGBA) or None, per slot; or
    resolve_mesh(mesh) -> per slot (key, RGBA, visible) or None, for a whole mesh at once."""
    scene = scene or fbx.load(data)
    names = [m.name for m in scene.meshes]
    sel = _pick_meshes(names, object_pattern, "mesh")
    textures: list[np.ndarray] = []
    tex_names: list[str] = []
    tex_index: dict[str, int] = {}
    others = [n for j, n in enumerate(names) if j not in set(sel)]
    notes = [x for x in scene.notes if not any(x.startswith(f"{n}: ") for n in others)]
    parts, face_mats = [], []
    mat_names: dict[str, int] = {}
    for i in sel:
        m = scene.meshes[i]
        mat_tex = []
        visible = []
        resolved = resolve_mesh(m) if (resolve_mesh is not None and image_override is None) else None
        for mi, mname in enumerate(m.materials):
            vis = True
            if image_override is not None:
                key, arr = "override", image_override
            else:
                found = resolved[mi] if resolved is not None else find_texture(mname, m.textures[mi])
                if found is None:
                    notes.append(f"{m.name}: no texture found for material '{mname}' (grey used; give --image)")
                    key, arr = f"(none: {mname})", _blank()
                else:
                    key, arr = found[0], found[1]
                    vis = found[2] if len(found) > 2 else True
            if key not in tex_index:
                tex_index[key] = len(textures)
                textures.append(arr)
                tex_names.append(key)
            mat_tex.append(tex_index[key])
            why = None if vis else "it is invisible in Unity"
            if vis and skip is not None:
                why = skip(mname, key)
                vis = why is None
            visible.append(vis)
            if not vis:
                notes.append(f"{m.name}: material '{mname}' left out: {why} ({os.path.basename(key)})")
        keep = np.asarray(visible, bool)[m.face_material]
        if not keep.any():
            raise SourceError(f"{m.name}: every material was left out; give --keep-hardware or change --skip-material")
        parts.append((m.positions, m.faces[keep], m.uvs, np.asarray(mat_tex, np.int32)[m.face_material][keep]))
        ids = np.array([mat_names.setdefault(n, len(mat_names)) for n in m.materials], np.int32)
        face_mats.append(ids[m.face_material][keep])
    out = _combine(label + ": " + "+".join(names[i] for i in sel), parts, textures, tex_names, notes)
    out.bones = [skeleton.Bone(b.name, b.head, b.parent) for b in scene.bones]
    total = sum(len(scene.meshes[i].positions) for i in sel)
    off = 0
    for i in sel:
        m = scene.meshes[i]
        for bname, w in m.skin.items():
            arr = out.skin.setdefault(bname, np.zeros(total, np.float32))
            arr[off:off + len(w)] = w
        _add_shapes(out, m, off)
        off += len(m.positions)
    out.materials, out.face_material = list(mat_names), np.concatenate(face_mats)
    return out


def _add_shapes(out: Outfit, m, off: int) -> None:
    for name, (at, move) in m.shapes.items():
        a, b = out.shapes.get(name, (np.zeros(0, np.int64), np.zeros((0, 3), np.float32)))
        out.shapes[name] = (np.concatenate([a, at + off]), np.concatenate([b, move]))
        out.shape_start[name] = max(out.shape_start.get(name, 0.0), m.shape_start.get(name, 0.0))


def material_look(pkg: unitypkg.Package, mat) -> MaterialLook:
    """Normal map, two-sidedness and cut-out of a Unity material (Standard, lilToon, Poiyomi, URP)."""
    text = (mat.data or b"").decode("utf-8", "replace")

    def number(*names):
        for n in names:
            m = re.search(r"- " + re.escape(n) + r": ([-\d.e]+)", text)
            if m:
                return float(m.group(1))
        return None

    look = MaterialLook()
    use = number("_UseBumpMap")
    bump = pkg.material_texture(mat, ("_BumpMap", "_NormalMap")) if use is None or use else None
    if bump is not None:
        try:
            look.normal = unitypkg.image_bytes_to_rgba(bump.data)[..., :3]
            look.normal_scale = float(np.clip(number("_BumpScale") or 1.0, 0.0, 2.0))
        except Exception:  # an image this can't read: the piece only loses its fine surface detail
            look.normal = None
    look.double_sided = number("_Cull", "_CullMode", "_CullOff") == 0
    queue = re.search(r"m_CustomRenderQueue: (-?\d+)", text)
    tag = re.search(r"RenderType:\s*(\w+)", text)
    look.see_through = bool((number("_TransparentMode") or 0) >= 1 or (number("_Mode") or 0) >= 1
                            or (tag and tag.group(1) in ("Transparent", "TransparentCutout"))
                            or (queue and int(queue.group(1)) >= 2450))
    return look


def _face_front(o: Outfit) -> None:
    """Turn a model that looks backwards (VRM 0 files do) round: its left hand is on the right."""
    lm = skeleton.landmarks(o.bones)
    if lm is None or "L" not in lm.arms or lm.arms["L"][0][0] - lm.centre[0] > -0.02:
        return
    o.positions = o.positions * np.array([-1, 1, -1], np.float32)
    o.bones = [skeleton.Bone(b.name, np.asarray(b.head) * [-1, 1, -1], b.parent) for b in o.bones]
    o.shapes = {k: (at, mv * np.array([-1, 1, -1], np.float32)) for k, (at, mv) in o.shapes.items()}


def _from_vicetools(out: Outfit, path: str, prims: list, idx: dict) -> None:
    """A piece that was made in ViceTools lies on the lead's own body already, and its materials say how they are."""
    x = gltf.about(path)
    if not x.get("vicetools") or x.get("who") not in ("lucia", "jason"):
        return
    out.made_for = f"gta:{x['who']}" + ("" if x.get("body") == "real" else ":stand-in")
    bumps = gltf.material_images(path, "normalTexture")
    out.look = [None] * len(out.textures)
    for p in prims:
        e = p.material_extras
        out.look[idx[f"material {p.material}"]] = MaterialLook(_rgba(bumps[p.material])[..., :3] if p.material in bumps else None, 1.0, bool(e.get("inside")), bool(e.get("holes")))


def load(path: str, object_pattern: str | None = None, image: str | None = None, material: str | None = None,
         sims_args: dict | None = None, extra_packages: list[str] | None = None, variant: str | None = None,
         keep_hardware: bool = False, skip_material: str | None = None, opened=None) -> Outfit:
    """opened: (unitypkg.Package, {mesh asset GUID: FbxScene}) already read from `path`, so a big package is read once."""
    k = kind(path)
    skip_re = re.compile(skip_material, re.I) if skip_material else None

    def skip(fbx_name: str, key: str) -> str | None:
        unity_name = key.split(" via ")[-1] if key else ""
        if skip_re is not None and (skip_re.search(fbx_name) or skip_re.search(os.path.basename(key or ""))):
            return "matches --skip-material"
        if not keep_hardware and is_hardware(fbx_name, os.path.splitext(os.path.basename(unity_name))[0]):
            return "metal trim (zips, chains, buttons); --keep-hardware keeps it"
        return None

    if k == "sims":
        pk = [dbpf.Package(p) for p in [path] + list(extra_packages or [])]
        sa = sims_args or {}
        return from_sims(simspart.load(pk, sa.get("part"), sa.get("lod"), sa.get("mesh"), sa.get("texture")))
    override = None
    if image and k != "unity":
        with open(image, "rb") as f:
            override = _rgba(f.read())
    if k == "fbx":
        folder = os.path.dirname(os.path.abspath(path))
        files = {}
        for root, dirs, fs in os.walk(folder):
            if root.count(os.sep) - folder.count(os.sep) >= 3:
                dirs[:] = []  # textures sit beside the FBX or a few folders below it
            for f in fs:
                if os.path.splitext(f)[1].lower() in unitypkg.IMAGE_EXT:
                    files[os.path.join(root, f)] = None

        def find(mname, tfile):
            cands = []
            if tfile:
                b = os.path.basename(tfile.replace("\\", "/")).lower()
                cands += [p for p in files if os.path.basename(p).lower() == b]
            stem = mname.lower()
            cands += [p for p in files if os.path.splitext(os.path.basename(p))[0].lower() in (stem, stem + "_d",
                                                                                                    stem + "_diffuse")]
            if not cands:
                return None
            with open(cands[0], "rb") as f:
                return os.path.relpath(cands[0], folder), _rgba(f.read())

        with open(path, "rb") as f:
            return load_fbx_bytes(f.read(), os.path.basename(path), object_pattern, find, override, skip=skip)
    if k == "gltf":
        prims = gltf.read(path)
        names = [p.mesh_name for p in prims]
        sel = _pick_meshes(names, object_pattern, "mesh")
        worn = dress.of(path, [prims[i] for i in sel])
        textures, tex_names, idx, parts, looks = [], [], {}, [], []
        mat_names, face_mats = {}, []
        for i in sel:
            p = prims[i]
            if 0 not in p.uvs:
                p.uvs[0] = np.zeros((len(p.positions), 2), np.float32)
            face_mats.append(np.full(len(p.faces), mat_names.setdefault(p.material_name or f"Material {p.material}", len(mat_names)), np.int32))
            key = "override" if override is not None else f"material {p.material}"
            if key not in idx:
                idx[key] = len(textures)
                d = worn.get(p.material)
                textures.append(override if override is not None else d.colour if d else _blank())
                # the inside of cut-outs shows (hair, lace). For the rest the file says nothing: Blender calls nearly everything double-sided
                looks.append(MaterialLook(d.normal, d.normal_scale, d.holes, d.holes) if d and override is None and (d.normal is not None or d.holes) else None)
                tex_names.append(key)
            parts.append((p.positions, p.faces, p.uvs[0], np.full(len(p.faces), idx[key], np.int32)))
        out = _combine(os.path.basename(path), parts, textures, tex_names, [n for d in worn.values() for n in d.notes] if override is None else [])
        out.look = looks if any(looks) else []
        out.bones = gltf.read_skeleton(path)
        out.materials, out.face_material = list(mat_names), np.concatenate(face_mats)
        _from_vicetools(out, path, [prims[i] for i in sel], idx)
        off, total = 0, len(out.positions)
        for i in sel:
            p = prims[i]
            for bname, w in p.skin.items():
                out.skin.setdefault(bname, np.zeros(total, np.float32))[off:off + len(w)] = w
            _add_shapes(out, p, off)
            off += len(p.positions)
        _face_front(out)
        return out
    if k == "obj":
        return _load_obj(path, object_pattern, override)
    # Unity package
    pkg, scenes = opened or (unitypkg.Package(path), {})
    meshes = [a for a in pkg.meshes() if a.ext == ".fbx"]
    if not meshes:
        raise SourceError("the package has no FBX mesh")
    mesh_asset = meshes[0]
    pattern = object_pattern
    if len(meshes) > 1:
        # --object may name the FBX file ("Outfit.fbx") and / or, after a colon, its meshes ("Outfit.fbx:Top")
        if not object_pattern:
            raise SourceError("the package holds several FBX files: pick one with --object \"<file>.fbx:<mesh>\". "
                              "FBX files: " + ", ".join(a.path for a in meshes))
        fpart, _, mpart = object_pattern.partition(":")
        hits = [a for a in meshes if fpart.lower() in a.path.lower()]
        if not hits:
            raise SourceError(f"no FBX matches '{fpart}': " + ", ".join(a.path for a in meshes))
        mesh_asset = hits[0]
        pattern = mpart or None
    elif object_pattern and ":" in object_pattern:
        pattern = object_pattern.partition(":")[2] or None
    override_arr = None
    if image:
        hits = pkg.find(image, unitypkg.IMAGE_EXT)
        if hits:
            override_arr = unitypkg.image_bytes_to_rgba(hits[0].data)
        elif os.path.exists(image):
            with open(image, "rb") as f:
                override_arr = _rgba(f.read())
        else:
            raise SourceError(f"no image '{image}' in the package or on disk")
    forced_mat = None
    if material:
        mats = pkg.find(material, {".mat"}) or [a for a in pkg.materials() if pkg.material_name(a) == material]
        if not mats:
            raise SourceError(f"no material '{material}' in the package")
        forced_mat = mats[0]
    cache: dict[str, np.ndarray] = {}
    looks: dict[str, MaterialLook] = {}

    def image_of(mat) -> tuple[str, np.ndarray] | None:
        """A material's look: its main texture times its colour, or the colour alone."""
        got = colour_of(mat)
        if got is not None and got[0] not in looks:
            looks[got[0]] = material_look(pkg, mat)
        return got

    def colour_of(mat) -> tuple[str, np.ndarray] | None:
        t = pkg.material_texture(mat)
        col = pkg.material_color(mat)
        if t is None:  # chrome and glass often have a MatCap (a picture of a lit ball) and no texture of their own
            ball = pkg.material_matcap(mat)
            if ball is not None:
                px = unitypkg.image_bytes_to_rgba(ball.data).reshape(-1, 4).astype(np.float64)
                w = px[:, 3:] / 255
                mean = (px[:, :3] * w).sum(0) / max(w.sum(), 1e-6) / 255
                col = tuple(np.asarray(col[:3] if col else (1, 1, 1)) * mean) + (1.0,)
        if t is None and col is None:
            return None
        tinted = col is not None and any(abs(c - 1) > 0.02 for c in col[:3])
        if t is None:
            key = f"colour of {os.path.basename(mat.path)}"
        elif tinted:
            key = f"{t.path} tinted by {os.path.basename(mat.path)}"
        else:
            key = t.path
        if key not in cache:
            if t is not None:
                if t.path not in cache:
                    cache[t.path] = unitypkg.image_bytes_to_rgba(t.data)
                arr = cache[t.path]
                if tinted:
                    arr = (arr.astype(np.float32) * np.array([*col[:3], 1.0], np.float32)).clip(0, 255).astype(np.uint8)
            else:
                arr = np.empty((4, 4, 4), np.uint8)
                arr[...] = [int(round(min(max(c, 0), 1) * 255)) for c in col[:3]] + [255]
            cache[key] = arr
        return key, cache[key]

    def find(mname, tfile):
        if forced_mat is not None:
            return image_of(forced_mat)
        t, _how = pkg.texture_for(mesh_asset, mname, tfile)
        if t is None:
            return None
        if t.path not in cache:
            cache[t.path] = unitypkg.image_bytes_to_rgba(t.data)
        return t.path, cache[t.path]

    mat_of_key: dict[str, str] = {}
    base_skip = skip

    def skip(fbx_name: str, key: str) -> str | None:  # noqa: F811  (also check the Unity material's name)
        return base_skip(fbx_name, key) or (base_skip(fbx_name, "x via " + mat_of_key[key]) if key in mat_of_key else None)

    scene = scenes.get(mesh_asset.guid) or fbx.load(mesh_asset.data)
    scene_names = [m.name for m in scene.meshes]
    prefab = None if forced_mat is not None else pkg.variant(variant, scene_names)
    rends = pkg.prefab_renderers(prefab) if prefab is not None else {}

    def resolve(mesh):
        guids = rends.get(mesh.name)
        if guids is None:
            return [find(n, t) for n, t in zip(mesh.materials, mesh.textures)]
        mats = [pkg.assets.get(g) if g else None for g in guids]
        unames = [pkg.material_name(a) if a else "" for a in mats]
        pick = match_slots(mesh.materials, unames)
        out = []
        for mi, j in enumerate(pick):
            a = mats[j] if j is not None and j < len(mats) else None
            if a is None or a.data is None:
                out.append(find(mesh.materials[mi], mesh.textures[mi]))
                continue
            got = image_of(a)
            vis = "invisible" not in os.path.basename(a.path).lower()
            if got:
                mat_of_key[got[0]] = os.path.basename(a.path)
            out.append((got[0], got[1], vis) if got else None)
        return out

    out = load_fbx_bytes(mesh_asset.data, os.path.basename(mesh_asset.path), pattern, find, override_arr,
                         resolve_mesh=resolve, skip=skip, scene=scene)
    out.look = [looks.get(n) for n in out.texture_names]
    if prefab is not None:
        start = pkg.prefab_shapes(prefab)
        for m in scene.meshes:
            for name, v in zip(m.shapes, start.get(m.name, [])):
                if name in out.shape_start:
                    out.shape_start[name] = min(max(v / 100, 0.0), 1.5)
        out.notes.insert(0, f"materials from {os.path.basename(prefab.path)} (choose another with --variant)")
    return out


def _load_obj(path: str, object_pattern: str | None, override) -> Outfit:
    v, vt = [], []
    groups: dict[str, list] = {}
    cur_g, cur_m = "default", None
    mtllibs = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.split()
            if not s:
                continue
            if s[0] == "v":
                v.append([float(x) for x in s[1:4]])
            elif s[0] == "vt":
                vt.append([float(s[1]), float(s[2]) if len(s) > 2 else 0.0])
            elif s[0] in ("o", "g"):
                cur_g = " ".join(s[1:]) or "default"
            elif s[0] == "usemtl":
                cur_m = " ".join(s[1:])
            elif s[0] == "mtllib":
                mtllibs.append(" ".join(s[1:]))
            elif s[0] == "f":
                corners = []
                for c in s[1:]:
                    a = c.split("/")
                    vi = int(a[0])
                    ti = int(a[1]) if len(a) > 1 and a[1] else 0
                    corners.append((vi - 1 if vi > 0 else len(v) + vi, ti - 1 if ti > 0 else len(vt) + ti if ti else -1))
                for k in range(1, len(corners) - 1):
                    groups.setdefault(cur_g, []).append((cur_m, corners[0], corners[k], corners[k + 1]))
    names = list(groups)
    sel = _pick_meshes(names, object_pattern, "object")
    maps = {}
    for lib in mtllibs:
        lp = os.path.join(os.path.dirname(path), lib)
        if os.path.exists(lp):
            cm = None
            for line in open(lp, encoding="utf-8", errors="replace"):
                s = line.split()
                if s and s[0] == "newmtl":
                    cm = " ".join(s[1:])
                elif s and s[0] == "map_Kd" and cm:
                    maps[cm] = os.path.join(os.path.dirname(lp), s[-1])
    V = np.asarray(v, float)
    T = np.asarray(vt, float) if vt else np.zeros((1, 2))
    textures, names_t, idx, pos, uvs, faces, ftex = [], [], {}, [], [], [], []
    n = 0
    for gi in sel:
        for mname, *cs in groups[names[gi]]:
            key = "override" if override is not None else (mname or "(none)")
            if key not in idx:
                idx[key] = len(textures)
                if override is not None:
                    textures.append(override)
                elif mname in maps and os.path.exists(maps[mname]):
                    textures.append(np.asarray(Image.open(maps[mname]).convert("RGBA")))
                else:
                    textures.append(_blank())
                names_t.append(key)
            for vi, ti in cs:
                pos.append(V[vi])
                uvs.append((T[ti][0], 1.0 - T[ti][1]) if ti >= 0 else (0.0, 0.0))  # OBJ runs bottom-up
            faces.append((n, n + 1, n + 2))
            ftex.append(idx[key])
            n += 3
    return Outfit(os.path.basename(path), np.asarray(pos, np.float32), np.asarray(faces, np.uint32),
                  np.asarray(uvs, np.float32), np.asarray(ftex, np.int32), textures, names_t, "+Z", [])


def describe(path: str) -> str:
    """What `list` prints for a non-Sims file."""
    k = kind(path)
    if k == "unity":
        pkg = unitypkg.Package(path)
        lines = [pkg.summary()]
        for a in pkg.meshes():
            if a.ext != ".fbx":
                continue
            try:
                sc = fbx.load(a.data)
            except fbx.FbxError as e:
                lines.append(f"{a.path}: {e}")
                continue
            names = [m.name for m in sc.meshes]
            pool = [p for p in pkg.prefabs() if set(pkg.prefab_renderers(p)) & set(names)]
            first = pool[0] if pool else None
            rends = pkg.prefab_renderers(first) if first else {}
            lines.append(f"\n{a.path}: {len(sc.meshes)} meshes, {len(sc.bones)} bones"
                         + (f"; materials as set up in {os.path.basename(first.path)}" if first else ""))
            for m in sc.meshes:
                mats = []
                guids = rends.get(m.name)
                if guids is not None:
                    assets = [pkg.assets.get(g) if g else None for g in guids]
                    pick = match_slots(m.materials, [pkg.material_name(x) if x else "" for x in assets])
                    for mn, j in zip(m.materials, pick):
                        ma = assets[j] if j is not None and j < len(assets) else None
                        if ma is None:
                            mats.append(f"{mn} -> ?")
                            continue
                        t = pkg.material_texture(ma)
                        mats.append(f"{mn} -> {os.path.basename(ma.path)}"
                                    + (f" ({os.path.basename(t.path)})" if t else " (colour only)"))
                else:
                    for mi, mn in enumerate(m.materials):
                        t, how = pkg.texture_for(a, mn, m.textures[mi])
                        mats.append(f"{mn} -> {t.path if t else 'no texture found'}")
                skinned = "skinned" if m.skin else "not skinned"
                lines.append(f"  {m.name}: {len(m.faces)} triangles, {skinned}; " + "; ".join(mats))
            if pool:
                lines.append("Colour variants (--variant): " + ", ".join(
                    os.path.splitext(os.path.basename(p.path))[0] for p in pool))
        return "\n".join(lines)
    if k == "fbx":
        with open(path, "rb") as f:
            sc = fbx.load(f.read())
        out = [f"{os.path.basename(path)}: {len(sc.meshes)} meshes"]
        for m in sc.meshes:
            out.append(f"  {m.name}: {len(m.faces)} triangles; materials " +
                       ", ".join(f"{n} ({t or 'no texture named'})" for n, t in zip(m.materials, m.textures)))
        return "\n".join(out + sc.notes)
    if k == "gltf":
        prims = gltf.read(path)
        return "\n".join([f"{os.path.basename(path)}: {len(prims)} meshes"] +
                         [f"  {p.mesh_name}: {len(p.faces)} triangles" for p in prims])
    o = _load_obj(path, ".*", None)
    return f"{os.path.basename(path)}: {len(o.faces)} triangles"
