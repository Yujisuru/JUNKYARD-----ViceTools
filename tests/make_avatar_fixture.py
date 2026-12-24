"""Run with Blender's Python (bpy): a small VRChat-style test avatar (T-pose, humanoid bone names, a body
mesh skinned to them), exported as FBX the way avatars are (forward -Z, up Y).

    python make_avatar_fixture.py <out folder>
"""
import math
import os
import sys

import bpy
import bmesh
import numpy as np
from mathutils import Vector

BONES = [  # name, head, tail, parent
    ("Hips", (0, 0, 0.92), (0, 0, 1.02), None),
    ("Spine", (0, 0, 1.02), (0, 0, 1.14), "Hips"),
    ("Chest", (0, 0, 1.14), (0, 0, 1.30), "Spine"),
    ("Neck", (0, 0, 1.30), (0, 0, 1.38), "Chest"),
    ("Head", (0, 0, 1.38), (0, 0, 1.60), "Neck"),
    ("UpperArm.L", (0.15, 0, 1.28), (0.40, 0, 1.28), "Chest"),
    ("LowerArm.L", (0.40, 0, 1.28), (0.62, 0, 1.28), "UpperArm.L"),
    ("Hand.L", (0.62, 0, 1.28), (0.70, 0, 1.28), "LowerArm.L"),
    ("UpperArm.R", (-0.15, 0, 1.28), (-0.40, 0, 1.28), "Chest"),
    ("LowerArm.R", (-0.40, 0, 1.28), (-0.62, 0, 1.28), "UpperArm.R"),
    ("Hand.R", (-0.62, 0, 1.28), (-0.70, 0, 1.28), "LowerArm.R"),
    ("UpperLeg.L", (0.09, 0, 0.92), (0.09, 0, 0.50), "Hips"),
    ("LowerLeg.L", (0.09, 0, 0.50), (0.09, 0, 0.08), "UpperLeg.L"),
    ("Foot.L", (0.09, 0, 0.08), (0.09, -0.12, 0.0), "LowerLeg.L"),
    ("UpperLeg.R", (-0.09, 0, 0.92), (-0.09, 0, 0.50), "Hips"),
    ("LowerLeg.R", (-0.09, 0, 0.50), (-0.09, 0, 0.08), "UpperLeg.R"),
    ("Foot.R", (-0.09, 0, 0.08), (-0.09, -0.12, 0.0), "LowerLeg.R"),
]


def cyl(bm, a, b, r, seg=24, rings=8):
    a, b = Vector(a), Vector(b)
    axis = (b - a).normalized()
    ref = Vector((0, 0, 1)) if abs(axis.z) < 0.9 else Vector((1, 0, 0))
    u = axis.cross(ref).normalized()
    v = axis.cross(u).normalized()
    rows = []
    for i in range(rings + 1):
        c = a + (b - a) * (i / rings)
        rows.append([bm.verts.new(c + (u * math.cos(t) + v * math.sin(t)) * r)
                     for t in (2 * math.pi * k / seg for k in range(seg))])
    for i in range(rings):
        for k in range(seg):
            q = [rows[i][k], rows[i][(k + 1) % seg], rows[i + 1][(k + 1) % seg], rows[i + 1][k]]
            f = bm.faces.new(q)
    for row, flip in ((rows[0], True), (rows[-1], False)):
        f = bm.faces.new(row[::-1] if flip else row)
    return rows


def main(out):
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    arm_data = bpy.data.armatures.new("Armature")
    arm = bpy.data.objects.new("Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for name, h, t, p in BONES:
        eb = arm_data.edit_bones.new(name)
        eb.head, eb.tail = h, t
        if p:
            eb.parent = arm_data.edit_bones[p]
    bpy.ops.object.mode_set(mode="OBJECT")

    bm = bmesh.new()
    cyl(bm, (0, 0, 0.90), (0, 0, 1.30), 0.13, 32, 12)  # torso
    cyl(bm, (0, 0, 1.30), (0, 0, 1.60), 0.09, 24, 8)  # neck + head
    for s in (1, -1):
        cyl(bm, (0.12 * s, 0, 1.28), (0.70 * s, 0, 1.28), 0.04, 16, 16)  # arm, T-pose
        cyl(bm, (0.09 * s, 0, 0.93), (0.09 * s, 0, 0.0), 0.06, 16, 12)  # leg
    me = bpy.data.meshes.new("Body")
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    body = bpy.data.objects.new("Body", me)
    bpy.context.scene.collection.objects.link(body)
    me.normals_split_custom_set_from_vertices if False else None
    # weights: each vertex to its nearest bone segment (simple, deterministic)
    segs = [(n, np.array(h), np.array(t)) for n, h, t, _ in BONES]
    groups = {n: body.vertex_groups.new(name=n) for n, *_ in BONES}
    for v in me.vertices:
        p = np.array(v.co)
        best, bd = None, 1e9
        for n, h, t in segs:
            d = t - h
            k = np.clip((p - h) @ d / (d @ d), 0, 1)
            dist = np.linalg.norm(p - (h + d * k))
            if dist < bd:
                best, bd = n, dist
        groups[best].add([v.index], 1.0, "REPLACE")
    body.parent = arm
    body.modifiers.new("Armature", "ARMATURE").object = arm
    mat = bpy.data.materials.new("Skin")
    mat.diffuse_color = (0.9, 0.75, 0.65, 1)
    me.materials.append(mat)
    bpy.ops.export_scene.fbx(filepath=os.path.join(out, "TestAvatar.fbx"), axis_forward="-Z", axis_up="Y",
                             add_leaf_bones=False)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else sys.argv[1])
