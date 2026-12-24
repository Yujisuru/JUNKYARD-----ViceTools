import json
import math
import os
import struct
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from junkyard import align, bake, casp, cli, dbpf, garment, geom, gltf, s4images, simspart, vicemod

from . import fixtures as fx

S4TK = os.environ.get("JUNKYARD_S4TK", "")  # the test/data folder of a clone of sims4toolkit/models
HAVE_S4TK = os.path.isdir(S4TK)


# --- real files from the S4TK test data ---------------------------------------------------------
@pytest.mark.skipif(not HAVE_S4TK, reason="S4TK test data not here")
def test_real_packages():
    p = dbpf.Package(f"{S4TK}/packages/InternalCompression.package")
    (e,) = p.live()
    assert e.compression == 0xFFFF and p.read(e)[:4] == b"STBL" and len(p.read(e)) == e.mem_size
    p = dbpf.Package(f"{S4TK}/packages/DeletedRecord.package")
    assert p.entries[0].deleted and not p.live()
    p = dbpf.Package(f"{S4TK}/packages/CompleteTrait.package")
    assert dbpf.Key(0x00B2D882, 0, 0x0B3417C01CCD98FE) in [e.key for e in p.live()]
    with pytest.raises(dbpf.PackageError):
        dbpf.Package(f"{S4TK}/packages/CorruptHeader.package")


@pytest.mark.skipif(not HAVE_S4TK, reason="S4TK test data not here")
def test_real_dst_matches_dxt():
    dst = open(f"{S4TK}/images/LB-DST.dds", "rb").read()
    dxt = open(f"{S4TK}/images/LB-DXT.dds", "rb").read()
    assert s4images.unshuffle_dst(dst)[128:] == dxt[128:]
    assert np.array_equal(s4images.decode(dbpf.DST, dst), s4images.decode(dbpf.DST, dxt))


# --- Sims 4 formats ------------------------------------------------------------------------------
def test_refpack_roundtrip_literal():
    # literal-only RefPack: header 10 FB, size, then a 0xE0+ run and a 0xFC terminator
    payload = b"abcdefgh" * 3
    body = bytes([0xE0 | ((len(payload) - 4) >> 2)]) + payload[:((len(payload) - 4) >> 2 << 2) + 4]
    data = bytes([0x10, 0xFB]) + len(payload).to_bytes(3, "big") + body + bytes([0xFC])
    assert dbpf.refpack_decompress(data) == payload


def test_rle2_and_lrle_decode():
    tex = fx.sims_texture(64, 128)
    dds = s4images.decode(0, s4images._dds_header(64, 128, b"DXT5", 64 * 128) + fx.dxt5_blocks(tex))
    a = s4images.decode(dbpf.RLE2, fx.rle2(tex))
    assert np.array_equal(a[..., :3][tex[..., 3] > 0], dds[..., :3][tex[..., 3] > 0])
    assert (a[..., 3][tex[..., 3] == 0] == 0).all()
    b = s4images.decode(dbpf.LRLE, fx.lrle_v2(tex))
    assert np.array_equal(b, tex)


def test_dst1_unshuffle():
    from PIL import Image
    import io
    img = fx.sims_texture(32, 32)[..., :3]
    bio = io.BytesIO()
    Image.fromarray(img).save(bio, "DDS", pixel_format="DXT1")
    d = bio.getvalue()
    n = (len(d) - 128) // 8
    blocks = np.frombuffer(d[128:128 + 8 * n], np.uint8).reshape(n, 8)
    dst = bytearray(d[:128])
    dst[84:88] = b"DST1"
    dst += blocks[:, :4].tobytes() + blocks[:, 4:].tobytes()
    assert s4images.unshuffle_dst(bytes(dst))[128:128 + 8 * n] == d[128:128 + 8 * n]


@pytest.mark.parametrize("version", [40, 46, 50, 52])
def test_casp_versions(version):
    keys = [dbpf.Key(dbpf.DST, 0, 1), dbpf.Key(dbpf.GEOM, 0, 2), dbpf.Key(dbpf.LRLE, 0, 3)]
    data = fx.casp_resource(version, "Ünïcode Top", keys, [(0, [1])], diffuse=2, shadow=0)
    p = casp.parse(data)
    assert p.walked, p.note
    assert p.name == "Ünïcode Top" and p.body_type == 6 and p.body_name == "Top"
    assert p.mesh_keys() == [(0, keys[1])] and p.diffuse_key() == keys[2]
    assert "female" in p.who


