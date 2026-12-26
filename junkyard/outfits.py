"""An outfit file opened once and kept: its models, colours, pieces, and each piece ready to fit.

A Booth package often holds one FBX per avatar it was made for, and one prefab per colour; both are choices here.
"""
from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import os
import re
import threading
import zipfile
from collections import OrderedDict

import numpy as np
from PIL import Image

from . import casp, closet, dbpf, fbx, gltf, labels, locker, part, red, sevenzip, skeleton, slots, source, unitypkg

OUTFIT_EXT = (".unitypackage", ".fbx", ".glb", ".vrm", ".obj", ".package", ".archive")
PACKED = (".zip", ".7z", ".rar")  # what downloads come in
SET_EXT = (".package", ".archive")  # files of which several can make one mod: Sims 4's and Cyberpunk 2077's
SET = 60  # that many of them that come together make one mod
BESIDE_EXT = (".png", ".jpg", ".jpeg", ".tga", ".psd", ".bmp", ".tif", ".tiff", ".mtl", ".bin")
MAX_UNZIPPED = 6 << 30


class OutfitError(ValueError):
    pass


def _stem(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


class OpenOutfit:
    def __init__(self, path: str):
        if not os.path.isfile(path) and not (os.path.isdir(path) and set_files(path)):
            raise OutfitError(f"{os.path.basename(path)} is no longer at {os.path.dirname(path)}. Import it again.")
        self.path, self.kind = path, source.kind(path)
        self.lock = threading.RLock()
        self.pkg = self.closet = None  # closet: the wardrobe of a Sims 4 or Cyberpunk 2077 mod, whose pieces each have their own colours
        self.scenes: dict = {}
        self._loaded: OrderedDict = OrderedDict()
        self._images: OrderedDict = OrderedDict()
        if self.kind == "unity":
            self.pkg = unitypkg.Package(path)
            if not [a for a in self.pkg.meshes() if a.ext == ".fbx"]:
                raise OutfitError("this package has no FBX model in it. It may hold only textures or a shader: "
                                  "import the package that has the clothes.")
        elif self.kind == "sims":
            try:
                self.closet = closet.Closet(path)
            except dbpf.PackageError as e:
                raise OutfitError(f"it isn't a Sims 4 package that can be read ({e}).") from e
            if not self.closet.items:
                raise OutfitError(self.closet.why_empty())
        elif self.kind == "cyber":
            try:
                self.closet = locker.Locker(path)
            except red.RedError as e:
                raise OutfitError(f"{e}." if str(e)[-1:] != "." else str(e)) from e
            if not self.closet.items:
                raise OutfitError(self.closet.why_empty())

    # --- choices -----------------------------------------------------------------------------------------------------

    def models(self) -> list[dict]:
        """The model files: one per avatar in many packages. Sims' and V's clothes: for women or for men, where a file has both."""
        if self.closet is not None:
            sexes = {i.sexes for i in self.closet.items}
            if len(sexes - {"fm"}) == 2:
                return [{"id": "f", "name": "Women"}, {"id": "m", "name": "Men"}]
            return [{"id": "", "name": _stem(self.path)}]
        if self.pkg is None:
            return [{"id": "", "name": _stem(self.path)}]
        return [{"id": a.path, "name": _stem(a.path)} for a in self.pkg.meshes() if a.ext == ".fbx"]

    def _scene(self, model: str):
        """The FBX's contents. model: the asset path ('' for the first)."""
        with self.lock:
            if self.pkg is None:
                if "" not in self.scenes:
                    with open(self.path, "rb") as f:
                        self.scenes[""] = fbx.load(f.read())
                return None, self.scenes[""]
            assets = [a for a in self.pkg.meshes() if a.ext == ".fbx"]
            a = next((x for x in assets if x.path == model), assets[0])
            if a.guid not in self.scenes:
                self.scenes[a.guid] = fbx.load(a.data)
            return a, self.scenes[a.guid]

    def variants(self, model: str = "") -> list[dict]:
        """The colour prefabs that dress this model's meshes."""
        if self.pkg is None:
            return []
        _, sc = self._scene(model)
        names = {m.name for m in sc.meshes}
        rows = [(p, len(set(self.pkg.prefab_renderers(p)) & names)) for p in self.pkg.prefabs()]
        rows = [(p, n) for p, n in rows if n]
        most = max((n for _, n in rows), default=0)
        full = [p for p, n in rows if n == most]  # a prefab with fewer pieces is a part, not a colour
        stems = [_stem(p.path) for p in full]
        lead = os.path.commonprefix(stems) if len(stems) > 1 else ""
        lead = lead[:max((lead.rfind(c) for c in "_- ."), default=-1) + 1]
        return [{"id": p.path, "name": re.sub(r"[_]+", " ", s[len(lead):]).strip(" -.") or s} for p, s in zip(full, stems)]

    def pieces(self, model: str = "", variant: str | None = None) -> list[dict]:
        """Every mesh with the slot it goes to."""
        out = []
        if self.kind == "sims":
            lm = skeleton.sims_landmarks()
            for it in self.closet.items:
                if model and model not in it.sexes:
                    continue
                f = self.closet.facts(it.id)
                word = casp.BODY_TYPES.get(it.body_type, "Piece")
                p = slots.place_sims(it.name, it.body_type, word, np.concatenate(f["positions"]) if f["positions"] else np.zeros((0, 3)), lm)
                out.append({"mesh": it.id, "name": it.name, "slot": p.slot, "how": p.how, "triangles": f["triangles"], "types": p.types[:4], "body": False,
                            "variants": [{"id": s.id, "name": s.name, "colour": s.colour} for s in it.swatches]})
            return out
        if self.kind == "cyber":
            for it in self.closet.items:
                if not model or model in it.sexes:
                    out.append({"mesh": it.id, "name": it.title or it.name, "slot": it.placed.slot, "how": it.placed.how, "triangles": it.triangles, "types": it.placed.types[:4], "body": False, "icon": bool(it.icon),
                                "variants": [{"id": s.id, "name": s.name, "colour": s.colour, **({"icon": True} if s.icon else {})} for s in it.swatches]})
            return out
        if self.kind in ("unity", "fbx"):
            _, sc = self._scene(model)
            lm = skeleton.landmarks([skeleton.Bone(b.name, b.head, b.parent) for b in sc.bones]) if sc.bones else None
            rends = {}
            if self.pkg is not None:
                pre = self.pkg.variant(variant, [m.name for m in sc.meshes])
                rends = self.pkg.prefab_renderers(pre) if pre is not None else {}
            for m in sc.meshes:
                extra = list(m.materials)
                for g in rends.get(m.name, []):
                    a = self.pkg.assets.get(g) if g else None
                    if a is not None:
                        extra.append(self.pkg.material_name(a))
                p = slots.place(m.name, m.positions, lm, extra)
                out.append({"mesh": m.name, "slot": p.slot, "how": p.how, "triangles": len(m.faces), "types": p.types[:4]})
        elif self.kind == "gltf":
            bones = gltf.read_skeleton(self.path)
            lm = skeleton.landmarks(bones) if bones else None
            by: OrderedDict = OrderedDict()
            for p in gltf.read(self.path):
                by.setdefault(p.mesh_name, []).append(p)
            for name, prims in by.items():
                p = slots.place(name, np.concatenate([x.positions for x in prims]), lm, [])
                said = prims[0].extras.get("slot")  # as its maker chose it in ViceTools
                out.append({"mesh": name, "slot": said if said in slots.ALL else p.slot, "how": p.how, "triangles": sum(len(x.faces) for x in prims), "types": p.types[:4]})
        else:
            o = source.load(self.path, ".*")
            p = slots.place(o.name, o.positions, o.landmarks(), [])
            out.append({"mesh": "", "slot": p.slot, "how": p.how, "triangles": len(o.faces), "types": p.types[:4]})
        for r in out:
            r["body"] = bool(re.search(r"^(body|face|head|kao|karada)(_base|_all|\d*)?$", r["mesh"], re.I)) or "(body, not part of the piece)" in r["mesh"]  # an avatar's own mesh, or the lead ViceTools saved with a piece
            r["name"] = tidy(r["mesh"]) or _stem(self.path)
        return out

    # --- a piece -----------------------------------------------------------------------------------------------------

    def load(self, mesh: str, model: str = "", variant: str | None = None) -> source.Outfit:
        key = (mesh, model, variant)
        with self.lock:
            if key in self._loaded:
                self._loaded.move_to_end(key)
                return self._loaded[key]
            rx = f"^{re.escape(mesh)}$" if mesh else None
            if self.kind == "unity":
                asset, sc = self._scene(model)
                o = source.load(self.path, f"{asset.path}:{rx or '.*'}", variant=variant, keep_hardware=True,
                                opened=(self.pkg, {asset.guid: sc}))
            elif self.closet is not None:
                o = self.closet.load(mesh, variant)
            elif self.kind == "fbx":
                o = source.load(self.path, rx or ".*", keep_hardware=True)
            else:
                o = source.load(self.path, rx or ".*", keep_hardware=True)
            self._loaded[key] = o
            while len(self._loaded) > (10 if self.closet is not None else 24):  # each swatch is a picture of its own
                self._loaded.popitem(last=False)
            return o

    def mates(self, mesh: str, model: str = "") -> list[source.Outfit]:
        """The file's other skinned meshes, bare (no pictures): together they tell the body that the outfit was cut for. The avatar's own
        body, where the file holds it, is the best of them."""
        if self.kind not in ("unity", "fbx"):
            return []
        key = ("mates", model)
        with self.lock:
            if key not in self._images:
                _, sc = self._scene(model)
                bones = [skeleton.Bone(b.name, b.head, b.parent) for b in sc.bones]
                none = np.zeros((0, 2), np.float32)
                self._images[key] = [source.Outfit(m.name, m.positions, m.faces, none, np.zeros(len(m.faces), np.int64), [], [], bones=bones, skin=m.skin)
                                     for m in sc.meshes if m.skin and len(m.faces)]
            return [o for o in self._images[key] if o.name != mesh]

    def details(self, mesh: str, model: str = "", variant: str | None = None) -> dict:
        """What can be changed on a piece: its shape sliders and its materials."""
        if self.kind == "sims":  # from the lists alone: a set can hold dozens of pieces
            f = self.closet.facts(mesh, variant)
            if self.closet.item(mesh).problem:
                raise OutfitError(self.closet.item(mesh).problem)
            if not f["picture"]:
                raise OutfitError("The picture of this colour isn't in the package.")
            return {"shapes": [], "materials": [{"name": n, "picture": "", "side": f["side"], "colour": f["colour"], "plain": False, "clear": n.startswith("Glass")} for n in f["names"]]}
        if self.kind == "cyber":
            f = self.closet.facts(mesh, variant)
            return {"shapes": [], "materials": [{"picture": "", "side": 0, **m} for m in f["materials"]], "says": f["notes"]}
        o = self.load(mesh, model, variant)
        mats = []
        for i, n in enumerate(o.materials):
            t = np.unique(o.face_tex[o.face_material == i])
            if len(t):
                img = o.textures[t[0]]
                mats.append({"name": n, "picture": o.texture_names[t[0]], "side": max(img.shape[:2]), "colour": mean_colour(img),
                             "plain": max(img.shape[:2]) <= 8, "clear": bool(t[0] < len(o.look) and o.look[t[0]] and o.look[t[0]].see_through)})
        return {"shapes": [{"name": k, "start": round(o.shape_start.get(k, 0.0), 3)} for k in o.shapes], "materials": mats}

    def edited(self, mesh: str, model: str, variant: str | None, shapes: dict, materials: dict, pictures: str) -> source.Outfit:
        """The piece with the player's shape sliders and material edits. pictures: the folder of replacement pictures."""
        o = self.load(mesh, model, variant)
        shapes = {k: float(shapes.get(k, o.shape_start.get(k, 0.0))) for k in o.shapes}
        shapes = {k: v for k, v in shapes.items() if v}
        materials = {k: v for k, v in materials.items() if k in o.materials and v}
        if not shapes and not materials:
            return o
        key = json.dumps(["edited", mesh, model, variant, shapes, materials], sort_keys=True)
        with self.lock:
            if key in self._loaded:
                self._loaded.move_to_end(key)
                return self._loaded[key]
        painted = {k: e["paints"] for k, e in materials.items() if e.get("paints") and o.paints.get(k)}
        if painted:
            o = self.closet.load(mesh, variant, painted)
        out = dataclasses.replace(o, textures=list(o.textures), texture_names=list(o.texture_names), look=list(o.look) or [None] * len(o.textures))
        if shapes:
            p = o.positions.astype(np.float32).copy()
            for k, v in shapes.items():
                at, move = o.shapes[k]
                p[at] += move * v
            out.positions = p
        if materials:
            keep, ft = np.ones(len(o.faces), bool), o.face_tex.copy()
            for i, name in enumerate(o.materials):
                e = materials.get(name)
                if not e:
                    continue
                mine = o.face_material == i
                if e.get("hide"):
                    keep &= ~mine
                    continue
                for t in np.unique(o.face_tex[mine]):  # its own copy: another material may show the same picture
                    img = o.textures[t]
                    if e.get("picture"):
                        img = read_picture(os.path.join(pictures, e["picture"]))
                    ft[mine & (o.face_tex == t)] = len(out.textures)
                    out.textures.append(dyed(img, e.get("dye"), e.get("amount", 1.0), e.get("light", 0.0)))
                    out.texture_names.append(f"{o.texture_names[t]}|{json.dumps(e, sort_keys=True)}")
                    out.look.append(out.look[t])
            if not keep.any():
                raise OutfitError("Every material of this piece is hidden. Show at least one, or switch the piece off.")
            out.faces, out.face_tex, out.face_material = o.faces[keep], ft[keep], o.face_material[keep]
        with self.lock:
            self._loaded[key] = out
        return out

    def layers(self, mesh: str, variant: str | None = None, materials: dict | None = None) -> dict[str, dict]:
        """The paint layers of a piece's pictures, where its maker painted it in layers (Cyberpunk 2077), by the pictures' names as edited() gives
        them: {name: {"layers": [...], "dye", "amount", "light"}}. A picture that the player replaced has none."""
        if self.kind != "cyber":
            return {}
        materials = {k: v for k, v in (materials or {}).items() if v}
        painted = {k: e["paints"] for k, e in materials.items() if e.get("paints")}
        got, out = self.closet.layers(mesh, variant, painted), {}
        for name, rows in got.items():
            out[name] = {"layers": rows, "dye": "", "amount": 1.0, "light": 0.0}
            for e in materials.values():
                if not e.get("picture") and not e.get("hide"):
                    out[f"{name}|{json.dumps(e, sort_keys=True)}"] = {"layers": rows, "dye": e.get("dye") or "", "amount": e.get("amount", 1.0), "light": e.get("light", 0.0)}
        return out

    def material_picture(self, mesh: str, material: str, model: str = "", variant: str | None = None, paints: dict | None = None) -> np.ndarray:
        o = self.load(mesh, model, variant)
        if paints and o.paints.get(material):
            o = self.edited(mesh, model, variant, {}, {material: {"paints": paints}}, "")
        if material not in o.materials:
            raise OutfitError("that material isn't in this piece")
        t = o.face_tex[o.face_material == o.materials.index(material)]
        return o.textures[int(t[0])]

    def model_glb(self, meshes: list[str], model: str = "", variant=None) -> bytes:
        """The pieces as the outfit's maker built them (.glb): meshes, pictures, skeleton, weights and shape sliders, for
        Blender. A .glb saved there can be imported here again. variant: the colour, or a function that gives a mesh's."""
        w = gltf.Writer()
        rows = [(m, self.load(m, model, variant(m) if callable(variant) else variant)) for m in meshes]
        bones: dict[str, skeleton.Bone] = {}
        for _, o in rows:
            for b in o.bones:
                bones.setdefault(b.name, b)
        names = list(bones)
        first = 0
        if names:
            first = len(w.doc["nodes"])
            for n in names:
                b = bones[n]
                up = bones[b.parent].head if b.parent in bones else np.zeros(3)
                w.doc["nodes"].append({"name": n, "translation": [float(v) for v in np.asarray(b.head) - up]})
            for i, n in enumerate(names):
                if bones[n].parent in bones:
                    w.doc["nodes"][first + names.index(bones[n].parent)].setdefault("children", []).append(first + i)
                else:
                    w.doc["scenes"][0]["nodes"].append(first + i)
            inv = np.repeat(np.eye(4, dtype=np.float32)[None], len(names), 0)
            inv[:, 3, :3] = -np.array([bones[n].head for n in names], np.float32)
            w.doc["skins"] = [{"name": "Armature", "joints": list(range(first, first + len(names))),
                               "inverseBindMatrices": w._acc(inv.reshape(-1, 16), "MAT4", 5126, None)}]
        for mesh, o in rows:
            n = len(o.positions)
            weights = None
            if names and o.skin:
                cols = np.zeros((n, len(names)), np.float32)
                for b, v in o.skin.items():
                    if b in bones:
                        cols[:, names.index(b)] = v
                top = np.argsort(-cols, axis=1)[:, :4]
                wt = np.take_along_axis(cols, top, 1)
                wt[wt.sum(1) <= 0, 0] = 1
                weights = (top.astype(np.uint16), (wt / wt.sum(1, keepdims=True)).astype(np.float32))
            prims, nrm = [], part.vertex_normals(o.positions, o.faces.astype(np.int64)).astype(np.float32)
            for i, mat in enumerate(o.materials or [mesh]):
                f = o.faces[o.face_material == i] if o.face_material is not None else o.faces
                if not len(f):
                    continue
                t = int(o.face_tex[o.face_material == i][0]) if o.face_material is not None else 0
                used, back = np.unique(f, return_inverse=True)
                at = {"POSITION": w._acc(o.positions[used].astype(np.float32), "VEC3", 5126, 34962, True), "NORMAL": w._acc(nrm[used], "VEC3", 5126, 34962),
                      "TEXCOORD_0": w._acc(o.uvs[used].astype(np.float32), "VEC2", 5126, 34962)}
                if weights:
                    at["JOINTS_0"], at["WEIGHTS_0"] = w._acc(weights[0][used], "VEC4", 5123, 34962), w._acc(weights[1][used], "VEC4", 5126, 34962)
                look = o.look[t] if t < len(o.look) else None
                w.doc["materials"].append({"name": mat, "doubleSided": bool(look is None or look.double_sided), "alphaMode": "BLEND" if look and look.see_through else "OPAQUE",
                                           "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.9, "baseColorTexture": {"index": w._image(png_bytes(o.textures[t]))}},
                                           **({"normalTexture": {"index": w._image(png_bytes(look.normal)), "scale": round(float(look.normal_scale), 3)}} if look and look.normal is not None else {})})
                prim = {"attributes": at, "indices": w._acc(back.reshape(-1, 1).astype(np.uint32), "SCALAR", 5125, 34963), "material": len(w.doc["materials"]) - 1}
                if o.shapes:
                    prim["targets"] = []
                    for k, (vs, move) in o.shapes.items():
                        full = np.zeros((n, 3), np.float32)
                        full[vs] = move
                        prim["targets"].append({"POSITION": w._acc(full[used], "VEC3", 5126, 34962, True)})
                prims.append(prim)
            me = {"name": mesh or _stem(self.path), "primitives": prims}
            if o.shapes:
                me["weights"], me["extras"] = [float(o.shape_start.get(k, 0)) for k in o.shapes], {"targetNames": list(o.shapes)}
            w.doc["meshes"].append(me)
            node = {"name": me["name"], "mesh": len(w.doc["meshes"]) - 1}
            if weights:
                node["skin"] = 0
            w.doc["nodes"].append(node)
            w.doc["scenes"][0]["nodes"].append(len(w.doc["nodes"]) - 1)
        return w.bytes()

    def icon(self, mesh: str, variant: str | None = None) -> bytes | None:
        """The mod's own picture of a piece (.webp), where it has one: of one of its colours, or of the piece."""
        key = ("icon", mesh, variant)
        with self.lock:
            if self.kind != "cyber":
                return None
            if key not in self._images:
                a = self.closet.icon(mesh, variant)
                b = io.BytesIO()
                if a is not None:
                    Image.fromarray(a).save(b, "WEBP", quality=88)
                self._images[key] = b.getvalue()
            return self._images[key] or None

    def picture(self, name: str, rgba: np.ndarray, side: int = 1024) -> bytes:
        """A texture for the 3D view, small and quick to send."""
        key = (name, rgba.shape, id(rgba) if name.startswith("(none") else 0)
        with self.lock:
            if key in self._images:
                self._images.move_to_end(key)
                return self._images[key]
        img = Image.fromarray(rgba)
        if max(img.size) > side:
            img = img.resize((max(1, img.width * side // max(img.size)), max(1, img.height * side // max(img.size))), Image.LANCZOS)
        buf = io.BytesIO()
        if rgba.shape[2] == 3 or np.asarray(img)[..., 3].min() >= 250:
            img.convert("RGB").save(buf, "JPEG", quality=88)
        else:
            img.save(buf, "PNG", compress_level=1)
        with self.lock:
            self._images[key] = buf.getvalue()
            while len(self._images) > 96:
                self._images.popitem(last=False)
        return buf.getvalue()


def tidy(name: str) -> str:
    """A mesh's name for people: '1-a.Bikini.Tops' -> 'Bikini Tops'."""
    s = re.sub(r"^\d+(-[a-z])?[._ -]+", "", name)
    s = re.sub(r"[._]+", " ", s)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    return s.strip(" -") or name


def png_bytes(rgba: np.ndarray) -> bytes:
    b = io.BytesIO()
    Image.fromarray(rgba).save(b, "PNG", compress_level=3)
    return b.getvalue()


def mean_colour(img: np.ndarray) -> str:
    px = img[::max(1, img.shape[0] // 64), ::max(1, img.shape[1] // 64)].reshape(-1, 4).astype(float)
    w = px[:, 3:] / 255
    c = (px[:, :3] * w).sum(0) / max(w.sum(), 1e-6)
    return "#" + "".join(f"{int(round(v)):02x}" for v in c)


def dyed(img: np.ndarray, dye: str | None, amount: float = 1.0, light: float = 0.0) -> np.ndarray:
    """A picture in another colour: its light and dark stay (folds, print, seams), its hue becomes the dye's.
    light: -1 to 1, darker or lighter."""
    out = img
    if dye:
        rgb = img[..., :3].astype(np.uint16)
        lum = ((rgb[..., 0] * 77 + rgb[..., 1] * 150 + rgb[..., 2] * 29) >> 8).astype(np.uint8)
        few = lum[::max(1, lum.shape[0] // 256), ::max(1, lum.shape[1] // 256)]
        seen = few[img[::max(1, lum.shape[0] // 256), ::max(1, lum.shape[1] // 256), 3] > 40]
        # the cloth's bright parts take the dye as it is; a black cloth is lifted, or no colour would show on it
        top = max(float(np.percentile(seen, 85)) if len(seen) else 255.0, 70.0)
        ramp = np.clip(np.arange(256) / top, 0, 1.25)
        want = [int(dye[i:i + 2], 16) for i in (1, 3, 5)]
        out = img.copy()
        a = int(round(min(max(amount, 0), 1) * 256))
        for c in range(3):
            lut = np.clip(ramp * want[c], 0, 255).astype(np.uint16)
            out[..., c] = (rgb[..., c] * (256 - a) + lut[lum] * a) >> 8
    if light:
        x = np.arange(256) / 255
        lut = (np.clip(x ** (2.0 ** (-1.6 * light)), 0, 1) * 255).round().astype(np.uint8)
        out = out.copy() if out is img else out
        out[..., :3] = lut[out[..., :3]]
    return out


def read_picture(path: str) -> np.ndarray:
    try:
        with Image.open(path) as im:
            return np.asarray(im.convert("RGBA"))
    except FileNotFoundError:
        raise OutfitError("A replaced picture is missing from JUNKYARD's data folder. Choose it again, or put the original back.") from None


def keep_picture(path: str, folder: str) -> str:
    """Store a player's picture for an edit; its name there."""
    try:
        with Image.open(path) as im:
            im.load()
            im = im.convert("RGBA")
            if max(im.size) > 4096:
                im.thumbnail((4096, 4096), Image.LANCZOS)
    except Exception as e:  # noqa: BLE001  (Pillow has many ways to say no)
        raise OutfitError(f"{os.path.basename(path)} isn't a picture that can be read. Use a PNG, JPG, TGA or BMP.") from e
    b = io.BytesIO()
    im.save(b, "PNG", compress_level=4)
    name = hashlib.sha256(b.getvalue()).hexdigest()[:16] + ".png"
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "wb") as f:
        f.write(b.getvalue())
    return name


def plain_name(name: str) -> str:
    """A download's name for people. Nexus Mods puts numbers after it: "Neon Bomber-21110-1-2-1755000000" -> "Neon Bomber"."""
    return re.sub(r"(?<=.)-\d{2,7}(-[0-9a-z]+)*-\d{9,11}(\s*\(\d+\))?$", "", name, flags=re.I).strip(" -_") or name


def set_files(folder: str) -> list[str]:
    """The files that make a folder one mod."""
    return sorted(os.path.join(r, f) for r, _, fs in os.walk(folder) for f in fs if f.lower().endswith(SET_EXT))


def size(path: str) -> int:
    return sum(os.path.getsize(f) for f in set_files(path)) if os.path.isdir(path) else os.path.getsize(path)


def fingerprint(path: str) -> str:
    h = hashlib.sha256()
    if os.path.isdir(path):  # a set: whatever its files are called
        for one in sorted(fingerprint(f) for f in set_files(path)):
            h.update(one.encode())
        return h.hexdigest()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def unpack(path: str, folder: str) -> list[str]:
    """The outfits in a .zip, .7z or .rar, unpacked into `folder` with the pictures beside them."""
    found, total = [], 0

    def place(name: str, size: int) -> str | None:
        """Where a file goes: inside `folder`, whatever its name says. None: not needed."""
        nonlocal total
        ext = os.path.splitext(name)[1].lower()
        if ext not in OUTFIT_EXT + BESIDE_EXT + labels.TEXTS or "__MACOSX" in name:
            return None
        parts = [re.sub(r'[<>:"|?*\x00-\x1f]', "_", p).rstrip(". ") for p in name.replace("\\", "/").split("/")]
        parts = [p for p in parts if p and set(p) != {"."}]
        if not parts:
            return None
        total += size
        if total > MAX_UNZIPPED:
            raise OutfitError("this download unpacks to more than 6 GB: unpack it yourself and import the outfit's file")
        to = os.path.join(folder, *parts)
        if ext in OUTFIT_EXT:
            found.append(to)
        return to

    if not path.lower().endswith(".zip"):
        try:
            sevenzip.unpack(path, place)
        except sevenzip.ArchiveError as e:
            raise OutfitError(f"{os.path.basename(path)}: {e}.") from e
    else:
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                name = i.filename
                if not i.flag_bits & 0x800:  # Japanese zips name files in Shift-JIS
                    try:
                        name = name.encode("cp437").decode("cp932")
                    except UnicodeError:
                        pass
                to = None if i.is_dir() else place(name, i.file_size)
                if to:
                    os.makedirs(os.path.dirname(to), exist_ok=True)
                    with z.open(i) as src, open(to, "wb") as dst:
                        while chunk := src.read(1 << 20):
                            dst.write(chunk)
    packs = [f for f in found if f.lower().endswith(".unitypackage")]
    return packs or found


def beside(path: str) -> list[str]:
    """An outfit's file and the pictures it needs, as `source` finds them: in its folder or a few below it."""
    if os.path.isdir(path):
        return set_files(path)
    if path.lower().endswith(".package"):
        return closet.Closet(path).files()
    if path.lower().endswith((".unitypackage", ".glb", ".vrm", ".archive")):
        return [path]
    top, out = os.path.dirname(path), [path]
    for r, ds, fs in os.walk(top):
        if r.count(os.sep) - top.count(os.sep) >= 3:
            ds[:] = []
        out += [os.path.join(r, f) for f in sorted(fs) if f.lower().endswith(BESIDE_EXT)]
    return out


def main_files(paths: list[str]) -> list[str]:
    """The outfits among files dropped together (an FBX and its pictures, say)."""
    out = [p for p in paths if p.lower().endswith(OUTFIT_EXT)]
    return [p for p in out if p.lower().endswith(".unitypackage")] or out
