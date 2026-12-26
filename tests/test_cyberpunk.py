"""Cyberpunk 2077 mods: the archive, the game's own file format, garments with bones, weights, colours and layered paints, and the downloads they
come in. Every file here is made up (red_fixture.py)."""
import json
import os
import random
import struct
import subprocess
import sys
import zipfile
import zlib

import numpy as np
import pytest

from . import red_fixture as rf
from junkyard import body, fitting, locker, outfits, packs, project, red, server, sevenzip, source


@pytest.fixture(scope="module")
def neon(tmp_path_factory):
    return rf.archive(str(tmp_path_factory.mktemp("neon") / "neon_set.archive"), rf.neon_set())


@pytest.fixture()
def app(tmp_path):
    return server.App(str(tmp_path / "data"))


# --- the files -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("named", [True, "packed", False])
def test_an_archive_and_its_names(tmp_path, named):
    long = rf.neon_set()
    p = rf.archive(str(tmp_path / "a.archive"), long, named)
    a = red.Archive(p)
    assert len(a.files) == len(long) and set(a.names.values()) == ({k.lower() for k in long} if named else set())
    h = red.path_hash("Someone/Neon_Set//tex\\white.mlsetup")  # however it is written
    d, bufs = a.raw(h)
    assert h in a and d == rf.neon_set()[rf.HOME + "tex\\white.mlsetup"][0] and not bufs and a.kind(h) == "Multilayer_Setup"


def test_the_file_for_checking_downloads():
    o = outfits.OpenOutfit(os.path.join(os.path.dirname(__file__), "data", "cyber", "neon_set.archive"))
    assert [p["name"] for p in o.pieces()] == ["Neon jacket"] and len(o.load("Neon jacket").paints["Neon jacket"]) == 3


def test_values_of_every_kind():
    c = rf.Cr2w()
    c.add("Thing", [("a", "Uint16", 7), ("b", "Float", 1.5), ("name", "CName", "someone"), ("way", "ESome", "ES_This"), ("many", "array:CName", ["x", "y"]), ("nums", "array:Uint32", [1, 2, 3]), ("ref", "raRef:CMesh", "a\\b.mesh"),
                    ("other", "handle:Thing", 1), ("inner", "Vector4", [("X", "Float", 2.0)]), ("rows", "array:Row", [[("n", "CName", "r")], []]), ("odd", "curveData:Float", "zz"), ("last", "Bool", True)])
    c.add("Thing", [("a", "Uint16", 9)], [("Tint", "Vector4", [("X", "Float", 0.5)]), ("Pic", "rRef:ITexture", "p.xbm"), ("Amount", "Float", 3.0)])
    f = red.File(c.bytes(), [])
    r = f.root
    assert (r["a"], r["b"], r["name"], r["way"], r["many"], list(r["nums"]), r["ref"], r["inner"]["X"], r["last"]) == (7, 1.5, "someone", "ES_This", ["x", "y"], [1, 2, 3], "a\\b.mesh", 2.0, True)
    assert [x.get("n") for x in r["rows"]] == ["r", None] and isinstance(r["odd"], red.Unknown) and f.get(r["other"])["a"] == 9
    v = f.values(f.object(1))
    assert v["Tint"]["X"] == 0.5 and v["Pic"] == "p.xbm" and isinstance(v["Pic"], red.Ref) and v["Amount"] == 3.0


def test_a_mesh_comes_out_as_it_went_in():
    p, f, u, s = rf.jacket()
    d, bufs = rf.mesh([(p, f, u, s)], rf.BONES, {"black": ["m@cloth"], "red": []}, {"@cloth": rf.instance("x.mt", [])})
    m = red.mesh(red.File(d, bufs))
    c, = m.chunks  # the copy for a distance is left out
    assert np.abs(c.positions - p).max() < 1e-4 and np.array_equal(c.faces, f) and np.abs(c.uvs - u).max() < 1e-3
    at = dict(m.bones)
    assert np.abs(at["LeftForeArm"] - rf.BONES["LeftForeArm"]).max() < 1e-5
    names = [n for n, _ in m.bones]
    w = np.zeros((len(p), len(names)))
    for k in range(4):
        np.add.at(w, (np.arange(len(p)), c.bone_index[:, k]), c.bone_weight[:, k])
    was = np.stack([s.get(n, np.zeros(len(p))) for n in names], 1)
    assert np.allclose(w.sum(1), 1) and (np.take_along_axis(was, w.argmax(1)[:, None], 1)[:, 0] > was.max(1) - 0.02).all()
    assert m.looks == {"black": ["m@cloth", "m@cloth"], "red": ["m@cloth", "m@cloth"]}