def test_casp_unknown_version_falls_back():
    keys = [dbpf.Key(dbpf.GEOM, 0, 2), dbpf.Key(dbpf.RLE2, 0, 3)]
    data = bytearray(fx.casp_resource(52, "Future", keys, [(0, [0])], diffuse=1))
    struct.pack_into("<I", data, 0, 99)  # a layout this tool doesn't know
    p = casp.parse(bytes(data))
    assert p.mesh_keys()[0][1] == keys[0] and p.diffuse_key() == keys[1]


def test_geom_reads():
    pos, nrm, uv, faces = fx.sims_top(8, 4)
    for v in (0x0C, 0x0D, 0x0E):
        m = geom.parse(fx.geom_resource(pos, nrm, uv, faces, version=v))
        assert np.allclose(m.positions, pos) and np.allclose(m.uvs[0], uv) and np.array_equal(m.faces, faces)


@pytest.mark.parametrize("kind", ["lrle", "rle2", "dds"])
def test_package_part(tmp_path, kind):
    path = str(tmp_path / "top.package")
    src = fx.sims_package(path, image_kind=kind)
    pk = [dbpf.Package(path)]
    infos = simspart.list_parts(pk)
    assert len(infos) == 1 and infos[0].part.name == "Test Stripy Top"
    part = simspart.load(pk)
    assert part.lod == 0 and part.mesh.vertex_count == len(src["pos"])
    on = src["texture"][..., 3] > 0
    diff = np.abs(part.texture[..., :3].astype(int) - src["texture"][..., :3].astype(int))[on]
    assert diff.mean() < 6  # DXT5 loses a little
    info = simspart.export(part, str(tmp_path / "exp"))
    prims = gltf.read(info["files"][0])
    assert len(prims) == 1 and np.allclose(prims[0].positions, part.mesh.positions)


def test_recolour_without_mesh(tmp_path):
    keys = [dbpf.Key(dbpf.GEOM, 0, 0xEE), dbpf.Key(dbpf.LRLE, 0, 0xEF)]
    data = fx.casp_resource(46, "Recolour", keys, [(0, [0])], diffuse=1)
    path = str(tmp_path / "rc.package")
    with open(path, "wb") as f:
        f.write(fx.package([(dbpf.Key(dbpf.CASP, 0, 1), data), (keys[1], fx.lrle_v2(fx.sims_texture(16, 16)))]))
    with pytest.raises(simspart.PartError, match="recolour"):
        simspart.load([dbpf.Package(path)])


# --- GTA VI side ---------------------------------------------------------------------------------
def test_garment_and_bake(tmp_path):
    fx.sims_package(str(tmp_path / "top.package"))
    fx.gta_garment(str(tmp_path / "garment"))
    g = garment.load(str(tmp_path / "garment"))
    assert g.presets == {0: "1a2b3c4d"} and "ttdb_peds_t.ttpf" in g.stores
    part = simspart.load([dbpf.Package(str(tmp_path / "top.package"))])
    gpos, gfaces = g.positions_faces()
    fit = align.fit(part.mesh.positions, gpos)
    assert fit.turn == 180
    spos = align.apply(fit.matrix, part.mesh.positions)
    res = bake.bake(gpos, gfaces, g.uv(1), spos, part.mesh.faces, part.mesh.uvs[0], part.texture, (256, 256), 0.05)
    assert res.covered > 0.95
    # the red disc must land on the front of the garment (-Z), the green square on the back
    red = (res.point_rgba[:, 0] > 150) & (res.point_rgba[:, 1] < 80)
    green = (res.point_rgba[:, 1] > 150) & (res.point_rgba[:, 0] < 80)
    assert red.sum() > 50 and green.sum() > 20
    assert res.points[red, 2].mean() < -0.1 and res.points[green, 2].mean() > 0.1
    # pattern placement: uv * scale + translation spans [0, 1]
    uv1 = g.uv(1)
    mapped = uv1 * np.array(res.scale) + np.array(res.translation)
    assert np.allclose(mapped.min(0), 0, atol=1e-6) and np.allclose(mapped.max(0), 1, atol=1e-6)


def test_closest_point_on_triangle():
    a = np.array([[0.0, 0, 0]] * 4)
    b = np.array([[1.0, 0, 0]] * 4)
    c = np.array([[0.0, 1, 0]] * 4)
    p = np.array([[0.2, 0.2, 1.0], [-1, -1, 0], [2, -0.5, 0], [1, 1, 0]])
    bc = bake.closest_on_triangles(p, a, b, c)
    pts = a * bc[:, :1] + b * bc[:, 1:2] + c * bc[:, 2:3]
    assert np.allclose(pts, [[0.2, 0.2, 0], [0, 0, 0], [1, 0, 0], [0.5, 0.5, 0]])


