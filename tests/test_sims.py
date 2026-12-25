"""Sims 4 packages in the app: reading, grouping, cutting the bare skin off, fitting, colours for each piece, sets, packs."""
import os
import zipfile

import numpy as np
import pytest

from . import fixtures as fx
from junkyard import body, casp, closet, cutout, dbpf, fitting, geom, outfits, packs, project, s4images, server, simsrig, skeleton, slots


@pytest.fixture()
def shelf(tmp_path):
    return fx.sims_wardrobe(str(tmp_path / "shelf"))


def alone(shelf, name, tmp_path):
    to = tmp_path / f"alone_{name}" / os.path.basename(shelf[name])
    to.parent.mkdir()
    to.write_bytes(open(shelf[name], "rb").read())
    return str(to)


def test_skeleton_names_and_places():
    b = {x.name: x for x in simsrig.bones()}
    assert simsrig.fnv32("b__Pelvis__") == 0x556B181A and simsrig.fnv32("b__L_Thigh__") == 0xC6035E5E
    lm = skeleton.sims_landmarks()
    assert abs(lm.heights["hips"] - 1.012) < 0.002 and abs(lm.shoulder_width - 0.32) < 0.002 and abs(lm.angle("L") - 45) < 1
    m = body.bone_map(list(b.values()), body.stand_in("lucia"), lambda y: y * 0.93 - 1)
    assert m["L_Forearm"] == "SKEL_L_Forearm" and m["L_ForearmTwist"] == "SKEL_L_Forearm" and m["R_Skirt"] == "SKEL_R_Thigh" and m["L_Toe"] == "SKEL_L_Toe0"
    skin, odd = simsrig.skin(np.array([[0, 1, 2, 0]]), np.array([[.5, .25, .25, 0]]), [simsrig.fnv32("b__L_breastTarget_slot"), simsrig.fnv32("b__Spine1__"), 0x1234])
    assert odd == 1 and abs(skin["L_Breast"][0] - .5) < 1e-6 and abs(skin["Pelvis"][0] - .25) < 1e-6  # an attachment point goes with its joint


@pytest.mark.parametrize("version", [5, 0x0C, 0x0D, 0x0E, 0x0F])
def test_mesh_end_of_every_version(version):
    pos, nrm, uv, faces = fx.sims_tube([(1.5, .2, .1), (1.2, .2, .1), (1.0, .2, .1)], 12)
    names = ["b__Spine2__", "b__Spine1__", "b__Pelvis__"]
    w = fx.near_joints(pos, names)
    data = fx.geom_resource(pos, nrm, uv, faces, version=version, bones=names, weights=w, normal_map=dbpf.Key(dbpf.DST, 0, 5))
    m = geom.parse(data)
    if version == 5:  # laid out otherwise after the triangles: the shape must still be read
        assert len(m.faces) == len(faces)
        return
    assert m.bone_hashes == [simsrig.fnv32(n) for n in names] and m.keys[m.normal_map] == (dbpf.DST, 0, 5)
    skin, odd = simsrig.skin(m.bone_index, m.bone_weight, m.bone_hashes)
    want = w / w.sum(1, keepdims=True)
    assert not odd and np.abs(skin["Spine2"] - want[:, 0]).max() < 0.01
    cut_short = geom.parse(data[:-40])
    assert len(cut_short.faces) == len(faces)


def test_pieces_colours_and_what_is_left_out(shelf, tmp_path):
    c = closet.Closet(alone(shelf, "tee", tmp_path))
    assert [i.name for i in c.items] == ["Crop Tee"] and c.items[0].sexes == "f" and len(c.items[0].meshes) == 1
    assert [s.name for s in c.items[0].swatches] == ["Sky Blue", "Black", "Red"]  # the creator's order
    assert c.items[0].swatches[0].colour == "#78b4e6"
    assert set(c.left_out) == {"made for children", "made for pets", "painted on the Sim's skin, with no shape of its own (tights, socks and tattoos often are)"}
    o = outfits.OpenOutfit(alone(shelf, "skirt", tmp_path))
    p, = o.pieces()
    assert p["slot"] == "Trousers, shorts or skirt" and p["types"][0].startswith(("skirt", "dress")) and p["name"] == "Pleated Skirt"
    with pytest.raises(outfits.OutfitError, match="no clothes"):
        outfits.OpenOutfit(shelf["script"])


