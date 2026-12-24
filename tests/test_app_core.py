"""The real-mesh swap: wardrobe data, model writer, fitting, pictures."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(__file__))
import kits_fixture as kf  # noqa: E402
import part_fixture as pf  # noqa: E402

from junkyard import atlas, body, fitting, kits, meshopt, part, skeleton, slots, source  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "data")


# --- wardrobe data --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("first", ["model", "hides"])
def test_kits_show_the_picture(first):
    k = kits.Kits(kf.sample(first))
    assert k.base("98a3197b").id == "aa000001" and k.base("CC000001").id == "aa000001" and k.base("12345678") is None
    pieces = k.pieces(["98a3197b"])
    assert pieces == [kf.nm(kf.HOODIE), kf.nm(kf.HOODIE_ALT)]  # not the invisible one
    before = list(k.lines)
    done = k.show_picture(pieces)
    assert done["kits"] == 2 and done["variants"] == 3 and done["items"] == 3 and done["wear"] == 3
    assert len(k.lines) == len(before) and all(len(a) == len(b) for a, b in zip(before, k.lines))  # values only
    again = kits.Kits(k.xml)
    sx = kits.swap_hex
    text = "\n".join(k.lines[again.kits["aa000002"].first:again.kits["aa000002"].last])
    assert sx(kits.COLOUR) in text and sx(kits.SURFACE) in text and kits.WEAR_PLAIN in text and kits.WEAR_CLOTH not in text
    assert again.kits["98a3197b"].look == again.kits["31b04eab"].look == "00000000"
    # the body's and legs' bits are cleared; the invisible variant and other garments stay as they were
    assert done["skin_lists"] == 6
    kit = again.kits["aa000001"]
    lines = k.lines[kit.first:kit.last]
    at = next(i for i, x in enumerate(lines) if sx(kf.NONE) in x)
    lo = next(i for i in range(at, 0, -1) if "0x612D31EA" in lines[i])
    assert "f" * 64 in "\n".join(lines[lo:]) and "f" * 64 not in "\n".join(lines[:lo])
    other = again.kits["aa000003"]
    assert before[other.first:other.last + 1] == k.lines[other.first:other.last + 1]
    assert again.kits["dd000001"].look == "f0f0f0f0"


def test_kits_that_inherit_their_hide_list():
    k = kits.Kits(kf.sample())
    done = k.show_picture(k.pieces(["dd000001"]))
    assert done["skin_lists"] == 0 and done["skin_inherited"] == 1


def test_kits_in_the_other_byte_order():
    text = kf.sample()
    pieces = [kf.nm(kf.HOODIE), kf.nm(kf.HOODIE_ALT)]
    for p in pieces + [kf.NONE]:
        text = text.replace(kits.swap_hex(p), p)
    assert not kits.Kits(text).wearers(pieces)  # what a wrong guess would give: nothing
    k = kits.Kits.of(text, pieces)
    assert k.show_picture(pieces)["variants"] == 3 and k.xml.count(f">{kits.COLOUR}<") == 3 and k.xml.count(f">{kits.WEAR}<") == 3
    same = kits.Kits.of(kf.sample(), pieces)
    assert same.show_picture(pieces)["variants"] == 3 and same.xml.count(kits.swap_hex(kits.COLOUR)) == 3


def test_kits_refuse_another_file():
    with pytest.raises(kits.KitError):
        kits.Kits("<a>\n</a>")


# --- the model writer -----------------------------------------------------------------------------------------------

def a_mesh(n=40, m=30, bones=None):
    p, nr, uv, f = pf._tube(n, m, 0.25, -0.5, 0.7)
    bones = bones or [f"SKEL_Spine{i}" for i in range(4)] + ["SKEL_Pelvis", "SKEL_Head", "SKEL_L_Thigh"]
    k = len(p)
    rng = np.random.default_rng(1)
    bi = np.zeros((k, 8), np.int64)
    bi[:, :3] = rng.integers(0, len(bones), (k, 1)) + [0, 1, 2]
    bi %= len(bones)
    w = np.zeros((k, 8))
    w[:, :3] = np.sort(rng.random((k, 3)) + 0.05, 1)[:, ::-1]
    return part.Mesh(p, nr / np.linalg.norm(nr, axis=1, keepdims=True), uv, bi, w / w.sum(1, keepdims=True), bones, f)


@pytest.mark.parametrize("levels,eight,shader", [(1, True, 0xD5ED50F4), (2, True, 0xD5ED50F4), (1, False, 0xEA8D09D0)])
def test_a_mesh_reads_back_from_the_part(levels, eight, shader):
    data, virt = pf.make(levels=levels, weights8=eight, shader=shader)
    m = a_mesh()
    v, ph = part.write(data, virt, m)
    for lv in range(levels):
        got = part.read_mesh(v + ph, len(v), lv)
        assert np.abs(got["positions"] - m.positions).max() < 1e-4 and np.abs(got["uvs"] - m.uvs).max() < 1e-4
        assert (got["normals"] * m.normals).sum(1).min() > 0.999
        assert sorted(map(tuple, np.sort(got["faces"], 1))) == sorted(map(tuple, np.sort(m.faces, 1)))
        assert got["bone_hashes"] == sorted(part.joaat(b) for b in m.bones)
        w = got["bone_weight"]
        assert (w.sum(1) == 255).all() and w.shape[1] == (8 if eight else 4)
        # every weight is on the right bone
        want = np.zeros((len(m.positions), len(m.bones)))
        np.add.at(want, (np.arange(len(want))[:, None], m.bone_index), m.bone_weight)
        have = np.zeros_like(want)
        col = {part.joaat(b): i for i, b in enumerate(m.bones)}
        to = np.array([col[h] for h in got["bone_hashes"]])
        np.add.at(have, (np.arange(len(want))[:, None], to[got["bone_index"]]), w / 255)
        assert np.abs(want - have).max() < 0.006
    # orientation is kept: a face's normal points the way its vertices' do
    p, f = got["positions"], got["faces"]
    fn = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    assert ((fn * got["normals"][f[:, 0]]).sum(1) > 0).mean() > 0.99


def test_the_part_keeps_the_games_rules():
    data, virt = pf.make(levels=2)
    m = a_mesh()
    v, ph = part.write(data, virt, m)
    r, t = part.Resource(v + ph, len(v)), part.Resource(data, virt)
    dr = r.drawables()[0]
    lo, hi = m.positions.min(0), m.positions.max(0)
    assert np.allclose(r.floats(dr + 0x30, 3), lo + [0, 0, 1], atol=1e-4) and np.allclose(r.floats(dr + 0x40, 3), hi + [0, 0, 1], atol=1e-4)
    at, n = part.geometry_boxes(r, dr)
    assert n == 2 and np.allclose(r.floats(at, 3), lo, atol=1e-4) and np.allclose(r.floats(at + 0x50 + 16, 3), hi, atol=1e-4)
    for (_, _, a), (_, _, b) in zip(part.geometries(r), part.geometries(t)):
        base = {s: off for s, off, *_ in b.slots}
        now = {s: off for s, off, *_ in a.slots}
        for w in range(1, 23):  # each tagged word still names the same stream and multiple
            x, y = t.u32(b.vdata + 4 * w), r.u32(a.vdata + 4 * w)
            assert (x == 0) == (y == 0)
            if x:
                off = (x >> 8) + 64
                s = max((o, s) for s, o in base.items() if o <= off)[1]
                k = (off - base[s]) // b.nverts
                assert (y >> 8) + 64 == now[s] + k * a.nverts and x & 0xFF == y & 0xFF
    assert part._blocks(len(ph), 0xFFFF0000) == part._blocks(len(data) - virt, 0xFFFF0000)


def test_the_part_refuses_what_the_game_cannot_take():
    data, virt = pf.make()
    m = a_mesh()
    big = part.Mesh(np.zeros((40000, 3)), np.zeros((40000, 3)), np.zeros((40000, 2)), np.zeros((40000, 8), int), np.zeros((40000, 8)), m.bones, m.faces)
    with pytest.raises(part.PartError, match="points"):
        part.write(data, virt, big)
    with pytest.raises(part.PartError, match="no model"):
        part.write(bytes(4096), 2048, m)
    with pytest.raises(part.PartError, match="not plain cloth"):
        part.plain_image(*pf.make(shader=0x379EFCEF))


def test_material_and_name():
    data, virt = pf.make(name="aaa_full")
    out = part.plain_image(part.rename(data, virt, part.joaat("aaa_full"), part.joaat("bbb_full")), virt)
    assert out.count(np.array([part.joaat("bbb_full")], "<u4").tobytes(), 0, virt) == 1
    assert out.count(part.NO_TEXTURE.to_bytes(8, "little")) == 4 and out.count(part.NO_TEXTURE_32.to_bytes(4, "little")) == 4
    with pytest.raises(part.PartError, match="own name"):
        part.rename(data, virt, 0x99999999, 1)


def test_simplify_and_meshlets():
    p, _, uv, f = pf._tube(120, 80)
    got = meshopt.simplify(p, f, uv, [1, 1], 2000)
    assert 1000 < len(got) <= 2000 and got.max() < len(p)
    ml = meshopt.meshlets(p, f)
    assert sum(len(t) for _, t in ml) == len(f) and all(len(v) <= 128 and len(t) <= 128 for v, t in ml)


# --- pictures -------------------------------------------------------------------------------------------------------

def test_atlas_moves_every_texture_with_its_colours():
    rng = np.random.default_rng(0)
    parts = []
    for i, (w, h) in enumerate([(256, 256), (512, 128), (4, 4)]):
        img = np.zeros((h, w, 4), np.uint8)
        img[..., 3] = 255
        yy, xx = np.mgrid[0:h, 0:w]
        img[..., 0], img[..., 1], img[..., 2] = 60 * (i + 1), (xx * 255 // max(w - 1, 1)), (yy * 255 // max(h - 1, 1))
        if w == 4:
            img[..., 1:3] = 90
        q = rng.random((60, 2)) * 0.5 + 0.2 + (3 if i == 1 else 0)  # the second lies three repeats away
        parts.append(atlas.Part(img, None, 1.0, q, np.arange(60).reshape(-1, 3), 0.3))
    colour, normal, uv, facts = atlas.build(parts, 512)
    assert colour.shape == (512, 512, 3) and (normal == [128, 128, 255]).all()
    for pt, new in zip(parts, uv):
        assert new.min() >= 0 and new.max() <= 1
        a = pt.colour[np.clip((pt.uvs[:, 1] % 1 * pt.colour.shape[0]).astype(int), 0, None), (pt.uvs[:, 0] % 1 * pt.colour.shape[1]).astype(int), :3].astype(int)
        b = colour[np.clip((new[:, 1] * 512).astype(int), 0, 511), np.clip((new[:, 0] * 512).astype(int), 0, 511)].astype(int)
        assert np.abs(a - b).max() <= 14


def test_atlas_keeps_repeats():
    img = np.zeros((64, 64, 4), np.uint8)
    img[..., 3] = 255
    img[:, :32, 0] = 255  # left half red
    uv = np.array([[0.1, 0.1], [2.9, 0.1], [0.1, 0.9], [2.9, 0.9]])  # one island across three repeats
    colour, _, (new,), _ = atlas.build([atlas.Part(img, None, 1.0, uv, np.array([[0, 1, 2], [1, 3, 2]]), 1.0)], 512)
    line = colour[int((new[0, 1] + new[2, 1]) / 2 * 512), int(new[0, 0] * 512):int(new[1, 0] * 512), 0] > 127
    assert (np.diff(line.astype(int)) != 0).sum() == 5  # red, black, red, black, red, black


# --- fitting --------------------------------------------------------------------------------------------------------

VRC = os.path.join(DATA, "bones", "vrc", "Outfit.fbx")


@pytest.mark.parametrize("who", ["lucia", "jason"])
def test_a_top_fits_the_body(who):
    o = source.load(VRC)
    b = body.stand_in(who)
    p = fitting.prepare(o, b, "Top")
    lm = b.landmarks
    assert p.positions[:, 1].max() < lm.heights["head"] and p.positions[:, 1].min() > lm.heights["knee"]
    d = fitting.surface_of(b).closest(p.positions)[2]
    assert ((d < -0.0005) & (d > -0.05)).mean() < 0.01  # nothing left in the skin
    # sleeves follow the arms, the front the spine
    main = np.array(p.bones)[p.bone_index[:, 0]]
    far = np.abs(p.positions[:, 0]) > b.landmarks.shoulder_width * 0.5 + 0.12
    assert far.any() and all("Arm" in x or "arm" in x for x in main[far])
    left = p.positions[:, 0] > 0.3
    assert all("_L_" in x for x in main[left])


def test_finished_pieces_go_into_a_part():
    b = body.stand_in("lucia")
    p = fitting.prepare(source.load(VRC), b, "Top", fitting.Adjust.of({"inside": "yes"}))
    colour, surface, done, facts = fitting.finish([p], 512, {"+hi": 4000, "": 1500, "+lo": 500})
    assert colour.shape == (512, 512, 3)
    n = [len(done[0].levels[k].faces) for k in ("+hi", "", "+lo")]
    assert n[0] <= 4000 and n[1] <= 1500 and n[2] <= 520 and n[0] >= n[1] >= n[2] > 100
    data, virt = pf.make()
    for m in done[0].levels.values():
        part.write(data, virt, m)


def test_adjusting_by_hand():
    b = body.stand_in("lucia")
    o = source.load(VRC)
    a = fitting.prepare(o, b, "Top", fitting.Adjust.of({"follow_body": False}))
    c = fitting.prepare(o, b, "Top", fitting.Adjust.of({"follow_body": False, "up": 0.1, "size": 1.2}))
    assert np.isclose(np.ptp(c.positions[:, 0]), 1.2 * np.ptp(a.positions[:, 0]))
    mid = lambda p: (p.positions.min(0) + p.positions.max(0)) / 2  # noqa: E731
    assert np.allclose(mid(c) - mid(a), [0, 0.1, 0], atol=1e-6)
    assert fitting.Adjust.of({"size": 99}).size == 3


def test_bone_names_of_vrchat_rigs():
    B = skeleton.Bone
    rows = [("Hips", (0, .8, 0), None), ("Spine", (0, .9, 0), "Hips"), ("Chest", (0, 1.0, 0), "Spine"), ("Neck", (0, 1.2, 0), "Chest"), ("Head", (0, 1.26, 0), "Neck")]
    for s, x in (("Left", 1), ("Right", -1)):
        rows += [(f"{s} shoulder", (.02 * x, 1.17, 0), "Chest"), (f"{s} arm", (.1 * x, 1.16, 0), f"{s} shoulder"), (f"{s} elbow", (.3 * x, 1.16, 0), f"{s} arm"),
                 (f"{s} wrist", (.5 * x, 1.16, 0), f"{s} elbow"), (f"{s} leg", (.07 * x, .76, 0), "Hips"), (f"{s} knee", (.07 * x, .42, 0), f"{s} leg"),
                 (f"{s} ankle", (.07 * x, .08, 0), f"{s} knee")]
    rows += [("Hood_01", (0, 1.15, -.05), "Chest"), ("Ribbon_L", (.07, .7, 0), "Left leg")]
    bones = [B(n, np.array(p, float), q) for n, p, q in rows]
    got = body.bone_map(bones, body.stand_in("lucia"), lambda y: y * 1.25 - 1)
    want = {"Hips": "SKEL_Pelvis", "Neck": "SKEL_Neck1", "Head": "SKEL_Head", "Left arm": "SKEL_L_UpperArm", "Left elbow": "SKEL_L_Forearm",
            "Right wrist": "SKEL_R_Hand", "Left leg": "SKEL_L_Thigh", "Left knee": "SKEL_L_Calf", "Right ankle": "SKEL_R_Foot",
            "Left shoulder": "SKEL_L_Clavicle", "Ribbon_L": "SKEL_L_Thigh"}
    assert {k: got[k] for k in want} == want
    assert got["Hood_01"] == got["Chest"] and got["Chest"].startswith("SKEL_Spine")


# --- shape sliders, materials, Blender ------------------------------------------------------------------------------

def test_shape_sliders_and_the_way_to_blender_and_back(tmp_path):
    from junkyard import outfits
    a = outfits.OpenOutfit(os.path.join(DATA, "shapes.fbx"))
    d = a.details("Top")
    assert {x["name"]: x["start"] for x in d["shapes"]} == {"Breast_Big": 0.0, "Long": pytest.approx(0.4, abs=1e-3)} and [m["name"] for m in d["materials"]] == ["Cloth", "Trim"]
    o = a.load("Top")
    big = a.edited("Top", "", None, {"Breast_Big": 1.0, "Long": 0.0}, {}, "")
    move = big.positions - o.positions
    assert np.allclose(move[np.abs(move).max(1) > 1e-6], [0, 0, 0.05], atol=1e-4)  # forward, in this app's axes
    assert (o.positions[np.abs(move).max(1) > 1e-6][:, 1] > 1.1 - 1e-4).all()
    low = a.edited("Top", "", None, {}, {}, "")  # as the outfit sets it: 40 % longer
    assert np.isclose(low.positions[:, 1].min(), o.positions[:, 1].min() - 0.04, atol=1e-4)
    hid = a.edited("Top", "", None, {}, {"Trim": {"hide": True}}, "")
    assert 0 < len(hid.faces) < len(o.faces) and set(hid.face_material) == {0}
    # saved for Blender and imported again: the same piece
    at = tmp_path / "top.glb"
    at.write_bytes(a.model_glb(["Top"]))
    b = outfits.OpenOutfit(str(at))
    r = b.load("Top")
    assert [m["name"] for m in b.details("Top")["materials"]] == ["Cloth", "Trim"] and b.pieces()[0]["slot"] == a.pieces()[0]["slot"]
    assert len(r.faces) == len(o.faces) and set(r.skin) == set(o.skin) and {x.name for x in r.bones} == {x.name for x in o.bones}
    key = lambda x: np.round(np.column_stack([x.positions[x.faces].mean(1), *[x.skin[n][x.faces].mean(1) for n in sorted(x.skin)]]), 4)  # noqa: E731
    assert np.allclose(np.array(sorted(map(tuple, key(r)))), np.array(sorted(map(tuple, key(o)))), atol=2e-3)
    assert set(r.shapes) == set(o.shapes) and np.isclose(r.shape_start["Long"], 0.4, atol=1e-3)
    assert np.isclose(b.edited("Top", "", None, {"Breast_Big": 1.0, "Long": 0.0}, {}, "").positions[:, 2].max(), big.positions[:, 2].max(), atol=1e-4)


def test_a_dye_keeps_light_and_dark():
    from junkyard import outfits
    img = np.zeros((8, 8, 4), np.uint8)
    img[..., 3], img[:, 4:, :3] = 255, 220
    img[0, 0, 3] = 0
    red = outfits.dyed(img, "#ff0000")
    assert red[0, 7, 0] > 230 and red[0, 7, 1] == 0 and red[0, 1, 0] == 0 and red[0, 0, 3] == 0
    assert (outfits.dyed(img, "#ff0000", 0.0) == img).all() and outfits.dyed(img, None) is img
    black = np.full((8, 8, 4), 20, np.uint8)
    black[..., 3] = 255
    assert outfits.dyed(black, "#ffffff")[0, 0, 0] > 50  # a black cloth takes some colour
    grey = np.full((8, 8, 4), 128, np.uint8)
    assert outfits.dyed(grey, None, light=0.5)[0, 0, 0] > 150 > 100 > outfits.dyed(grey, None, light=-0.5)[0, 0, 0]


def test_a_garment_the_game_moves_by_itself():
    data, virt = pf.make()
    assert not part.simulated(data, virt)
    r = part.Resource(data, virt)
    g = part.geometries(r)[0][2]
    off = next(o for s, o, *_ in g.slots if s == 20)
    tied = bytearray(data)
    tied[g.vdata + off + 2] = 0x40  # above the 12 bits of a bone's number
    assert part.simulated(bytes(tied), virt)
    more = bytearray(data)
    spare = next(o for o in range(0x18, 0x50, 8) if more[o:o + 8] == bytes(8))
    more[spare:spare + 8] = (part.PBASE + 16).to_bytes(8, "little")
    assert part.simulated(bytes(more), virt)


def test_hair_hides_the_leads_own():
    """Under a full-head mask the game draws no hair; its request for no lashes, brows, teeth or eyes goes. A variant that asks for nothing can't."""
    face = kf.nm("masksnovelty_fr1_046_full")
    other = kf.nm("masksnovelty_fr1_050_full")
    head = (("0xC31870ED", "f" * 64),)
    k = kits.Kits(kf.xml([kf.record("aa00000a", variants=[kf.variant("Base", face, hides=head, asks=["0x612D31EA", "0x90E97AD8", "0xB7D41D28", "0x337B1E77"]),
                                                          kf.variant("0x0CA9532A", face, hides=head, asks=["0x12345678", "0x23456789"])]),
                          kf.record("aa00000b", variants=[kf.variant("Base", other, hides=head, asks=[])])]))
    k.show_picture([face, other])
    assert "f" * 64 not in k.xml  # and her face shows
    assert k.hide_hair([face]) == {"asked": 2, "silent": 0} and k.hide_hair([other]) == {"asked": 0, "silent": 1}
    rows = [x.strip() for x in k.xml.split("\n") if x.strip().startswith("<Item>0x")]
    assert rows == ["<Item>0x612D31EA</Item>", "<Item>0x90E97AD8</Item>", "<Item>0x612D31EA</Item>", "<Item>0x612D31EA</Item>", "<Item>0x12345678</Item>", "<Item>0x612D31EA</Item>"]


