"""What the materials of a .glb or .vrm look like: colour picture times colour, bump picture, holes, and how the pictures lie on the mesh.

A garment in the game has one colour picture and one bump picture on one set of coordinates. A .glb can say more: a colour without a
picture, pictures on another set of coordinates, moved, turned or repeated (KHR_texture_transform, what Blender's Mapping node becomes:
the knit of a hat is often one small picture repeated many times), WebP pictures, or the older specular materials. This turns all of it into the
two pictures and one set of coordinates.
"""
from __future__ import annotations

import base64
import io
import os
import re
from dataclasses import dataclass, field
from urllib.parse import unquote

import numpy as np
from PIL import Image

from . import gltf

SIDE = 2048  # of a picture that is put together here: all pieces share one of that size in the game (atlas.py)
SAME = 1e-5
KEEP = 60 / 255  # a see-through (BLEND) material is a hole below this, as in fitting.py


@dataclass
class Dress:
    colour: np.ndarray  # RGBA
    normal: np.ndarray | None = None  # RGB, green up
    normal_scale: float = 1.0
    holes: bool = False
    notes: list[str] = field(default_factory=list)


def _ext(d, name: str) -> dict:
    x = d.get("extensions") if isinstance(d, dict) else None
    x = x.get(name) if isinstance(x, dict) else None
    return x if isinstance(x, dict) else {}


def _numbers(v, like: tuple) -> tuple:
    """v when it is as many plain numbers as `like`, else like."""
    ok = isinstance(v, (list, tuple)) and len(v) == len(like) and all(isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e6 for x in v)
    return tuple(float(x) for x in v) if ok else like


def image_bytes(doc: dict, blob: bytes, img: dict, folder: str) -> bytes | None:
    """A picture of the file: inside it, or beside it."""
    if isinstance(img.get("bufferView"), int):
        bv = doc["bufferViews"][img["bufferView"]]
        o = bv.get("byteOffset", 0)
        return blob[o:o + bv["byteLength"]]
    uri = img.get("uri")
    if not isinstance(uri, str):
        return None
    if uri.startswith("data:"):
        return base64.b64decode(uri.partition(",")[2])
    uri = unquote(uri).replace("\\", "/")
    at, home = os.path.realpath(os.path.join(folder, uri)), os.path.realpath(folder)
    if re.match(r"^(?:[a-zA-Z][\w+.-]*:|/)", uri) or not at.startswith(home.rstrip(os.sep) + os.sep) or not os.path.isfile(at):
        return None  # a file only names pictures that lie with it
    with open(at, "rb") as f:
        return f.read()


class _Pictures:
    def __init__(self, doc: dict, blob: bytes, folder: str):
        self.doc, self.blob, self.folder, self.had = doc, blob, folder, {}

    def of(self, ref) -> np.ndarray | None:
        """The picture that a material names, as RGBA. None: it names none, or this can't read it."""
        try:
            t = self.doc["textures"][ref["index"]]
        except (KeyError, IndexError, TypeError):
            return None
        if not isinstance(t, dict):
            return None
        for src in (t.get("source"), _ext(t, "EXT_texture_webp").get("source"), _ext(t, "MSFT_texture_dds").get("source"), _ext(t, "EXT_texture_avif").get("source")):
            if not isinstance(src, int) or isinstance(src, bool):
                continue
            if src not in self.had:
                try:
                    im = Image.open(io.BytesIO(image_bytes(self.doc, self.blob, self.doc["images"][src], self.folder) or b""))
                    im.load()
                    if im.mode.startswith("I;16") or im.mode == "I":  # 16 bits a channel
                        im = Image.fromarray((np.asarray(im).astype(np.float64) / 257).clip(0, 255).astype(np.uint8))
                    self.had[src] = np.asarray(im.convert("RGBA"))
                except (OSError, ValueError, KeyError, IndexError, TypeError, SyntaxError, Image.DecompressionBombError):
                    self.had[src] = None
            if self.had[src] is not None:
                return self.had[src]
        return None


def _way(ref) -> tuple[int, np.ndarray]:
    """(the set of coordinates, the 2 x 3 matrix that puts them on the picture) of a picture in a material."""
    x = _ext(ref, "KHR_texture_transform")
    at = x.get("texCoord", ref.get("texCoord", 0))
    (ox, oy), (sx, sy) = _numbers(x.get("offset"), (0.0, 0.0)), _numbers(x.get("scale"), (1.0, 1.0))
    r = _numbers([x.get("rotation")], (0.0,))[0]
    c, s = np.cos(r), np.sin(r)  # against the clock, on coordinates that run downward
    return at if isinstance(at, int) and not isinstance(at, bool) and 0 <= at < 16 else 0, np.array([[c * sx, s * sy, ox], [-s * sx, c * sy, oy]], np.float64)