def test_recolour_finds_its_mesh(shelf, tmp_path, monkeypatch):
    c = closet.Closet(shelf["recolour"])  # beside the tee's package
    assert [i.swatches[0].name for i in c.items] == ["Yellow"] and c.files() == [shelf["recolour"], shelf["tee"]]
    assert len(c.load(c.items[0].id).faces) > 500
    lone = alone(shelf, "recolour", tmp_path)
    with pytest.raises(outfits.OutfitError, match="original mesh"):
        outfits.OpenOutfit(lone)
    game = tmp_path / "The Sims 4" / "Data" / "Client"
    game.mkdir(parents=True)
    (game / "ClientFullBuild0.package").write_bytes(open(shelf["tee"], "rb").read())
    monkeypatch.setenv("JUNKYARD_SIMS4", str(tmp_path / "The Sims 4"))
    c = closet.Closet(lone)
    assert len(c.items) == 1 and c.files() == [lone]  # the game's own file is never part of the outfit
    assert len(c.load(c.items[0].id).faces) > 500


def test_bare_skin_is_cut_along_the_line(shelf):
    c = closet.Closet(shelf["tee"])
    o = c.load(c.items[0].id)
    m = geom.parse(c.data(c.items[0].meshes[0]))
    v = 0.60 + 0.04 * np.cos((o.uvs[:, 0] - 0.02) / 0.96 * 2 * np.pi)  # where the cloth starts
    assert len(o.faces) and (o.uvs[:, 1] - v).min() > -0.006  # nothing above it but what a pixel is wide
    cloth = fx_area(m.positions, m.faces[(m.uvs[0][m.faces][:, :, 1].mean(1) > (0.60 + 0.04 * np.cos((m.uvs[0][m.faces][:, :, 0].mean(1) - 0.02) / 0.96 * 2 * np.pi)))])
    assert abs(fx_area(o.positions, o.faces) / cloth - 1) < 0.02
    # its upper edge is a line without steps: neighbours on it differ by little
    top = np.abs(o.uvs[:, 1] - v) < 0.004
    assert top.sum() > 60
    total = sum(o.skin.values())
    assert np.abs(total - 1).max() < 0.02 and o.textures[0][..., 3].min() == 255
    n = o.look[0].normal
    assert n.shape[0] == 2 * n.shape[1] and n[-1, 5, 0] > 190 and abs(int(n[5, 5, 0]) - 128) < 3 and abs(int(n[-1, 5, 1]) - 128) < 3
    # and the seam holds: no hole between split triangles
    _, spot = np.unique(np.round(o.positions, 4), axis=0, return_inverse=True)
    e = np.sort(spot.reshape(-1)[o.faces][:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), 1)
    edge, count = np.unique(e, axis=0, return_counts=True)
    ends = edge[count == 1]
    y = np.zeros(spot.max() + 1)
    y[spot.reshape(-1)] = o.positions[:, 1]
    low = o.positions[:, 1].min()
    assert ((y[ends].min(1) > 1.30) | (y[ends].max(1) < low + 0.002)).all()  # open edges only at the neck and the hem


def fx_area(p, f):
    return float(np.linalg.norm(np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]), axis=1).sum() / 2)


def test_sheer_cloth_and_empty_pictures():
    pos, _, uv, faces = fx.sims_tube([(1.5, .2, .1), (1.0, .2, .1)], 24)
    sheer = np.full((128, 64), 90, np.uint8)
    level, facts = cutout.level_for(sheer, uv, faces, pos)
    assert level == 40 and facts["sheer"]
    w, f, src = cutout.cut(pos, uv, faces, sheer, level)
    assert len(f) == len(faces)
    w, f, src = cutout.cut(pos, uv, faces, np.zeros((128, 64), np.uint8))
    assert len(f) == 0


