"""How the materials of a .glb become the two pictures of a garment. tests/data/glb/ was made with Blender by make_hats.py."""
import base64
import io
import json
import os
import struct

import numpy as np
import pytest
from PIL import Image

from junkyard import atlas, dress, fitting, gltf, source

HERE = os.path.dirname(os.path.abspath(__file__))
HATS = os.path.join(HERE, "data", "glb")
SQUARE = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)


def look_at(img, uv):
    """A picture at these coordinates, between its pixels, repeated."""
    h, w = img.shape[:2]
    x, y = uv[:, 0] * w - .5, uv[:, 1] * h - .5
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    f, g, im = (x - i)[:, None], (y - j)[:, None], img.astype(float)
    return (im[j % h, i % w] * (1 - f) + im[j % h, (i + 1) % w] * f) * (1 - g) + (im[(j + 1) % h, i % w] * (1 - f) + im[(j + 1) % h, (i + 1) % w] * f) * g


def mapped(uv, move, turn, size):
    """Blender's Mapping node. Its coordinates run upward."""
    v = np.stack([uv[:, 0], 1 - uv[:, 1]], 1) * size
    c, s = np.cos(turn), np.sin(turn)
    v = np.stack([c * v[:, 0] - s * v[:, 1], s * v[:, 0] + c * v[:, 1]], 1) + move
    return np.stack([v[:, 0], 1 - v[:, 1]], 1)