# --- vicerpf mod ---------------------------------------------------------------------------------
def _apply(xml_path: str, patch: dict) -> ET.Element:
    """Apply a patch with ElementTree, for the subset of XPath the patch uses (absolute, [n], [@key])."""
    root = ET.parse(xml_path).getroot()
    for op in patch["patches"]:
        path = op["xpath"].lstrip("/").split("/", 1)[1]
        els = root.findall(path)
        assert len(els) == 1, op["xpath"]
        if "set" in op:
            assert (els[0].text or "").strip() == op["expect"]
            els[0].text = op["set"]
        else:
            els[0].append(ET.fromstring(op["add"]))
    return root


def _params(rec: ET.Element) -> dict:
    out = {}
    for lst in rec:
        for it in lst:
            n = it.find("Name")
            if n is None:
                continue
            out[(lst.tag, int(n.text, 16), int(it.find("Index").text), int(it.find("_0xAADEB53E").text))] = it.find("Value").text
    return out


@pytest.mark.parametrize("layout", ["hashmap", "bucket"])
def test_preset_patch(tmp_path, layout):
    xml = str(tmp_path / "lib.xml")
    fx.library_xml(xml, "1a2b3c4d", layout)
    th = vicemod.name64("v2g_test")
    params = vicemod.pattern_params(th, (0.5, 0.25), (-0.1, 0.0), [0, 1])
    patch, rep = vicemod.preset_patch(xml, "1a2b3c4d", params)
    assert rep["subs"] == [0, 1]
    assert rep["set"] == 1 and rep["added"] == len(params) - 1  # opacity of sub 0 was there
    root = _apply(xml, patch)
    recs = [v for v in root.iter() if v.find("_0x1652FCE8") is not None]
    mine = [r for r in recs if any((it.findtext("Value") == "2.5") for it in r.find("_0x1652FCE8"))][0]
    got = _params(mine)
    J = vicemod.joaat
    assert got[("_0x0F208402", J("tintablepatternmap"), 255, 1)] == str(th)
    assert got[("_0x1652FCE8", J("tintablepatternscale"), 1, 0)] == "0.25"
    assert got[("_0x1652FCE8", J("tintablepatternopacity"), 255, 0)] == "1"
    assert got[("_0xFC24D9C5", J("tintablepatterntint"), 0, 1)] == "0"
    other = [r for r in recs if r is not mine][0]
    assert len(list(other.find("_0x1652FCE8"))) == 1  # the other preset is left alone


def test_cli_end_to_end(tmp_path, capsys):
    fx.sims_package(str(tmp_path / "top.package"), casp_version=52, image_kind="rle2")
    fx.gta_garment(str(tmp_path / "garment"))
    fx.library_xml(str(tmp_path / "lib.xml"))
    assert cli.main(["list", "-v", str(tmp_path / "top.package")]) == 0
    out = str(tmp_path / "bake")
    assert cli.main(["bake", "--package", str(tmp_path / "top.package"), "--garment", str(tmp_path / "garment"),
                     "--out", out, "--size", "256"]) == 0
    rep = json.load(open(os.path.join(out, "bake.json")))
    assert rep["coverage"] > 0.9 and rep["alignment"]["turn_degrees"] == 180
    mods = str(tmp_path / "mods")
    assert cli.main(["mod", "--bake", os.path.join(out, "bake.json"), "--store", "data/ttdb/peds/ttdb_peds_t.ttpf",
                     "--name", "stripy top", "--out", mods, "--library-xml", str(tmp_path / "lib.xml"),
                     "--library-entry", "data.rpf/data/dynamic_art/clothing_matlib.zpso"]) == 0
    png = os.path.join(mods, "stripy-top", "data", "ttdb", "peds", "ttdb_peds_t.ttpf", "v2g_stripy_top.png")
    assert os.path.exists(png)
    man = json.load(open(os.path.join(mods, "stripy-top", "vicerpf-mod.json")))
    assert man["name"] == "stripy-top" and man["build"] == "1.0.2.1"
    assert sorted(man["files"]) == ["data.rpf/data/dynamic_art/clothing_matlib.zpso.patch.json",
                                    "data/ttdb/peds/ttdb_peds_t.ttpf/v2g_stripy_top.png"]
    pj = os.path.join(mods, "stripy-top", "data.rpf", "data", "dynamic_art", "clothing_matlib.zpso.patch.json")
    patch = json.load(open(pj))
    assert patch["patches"] and all("xpath" in p for p in patch["patches"])


# --- VRChat / FBX / Unity packages -------------------------------------------------------------------
from junkyard import fbx, source, unitypkg  # noqa: E402

FBXD = os.path.join(os.path.dirname(__file__), "data", "fbx")