def test_pictures_and_masks():
    img = np.zeros((32, 64, 4), np.uint8)
    img[..., 3], img[:16, :, 0], img[16:, :, 1] = 255, 240, 240
    f = red.File(*rf.picture(img))
    big, small = red.texture(f), red.texture(f, 32)
    assert big.shape == (32, 64, 4) and small.shape == (16, 32, 4) and big[2, 2, 0] > 230 and big[30, 60, 1] > 230 and small[1, 1, 0] > 230
    z = rf.zones()
    m = red.layers(red.File(*rf.masks(z)))
    assert np.array_equal(m > 127, z > 127) and red.layers(red.File(*rf.masks(z)), 64).shape == (3, 64, 64)


def test_damaged_files_end_in_a_message(neon, tmp_path):
    good = open(neon, "rb").read()
    for d in (b"", b"RDAR", good[:200], good[:-50], b"PK\3\4" + good[4:]):
        p = tmp_path / "bad.archive"
        p.write_bytes(d)
        with pytest.raises(outfits.OutfitError):
            outfits.OpenOutfit(str(p))
    r = random.Random(5)
    for _ in range(25):  # a wrong byte somewhere: whatever comes of it, no crash and nothing but plain errors
        b = bytearray(good)
        for _ in range(6):
            b[r.randrange(200, len(b))] = r.randrange(256)
        p.write_bytes(b)
        try:
            o = outfits.OpenOutfit(str(p))
            for x in o.pieces():
                o.load(x["mesh"])
        except (outfits.OutfitError, locker.LockerError):
            pass


def test_the_unpacker_fails_without_falling():
    rows = [b"\xcc\x06" + bytes(100), b"\x8c\x06\x00\x10" + bytes(range(200)), bytes(50), b"\xff" * 300]
    r = random.Random(1)
    rows += [bytes([0x8C, 0x06]) + bytes(r.randrange(256) for _ in range(400)) for _ in range(300)]
    for d in rows[1:]:
        try:
            red._kraken(d, 5000)
        except red.RedError:
            pass
    assert red._kraken(rows[0], 100) == bytes(100)


# --- the garments --------------------------------------------------------------------------------------------------------

def test_pieces_of_a_mod(neon):
    o = outfits.OpenOutfit(neon)
    assert [m["name"] for m in o.models()] == ["Women", "Men"]
    her, him = o.pieces("f"), o.pieces("m")
    assert [(p["name"], p["slot"]) for p in her] == [("Neon jacket", "Jacket"), ("Cargo pants", "Trousers, shorts or skirt"), ("Moon boot", "Shoes")] and [p["name"] for p in him] == ["Neon jacket"]
    assert [v["name"] for v in her[0]["variants"]] == ["Black red", "White", "Satin"] and her[0]["variants"][1]["colour"] == "#e9e8e4"
    note = o.closet.note()
    assert "1 made for children" in note and "bodies, skin" in note and "shadow" not in note
    assert not any("small" in i.name.lower() for i in o.closet.items)


def test_children_stay_out_with_and_without_names(tmp_path):
    p, *rest = rf.jacket(0.6)
    m = rf.mesh([(p, *rest)], rf.BONES, {"a": ["a"]}, {"a": rf.layered("someone\\garment\\t1_004_mc_shirt__small\\t1_004_mc_shirt__small_01.mlsetup", "someone\\garment\\t1_004_mc_shirt__small\\t1_004_mc_shirt__small_masksset.mlmask")})
    for i, (path, named) in enumerate((("x\\t1_004_mc_shirt__small.mesh", True), ("x\\t1_004_mc_shirt__small.mesh", False), ("x\\child\\shirt.mesh", True), ("base\\man_child\\shirt.mesh", True))):
        with pytest.raises(outfits.OutfitError, match="children"):
            outfits.OpenOutfit(rf.archive(str(tmp_path / f"{i}.archive"), {path: m}, named))