def _put(uv: np.ndarray, m: np.ndarray) -> np.ndarray:
    return np.asarray(uv, np.float64) @ m[:, :2].T + m[:, 2]


def _linear(v: np.ndarray) -> np.ndarray:
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _screen(v: np.ndarray) -> np.ndarray:
    v = np.clip(v, 0, 1)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)


def _tinted(img: np.ndarray | None, colour: tuple) -> np.ndarray:
    """A picture times a material's colour, which counts in light, not in screen values. No picture: the colour."""
    if img is None:
        out = np.empty((4, 4, 4), np.uint8)
        out[...] = np.rint(np.append(_screen(np.array(colour[:3])), np.clip(colour[3], 0, 1)) * 255)
        return out
    if all(abs(c - 1) < 1 / 512 for c in colour):
        return img
    v, out = np.arange(256) / 255, img.copy()
    for k in range(3):
        out[..., k] = np.rint(_screen(_linear(v) * colour[k]) * 255).astype(np.uint8)[img[..., k]]
    out[..., 3] = np.rint(np.clip(v * colour[3], 0, 1) * 255).astype(np.uint8)[img[..., 3]]
    return out


def _spread(img: np.ndarray, m: np.ndarray, low: np.ndarray, high: np.ndarray, w: int, h: int) -> np.ndarray:
    """The picture as it lies over the coordinates low..high, repeats and all, as w x h pixels."""
    H, W = img.shape[:2]
    # pixels of the picture for each pixel made: take it that much smaller first, or fine patterns flicker
    step = np.abs(m[:, :2]) @ ((high - low) / [w, h]) * [W, H]
    small = max(1, int(min(step.min(), min(W, H) / 4)))
    if small > 1:
        img = np.asarray(Image.fromarray(img).resize((max(W // small, 1), max(H // small, 1)), Image.BOX))
        H, W = img.shape[:2]
    out, img = np.empty((h, w, img.shape[2]), np.uint8), img.astype(np.float32)
    xs = low[0] + (np.arange(w) + 0.5) / w * (high[0] - low[0])
    for y0 in range(0, h, 256):
        ys = low[1] + (np.arange(y0, min(y0 + 256, h)) + 0.5) / h * (high[1] - low[1])
        u = (m[0, 0] * xs[None] + m[0, 1] * ys[:, None] + m[0, 2]) * W - 0.5
        v = (m[1, 0] * xs[None] + m[1, 1] * ys[:, None] + m[1, 2]) * H - 0.5
        iu, iv = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
        fu, fv = (u - iu)[..., None].astype(np.float32), (v - iv)[..., None].astype(np.float32)
        a, b = iu % W, (iu + 1) % W
        c, d = iv % H, (iv + 1) % H
        out[y0:y0 + len(ys)] = np.rint((img[c, a] * (1 - fu) + img[c, b] * fu) * (1 - fv) + (img[d, a] * (1 - fu) + img[d, b] * fu) * fv)
    return out


def _see_through(m: dict, img: np.ndarray, tint: float) -> tuple[np.ndarray, bool]:
    """(the picture, whether it has holes): a garment's pixel is there or not."""
    mode = m.get("alphaMode", "OPAQUE")
    if mode not in ("MASK", "BLEND"):
        return img, False
    cut = _numbers([m.get("alphaCutoff")], (0.5,))[0] if mode == "MASK" else KEEP * min(tint, 1.0)  # glass that is thin all over is still there
    there = img[..., 3] >= max(cut * 255, 1)
    if there.all() or not there.any():
        return img, False
    if tint < 0.99 or mode == "MASK" and abs(cut - 0.5) > 0.02:  # what fitting.py goes by is a picture's plain alpha
        img = img.copy()
        img[..., 3] = np.where(there, 255, 0)
    return img, True


def of(path: str, prims: list) -> dict[int | None, Dress]:
    """Material -> how it looks, for these meshes of a file (gltf.read). Their first set of coordinates becomes the one that the pictures lie on."""
    with open(path, "rb") as f:
        doc, blob = gltf.document(f.read())
    pics, out = _Pictures(doc, blob, os.path.dirname(os.path.abspath(path))), {}
    mats = doc.get("materials", [])
    for i in dict.fromkeys(p.material for p in prims):
        mine = [p for p in prims if p.material == i]
        m = mats[i] if i is not None and i < len(mats) and isinstance(mats[i], dict) else None
        if m is None:
            continue
        for p in mine:
            if 0 not in p.uvs:
                p.uvs[0] = np.zeros((len(p.positions), 2), np.float32)
        out[i] = _one(m, pics, mine)
    return out


def _one(m: dict, pics: _Pictures, prims: list) -> Dress:
    pbr, old = m.get("pbrMetallicRoughness") if isinstance(m.get("pbrMetallicRoughness"), dict) else {}, _ext(m, "KHR_materials_pbrSpecularGlossiness")
    ref, tint, notes = pbr.get("baseColorTexture"), _numbers(pbr.get("baseColorFactor"), (1.0,) * 4), []
    if not isinstance(ref, dict) and old:
        ref, tint = old.get("diffuseTexture"), _numbers(old.get("diffuseFactor"), tint)
    ref = ref if isinstance(ref, dict) else {}
    bump_ref = m["normalTexture"] if isinstance(m.get("normalTexture"), dict) else {}
    img, bump = pics.of(ref), pics.of(bump_ref)
    name = str(m.get("name") or "a material")[:60]
    if ref and img is None:
        notes.append(f"the picture of {name} can't be read, so it shows as a plain colour: save the .glb with PNG or JPEG pictures")
    colour, holes = _see_through(m, _tinted(img, tint), tint[3])
    scale = float(np.clip(_numbers([bump_ref.get("scale")], (1.0,))[0], 0, 2))
    (cs, cm), (bs, bm) = _way(ref), _way(bump_ref)
    has = lambda k: all(k in p.uvs for p in prims)  # noqa: E731

    if img is not None and not has(cs):
        cs = 0
    if bump is not None and not has(bs):
        bump = None
    if bump is not None and img is not None and cs != bs:
        if all(np.abs(p.uvs[cs] - p.uvs[bs]).max(initial=0) < SAME for p in prims):
            bs = cs
        else:
            bump = None
            notes.append(f"the bump picture of {name} lies on other coordinates than its colours, so it is left out")
    if bump is not None:
        bump = bump[..., :3]
        if img is None:  # only a colour: the bumps say how it lies
            colour = np.broadcast_to(colour[:1, :1], (*bump.shape[:2], 4)).copy()
            cs, cm = bs, bm
    turned = bump is not None and (np.abs(cm[[0, 1], [1, 0]]).max() > SAME or cm[0, 0] < 0 or cm[1, 1] < 0)
    if bump is not None and (turned or np.abs(cm - bm).max() > SAME):
        # the two are repeated or turned differently: lay both over the part of the mesh's coordinates that is in use. Bumps keep their
        # directions there: Blender goes by the mesh's coordinates for them too, however the picture is turned
        used = np.concatenate([p.uvs[cs][np.unique(p.faces)] for p in prims]).astype(np.float64)
        low, high = used.min(0), used.max(0)
        edge = np.maximum((high - low) * 0.004, 1e-4)
        low, high = low - edge, high + edge
        need = np.maximum(np.linalg.norm(cm[:, :2] * np.array([colour.shape[1], colour.shape[0]])[:, None], axis=0), np.linalg.norm(bm[:, :2] * np.array([bump.shape[1], bump.shape[0]])[:, None], axis=0)) * (high - low)
        w, h = (int(x) for x in np.clip(np.ceil(need), 16, SIDE))
        flat = colour.shape[0] <= 8 and colour.shape[1] <= 8
        colour = np.broadcast_to(colour[:1, :1], (h, w, 4)).copy() if flat else _spread(colour, cm, low, high, w, h)
        bump = _spread(bump, bm, low, high, w, h)
        cm = np.array([[1 / (high[0] - low[0]), 0, -low[0] / (high[0] - low[0])], [0, 1 / (high[1] - low[1]), -low[1] / (high[1] - low[1])]])
    if cs in prims[0].uvs and (cs != 0 or np.abs(cm - [[1, 0, 0], [0, 1, 0]]).max() > SAME):
        for p in prims:
            p.uvs[0] = _put(p.uvs[cs], cm).astype(np.float32)
    return Dress(colour, bump, scale, holes, notes)