@pytest.mark.parametrize("name", ["unity.fbx", "blender_axes.fbx"])
def test_fbx_matches_blenders_gltf(name):
    """Blender exported one scene as glTF and as FBX with two axis settings: the FBX reader must give the
    glTF's positions and UVs (same axes, metres, UVs top-down) and front faces at +Z."""
    from scipy.spatial import cKDTree
    ref = gltf.read(os.path.join(FBXD, "reference.glb"))
    rp = np.concatenate([p.positions for p in ref])
    ruv = np.concatenate([p.uvs[0] for p in ref])
    sc = fbx.load(open(os.path.join(FBXD, name), "rb").read())
    (m,) = sc.meshes
    assert m.materials == ["Front", "Back"] and m.textures == ["front.png", "back.png"]
    d, _ = cKDTree(np.hstack([rp, ruv])).query(np.hstack([m.positions, m.uvs]))
    assert d.max() < 1e-5
    centres = m.positions[m.faces].mean(1)
    assert centres[m.face_material == 0, 2].mean() > 0.05 > centres[m.face_material == 1, 2].mean()


def test_fbx_rejects_ascii(tmp_path):
    p = tmp_path / "a.fbx"
    p.write_bytes(b"; FBX 7.4.0 project file\nFBXHeaderExtension:  {\n")
    with pytest.raises(fbx.FbxError, match="ASCII"):
        fbx.load(p.read_bytes())


def test_unity_package_materials(tmp_path):
    path = str(tmp_path / "o.unitypackage")
    fx.unity_package(path)
    pkg = unitypkg.Package(path)
    mesh = pkg.meshes()[0]
    t, how = pkg.texture_for(mesh, "Top_Front", None)
    assert t.path.endswith("Top_Front_Black.png") and "import settings" in how
    t, how = pkg.texture_for(mesh, "Body", None)  # by name, URP-style _BaseMap
    assert t.path.endswith("Body.png") and "same name" in how
    with pytest.raises(source.SourceError, match="--object"):
        source.load(path)  # body, top and skirt: must pick
    o = source.load(path, "Top")
    assert len(o.textures) == 2 and o.texture_names[0].endswith("Top_Front_Black.png")
    w = source.load(path, "Top", material="Top_Front_White")
    assert w.texture_names == ["Assets/CoolOutfit/Textures/Top_Front_White.png"]
    assert w.textures[0][32, 32, 0] > 200  # white


def test_unity_prefab_variants(tmp_path):
    path = str(tmp_path / "o.unitypackage")
    fx.unity_package(path, prefabs=True)
    pkg = unitypkg.Package(path)
    assert [os.path.basename(p.path) for p in pkg.prefabs()][0] == "(Outfit) 01 White.prefab"
    o = source.load(path, "Top")  # the first prefab; its slots are back-first, but they pair up by name
    assert "01 White" in o.notes[0]
    assert o.texture_names[0].endswith("Top_Front_White.png") and o.texture_names[1].endswith("Top_Back_White.png")
    b = source.load(path, "Top", variant="02 black")
    assert b.texture_names[0].endswith("Top_Front_Black.png")
    with pytest.raises(unitypkg.UnityPackageError, match="Variants:"):
        source.load(path, "Top", variant="purple")
    f = source.load(path, "Top", variant="front only")  # the back's material is invisible in Unity
    assert len(f.faces) < len(o.faces) and any("invisible" in n for n in f.notes)
    k = source.load(path, "Top", skip_material="back")
    assert len(k.faces) == len(f.faces) and any("--skip-material" in n for n in k.notes)
    listing = source.describe(path)
    assert "Colour variants (--variant): (Outfit) 01 White" in listing and "Top_Front -> Top_Front_White.mat" in listing


def test_hardware_names():
    assert source.is_hardware("Metal Silver") and source.is_hardware("ZipperPull") and source.is_hardware("x", "Gold")
    assert not source.is_hardware("Parker Edge n Tag") and not source.is_hardware("String Ribbon")
    assert not source.is_hardware("GoldenTop") and not source.is_hardware("Top_Front_White")


def test_normalize_weights():
    W = np.array([[1.0, 1.0, 0.5, 0.25, 0.2, 0.05],  # 3.0 over six bones
                  [0.5, 0.5, 0, 0, 0, 0],  # already fine
                  [0, 0, 0, 0, 0, 0.0005]], np.float32)  # only a negligible weight
    out, fixed = fbx.normalize_weights(W, 4)
    assert fixed == 1
    assert np.allclose(out[0], np.array([1, 1, 0.5, 0.25, 0, 0]) / 2.75)
    assert np.allclose(out[1], [0.5, 0.5, 0, 0, 0, 0]) and not out[2].any()