def test_skirt_keeps_one_side_and_shows_both(shelf):
    c = closet.Closet(shelf["skirt"])
    o = c.load(c.items[0].id)
    m = geom.parse(c.data(c.items[0].meshes[0]))
    assert abs(fx_area(o.positions, o.faces) / (fx_area(m.positions, m.faces) / 2) - 1) < 0.01 and o.look[0].double_sided
    a, b, d = (o.positions[o.faces[:, k]] for k in range(3))
    n, mid = np.cross(b - a, d - a), (a + b + d) / 3
    assert ((n * mid * [1, 0, 1]).sum(1) > 0).all()  # the side that faces out


def test_big_triangles_are_rounded():
    pos, _, uv, faces = fx.sims_tube([(1.0 + 0.1 * i, .15, .15) for i in range(6)][::-1], 12)  # a round post with 12 flat sides
    w, p, f, src = cutout.refine(pos, faces)
    assert len(f) > 8 * len(faces) and len(f) == len(src) and np.allclose((w @ pos)[: len(pos)], pos)
    r = lambda q, g: np.linalg.norm(q[g].mean(1)[:, [0, 2]], axis=1)  # noqa: E731
    assert r(pos, faces).min() < 0.146 and r(p, f).min() > 0.148 and np.linalg.norm(p[:, [0, 2]], axis=1).max() < 0.152
    e = np.sort(np.unique(np.round(p, 5), axis=0, return_inverse=True)[1].reshape(-1)[f][:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), 1)
    assert (np.unique(e, axis=0, return_counts=True)[1] == 1).sum() < 200  # open only at its two ends
    sharp = np.array([[0, 0, 0], [.1, 0, 0], [0, .1, 0], [0, 0, .1]], float)
    w, p, f, _ = cutout.refine(sharp, np.array([[0, 1, 2], [0, 3, 1]]))  # a right angle stays one
    assert np.minimum(np.abs(p[:, 1]), np.abs(p[:, 2])).max() < 0.004


def test_a_top_stays_over_what_is_under_it(shelf):
    """Two pieces from one body, one over the other: the outer doesn't sink into the inner."""
    c = closet.Closet(shelf["tee"])
    o, b = c.load(c.items[0].id), body.stand_in("lucia")
    under, over = fitting.prepare(o, b, "Leggings"), fitting.prepare(o, b, "Top")
    d = fitting.Surface(under.positions, under.faces).closest(over.positions)[2]
    assert np.median(d) > 0.002 and (d < 0).mean() < 0.05


def test_fits_on_both_leads(shelf):
    c = closet.Closet(shelf["tee"])
    o = c.load(c.items[0].id)
    for who in ("lucia", "jason"):
        b = body.stand_in(who)
        p = fitting.prepare(o, b, "Top")
        sh, hips = b.landmarks.heights["shoulders"], b.landmarks.heights["hips"]
        assert hips - 0.02 < p.positions[:, 1].min() < hips + 0.12 and p.positions[:, 1].max() < sh + 0.05
        assert p.info["fit"]["how"] == "lined up by the avatar's bones" and any("Spine" in n for n in p.bones)
        d = fitting.surface_of(b).closest(p.positions)[2]
        assert d.min() > 0.0025


def test_slots_for_sims_categories():
    lm = skeleton.sims_landmarks()
    at = np.zeros((3, 3))
    s = lambda name, kind: slots.place_sims(name, kind, casp.BODY_TYPES[kind], at, lm).slot  # noqa: E731
    assert s("Summer Dress", 5) == "Full body" and s("Frilly Swimsuit", 5) == "Swimsuit" and s("Denim Jacket", 6) == "Jacket" and s("Sunset", 6) == "Top"
    assert s("Ribbed Leggings", 7) == "Leggings" and s("Boots", 8) == "Shoes" and s("Leather Watch", 0x0E) == "Watch" and s("Signet", 0x18) == "Rings"
    assert s("Long gloves", 0x0D) is None
    assert slots.by_name("Floral dress")[0] == "Full body" and slots.by_name("dress shirt")[0] == "Shirt" and slots.by_name("Dress Pants")[0] == "Trousers, shorts or skirt"