def hats():
    y, x = np.mgrid[0:64, 0:64]
    up = 63 - y
    colour = np.stack([(x + .5) / 64, (up + .5) / 64, np.where((x // 8 + up // 8) % 2, .25, .75)], -1) * 255
    y, x = np.mgrid[0:32, 0:32]
    up = 31 - y
    return colour, np.stack([.5 + .4 * np.sin(2 * np.pi * (x + .5) / 32), .5 + .3 * np.sin(2 * np.pi * (up + .5) / 32), np.full((32, 32), .9)], -1) * 255


@pytest.mark.parametrize("name, colour_way, bump_way", [
    ("Knit", ((.1, .2), .5, (1, 1)), ((.3, -.1), np.radians(30), (6, 4))), ("Tiled", ((0, 0), 0, (3, 3)), ((0, 0), 0, (3, 3))), ("Plain knit", None, ((0, 0), 0, (5, 5)))])
def test_a_knit_hat_from_blender(name, colour_way, bump_way):
    """A small picture of knit, repeated by a Mapping node, over colours that lie another way."""
    at = os.path.join(HATS, "hat.glb")
    o, raw = source.load(at, f"^{name}$"), next(p for p in gltf.read(at) if p.mesh_name == name)
    look, k = o.look[0], np.random.default_rng(1)
    face, w = k.integers(0, len(raw.faces), 3000), k.dirichlet((1, 1, 1), 3000)[..., None]
    old, new = (raw.uvs[0][raw.faces[face]] * w).sum(1), (o.uvs[o.faces[face]] * w).sum(1)
    colour, knit = hats()
    assert np.quantile(np.abs(look_at(look.normal, new) - look_at(knit, mapped(old, *bump_way))), .95) < 2 and look.normal_scale == pytest.approx(.7)
    if colour_way:
        assert np.quantile(np.abs(look_at(o.textures[0][..., :3], new) - look_at(colour, mapped(old, *colour_way)))[:, :2], .95) < 2
    else:
        assert o.textures[0][..., :3].reshape(-1, 3).max(0).tolist() == [39, 48, 124] and o.textures[0].shape[:2] == look.normal.shape[:2]


def test_colours_without_a_picture_and_webp():
    o = source.load(os.path.join(HATS, "hat.glb"), "^Plain red$")
    assert o.textures[0][0, 0].tolist() == [231, 63, 39, 255] and not o.look  # 0.8, 0.05, 0.02 of the light
    o = source.load(os.path.join(HATS, "hat_webp.glb"), "^Tiled$")  # Blender names no other picture for such a file
    assert o.textures[0].shape == (64, 64, 4) and o.look[0].normal.shape == (32, 32, 3) and not o.notes


def picture(rgba, kind="PNG"):
    b = io.BytesIO()
    Image.fromarray(np.asarray(rgba, np.uint8)).save(b, kind)
    return b.getvalue()


def write(at, material, images=(), textures=None, uv1=None, more=None):
    """A square with this material."""
    w = gltf.Writer()
    w.add_mesh("Square", np.c_[SQUARE, np.zeros(4)], [[0, 1, 2], [0, 2, 3]], [SQUARE] + ([uv1] if uv1 is not None else []))
    w.doc["materials"][0] = material
    w.doc["images"] = [i if isinstance(i, dict) else {"uri": "data:image/png;base64," + base64.b64encode(i).decode()} for i in images]
    w.doc["textures"] = textures if textures is not None else [{"source": i} for i in range(len(images))]
    w.doc.update(more or {})
    w.save(str(at))
    return str(at)


RED, HALF = np.full((8, 8, 4), (200, 100, 50, 255)), np.full((16, 16, 4), (90, 90, 90, 255))
HALF[:, 8:, 3] = 0


def test_what_a_material_can_say(tmp_path):
    base = lambda **k: {"name": "Cloth", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, **k}}  # noqa: E731
    load = lambda *a, **k: source.load(write(tmp_path / "a.glb", *a, **k))  # noqa: E731
    o = load(base(), [picture(RED)])
    assert (o.textures[0] == RED).all() and not o.look and (o.uvs == SQUARE).all()
    # times a colour, in light: half of it is no half on the screen
    o = load(base(baseColorFactor=[.5, 1, 0, 1]), [picture(RED)])
    assert o.textures[0][0, 0].tolist() == [146, 100, 0, 255]
    # the older kind of material, and none at all
    o = load({"extensions": {"KHR_materials_pbrSpecularGlossiness": {"diffuseTexture": {"index": 0}, "diffuseFactor": [1, 1, 1, 1]}}}, [picture(RED)])
    assert (o.textures[0] == RED).all()
    assert load({"name": "White"}).textures[0][0, 0].tolist() == [255] * 4
    # holes: only where the material says so
    o = load({**base(), "alphaMode": "MASK"}, [picture(HALF)])
    assert o.look[0].see_through and o.look[0].double_sided and o.textures[0][0, 12, 3] == 0
    assert not load(base(), [picture(HALF)]).look
    thin = np.full((8, 8, 4), (9, 9, 9, 255))
    assert not load({**base(baseColorFactor=[1, 1, 1, .1]), "alphaMode": "BLEND"}, [picture(thin)]).look  # glass that is thin all over stays
    # the second set of coordinates
    o = load({"pbrMetallicRoughness": {"baseColorTexture": {"index": 0, "texCoord": 1}}}, [picture(RED)], uv1=SQUARE * .5 + .25)
    assert np.allclose(o.uvs, SQUARE * .5 + .25)
    bump = np.full((4, 4, 3), (128, 128, 255))
    m = {**base(), "normalTexture": {"index": 1, "texCoord": 1}}
    assert load(m, [picture(RED), picture(bump)], uv1=SQUARE).look[0].normal.shape == (4, 4, 3)
    o = load(m, [picture(RED), picture(bump)], uv1=SQUARE[::-1])
    assert not o.look and "bump picture of Cloth" in o.notes[0]


def test_files_that_say_nonsense(tmp_path):
    at, ok = tmp_path / "a.glb", picture(RED)
    outside = tmp_path / "secret.png"
    outside.write_bytes(ok)
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "my red.png").write_bytes(ok)
    m = {"name": "Cloth", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}
    o = source.load(write(tmp_path / "in" / "a.glb", m, [{"uri": "my%20red.png"}]))
    assert (o.textures[0] == RED).all()
    for uri in ("../secret.png", "..\\secret.png", str(outside), outside.as_uri(), "//server/share/x.png", "\\\\server\\share\\x.png", "https://example.com/x.png", "data:image/png;base64,AAAA", "in\0x", 5, None):
        o = source.load(write(tmp_path / "in" / "a.glb", m, [{"uri": uri}]))
        assert o.textures[0].shape == (4, 4, 4) and "can't be read" in o.notes[0], uri
        assert gltf.material_images(str(tmp_path / "in" / "a.glb")) == ({0: b"\0\0\0"} if str(uri).startswith("data:") else {})
    way = lambda **k: {"pbrMetallicRoughness": {"baseColorTexture": {"index": 0, "extensions": {"KHR_texture_transform": k}}}}  # noqa: E731
    for x in ({"offset": "a"}, {"offset": [1]}, {"scale": [None, 2]}, {"rotation": [1]}, {"scale": [1e300, 1]}, {"rotation": float("nan")}, {"texCoord": 7}, {"texCoord": -1}, {"texCoord": True}):
        o = source.load(write(at, way(**x), [ok]))
        assert (o.uvs == SQUARE).all(), x
    for bad in ({"pbrMetallicRoughness": 5}, {"pbrMetallicRoughness": {"baseColorTexture": 1}}, {"pbrMetallicRoughness": {"baseColorTexture": {"index": 9}}}, {"pbrMetallicRoughness": {"baseColorTexture": {"index": "x"}}}, {"normalTexture": []}, {"normalTexture": {"index": 0, "scale": "x"}},
                {"extensions": 5}, {"extensions": {"KHR_materials_pbrSpecularGlossiness": 5}}, {"pbrMetallicRoughness": {"baseColorFactor": [1, 2]}}, {"alphaMode": 5, "alphaCutoff": "x"}, {"name": 5, "alphaMode": "MASK", "alphaCutoff": 99, "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}):
        assert len(source.load(write(at, bad, [ok])).textures) == 1, bad
    for textures in ([{}], [{"source": 3}], [{"source": "0"}], [5], []):
        assert source.load(write(at, m, [ok], textures)).textures[0].shape == (4, 4, 4)


def test_fine_bumps_on_a_plain_colour_reach_the_game():
    """The shared picture gives a piece room by its larger picture; a plain colour used to get 16 pixels."""
    y, x = np.mgrid[0:256, 0:256]
    knit = np.stack([128 + 100 * np.sin(x), 128 + 0 * x, 200 + 0 * x], -1).astype(np.uint8)
    uv, f = SQUARE.astype(float), np.array([[0, 1, 2], [0, 2, 3]])
    colour, bumps, moved, _ = atlas.build([atlas.Part(np.full((4, 4, 4), 90, np.uint8), knit, 1.0, uv, f, .1), atlas.Part(np.full((4, 4, 4), 200, np.uint8), None, 1.0, uv, f, .1)], 1024)
    wide = [np.ptp(m[:, 0]) * 1024 for m in moved]
    assert wide[0] > 200 and wide[1] < 20
    at = np.rint(moved[0].mean(0) * 1024).astype(int)
    assert np.ptp(bumps[at[1], at[0] - 60:at[0] + 60, 0].astype(int)) > 150 and (np.abs(colour[at[1], at[0] - 60:at[0] + 60].astype(int) - 90) <= 1).all()


def small(p):
    """What the game gets of one piece."""
    colour, normal, (uv,), facts = atlas.build([p])
    assert np.isfinite(uv).all() and uv.min() >= 0 and uv.max() <= 1
    return colour, normal, uv


@pytest.mark.parametrize("name", ("Tiled", "Plain knit", "Knit"))
def test_a_pattern_repeated_hundreds_of_times(tmp_path, name):
    """github issue 2: a hat whose knit repeats 800 x 300 times asked for a picture of 2.9 TB."""
    with open(os.path.join(HATS, "hat.glb"), "rb") as f:
        doc, blob = gltf.document(f.read())
    for m in doc["materials"]:
        for ref in (m["pbrMetallicRoughness"].get("baseColorTexture"), m.get("normalTexture")):
            if ref and "KHR_texture_transform" in ref.get("extensions", {}):
                ref["extensions"]["KHR_texture_transform"]["scale"] = [26000.0, 10000.0]  # of a picture of 64 pixels: as many as 814 x 314 of one of 2048
    at = tmp_path / "hat.glb"
    at.write_bytes(gltf._pack(doc, bytes(blob)))
    o = source.load(str(at), f"^{name}$")
    look = o.look[0]
    colour, normal, uv = small(atlas.Part(o.textures[0], look.normal, look.normal_scale, o.uvs, o.faces, .1))
    if name == "Tiled":  # so fine that only its mean can be seen
        assert np.abs(colour[200:1800, 200:1800].reshape(-1, 3).mean(0) - hats()[0].reshape(-1, 3).mean(0)).max() < 12


def test_stray_coordinates_dont_take_the_room():
    n = 9
    g = np.stack(np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, n)), -1).reshape(-1, 2)
    f = np.array([[y * n + x + a for a in t] for y in range(n - 1) for x in range(n - 1) for t in ((0, 1, n), (1, n + 1, n))])
    img = np.zeros((256, 256, 4), np.uint8)
    img[..., 0], img[..., 3] = np.arange(256), 255
    for odd in ([[0, 0], [90000, 0], [0, 70000]], [[np.nan, 0], [np.inf, 1], [0, -np.inf]]):
        colour, _, uv = small(atlas.Part(img, None, 1.0, np.concatenate([g, odd]), np.concatenate([f, [[n * n, n * n + 1, n * n + 2]]]), .1))
        assert np.ptp(uv[:n * n], axis=0).min() > .1  # all of the picture is still there for the others
        assert np.abs(look_at(colour, uv[:n * n])[1:-1, 0] - look_at(img[..., :3], g)[1:-1, 0]).reshape(-1)[np.tile(np.arange(n), n)[1:-1] % (n - 1) > 0].max() < 4


def test_saved_for_blender_and_back(tmp_path):
    from junkyard import outfits
    o = outfits.OpenOutfit(os.path.join(HATS, "hat.glb"))
    back = tmp_path / "back.glb"
    back.write_bytes(o.model_glb(["Knit", "Plain red"]))
    was, now = o.load("Knit"), outfits.OpenOutfit(str(back)).load("Knit")
    assert (now.look[0].normal == was.look[0].normal).all() and now.look[0].normal_scale == pytest.approx(was.look[0].normal_scale, abs=.01) and (now.textures[0] == was.textures[0]).all() and np.allclose(now.uvs, was.uvs)
    row = next(m for p in o.pieces() if p["mesh"] == "Plain red" for m in o.details("Plain red")["materials"])
    assert row["plain"] and row["colour"] == "#e73f27"