def test_a_childs_skeleton_is_enough(tmp_path):
    p, *rest = rf.jacket(0.6)
    k = {n: tuple(0.74 * x for x in at) for n, at in rf.BONES.items()}
    m = rf.mesh([(p * 0.74, *rest)], k, {"a": ["a"]}, {"a": rf.instance("x.mt", [])})  # nothing in it says a word
    for named in (True, False):
        with pytest.raises(outfits.OutfitError, match="children"):
            outfits.OpenOutfit(rf.archive(str(tmp_path / "x.archive"), {"a\\b.mesh": m}, named))
    assert not locker.small([(n, np.array(at, float)) for n, at in rf.BONES.items()]) and not locker.small([("LeftFoot", np.array([0, 0.09, 0]))])


def test_paints_say_where_and_guess_what(neon):
    o = outfits.OpenOutfit(neon)
    x = o.load("Neon jacket", "f", "black_red")
    rows = x.paints["Neon jacket"]
    assert [(r["name"], r["colour"]) for r in rows] == [("cloth", "#1c1c1e"), ("cloth", "#a51f24"), ("metal", "#8b8f94")] and abs(rows[0]["share"] - 0.656) < 0.01 and not any(r["known"] for r in rows)
    img = x.textures[x.materials.index("Neon jacket")]
    assert tuple(img[100, 10, :3]) == (0x1C, 0x1C, 0x1E) and tuple(img[5, 10, :3]) == (0xA5, 0x1F, 0x24) and tuple(img[100, 70, :3]) == (0x8B, 0x8F, 0x94)
    y = o.load("Neon jacket", "f", "satin")  # this paint's own file is in the mod
    rows = y.paints["Neon jacket"]
    assert rows[0]["known"] and rows[0]["colour"] == "#007c7c" and rows[1]["colour"] == "#e7bc00"
    red_ = o.edited("Neon jacket", "f", "black_red", {}, {"Neon jacket": {"paints": {"black_red/0": "#ff0000"}}}, "")
    assert tuple(red_.textures[0][100, 10, :3]) == (255, 0, 0) and tuple(red_.textures[0][5, 10, :3]) == (0xA5, 0x1F, 0x24)
    same = o.edited("Neon jacket", "f", "white", {}, {"Neon jacket": {"paints": {"black_red/0": "#ff0000"}}}, "")
    assert tuple(same.textures[0][100, 10, :3]) == (0xE9, 0xE8, 0xE4)  # each appearance has its own


def test_a_zip_of_its_own_belongs_to_the_jacket(neon):
    x = outfits.OpenOutfit(neon).load("Neon jacket", "f")
    assert x.materials == ["Neon jacket", "Neon jacket, zip"]
    z = x.textures[int(x.face_tex[x.face_material == 1][0])]
    assert abs(int(z[0, 0, 0]) - 188) < 3 and abs(int(z[0, 0, 2]) - 89) < 3  # half the light is not half the number


def test_one_material_for_many_colours(neon):
    o = outfits.OpenOutfit(neon)
    grey, khaki, camo = (o.load("Cargo pants", "f", v) for v in ("grey", "khaki", "camo"))
    assert grey.materials == ["Cargo pants, cloth", "Cargo pants, own"]
    assert grey.textures[0][10, 5, 0] > 190 and 90 < khaki.textures[0][10, 5, 0] < 110  # a quarter of the light
    assert tuple(camo.textures[0][0, 0, :3]) == (0x5B, 0x60, 0x45) and any("not in the mod" in n for n in camo.notes)
    assert grey.look[1].see_through and not grey.look[0].see_through and grey.textures[1][2, 5, 3] == 0


def test_without_names_the_textures_tell(tmp_path):
    p, f, u, s = rf.jacket()
    d = "someone\\garment\\t1_055_pwa_shirt__lace\\textures\\"
    files = {"a\\b.mesh": rf.mesh([(p, f, u, s)], rf.BONES, {"default": ["a"]}, {"a": rf.layered(d + "ml_t1_055_pwa_shirt__lace_01.mlsetup", d + "ml_t1_055_pwa_shirt__lace_masksset.mlmask")})}
    o = outfits.OpenOutfit(rf.archive(str(tmp_path / "x.archive"), files, False))
    q, = o.pieces()
    assert q["name"] == "Lace shirt" and q["slot"] == "Shirt" and o.closet.items[0].sexes == "f"