def test_palette_runs_of_lrle():
    rng = np.random.default_rng(3)
    ids = rng.integers(0, 300, 5000)
    raw = b"".join(bytes([i & 127 | 128, i >> 7]) if i > 127 else bytes([i]) for i in ids.tolist())
    got, end = s4images._varints(b"??" + raw + b"xx", 2, len(ids))
    assert np.array_equal(got, ids) and end == 2 + len(raw)


@pytest.fixture()
def app(tmp_path):
    return server.App(str(tmp_path / "data"))


def test_a_colour_for_each_piece_and_a_set(app, shelf, tmp_path):
    z = tmp_path / "Beach Set.zip"
    with zipfile.ZipFile(z, "w") as f:
        for n in ("tee", "skirt"):
            f.write(shelf[n], f"Set/{n}.package")
        f.writestr("Set/read me.txt", "hi")
    r = app.do_import({"path": str(z)})
    o, = r["outfits"]
    assert o["name"] == "Beach Set" and os.path.isdir(o["path"])
    i = app.outfit_info(o["id"])
    assert i["closet"] and {p["name"] for p in i["pieces"]} == {"Crop Tee", "Pleated Skirt"} and "children" in i["left_out"]
    tee = next(p for p in i["pieces"] if p["name"] == "Crop Tee")
    assert [v["name"] for v in tee["variants"]] == ["Sky Blue", "Black", "Red"] and tee["variant"] == tee["variants"][0]["id"] and tee["materials"][0]["name"] == "Cloth"
    s = {"outfit": o["id"], "mesh": "Crop Tee", "who": "lucia", "fit": "Top"}
    first = app.prepared(s)
    app.set_mod({"id": o["id"], "settings": {"colours": {"Crop Tee": tee["variants"][2]["id"]}}})
    second = app.prepared(s)
    mean = lambda p: p.textures[0][..., :3].reshape(-1, 3).mean(0)  # noqa: E731
    assert mean(first)[2] > 200 and mean(second)[0] > 180 and mean(second)[2] < 80
    assert next(p for p in app.outfit_info(o["id"])["pieces"] if p["name"] == "Crop Tee")["variant"] == tee["variants"][2]["id"]
    assert app.fit_glb(s)[:4] == b"glTF"
    sig = app.project.signature()
    app.project.put_swap({**s, "garment": "g", "items": ["c04c0dec"], "gta_model": "x", "model": ""})
    assert app.project.signature() != sig
    glb = app.open(o["id"]).model_glb(["Crop Tee", "Pleated Skirt"], "", lambda m: app.colour_of(app.open(o["id"]), app.project.mod(o["id"]), m))
    assert glb[:4] == b"glTF"
    # a pack with the files in it opens on another computer
    app.project.put_swap({**s, "garment": "g", "items": ["c04c0dec"], "gta_model": "x", "model": ""})
    at = str(tmp_path / "a.junkpack")
    packs.write(app.project, [{"id": o["id"], "files": True}], app.pictures, at)
    other = server.App(str(tmp_path / "other"))
    got = other.do_import({"path": at}, straight=True)["outfits"][0]
    assert other.project.mod(got["id"])["colours"] == {"Crop Tee": tee["variants"][2]["id"]} and len(other.outfit_info(got["id"])["pieces"]) == 2
    assert np.allclose(mean(other.prepared({**s, "outfit": got["id"]})), mean(second))
    # without them it opens where the same files are, whatever the folder is called
    packs.write(app.project, [{"id": o["id"]}], app.pictures, str(tmp_path / "bare.junkpack"))
    assert app.do_import({"path": str(tmp_path / "bare.junkpack")}, straight=True)["pack"]
    # whoever has neither shows their own copy, a set of files too
    third = server.App(str(tmp_path / "third"))
    p = third.do_import({"path": str(tmp_path / "bare.junkpack")})["packs"][0]
    assert p["mods"][0]["from"] == ""
    p = third.pack_own({"t": p["t"], "i": 0, "path": o["path"]})
    assert p["mods"][0]["from"] == "own" and third.pack_add({"t": p["t"], "mods": [{}]})["outfits"][0]["path"] == o["path"]


