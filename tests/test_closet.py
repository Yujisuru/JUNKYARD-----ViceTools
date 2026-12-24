"""All kinds of clothes fit the leads: close where they were close on the avatar, over each other, and with the skin under them left out."""
import dataclasses
import json
import os
import sys

import numpy as np
import pytest
from scipy.cluster.vq import kmeans2
from scipy.spatial import cKDTree

from junkyard import align, body, build, cover, deform, fitting, game, kits, part, poses, server, source

sys.path.insert(0, os.path.dirname(__file__))
import fake_game  # noqa: E402
import kits_fixture as kf  # noqa: E402

from . import closet_fixture as closet  # noqa: E402
from .test_poses import like_the_games  # noqa: E402

BODY, LEGS = cover.LAYERS[:2]


@pytest.fixture(scope="module")
def her():
    return regioned(like_the_games("lucia"))


def regioned(b):
    """The skin cut into regions as the game's is: patches all over, each layer with numbers of its own."""
    top, head = b.positions[:, 1] > -0.13, b.positions[:, 1] >= 0.5
    b.region = np.zeros(len(b.positions), np.int64)
    for i, (m, k) in enumerate(((top & ~head, 180), (~top, 160))):
        c, at = kmeans2(b.positions[m], k, minit="++", seed=2, iter=8)
        number = np.empty(k, int)
        number[np.argsort(c[:, 1] * 3 + c[:, 0])] = np.arange(k)
        b.region[m] = i * 256 + 1 + number[at]
    b.region[head] = 2 * 256 + 1
    return b


def off(b, p):
    return fitting.surface_of(b).closest(p.positions)[2] * 1000


@pytest.mark.parametrize("name, most", [("tight top", 12), ("turtleneck", 14), ("leggings", 8), ("stockings", 8), ("swimsuit", 10)])
def test_tight_clothes_lie_on_the_skin(her, name, most):
    o, slot, _ = closet.piece(name), *closet.CLOSET[name][1:]
    p = fitting.prepare(o, her, slot)
    d = off(her, p)
    assert p.info["body"]["tight"] > 0.5 and np.median(d) < most and np.percentile(d, 90) < 2.2 * most and (d < -0.3).mean() < 0.002
    if name == "leggings":  # and before, they were lined up by the bones alone
        b = align.fit_bones(o.positions, o.bones, o.skin, o.landmarks(), her.landmarks, 0)
        assert np.percentile(np.abs(fitting.surface_of(her).closest(b.positions)[2]), 90) * 1000 > 2 * np.percentile(d, 90)


@pytest.mark.parametrize("name", ["loose trousers", "tee", "coat", "skirt"])
def test_loose_clothes_stay_loose(her, name):
    p = fitting.prepare(closet.piece(name), her, closet.CLOSET[name][1])
    d = off(her, p)
    assert p.info["body"]["tight"] < 0.6 and np.median(d) > 15 and (d < -0.3).mean() < 0.002


def test_on_jason_too():
    b = like_the_games("jason")
    for name in ("leggings", "tight top"):
        d = off(b, fitting.prepare(closet.piece(name), b, closet.CLOSET[name][1]))
        assert np.median(d) < 14 and (d < -0.3).mean() < 0.002


def test_the_avatar_worked_out_from_its_clothes():
    o = closet.piece("leggings")
    p, f, w, facts = deform.avatar_of([o], o.landmarks(), o.bones)
    ap, af = closet.avatar()[:2]
    d = np.abs(fitting.Surface(ap, af).closest(p)[2])
    leg = (p[:, 1] < o.landmarks().heights["hips"]) & (p[:, 1] > 0.15)
    assert np.median(d[leg]) < 0.006 and np.isfinite(p).all()


def test_what_is_worn_over_something_goes_over_it(her):
    inner = fitting.prepare(closet.piece("tight top"), her, "Top")
    outer = fitting.prepare(closet.piece("coat"), her, "Jacket", under=[inner])
    assert outer.info["over"] == [inner.name]
    s = fitting.Surface(inner.positions, inner.faces)
    q = np.concatenate([outer.positions, outer.positions[outer.faces].mean(1)])
    pt, n, d, _, _ = s.closest(q)
    straight = np.abs(((q - pt) * n).sum(1)) > 0.9 * np.linalg.norm(q - pt, axis=1)
    assert (straight & (d < -0.0004) & (d > -0.012)).mean() < 0.002
    thick = fitting.clothed(her, [inner])
    assert np.linalg.norm(thick.positions - her.positions, axis=1).max() > 0.004 and len(thick.positions) == len(her.positions)