@pytest.mark.parametrize("name, slot", [("t2_1_pwa_x.mesh", "Top"), ("t2_001_pwa_thing.mesh", "Jacket"), ("t1_001_pwa_hoodie__a.mesh", "Sweater or hoodie"), ("l1_001_pwa_leggings.mesh", "Leggings"), ("l1_001_pwa_thing.mesh", "Trousers, shorts or skirt"),
                                        ("s1_001_pwa_thing.mesh", "Shoes"), ("h1_001_pwa_mask__x.mesh", "Mask"), ("h2_001_pwa_thing.mesh", "Hat"), ("hh_001_wa_thing.mesh", "Hair"), ("i1_001_pwa_necklace.mesh", "Necklace")])
def test_where_it_is_worn(name, slot):
    c = locker.CODE.match(name)
    it = locker.Item("x", locker.clean_name(name), name, c["at"] + c["layer"] if c else "", "f", [], positions=(rf.trousers() if name[0] == "l" else rf.jacket())[0].astype(np.float32))
    assert locker.place(it, locker.skeleton.landmarks(locker.whole({k: np.array(v, float) for k, v in rf.BONES.items() if k in locker.UP}))).slot == slot


def test_bones_that_a_mod_leaves_out():
    known = {k: np.array(v, float) for k, v in rf.BONES.items() if k in ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase")}
    b = {x.name: x for x in locker.whole(known)}
    assert np.allclose(b["LeftFoot"].head, rf.BONES["LeftFoot"]) and 0.8 < b["Hips"].head[1] < 1.1 and 1.4 < b["Head"].head[1] < 1.8 and b["LeftLeg"].parent == "LeftUpLeg" and b["LeftArm"].head[0] > 0 > b["RightArm"].head[0]
    spots = {k: x.head for k, x in b.items()}
    assert locker.carrier("l_elbow_back_mscl_JNT", np.array([0.36, 1.22, -0.04]), {**spots, **{k: np.array(v, float) for k, v in rf.BONES.items()}}) in ("LeftForeArm", "LeftArm")
    assert locker.carrier("l_J_jaw_rowB_0_JNT", np.zeros(3), spots) == "Head" and locker.main_bone("LeftInHandThumb") == "LeftHandThumb1" and locker.main_bone("LeftInHandRing") == "LeftHand" and locker.main_bone("r_thigh_0_JNT") is None


@pytest.mark.parametrize("who", ["lucia", "jason"])
def test_it_fits(neon, who):
    o, b = outfits.OpenOutfit(neon), body.stand_in(who)
    for p in o.pieces("f"):
        x = o.load(p["mesh"], "f")
        r = fitting.prepare(x, b, p["slot"], mates=[x])
        lo, hi = r.positions.min(0), r.positions.max(0)
        at = {k.name: k.head for k in b.bones}
        if p["slot"] == "Jacket":
            assert "bones" in r.info["fit"]["how"] and hi[0] > at["SKEL_L_Forearm"][0] + 0.05 and at["SKEL_Pelvis"][1] - 0.12 < lo[1] < at["SKEL_Spine2"][1] and r.info["bones"]["LeftForeArm"] == "SKEL_L_Forearm"
        if p["slot"] == "Shoes":
            assert abs(lo[1] - -1.0) < 0.05 and hi[1] < at["SKEL_L_Calf"][1]


# --- in the app ----------------------------------------------------------------------------------------------------------

def test_a_download_from_nexus(app, neon, tmp_path):
    z = tmp_path / "Neon Bomber-21110-1-2-1755000000.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.write(neon, "archive/pc/mod/neon_set.archive")
        f.writestr("archive/pc/mod/neon_set.archive.xl", "x")
        f.writestr("r6/tweaks/neon.yaml", "x")
    o, = app.do_import({"path": str(z)})["outfits"]
    assert o["name"] == "Neon Bomber" and o["game"] == "cyber"
    i = app.outfit_info(o["id"])
    assert i["closet"] == "cyber" and i["model"] == "f" and "children" in i["left_out"]
    j = next(p for p in i["pieces"] if p["name"] == "Neon jacket")
    assert [m["name"] for m in j["materials"]] == ["Neon jacket", "Neon jacket, zip"] and len(j["materials"][0]["paints"]) == 3 and j["says"]
    s = {"outfit": o["id"], "mesh": "Neon jacket", "who": "lucia", "fit": "Jacket"}
    one = app.prepared(s)
    app.set_mod({"id": o["id"], "settings": {"materials": {"Neon jacket": {"paints": {"black_red/0": "#00ff00", "bad": "#00ff00", "black_red/1": "url(x)"}}}}})
    assert app.project.mod(o["id"])["materials"] == {"Neon jacket": {"paints": {"black_red/0": "#00ff00"}}}
    two = app.prepared(s)
    assert one.textures[0][100, 10, 1] < 40 and two.textures[0][100, 10, 1] == 255
    app.set_mod({"id": o["id"], "settings": {"colours": {"Neon jacket": "white"}}})
    assert app.prepared(s).textures[0][100, 10, 1] == 0xE8
    assert app.fit_glb(s)[:4] == b"glTF" and app.open(o["id"]).model_glb(["Neon jacket"], "f", "white")[:4] == b"glTF"
    assert "Cyberpunk mod: 1 archive" in app.report()


def test_several_archives_are_one_mod(app, neon, tmp_path):
    p, f, u, s = rf.trousers()
    more = rf.archive(str(tmp_path / "more.archive"), {"someone\\l1_002_pwa_skirt__pleated.mesh": rf.mesh([(p, f, u, s)], rf.BONES, {"black": ["a"]}, {"a": rf.layered(rf.HOME + "tex\\black_red.mlsetup", rf.HOME + "tex\\jacket.mlmask")})})
    z = tmp_path / "Full Set.zip"
    with zipfile.ZipFile(z, "w") as out:
        out.write(neon, "archive/pc/mod/a.archive")
        out.write(neon, "archive/pc/mod/a copy.archive")
        out.write(more, "archive/pc/mod/b.archive")
    o, = app.do_import({"path": str(z)})["outfits"]
    names = [x["name"] for x in app.outfit_info(o["id"])["pieces"]]
    assert os.path.isdir(o["path"]) and o["name"] == "Full Set" and sorted(names) == ["Cargo pants", "Moon boot", "Neon jacket", "Pleated skirt"]
    x = app.open(o["id"]).load("Pleated skirt", "f")  # its paints are in the other archive
    assert len(x.paints["Pleated skirt"]) == 3
    assert outfits.size(o["path"]) == sum(os.path.getsize(f) for f in outfits.set_files(o["path"])) and len(outfits.beside(o["path"])) == 3


def test_a_mod_with_no_clothes_says_so(tmp_path):
    p = rf.archive(str(tmp_path / "x.archive"), {"a\\b.xbm": rf.picture(np.full((16, 16, 4), 255, np.uint8))})
    with pytest.raises(outfits.OutfitError, match="no clothes in it"):
        outfits.OpenOutfit(p)
    assert source.kind(p) == "cyber" and source.kind(str(tmp_path)) == "cyber"


def test_packs_ask_twice(app, neon, tmp_path):
    o, = app.do_import({"path": neon})["outfits"]
    assert packs.needs(o) == "cyber" and packs.needs({"path": "x/y.ARCHIVE"}) == "cyber" and packs.needs({"path": "x.glb"}) == "terms"
    app.project.put_swap({"outfit": o["id"], "mesh": "Neon jacket", "who": "lucia", "fit": "Jacket", "garment": "g", "items": ["c04c0dec"], "gta_model": "x", "gta": "Jacket", "model": "f"})
    at = tmp_path / "p.junkpack"
    with open(at, "wb") as f:
        packs.write(app.project, [{"id": o["id"], "files": False}], app.pictures, f)
    with zipfile.ZipFile(at) as z:
        assert not any(n.endswith(".archive") for n in z.namelist()) and json.loads(z.read("pack.json"))["mods"][0]["game"] == "cyber"


def test_from_a_dropped_mod_to_the_game_and_back(neon, tmp_path, monkeypatch):
    from .test_server import HERE, Page, drop, fake_game
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    page = Page(tmp_path / "data")
    try:
        with open(neon, "rb") as f:
            o, = drop(page, {"Neon Bomber-21110-1-2-1755000000.7z": seven({"archive/pc/mod/neon_set.archive": f.read()})})["outfits"]
        page.ok("/api/mod", {"id": o["id"], "settings": {"materials": {"Neon jacket": {"paints": {"black_red/0": "#0044ff"}}}}})
        page.ok("/api/swap", {"outfit": o["id"], "mesh": "Neon jacket", "model": "f", "who": "lucia", "fit": "Jacket", "piece": "Neon jacket", "slot": "Sweater or hoodie", "garment": "L:x", "gta": "A hoodie", "gta_model": "hoodiezip_fr1_008", "items": ["98a3197b"]})
        page.ok("/api/settings", {"game": fake_game.make(str(tmp_path / "game")), "vicerpf": os.path.join(HERE, "fake_vicerpf.py"), "layer": "victory"})
        for job in ("names", "loader", "install"):
            page.ok("/api/job", {"do": job})
            j = page.wait()
            assert not j["error"], j
        assert any("jacket" in s["label"].lower() for s in j["result"]["swaps"]) and page.ok("/api/state")["installed"]["current"]
        page.ok("/api/job", {"do": "uninstall"})
        assert not page.wait()["error"]
    finally:
        page.srv.shutdown()


def test_vicetools_brings_them_in(neon):
    from vicetools import exchange
    rows = exchange.meshes_in(neon)
    assert [(r["name"], r["slot"]) for r in rows][:2] == [("Neon jacket", "Jacket"), ("Cargo pants", "Trousers, shorts or skirt")]
    got = exchange.load(neon, ["Neon jacket"], body.stand_in("lucia"), slot="Jacket")
    assert got and all(g["how"] != "there" for g in got)


def test_old_edits_and_new_ones_come_together():
    a = project.over({"dye": "#111111", "paints": {"x/0": "#000000", "x/1": "#111111"}}, {"paints": {"x/1": "#222222"}})
    assert a == {"dye": "#111111", "paints": {"x/0": "#000000", "x/1": "#222222"}} and project.over(None, {"hide": True}) == {"hide": True}


# --- downloads that aren't zips ------------------------------------------------------------------------------------------

def seven(files: dict, codec=b"\x21", props=b"\x18", solid=True) -> bytes:
    """A .7z written here, with an unpacked list of files."""
    import lzma
    num = lambda n: bytes([n]) if n < 0x80 else bytes([0x80 | n >> 8, n & 255]) if n < 0x4000 else b"\xf0" + struct.pack("<I", n)  # noqa: E731
    pack = lambda d: d if codec == b"\0" else lzma.compress(d, lzma.FORMAT_RAW, filters=[{"id": lzma.FILTER_LZMA2, "dict_size": 1 << 24}])  # noqa: E731
    folders = [list(files.values())] if solid else [[d] for d in files.values()]
    data = [pack(b"".join(f)) for f in folders]
    coder = bytes([len(codec) | (0x20 if props else 0)]) + codec + (num(len(props)) + props if props else b"")
    h = b"\x01\x04\x06" + num(0) + num(len(data)) + b"\x09" + b"".join(num(len(d)) for d in data) + b"\0"
    h += b"\x07\x0b" + num(len(folders)) + b"\0" + (b"\x01" + coder) * len(folders) + b"\x0c" + b"".join(num(sum(map(len, f))) for f in folders) + b"\0"
    h += b"\x08\x0d" + b"".join(num(len(f)) for f in folders) + b"\x09" + b"".join(num(len(x)) for f in folders for x in f[:-1]) + b"\0\0"
    names = b"\0" + "".join(n + "\0" for n in files).encode("utf-16-le")
    h += b"\x05" + num(len(files)) + b"\x11" + num(len(names)) + names + b"\0\0"
    body = b"".join(data)
    start = struct.pack("<QQI", len(body), len(h), zlib.crc32(h))
    return sevenzip.SEVEN + b"\0\x04" + struct.pack("<I", zlib.crc32(start)) + start + body + h


def rar(files: dict) -> bytes:
    """A .rar (the older kind) that keeps its files as they are."""
    def block(kind, flags, rest, data=b""):
        h = struct.pack("<BHH", kind, flags, 7 + len(rest)) + rest
        return struct.pack("<H", zlib.crc32(h) & 0xFFFF) + h + data
    out = b"Rar!\x1a\x07\0" + block(0x73, 0, bytes(6))
    for n, d in files.items():
        name = n.replace("/", "\\").encode()
        out += block(0x74, 0x8000, struct.pack("<IIBIIBBHI", len(d), len(d), 2, zlib.crc32(d), 0x5A210000, 20, 0x30, len(name), 0x20) + name, d)
    return out + block(0x7B, 0x4000, b"")


@pytest.mark.parametrize("codec, solid", [(b"\x21", True), (b"\x21", False), (b"\0", True)])
def test_a_7z_download(app, neon, tmp_path, codec, solid):
    p = tmp_path / "Neon Bomber-21110-1-2-1755000000.7z"
    p.write_bytes(seven({"../../evil.txt": b"no", "archive/pc/mod/neon_set.archive": open(neon, "rb").read(), "C:\\x\\..\\readme.txt": b"hello"}, codec, b"\x18" if codec != b"\0" else b"", solid))
    o, = app.do_import({"path": str(p)})["outfits"]
    assert o["name"] == "Neon Bomber" and o["path"].startswith(os.path.join(app.folder, "imports")) and len(app.outfit_info(o["id"])["pieces"]) == 3
    p.write_bytes(p.read_bytes()[:-3000])
    with pytest.raises(outfits.OutfitError, match="Download it again"):
        app.do_import({"path": str(p)})


@pytest.mark.skipif(not any("tar" in os.path.basename(c[0]) for c in sevenzip.openers()), reason="nothing here opens a .rar")
def test_a_rar_download(app, neon, tmp_path):
    p = tmp_path / "Neon Bomber.rar"
    p.write_bytes(rar({"archive/pc/mod/neon_set.archive": open(neon, "rb").read(), "readme.txt": b"hello"}))
    o, = app.do_import({"path": str(p)})["outfits"]
    assert o["name"] == "Neon Bomber" and len(app.outfit_info(o["id"])["pieces"]) == 3


def test_a_rar_that_nothing_opens(app, tmp_path, monkeypatch):
    monkeypatch.setattr(sevenzip, "openers", lambda: [])
    p = tmp_path / "x.rar"
    p.write_bytes(b"Rar!")
    with pytest.raises(outfits.OutfitError, match="Unpack it first"):
        app.do_import({"path": str(p)})


def test_the_unpacker_is_there_for_every_system():
    at = os.path.join(os.path.dirname(red.__file__), "native")
    for n, magic in (("unpack_win64.dll", b"MZ"), ("libunpack_linux64.so", b"\x7fELF"), ("libunpack_linux_arm64.so", b"\x7fELF"), ("libunpack_mac.dylib", b"\xca\xfe\xba\xbe")):
        with open(os.path.join(at, n), "rb") as f:
            assert f.read(4).startswith(magic)
    r = subprocess.run([sys.executable, "-c", "from junkyard import red; print(red._kraken(bytes([0xcc, 6]) + b'abc', 3))"], capture_output=True, text=True, cwd=os.path.dirname(at.rsplit(os.sep, 1)[0]), check=False)
    assert "b'abc'" in r.stdout, r.stderr


# --- the names and icons that a mod's maker wrote ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def dressed_up(tmp_path_factory):
    """A download as Nexus has them: the archive, ArchiveXL's list beside it, TweakXL's in a folder of its own."""
    top = tmp_path_factory.mktemp("named")
    p = rf.archive(str(top / "neon.archive"), rf.neon_with_names())
    z = str(top / "Neon Bomber-21110-1-2-1755000000.zip")
    with zipfile.ZipFile(z, "w") as f:
        f.write(p, "archive/pc/mod/neon.archive")
        f.writestr("archive/pc/mod/neon.archive.xl", rf.LISTS)
        f.writestr("r6/tweaks/someone/neon.yaml", rf.TWEAKS)
    return z


def test_a_mods_own_names_and_icons(app, dressed_up):
    o, = app.do_import({"path": dressed_up})["outfits"]
    rows = {p["mesh"]: p for p in app.outfit_info(o["id"])["pieces"]}
    j, c, b = rows["Neon jacket"], rows["Cargo pants"], rows["Moon boot"]  # what they are known by stays, or a mod's settings would be lost
    assert (j["name"], c["name"], b["name"]) == ("Night City Bomber", "Street Cargos", "Moon Walkers")
    assert {v["id"]: (v["name"], v.get("icon", False)) for v in j["variants"]} == {"black_red": ("Red", True), "white": ("White", True), "satin": ("Satin", False)}
    assert {v["id"]: (v["name"], v.get("icon", False)) for v in c["variants"]} == {"grey": ("Grey", True), "khaki": ("Khaki", False), "camo": ("Camo", False)}
    assert j["icon"] and c["icon"] and not b["icon"]
    x = app.open(o["id"])
    from PIL import Image
    import io
    got = {v: np.asarray(Image.open(io.BytesIO(x.icon("Neon jacket", v))).convert("RGB")).reshape(-1, 3).mean(0) for v in ("black_red", "white")}
    assert got["black_red"][0] > 200 > 80 > got["black_red"][1] and got["white"].min() > 220
    assert Image.open(io.BytesIO(x.icon("Cargo pants"))).size == (64, 64) and x.icon("Neon jacket", "satin") is None and x.icon("Moon boot") is None
    men = {p["mesh"]: p["name"] for p in x.pieces("m")}
    assert men["Neon jacket, for men"] == "Night City Bomber"


def test_without_its_lists_a_mod_goes_by_its_files(tmp_path):
    p = rf.archive(str(tmp_path / "neon.archive"), rf.neon_with_names())
    assert [r["name"] for r in outfits.OpenOutfit(p).pieces("f")] == ["Neon jacket", "Cargo pants", "Moon boot"]
    (tmp_path / "neon.archive.xl").write_text(rf.LISTS)  # says where, not what
    (tmp_path / "somebody else.yaml").write_text(rf.TWEAKS)
    assert [r["name"] for r in outfits.OpenOutfit(p).pieces("f")] == ["Neon jacket", "Cargo pants", "Moon boot"]
    (tmp_path / "neon.yaml").write_text(rf.TWEAKS)
    assert [r["name"] for r in outfits.OpenOutfit(p).pieces("f")] == ["Night City Bomber", "Street Cargos", "Moon Walkers"]


def test_lists_that_make_no_sense_cost_nothing(tmp_path):
    p = rf.archive(str(tmp_path / "neon.archive"), rf.neon_with_names())
    rnd = random.Random(5)
    for _ in range(25):
        t = list(rf.TWEAKS)
        for _ in range(rnd.randint(1, 40)):
            t[rnd.randrange(len(t))] = rnd.choice("{}[]:-&*!|>'\"# \n$(")
        (tmp_path / "neon.yaml").write_text("".join(t))
        assert len(outfits.OpenOutfit(p).pieces("f")) == 3


def test_what_items_are_called_together():
    from junkyard import labels
    assert labels.common(["Bomber (Red)", "Bomber (Black)"]) == "Bomber" and labels.rest("Bomber (Red)", "Bomber") == "Red"
    assert labels.common(["Red Street Bomber", "Black Street Bomber"]) == "Street Bomber" and labels.rest("Red Street Bomber", "Street Bomber") == "Red"
    assert labels.common(["The Fox", "The Hound"]) == "" and labels.rest("The Fox", "") == "The Fox"
    assert labels.common(["Mox Top - Neon Pink", "Mox Top - Neon Green"]) == "Mox Top - Neon"


def test_the_small_yaml_reader():
    from junkyard import plainyaml
    d = plainyaml.load(rf.TWEAKS)
    assert d["Items.neon_jacket_black_red"]["statModifiers"] == ["Quality.IconicItem"] and d["Items.neon_jacket_black_red"]["appearanceSuffixes"] == ["itemsFactoryAppearanceSuffix.Gender"]
    assert d["Items.neon_cargo_$(color)"]["$instances"][1] == {"color": "khaki", "part": "not_there"} and d["Items.neon_cargo_$(color)"]["icon"]["atlasPartName"] == "$(part)"
    assert plainyaml.load("a: &x [1, 'b: c', \"d\\u00e9\"]\nb: *x\nc:\n- d: 1\n  e: 2\n-  f\ng: |\n  one\n   two\nh: >-\n  one\n  two # not a comment\ni: it's # a comment\n") == {
        "a": ["1", "b: c", "dé"], "b": ["1", "b: c", "dé"], "c": [{"d": "1", "e": "2"}, "f"], "g": "one\n two", "h": "one two # not a comment", "i": "it's"}
    assert plainyaml.load("") == "" and plainyaml.load("just text") == "just text" and plainyaml.load("a: {b: [c") == {"a": {"b": ["c"]}}