def test_recolour_pack_brings_the_mesh(app, shelf, tmp_path):
    o = app.do_import({"path": shelf["recolour"]})["outfits"][0]
    packs.write(app.project, [{"id": o["id"], "files": True}], app.pictures, str(tmp_path / "a.junkpack"))
    other = server.App(str(tmp_path / "other"))
    got = other.do_import({"path": str(tmp_path / "a.junkpack")}, straight=True)["outfits"][0]
    assert other.outfit_info(got["id"])["pieces"][0]["name"] and other.prepared({"outfit": got["id"], "mesh": other.outfit_info(got["id"])["pieces"][0]["mesh"], "who": "lucia", "fit": "Top"}).faces.size


def test_damaged_packages_say_so(app, tmp_path):
    for n, b in (("a", b"nonsense"), ("b", b"DBPF" + bytes(200)), ("c", b"DBPF\x02\0\0\0\x01\0\0\0" + b"\xff" * 200)):
        p = tmp_path / f"{n}.package"
        p.write_bytes(b)
        with pytest.raises(ValueError):
            app.do_import({"path": str(p)})


def test_one_bad_item_leaves_the_others(app, shelf, tmp_path):
    k = dbpf.Key
    pos, nrm, uv, faces = fx.sims_tube([(1.5, .2, .1), (1.2, .2, .1), (1.0, .2, .1)], 12)
    good, bad, pic = k(dbpf.GEOM, 0, 1), k(dbpf.GEOM, 0, 2), k(dbpf.PNG_IMAGE, 0, 3)
    img = np.full((64, 32, 4), 255, np.uint8)
    part = lambda n, m: fx.casp_resource(52, n, [pic, m], [(0, [1])], 0, body_type=6)  # noqa: E731
    p = tmp_path / "mixed.package"
    p.write_bytes(fx.package([(good, fx.geom_resource(pos, nrm, uv, faces, bones=["b__Spine1__"], weights=np.ones((len(pos), 1)))), (bad, b"GEOM" + bytes(30)), (pic, fx.png(img)),
                              (k(dbpf.CASP, 0, 10), part("yfTop_Fine", good)), (k(dbpf.CASP, 0, 11), part("yfTop_Broken", bad))]))
    o, = app.do_import({"path": str(p)})["outfits"]
    rows = {r["name"]: r for r in app.outfit_info(o["id"])["pieces"]}
    assert "problem" not in rows["Fine"] and "can't be read" in rows["Broken"]["problem"]
    assert app.prepared({"outfit": o["id"], "mesh": "Fine", "who": "jason", "fit": "Top"}).faces.size
    with pytest.raises(ValueError, match="Broken"):
        app.prepared({"outfit": o["id"], "mesh": "Broken", "who": "lucia", "fit": "Top"})
    text = app.report()
    assert "Fine: type 6" in text and "unreadable" in text


def test_pictures_dont_pile_up(app, shelf, monkeypatch):
    monkeypatch.setattr(server, "MOST_PICTURES", 1)
    o, = app.do_import({"path": shelf["tee"]})["outfits"]
    for up in range(14):
        app.prepared({"outfit": o["id"], "mesh": "Crop Tee", "who": "lucia", "fit": "Top", "adjust": {"up": up / 100}})
    assert len(app.fits) == 8
