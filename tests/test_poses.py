"""Clothes move with the body: sleeves stay on the arms when they bend, whatever the skeleton's extra bones and the resting pose are."""
import numpy as np
import pytest

from junkyard import align, body, fitting, poses, skeleton, source
from junkyard.skeleton import Bone

from .test_junkyard import VRC_TOP


def like_the_games(who="lucia"):
    """The stand-in, made to be as the game's: arms held higher, elbows a little forward, and muscle bones beside the joints."""
    b = body.stand_in(who)
    want = {"arm": ((0.85, -0.53, 0.0), (0.83, -0.53, 0.18))}
    poses.POSES["_test"] = want
    moved = poses.turns(b, "_test")
    del poses.POSES["_test"]
    at = lambda x: moved[x.name][0] @ x.head + moved[x.name][1] if x.name in moved else np.array(x.head)  # noqa: E731
    bones = [Bone(x.name, at(x), x.parent) for x in b.bones]
    j = {x.name: x.head for x in bones}
    for s in "LR":
        bones += [Bone(f"BM_{s}_Forearm", (j[f"SKEL_{s}_Forearm"] + j[f"SKEL_{s}_Hand"]) / 2, f"SKEL_{s}_Forearm"),
                  Bone(f"BM_{s}_Calf", j[f"SKEL_{s}_Calf"] * 0.6 + j[f"SKEL_{s}_Foot"] * 0.4, f"SKEL_{s}_Calf"),
                  Bone(f"RB_{s}_Wrist01", j[f"SKEL_{s}_Hand"] * 0.8 + j[f"SKEL_{s}_Forearm"] * 0.2, f"SKEL_{s}_Forearm")]
    bones += [Bone("BM_Head", j["SKEL_Head"] + [0, 0.1, 0.03], "SKEL_Head")]
    return body.Body(who, bones, True, poses.bend(b.positions, b.bone_names, b.bone_index, b.bone_weight, moved), b.faces, b.bone_index, b.bone_weight, b.bone_names)


def test_only_real_joints_count():
    b = like_the_games()
    lm = b.landmarks
    assert [n for n, _ in lm.limbs["arm", "L"]] == ["SKEL_L_UpperArm", "SKEL_L_Forearm", "SKEL_L_Hand"]
    assert [n for n, _ in lm.limbs["leg", "R"]] == ["SKEL_R_Thigh", "SKEL_R_Calf", "SKEL_R_Foot", "SKEL_R_Toe0"]
    assert lm.found["head"] == ["SKEL_Head"] and np.allclose(lm.arms["L"][1], next(x.head for x in b.bones if x.name == "SKEL_L_Forearm"))


@pytest.mark.parametrize("make", [body.stand_in, like_the_games])
def test_sleeves_stay_on_the_arms(make):
    b = make("lucia")
    o = source.load(VRC_TOP)
    p = fitting.prepare(o, b, "Top")
    region = fitting._shares(b.bones)
    share = np.zeros(len(p.positions))
    for k in range(8):
        share += p.bone_weight[:, k] * np.array([region.get(n, 4) < 2 for n in p.bones])[p.bone_index[:, k]]
    sleeve = share > 0.9
    assert sleeve.sum() > 100
    # how far each sleeve point is from the place on the arm that it was next to
    surf = fitting.Regions(b, fitting.surface_of(b), np.eye(5)[np.where(p.positions[:, 0] > 0, 0, 1)])
    _, _, d, tri, bary = surf.closest(p.positions)
    for pose in poses.POSES:
        p2, b2 = poses.of_piece(p, b, pose), poses.of_body(b, pose)
        near = (bary[:, :, None] * b2[surf.whole.f[tri]]).sum(1)
        moved = np.abs(np.linalg.norm(p2 - near, axis=1) - np.abs(d))[sleeve]
        # the made-up outfit's sleeves are plain wide tubes, so inside a sharp elbow they come closer; before 0.16 this was 5 cm and more
        assert np.median(moved) < 0.012 and np.percentile(moved, 95) < 0.036, (pose, np.median(moved), np.percentile(moved, 95))
        assert not np.allclose(b2, b.positions) and np.isfinite(p2).all()


def test_each_part_of_an_arm_by_itself():
    """A forearm that isn't as long, or doesn't point the way, of the upper arm before it."""
    o, b = source.load(VRC_TOP), like_the_games()
    src, dst = o.landmarks(), b.landmarks
    src.limbs = {("arm", s): [*c, (f"hand {s}", c[1][1] + (c[1][1] - c[0][1]) * 0.8)] for s in "LR" for c in [src.limbs["arm", s][:2]]}
    o.bones += [Bone(f"hand {s}", src.limbs["arm", s][2][1], src.limbs["arm", s][1][0]) for s in "LR"]
    points = np.array([j for s in "LR" for _, j in src.limbs["arm", s]])
    want = np.array([j for s in "LR" for _, j in dst.limbs["arm", s]])
    names = [n for s in "LR" for n, _ in src.limbs["arm", s]]
    skin = {n: (np.arange(len(points)) == i).astype(float) for i, n in enumerate(names)}
    got = align.fit_bones(points, o.bones, skin, src, dst, 0).positions
    assert np.abs(got - want).max() < 1e-3


def test_buttons_stay_stiff():
    ring = np.array([[0, 0, 0], [0.01, 0, 0], [0, 0.01, 0], [0.3, 0, 0], [0.6, 0, 0], [0.3, 0.4, 0]])
    f = np.array([[0, 1, 2], [3, 4, 5]])
    which, many = fitting._small_parts(ring, f, np.arange(6))
    assert many == 1 and list(which) == [0, 0, 0, -1, -1, -1]
    assert np.allclose(fitting._together(np.arange(6.0)[:, None], which, many)[:, 0], [1, 1, 1, 3, 4, 5])


def test_the_skeleton_finds_hands_and_toes():
    bones = [Bone(n, np.array(p, float), None) for n, p in (("Upper_arm.L", (.1, 1, 0)), ("Lower_arm.L", (.3, 1, 0)), ("Hand.L", (.5, 1, 0)), ("Thumb Proximal.L", (.52, 1, 0)), ("Arm_twist.L", (.3, 1, 0)))]
    assert [skeleton.find(bones, k, "L")[0].name for k in ("upperarm", "forearm", "hand")] == ["Upper_arm.L", "Lower_arm.L", "Hand.L"]


def test_clear_of_the_skin_when_she_moves():
    """No more cloth in the skin standing, with a bent arm or sitting than a trace, though the resting pose alone was made for it."""
    b = like_the_games()
    p = fitting.prepare(source.load(VRC_TOP), b, "Top")
    of = np.eye(5)[np.where(p.positions[:, 0] > 0, 0, 1)]
    assert set(p.info["posed"]["inside_before"]) == {"relaxed", "hip", "bent", "sit"}
    region = fitting._shares(b.bones)
    share = sum(p.bone_weight[:, k] * np.array([region.get(n, 4) < 2 for n in p.bones])[p.bone_index[:, k]] for k in range(8))
    got = {}
    for pose in ("relaxed", "hip", "bent", "sit"):
        posed = body.Body(b.who, b.bones, True, poses.of_body(b, pose), b.faces, b.bone_index, b.bone_weight, b.bone_names)
        d = fitting.Regions(posed, fitting.surface_of(posed), of).closest(poses.of_piece(p, b, pose))[2][share > 0.9]
        got[pose] = round(float(((d < -0.001) & (d > -0.03)).mean()), 3)
    assert max(got.values()) < 0.03, (got, p.info["posed"])