def test_accessory_bones_do_not_count():
    B = skeleton.Bone
    bones = [B("Hips", np.array([0, 0.8, 0.0]), None), B("Spine", np.array([0, 0.9, 0.0]), "Hips"),
             B("Chest", np.array([0, 1.0, 0.0]), "Spine"), B("Neck", np.array([0, 1.15, 0.0]), "Chest"),
             B("Head", np.array([0, 1.22, 0.0]), "Neck"),
             B("Necklace.B.001_end", np.array([0, 1.05, 0.1]), "Chest"), B("Hair_Neck", np.array([0, 1.12, 0.0]), "Head"),
             B("Skirt_Hips.L", np.array([0.1, 0.7, 0.0]), "Hips")]
    lm = skeleton.landmarks(bones)
    assert lm.found["neck"] == ["Neck"] and lm.found["head"] == ["Head"]


def test_arm_length_follows_the_bones():
    B = skeleton.Bone

    def body(names, hips, legx, shx, shy, elbow):
        p, ul, ll, ft, ua, fa, nk, hd = names
        out = [B(p, np.array([0, hips, 0.0]), None), B(nk, np.array([0, shy + 0.05, 0.0]), p),
               B(hd, np.array([0, shy + 0.12, 0.0]), nk)]
        for sgn, side in ((1, "L"), (-1, "R")):
            out += [B(ul.format(side), np.array([sgn * legx, hips, 0.0]), p),
                    B(ll.format(side), np.array([sgn * legx, hips * 0.55, 0.0]), ul.format(side)),
                    B(ft.format(side), np.array([sgn * legx, 0.08, 0.0]), ll.format(side)),
                    B(ua.format(side), np.array([sgn * shx, shy, 0.0]), p),
                    B(fa.format(side), np.array([sgn * elbow[0], elbow[1], 0.0]), ua.format(side))]
        return out

    src = body(["Hips", "Upper_leg.{}", "Lower_leg.{}", "Foot.{}", "Upper_arm.{}", "Lower_arm.{}", "Neck", "Head"],
               0.8, 0.08, 0.1, 1.1, (0.3, 1.1))  # T-pose, upper arm 0.2 long
    d = 0.3 / math.sqrt(2)
    dst = body(["SKEL_Pelvis", "SKEL_{}_Thigh", "SKEL_{}_Calf", "SKEL_{}_Foot", "SKEL_{}_UpperArm", "SKEL_{}_Forearm",
                "SKEL_Neck1", "SKEL_Head"], 1.0, 0.1, 0.18, 1.44, (0.18 + d, 1.44 - d))  # 45 deg, 0.3 long
    pos = np.array([[0.3, 1.1, 0.0], [0.0, 0.95, 0.0]])  # the left elbow; the chest
    skin = {"Lower_arm.L": np.array([1.0, 0.0]), "Hips": np.array([0.0, 1.0])}
    f = align.fit_bones(pos, src, skin, skeleton.landmarks(src), skeleton.landmarks(dst), turn=0)
    a = f.info["arms"]["L"]
    assert abs(a["length_scale"] - 1.5) < 1e-6 and abs(a["turned"] - 45) < 0.5
    anchor_x = 0.1 * f.info["width_scale"]
    assert np.allclose(f.positions[0], [anchor_x + d, 1.44 - d, 0], atol=1e-4)


def test_vrchat_top_onto_garment(tmp_path):
    path = str(tmp_path / "o.unitypackage")
    fx.unity_package(path)
    fx.gta_garment(str(tmp_path / "garment"))
    o = source.load(path, "Top")
    g = garment.load(str(tmp_path / "garment"))
    gpos, gfaces = g.positions_faces()
    fit = align.fit(o.positions, gpos)
    res = bake.bake(gpos, gfaces, g.uv(1), align.apply(fit.matrix, o.positions), o.faces, o.uvs, o.textures,
                    (256, 256), 0.06, s_face_tex=o.face_tex)
    pink = (res.point_rgba[:, 0] > 200) & (res.point_rgba[:, 2] > 100) & (res.point_rgba[:, 1] < 80)
    assert res.covered > 0.9 and pink.sum() > 100
    assert res.points[pink, 2].mean() < -0.05  # the front texture's band is on the garment's front