def test_hidden_skin_leaves_no_hole(her):
    for name, layer, least in (("leggings", LEGS, 60), ("tight top", BODY, 40)):
        p = fitting.prepare(closet.piece(name), her, closet.CLOSET[name][1])
        c = cover.covered(her, p)
        h = cover.hidden(her, c)
        assert len(h[layer]) >= least and set(h) == {BODY, LEGS}
        gone = cover.gone(her, [h])
        assert gone.sum() > 500
        # hands, feet and the face are never touched
        lm = her.landmarks.heights
        y = her.positions[her.faces[gone]][:, :, 1]
        assert y.max() < lm["neck"] + 0.02 and y.min() > lm["feet"] - 0.03
        for pose in ("", "bent", "sit"):  # every bit of skin that is gone has cloth near it, whatever she does
            x = poses.of_piece(p, her, pose)
            d = cKDTree(np.concatenate([x, x[p.faces].mean(1)])).query(poses.of_body(her, pose)[her.faces[gone]].mean(1))[0]
            assert d.max() < 0.05, (name, pose)


def test_open_and_see_through_cloth_hides_nothing(her):
    p = fitting.prepare(closet.piece("leggings"), her, "Leggings")
    assert p.solid.all()
    net = dataclasses.replace(p, solid=np.zeros(len(p.faces), bool))
    assert not cover.covered(her, net).any()
    skirt = fitting.prepare(closet.piece("skirt"), her, "Trousers, shorts or skirt")
    assert len(cover.hidden(her, cover.covered(her, skirt))[LEGS]) < 40