def test_hair_has_a_slot():
    for n in ("Hair", "hair_front", "Hair Base", "twintail", "Pony Tail", "前髪", "後ろ髪", "ツインテール"):
        assert slots.by_name(n)[0] == "Hair", n
    for n in ("Hair Pin", "hair ribbon", "HairClip", "髪飾り", "ヘアピン", "Tail"):
        assert slots.by_name(n)[0] != "Hair", n
    assert slots.rank_types("Hair", "Hair") == ["masksnovelty"]


@pytest.mark.parametrize("who", ["lucia", "jason"])
def test_hair_sits_on_the_skull(who, tmp_path):
    import hair_fixture
    b = body.stand_in(who)
    p = fitting.prepare(source.load(hair_fixture.write(str(tmp_path / "Twintail.glb"))), b, "Hair")
    h = fitting.head_of(b)
    assert 0 < p.positions[:, 1].max() - h["top"] < 0.03  # on the head, although the avatar's is half as big again
    up = b.positions[:, 1] > h["joint"][1] + (h["top"] - h["joint"][1]) * 0.8
    d = fitting.surface_of(b).closest(p.positions)[2]
    assert up.any() and (d[p.positions[:, 1] < b.landmarks.heights["shoulders"]] > -0.002).all()
    assert set(p.bones) == {"SKEL_Head", "SKEL_Neck1", "SKEL_Spine3"}
    w = np.zeros((len(p.positions), 3))
    for k in range(p.bone_index.shape[1]):
        w[np.arange(len(w)), p.bone_index[:, k]] += p.bone_weight[:, k]
    head = w[:, p.bones.index("SKEL_Head")]
    assert head[p.positions[:, 1] > h["joint"][1]].min() > 0.99 and head[p.positions[:, 1].argmin()] < 0.7


def test_spare_bones():
    b = body.stand_in("lucia")
    b.bones = [*b.bones, skeleton.Bone("SEC_Loose", np.zeros(3), "SKEL_Spine3"), skeleton.Bone("SEC_Loose_End", np.zeros(3), "SEC_Loose")]
    assert [x.name for x in b.spare() if x.name.startswith("SEC_")] == ["SEC_Loose", "SEC_Loose_End"] and not {"SKEL_Spine3", "SKEL_ROOT"} & {x.name for x in b.spare()}
