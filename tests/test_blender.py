"""The Blender side, run through Blender's Python: skipped when no Blender is found.
Set JUNKYARD_BLENDER to a `blender` executable or to a Python that has the bpy module."""
import json
import os
import shutil
import subprocess
import sys

import pytest

import junkyard

from . import fixtures as fx

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _blender():
    cand = [os.environ.get("JUNKYARD_BLENDER"), shutil.which("blender")]
    for c in cand:
        if c and os.path.exists(c):
            return c
    return None


BL = _blender()


def run(script, *args, timeout=600):
    if os.path.basename(BL).startswith("blender"):
        cmd = [BL, "-b", "--factory-startup", "-P", script, "--", *args]
    else:
        cmd = [BL, script, "--", *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


@pytest.mark.skipif(BL is None, reason="no Blender here")
def test_fit_sleeved_top_onto_avatar(tmp_path):
    outfit = fx.sims_top_with_sleeves(str(tmp_path / "outfit"))
    out = str(tmp_path / "fitted")
    p = run(os.path.join(os.path.dirname(junkyard.__file__), "fit_to_avatar.py"), "--outfit", outfit, "--avatar",
            os.path.join(HERE, "data", "avatar", "TestAvatar.fbx"), "--out", out, "--arm-angle", "45")
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-3000:]
    base = os.path.join(out, "Sleeved Top")
    for ext in (".fbx", ".blend", "_preview_front.png", "_preview_back.png", "_fit.json"):
        assert os.path.exists(base + ext), ext
    c = run(os.path.join(HERE, "check_fitted.py"), base + ".blend", base + ".fbx")
    line = [l for l in c.stdout.splitlines() if l.startswith("CHECK ")]
    assert line, c.stdout[-3000:] + c.stderr[-3000:]
    r = json.loads(line[0][6:])
    assert r["parent_ok"] and r["armature_mod"]
    assert r["inside_body"] == 0
    for side in ("L", "R"):
        assert r[f"sleeve_{side}_count"] > 50
        assert r[f"sleeve_{side}_arm_bones"] > 0.95
        assert abs(r[f"sleeve_{side}_mean_z"] - 1.28) < 0.05  # along the T-posed arm
    assert r["sleeve_follows_arm_drop_m"] > 0.1
    assert r["fbx_bones"] == 17 and r["fbx_meshes"] == ["Sleeved Top"] and r["fbx_groups"] >= 6