def garments(her):
    """What garments of the game would hide: everything above, below or between some heights."""
    rng, out = np.random.default_rng(4), []
    for i, layer in enumerate((BODY, LEGS)):
        rows = [r for r in np.unique(her.region) if r // 256 == i]
        y = {r: her.positions[her.region == r].mean(0) for r in rows}
        lo, hi = min(v[1] for v in y.values()), max(v[1] for v in y.values())
        for _ in range(12):
            a, b = sorted(rng.uniform(lo, hi, 2))
            side = rng.uniform(0.1, 0.5)
            out.append((layer, {r % 256 - 1 for r in rows if a < y[r][1] < b or abs(y[r][0]) > side}))
    return out


@pytest.fixture(scope="module")
def worn(her):
    return garments(her)


@pytest.mark.parametrize("order", cover.ORDERS)
def test_the_games_own_garments_tell_how_lists_are_written(her, worn, order):
    lists = [(layer, cover.text_of(bits, order)) for layer, bits in worn]
    got, facts = cover.order_of(lists, her)
    assert got == order, facts
    assert all(set(np.nonzero(cover.bits_of(t, order))[0]) == b for (_l, t), (_m, b) in zip(lists, worn))


def test_lists_that_tell_nothing(her):
    rng = np.random.default_rng(1)
    noise = [(BODY, rng.integers(0, 256, 32, np.uint8).tobytes().hex()) for _ in range(40)]
    assert cover.order_of(noise, her)[0] is None and cover.order_of(noise[:2], her)[0] is None
    assert cover.order_of(noise, like_the_games())[0] is None


def far(layer, bits):
    return ['                <_0x3B7601DE n="1">', "                  <Item>", f"                    <_0x6098A50E>{layer}</_0x6098A50E>", '                    <_0x063FA3F2 n="1">', "                      <Item>",
            "                        <_0x6098A50E>2</_0x6098A50E>", f'                        <_0x063FA3F2 hex="1">{bits}</_0x063FA3F2>', "                      </Item>", "                    </_0x063FA3F2>", "                  </Item>",
            "                </_0x3B7601DE>"]


def test_the_wardrobe_data_gets_the_new_lists():
    boots = "0xBF1F8F5F"
    v = kf.variant("Base", kf.nm(kf.SHORTS), hides=((LEGS, "0" * 48 + "f" * 16), (boots, "a" * 64)))
    v = v[:-1] + far(LEGS, "c" * 64) + v[-1:]
    text = kf.xml([kf.record("ee000001", variants=[v]), kf.record("c679fde8", "ee000001", "c0c0c0c0")])
    name = kf.nm(kf.SHORTS)
    same, less = "0" * 48 + "f" * 14 + "00", "0" * 62 + "ff"
    for hides, legs, shaft in ((None, "0" * 64, "a" * 64), ({LEGS: same}, same, "a" * 64), ({LEGS: less}, less, "0" * 64), ({}, "0" * 64, "0" * 64)):
        k = kits.Kits(text)
        done = k.show_picture([name], hides=hides)
        assert dict(k.lists())[LEGS] == legs and dict(k.lists())[boots] == shaft
        assert "c" * 64 not in k.xml and len(k.xml) == len(text) and done["skin_lists"] >= 2 and done["hidden"] == (legs != "0" * 64)


def test_regions_are_read_from_a_part():
    from . import part_fixture
    data, virt = part_fixture.make()
    p, r = part.regions(data, virt)
    m = part.read_mesh(data, virt)["positions"]
    assert len(p) == len(m) and (r == 0x20).all() and np.allclose(p, np.stack([m[:, 0], m[:, 2], -m[:, 1]], 1), atol=1e-5)


def test_the_real_thing_if_it_is_here():
    at = "/mnt/user-data/uploads/AVL3D_1_Sol_Paraiso_-_Sio_ver1_0.unitypackage"
    if not os.path.isfile(at):
        pytest.skip("not here")
    b = like_the_games()
    p = fitting.prepare(source.load(at, "1-a.Bikini.Tops"), b, "Bra or bikini top")
    assert np.median(off(b, p)) < 9 and json.dumps(p.info)


def test_from_the_window_to_the_game(tmp_path, monkeypatch):
    """The lead's skin with its regions out of the game's files, the skin left out in the window, and the lists in the mod."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    b = regioned(body.stand_in("lucia"))
    extra = [kf.record(f"ab{i:06x}", variants=[kf.variant("Base", kf.nm(f"plain_{i}"), hides=((layer, cover.text_of(bits, "low")),))]) for i, (layer, bits) in enumerate(garments(b))]
    folder = fake_game.make(str(tmp_path / "game"), ("lucia",), {"lucia": b.region}, extra)
    g = game.Game(folder, os.path.join(os.path.dirname(__file__), "fake_vicerpf.py"), str(tmp_path / "cache"))
    g.build_names()
    got = g.body("lucia")
    assert (got.region % 256 > 0).mean() > 0.8 and (got.region == b.region)[got.region > 0].mean() > 0.999
    app = server.App(str(tmp_path / "data"))
    app.game, app.bodies = g, {"lucia": got}
    p = fitting.prepare(closet.piece("tight top"), got, "Top")
    monkeypatch.setattr(app, "prepared", lambda s, worn=None: p)
    monkeypatch.setattr(app, "_fit_key", lambda s, worn: s["mesh"] + str(s.get("adjust")))
    s = {"outfit": "x", "mesh": "top", "who": "lucia", "adjust": {}}
    hides = app.covers(s, [])
    assert len(hides[BODY]) > 30 and not app.covers({**s, "adjust": {"hide_skin": False}}, [])
    whole, less = app.body_glb("lucia"), app.body_glb("lucia", "", [s])
    assert len(less) < len(whole)
    said = []
    for wants, there in ((hides, True), ({}, False)):
        mod = str(tmp_path / ("mod" + str(there)))
        rep = build.build(g, [build.Job("Top", "lucia", ["98a3197b"], p, hides=wants)], mod, lambda f, t: said.append(t), side=128, bodies={"lucia": got})
        for where in ("character_kits_streamed.zmt.xml", "character_kits_streamed.rpf/player_story000_00.zkit.xml"):
            with open(os.path.join(mod, "packs.rpf/packs/base/data", where), encoding="utf-8") as f:
                k = kits.Kits(f.read())
            want = cover.text_of(hides[BODY], "low") if there else "0" * 64
            assert sum(t == want for layer, t in k.lists() if layer == BODY) >= 1
        assert (rep.swaps[0]["changed"]["hidden"] > 0) == there


@pytest.mark.parametrize("name", ["skirt", "long skirt"])
def test_what_hangs_over_the_thighs_goes_with_them(her, name):
    """The avatar's skirt hangs on its hips alone: sitting, the thighs would go straight through it."""
    o = closet.piece(name)
    hips = np.zeros((len(o.positions), 1), np.float32)
    joint = next(b.name for b in o.bones if "hip" in b.name.lower())
    o.skin = {joint: hips[:, 0] + 1}
    p = fitting.prepare(o, her, closet.CLOSET[name][1])
    x, skin = poses.of_piece(p, her, "sit"), poses.of_body(her, "sit")
    thigh = her.landmarks.limbs["leg", "L"]
    hem = p.positions[:, 1] < thigh[0][1][1] - 0.12
    front = hem & (p.positions[:, 2] > np.median(p.positions[:, 2]))
    assert front.sum() > 50 and (x[front, 1] - p.positions[front, 1]).mean() > 0.08  # the lap lifts it
    top = skin[(np.abs(her.positions[:, 1] - thigh[0][1][1] + 0.2) < 0.03)]
    assert x[front, 2].max() > top[:, 2].max() - 0.02
