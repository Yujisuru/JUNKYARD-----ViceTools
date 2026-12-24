"""Run with Blender's Python (bpy): checks what fit_to_avatar.py wrote. Prints one JSON line of results.

    python check_fitted.py <fitted .blend> <fitted .fbx>
"""
import json
import math
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


def world(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    mw = obj.matrix_world
    v = np.array([(mw @ x.co)[:] for x in me.vertices])
    t = np.array([x.vertices[:] for x in me.loop_triangles])
    ev.to_mesh_clear()
    return v, t


def main(blend, fbx):
    bpy.ops.wm.open_mainfile(filepath=blend)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    outfit = next(o for o in bpy.data.objects if o.type == "MESH" and o.name != "Body")
    body = bpy.data.objects["Body"]
    r = {"outfit": outfit.name, "parent_ok": outfit.parent == arm,
         "armature_mod": any(m.type == "ARMATURE" and m.object == arm for m in outfit.modifiers)}
    ov, _ = world(outfit)
    bv, bt = world(body)
    tree = BVHTree.FromPolygons([Vector(p) for p in bv], bt.tolist())
    inside = 0
    for p in ov:
        loc, n, _i, _d = tree.find_nearest(Vector(p))
        if (Vector(p) - loc).dot(n) < -0.001:
            inside += 1
    r["inside_body"] = inside
    gname = {g.index: g.name for g in outfit.vertex_groups}
    sleeve = {"L": [], "R": []}
    for v in outfit.data.vertices:
        x = (outfit.matrix_world @ v.co).x
        if abs(x) > 0.28:
            best = max(v.groups, key=lambda g: g.weight, default=None)
            sleeve["L" if x > 0 else "R"].append((gname[best.group] if best else None, (outfit.matrix_world @ v.co).z))
    for side in ("L", "R"):
        names = [n for n, _z in sleeve[side]]
        r[f"sleeve_{side}_count"] = len(names)
        r[f"sleeve_{side}_arm_bones"] = sum(1 for n in names if n and ("Arm" in n or "Hand" in n) and n.endswith(side)) / max(len(names), 1)
        r[f"sleeve_{side}_mean_z"] = float(np.mean([z for _n, z in sleeve[side]])) if sleeve[side] else None
    # the sleeve follows the arm when it moves
    pb = arm.pose.bones["UpperArm.L"]
    before = np.array([(outfit.matrix_world @ v.co).z for v in outfit.data.vertices if (outfit.matrix_world @ v.co).x > 0.45])
    head = arm.matrix_world @ arm.data.bones["UpperArm.L"].head_local
    pb.matrix = arm.matrix_world.inverted() @ (Matrix.Translation(head) @ Matrix.Rotation(math.radians(40), 4, "Y")
                                               @ Matrix.Translation(-head) @ arm.matrix_world @ pb.matrix)
    bpy.context.view_layer.update()
    ov2, _ = world(outfit)
    after = ov2[ov[:, 0] > 0.45][:, 2]
    r["sleeve_follows_arm_drop_m"] = float(before.mean() - after.mean()) if len(after) else None
    # the FBX re-imports with the armature and a skinned mesh
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=fbx)
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    r["fbx_bones"] = len(arms[0].data.bones) if arms else 0
    r["fbx_meshes"] = [m.name for m in meshes]
    r["fbx_groups"] = len(meshes[0].vertex_groups) if meshes else 0
    print("CHECK " + json.dumps(r))


if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(a[0], a[1])