def test_obj_and_glb_sources(tmp_path):
    pos, nrm, uv, faces = fx.sims_top(16, 6)
    tex = fx.sims_texture(64, 128)
    from PIL import Image
    Image.fromarray(tex).save(tmp_path / "t.png")
    with open(tmp_path / "o.mtl", "w") as f:
        f.write("newmtl cloth\nmap_Kd t.png\n")
    with open(tmp_path / "o.obj", "w") as f:
        f.write("mtllib o.mtl\no Top\nusemtl cloth\n")
        for p in pos:
            f.write("v %f %f %f\n" % tuple(p))
        for t in uv:
            f.write("vt %f %f\n" % (t[0], 1 - t[1]))
        for a, b, c in faces + 1:
            f.write(f"f {a}/{a} {b}/{b} {c}/{c}\n")
    o = source.load(str(tmp_path / "o.obj"))
    assert len(o.faces) == len(faces) and o.textures[0].shape == tex.shape
    corner_uv = o.uvs[o.faces[0]]
    assert np.allclose(corner_uv, uv[faces[0]], atol=1e-5)
    w = gltf.Writer()
    w.add_mesh("Top", pos, faces, [uv], png=simspart.png_bytes(tex))
    w.save(str(tmp_path / "o.glb"))
    g = source.load(str(tmp_path / "o.glb"))
    assert np.array_equal(g.textures[0], tex) and np.allclose(g.uvs, uv)


# --- lining up by bones ---------------------------------------------------------------------------
from junkyard import skeleton  # noqa: E402

BONED = os.path.join(os.path.dirname(__file__), "data", "bones")


@pytest.mark.parametrize("names,key,side,want", [
    (["mixamorig:LeftArm", "mixamorig:LeftForeArm", "mixamorig:LeftShoulder"], "upperarm", "L", "mixamorig:LeftArm"),
    (["mixamorig:LeftUpLeg", "mixamorig:LeftLeg"], "lowerleg", "L", "mixamorig:LeftLeg"),
    (["J_Bip_L_UpperArm", "J_Bip_L_LowerArm"], "upperarm", "L", "J_Bip_L_UpperArm"),
    (["UpperArm_R", "UpperArm_L", "UpperArm_Twist_L"], "upperarm", "L", "UpperArm_L"),
    (["Thigh.L", "Thigh.R"], "upperleg", "R", "Thigh.R"),
    (["左腕", "右腕", "Upper_Arm.左"], "upperarm", "L", "Upper_Arm.左"),
    (["RB_L_ArmRoll", "SKEL_L_UpperArm", "MH_L_Elbow"], "upperarm", "L", "SKEL_L_UpperArm"),
    (["RB_Pelvis", "SKEL_Pelvis", "MH_L_HipSide"], "hips", "", "SKEL_Pelvis"),
    (["SKEL_L_Calf", "RB_L_Thigh03", "SKEL_L_Thigh"], "upperleg", "L", "SKEL_L_Thigh"),
])
def test_bone_names(names, key, side, want):
    bones = [skeleton.Bone(n, np.zeros(3), None) for n in names]
    hits = skeleton.find(bones, key, side)
    assert hits and hits[0].name == want


def test_skeletons_from_files():
    g = garment.load(os.path.join(BONED, "gta", "garment.glb"))
    assert g.presets and list(g.presets.values()) == ["8337d622"]  # from SixNG-style material extras
    lm = skeleton.landmarks(g.bones)
    assert abs(lm.angle("L") - 45) < 0.5 and abs(lm.angle("R") - 45) < 0.5
    assert lm.arms["L"][0][0] < 0  # facing -Z, the ped's left is at -X
    o = source.load(os.path.join(BONED, "vrc", "Outfit.fbx"))
    sl = o.landmarks()
    assert abs(sl.angle("L")) < 0.5 and set(sl.heights) >= {"feet", "knee", "hips", "shoulders", "neck", "head"}
    assert "UpperArm.L" in o.skin and o.skin["UpperArm.L"].max() == 1


def _score(g, o, sp):
    gp, gf = g.positions_faces()
    r = bake.bake(gp, gf, g.uv(1), sp, o.faces, o.uvs, o.textures, (192, 192), 0.08, s_face_tex=o.face_tex)
    p, c = r.points, r.point_rgba.astype(int)
    sleeve = np.abs(p[:, 0]) > 0.24
    yellow = (c[:, 0] > 200) & (c[:, 1] > 150) & (c[:, 2] < 80)
    red = (c[:, 0] > 200) & (c[:, 1] < 60) & (c[:, 2] < 60)
    blue = (c[:, 2] > 200) & (c[:, 0] < 60)
    front, back = (~sleeve) & (p[:, 2] < -0.1), (~sleeve) & (p[:, 2] > 0.1)
    return yellow[sleeve].mean(), red[front].mean(), blue[back].mean(), r.distance_p95


def test_bone_fit_tpose_outfit_onto_apose_garment():
    """A T-posed VRChat top onto an A-posed, taller GTA-style top: sleeves must land on sleeves."""
    g = garment.load(os.path.join(BONED, "gta", "garment.glb"))
    o = source.load(os.path.join(BONED, "vrc", "Outfit.fbx"))
    bf = align.fit_bones(o.positions, o.bones, o.skin, o.landmarks(), skeleton.landmarks(g.bones), 180)
    assert bf.info["arms"]["L"]["turned"] == pytest.approx(45, abs=0.5)
    sleeves, front, back, gap = _score(g, o, bf.positions)
    assert sleeves > 0.97 and front > 0.97 and back > 0.97 and gap < 0.05
    plain = align.fit_bones(o.positions, o.bones, o.skin, o.landmarks(), skeleton.landmarks(g.bones), 180,
                            match_arms=False)
    assert _score(g, o, plain.positions)[0] < sleeves - 0.05  # turning the arms is what puts sleeves on sleeves


def test_cli_picks_bone_fit(tmp_path):
    out = str(tmp_path / "b")
    assert cli.main(["bake", "--source", os.path.join(BONED, "vrc", "Outfit.fbx"), "--garment",
                     os.path.join(BONED, "gta", "garment.glb"), "--out", out, "--size", "128"]) == 0
    rep = json.load(open(os.path.join(out, "bake.json")))
    assert rep["alignment"]["method"] == "bones" and rep["coverage"] > 0.95
    assert rep["garment"]["presets"] == {"1000": "8337d622"}


# --- swapping a GTA VI garment for a VRChat piece --------------------------------------------------------------
from junkyard import donor as donor_mod  # noqa: E402
from junkyard import reshape, slots, swap  # noqa: E402

GTA_GARMENT = os.path.join(BONED, "gta", "garment.glb")
VRC_TOP = os.path.join(BONED, "vrc", "Outfit.fbx")


def test_donor_round_trip(tmp_path):
    path = fx.convert_donor(str(tmp_path), GTA_GARMENT)
    d = donor_mod.load(path)
    assert donor_mod.entry_path(path) == fx.DONOR_ENTRY
    d.save(str(tmp_path / "same.glb"), d.positions, d.normals)
    a, b = (donor_mod._parse_glb(open(x, "rb").read()) for x in (path, tmp_path / "same.glb"))
    assert a[0] == b[0] and a[1] == b[1]  # unmoved: the same JSON and the same binary bytes
    moved = d.positions + np.array([0.0, 0.1, 0.0])
    d.save(str(tmp_path / "moved.glb"), moved, d.normals)
    m = donor_mod.load(str(tmp_path / "moved.glb"))
    assert np.allclose(m.positions, moved, atol=1e-6)
    assert np.array_equal(m.faces, d.faces) and np.array_equal(m.uvs, d.uvs)
    assert m.prims[0].extras == {"drawable": 0, "geometry": 0} and m.prims[0].material == "drawable0_shader0"
    assert m.doc["accessors"][0]["min"][1] == pytest.approx(d.doc["accessors"][0]["min"][1] + 0.1, abs=1e-6)
    wp, wf, inv = d.weld()
    assert len(wp) < len(d.positions)  # the garment's vertices are split at its seams
    assert np.allclose(wp[inv], d.positions, atol=1e-5)


def test_frame_match_finds_turned_axes(tmp_path):
    gpos, _ = garment.load(GTA_GARMENT).positions_faces()
    gpos = gpos.astype(np.float64)
    lopsided = gpos + np.where(gpos[:, [0]] > 0.1, [0.0, 0.0, 0.04], 0.0)  # one side pushed forward
    turn = np.array([[-1.0, 0, 0], [0, 0, 1], [0, 1, 0]])  # mirrored and Z-up
    f = swap.match_frame(lopsided @ turn.T, lopsided)
    assert f.residual_mm < 0.01 and np.allclose(f.matrix, np.linalg.inv(turn))
    # a symmetric garment fits several ways: the plain one is taken
    d = donor_mod.load(fx.convert_donor(str(tmp_path), GTA_GARMENT))
    f = swap.match_frame(d.positions, gpos)
    assert f.residual_mm < 0.01 and np.allclose(f.matrix, np.eye(3))
    with pytest.raises(swap.SwapError, match="don't line up"):
        swap.match_frame(d.positions * 1.3, gpos)


def test_reshape_puts_the_donor_on_the_piece(tmp_path):
    d = donor_mod.load(fx.convert_donor(str(tmp_path), GTA_GARMENT))
    wp, wf, inv = d.weld()
    g = garment.load(GTA_GARMENT)
    o = source.load(VRC_TOP)
    bf = align.fit_bones(o.positions, o.bones, o.skin, o.landmarks(), skeleton.landmarks(g.bones), 180)
    piece = bf.positions.astype(np.float64)
    c = piece.mean(0)
    piece = (piece - c) * [1.2, 1.2, 1.2] + c - [0.0, 0.04, 0.0]  # a looser, longer piece than the donor
    before = reshape._Surface(piece, o.faces.astype(np.int64)).closest(wp)[1]
    r = reshape.reshape(wp, wf, piece, o.faces.astype(np.int64), max_inward=0.01)
    assert r.positions.shape == wp.shape
    assert (before < 0.01).mean() < 0.3 and r.info["on_piece"] > 0.8 and r.info["piece_covered"] > 0.8
    n0 = reshape.vertex_normals(wp, wf)
    assert (((r.positions - wp) * n0).sum(1) >= -0.01 - 1e-6).all()  # never more than 1 cm tighter
    nn = reshape.carry_normals(d.normals, inv, wp, r.positions, wf)
    assert np.allclose(np.linalg.norm(nn, axis=1), 1, atol=1e-6)


def test_slots_of_pieces():
    lm = skeleton.Landmarks({"feet": 0.08, "knee": 0.5, "hips": 0.9, "shoulders": 1.4, "neck": 1.48, "head": 1.6},
                            np.zeros(2), 0.36, 0.2, {}, {})
    cube = lambda y0, y1, w=0.3: np.array([[x, y, z] for x in (-w / 2, w / 2) for y in (y0, y1)  # noqa: E731
                                            for z in (-0.1, 0.1)])
    assert slots.place("1-a.Bikini.Tops", cube(1.1, 1.3), lm).slot == "Bra or bikini top"
    assert slots.place("2.Parker", cube(0.8, 1.4), lm).types[0] == "sweatshirtcrewneck"  # not a hoodie: the game still moves its hood, and the hair with it
    assert slots.place("3-b.Thigh Ribbon", cube(0.6, 0.7), lm).slot is None
    assert slots.place("Mesh_012", cube(0.0, 0.12), lm).slot == "Shoes"  # by body position
    assert slots.place("Mesh_013", cube(1.62, 1.85, 0.25), lm).slot == "Hat"
    assert slots.place("パンツ", cube(0.82, 0.95), lm).slot == "Underwear"  # VRChat "pants": by body
    assert slots.place("Pants", cube(0.1, 0.95), lm).slot == "Trousers, shorts or skirt"
    hat = slots.place("7.Hat", cube(1.6, 1.75, 0.55), lm)
    assert hat.types[0] == "hatsun"  # a wide brim


def test_slots_suggests_lucias_garments(tmp_path, capsys):
    sg = fx.save_garage(str(tmp_path / "sg"))
    c = slots.suggest(sg, "Sweater or hoodie", ["hoodiezip", "hoodiepullover"])
    assert [x.model for x in c] == ["hoodiezip_fr1_008", "hoodiezip_fr1_002", "hoodiepullover_fr1_003"]
    assert c[0].names == ["Baddie Zipped Hoodie", "Heat Zipped Hoodie"] and c[0].tested and not c[1].tested
    assert c[0].pattern == "hoodiezip_fr1_008_*+hi.zdd"
    path = str(tmp_path / "o.unitypackage")
    fx.unity_package(path, prefabs=True)
    assert cli.main(["slots", path, "--save-garage", sg]) == 0
    out = capsys.readouterr().out
    assert "Top: Top" in out and "Skirt: Trousers, shorts or skirt" in out


def test_cli_swap_writes_a_model_mod_and_a_print(tmp_path, capsys):
    path = fx.convert_donor(str(tmp_path / "donor"), GTA_GARMENT)
    mods = str(tmp_path / "mods")
    assert cli.main(["swap", "--source", VRC_TOP, "--donor", path, "--garment", GTA_GARMENT, "--name", "Test Top",
                     "--out", mods, "--size", "128"]) == 0
    out = capsys.readouterr().out
    assert "Slot: Top" in out and "donor tshirtcrewneck (Top)" in out
    root = os.path.join(mods, "test-top")
    model = os.path.join(root, *fx.DONOR_ENTRY.split("/"))
    m, d = donor_mod.load(model), donor_mod.load(path)
    assert np.array_equal(m.faces, d.faces) and np.array_equal(m.uvs, d.uvs)  # the same triangles
    assert np.abs(m.positions - d.positions).max() > 0.02  # and moved
    man = json.load(open(os.path.join(root, "vicerpf-mod.json")))
    assert man["files"] == [fx.DONOR_ENTRY]
    rep = json.load(open(os.path.join(mods, "test-top.junkyard", "swap.json")))
    assert rep["reshape"]["on_piece"] > 0.8 and rep["frame"]["residual_mm"] < 0.01
    bake_json = rep["print"]
    assert os.path.exists(bake_json)
    # the print goes into the same mod
    assert cli.main(["mod", "--bake", bake_json, "--store", "data/ttdb/test.ttpf", "--name", "Test Top",
                     "--out", mods]) == 0
    man = json.load(open(os.path.join(root, "vicerpf-mod.json")))
    assert fx.DONOR_ENTRY in man["files"] and any(f.endswith(".png") for f in man["files"])
