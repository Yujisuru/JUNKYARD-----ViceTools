"""Run with Blender's Python (bpy). Writes two test files for the bone-based fit:

  <out>/vrc/Outfit.fbx     a VRChat-style top with sleeves on a T-posed humanoid skeleton (Hips, UpperArm.L ...),
                           skinned, front red, back blue, sleeves yellow (Unity axes, as avatars are exported)
  <out>/gta/garment.glb    a GTA VI-style top on an A-posed RAGE skeleton (SKEL_Pelvis, SKEL_L_UpperArm ...),
                           taller and broader, facing -Z in glTF like SixNG's exports, with a tiling UV set and
                           the material extras SixNG writes (shader_name, ped_tint.preset)

    python make_bone_fixtures.py <out folder>
"""
import math
import os
import sys

import bpy  # noqa: I001 - bpy before bmesh
import bmesh
import numpy as np
from mathutils import Vector


def cyl(bm, a, b, r, seg=24, rings=8, uv_layer=None, uv_rect=(0, 0, 1, 1), tile=None):
    a, b = Vector(a), Vector(b)
    axis = (b - a).normalized()
    ref = Vector((0, 0, 1)) if abs(axis.z) < 0.9 else Vector((0, -1, 0))
    u = axis.cross(ref).normalized()
    v = axis.cross(u).normalized()
    rows = []
    for i in range(rings + 1):
        c = a + (b - a) * (i / rings)
        rows.append([bm.verts.new(c + (u * math.cos(t) + v * math.sin(t)) * r)
                     for t in (2 * math.pi * k / seg for k in range(seg + 1))])
    faces = []
    for i in range(rings):
        for k in range(seg):
            q = [rows[i][k], rows[i][k + 1], rows[i + 1][k + 1], rows[i + 1][k]]
            f = bm.faces.new(q)
            faces.append((f, i, k))
    if uv_layer is not None:
        x0, y0, x1, y1 = uv_rect
        for f, i, k in faces:
            for loop, (di, dk) in zip(f.loops, ((0, 0), (0, 1), (1, 1), (1, 0))):
                s = (k + dk) / seg
                t = (i + di) / rings
                loop[uv_layer[0]].uv = (x0 + (x1 - x0) * s, y0 + (y1 - y0) * t)
                if tile is not None and len(uv_layer) > 1:
                    loop[uv_layer[1]].uv = (tile[0] + s * tile[2], tile[1] + t * tile[3])
    return [f for f, _i, _k in faces]


def image(path, rgb, band=None):
    w = h = 64
    img = bpy.data.images.new(os.path.basename(path), w, h)
    px = np.zeros((h, w, 4), np.float32)
    px[..., :3] = rgb
    px[..., 3] = 1
    img.pixels = px.ravel()
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    return img


def material(name, img=None, color=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if img is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if color is not None:
        bsdf.inputs["Base Color"].default_value = color
    return m


def armature(name, bones):
    data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for n, h, t, p in bones:
        eb = data.edit_bones.new(n)
        eb.head, eb.tail = h, t
        if p:
            eb.parent = data.edit_bones[p]
    bpy.ops.object.mode_set(mode="OBJECT")
    return arm


def skin_nearest(obj, arm, bones, only=None):
    segs = [(n, np.array(h), np.array(t)) for n, h, t, _ in bones if only is None or n in only]
    groups = {n: obj.vertex_groups.new(name=n) for n, *_ in segs}
    for v in obj.data.vertices:
        p = np.array(obj.matrix_world @ v.co)
        best, bd = None, 1e9
        for n, h, t in segs:
            d = t - h
            k = np.clip((p - h) @ d / (d @ d), 0, 1)
            dist = np.linalg.norm(p - (h + d * k))
            if dist < bd:
                best, bd = n, dist
        groups[best].add([v.index], 1.0, "REPLACE")
    obj.parent = arm
    obj.modifiers.new("Armature", "ARMATURE").object = arm


def arm_dir(angle_deg):
    a = math.radians(angle_deg)
    return math.cos(a), -math.sin(a)


def vrc(out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(out, exist_ok=True)
    B = [("Hips", (0, 0, 0.92), (0, 0, 1.02), None), ("Spine", (0, 0, 1.02), (0, 0, 1.14), "Hips"),
         ("Chest", (0, 0, 1.14), (0, 0, 1.30), "Spine"), ("Neck", (0, 0, 1.30), (0, 0, 1.38), "Chest"),
         ("Head", (0, 0, 1.38), (0, 0, 1.60), "Neck"),
         ("UpperArm.L", (0.15, 0, 1.28), (0.40, 0, 1.28), "Chest"), ("LowerArm.L", (0.40, 0, 1.28), (0.62, 0, 1.28), "UpperArm.L"),
         ("UpperArm.R", (-0.15, 0, 1.28), (-0.40, 0, 1.28), "Chest"), ("LowerArm.R", (-0.40, 0, 1.28), (-0.62, 0, 1.28), "UpperArm.R"),
         ("UpperLeg.L", (0.09, 0, 0.92), (0.09, 0, 0.50), "Hips"), ("LowerLeg.L", (0.09, 0, 0.50), (0.09, 0, 0.08), "UpperLeg.L"),
         ("Foot.L", (0.09, 0, 0.08), (0.09, -0.12, 0.0), "LowerLeg.L"),
         ("UpperLeg.R", (-0.09, 0, 0.92), (-0.09, 0, 0.50), "Hips"), ("LowerLeg.R", (-0.09, 0, 0.50), (-0.09, 0, 0.08), "UpperLeg.R"),
         ("Foot.R", (-0.09, 0, 0.08), (-0.09, -0.12, 0.0), "LowerLeg.R")]
    arm = armature("Armature", B)
    tex = os.path.join(out, "Textures")
    os.makedirs(tex, exist_ok=True)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    torso = cyl(bm, (0, 0, 0.95), (0, 0, 1.30), 0.15, 32, 10, [uv], (0, 0, 0.5, 1))
    sleeves = []
    for s in (1, -1):
        sleeves += cyl(bm, (0.13 * s, 0, 1.28), (0.48 * s, 0, 1.28), 0.06, 16, 10, [uv], (0.5, 0, 1, 1))
    for f in torso:
        f.material_index = 0 if f.calc_center_median().y < 0 else 1  # front faces -Y in Blender
    for f in sleeves:
        f.material_index = 2
    me = bpy.data.meshes.new("Top")
    bm.to_mesh(me)
    bm.free()
    top = bpy.data.objects.new("Top", me)
    bpy.context.scene.collection.objects.link(top)
    for n, rgb in (("Front", (1, 0.05, 0.05)), ("Back", (0.05, 0.1, 1)), ("Sleeves", (1, 0.85, 0.05))):
        me.materials.append(material(n, image(os.path.join(tex, f"{n}.png"), rgb)))
    skin_nearest(top, arm, B)
    bpy.ops.export_scene.fbx(filepath=os.path.join(out, "Outfit.fbx"), axis_forward="-Z", axis_up="Y",
                             add_leaf_bones=False, path_mode="STRIP")


def gta(out, arm_angle=45.0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(out, exist_ok=True)
    dx, dz = arm_dir(arm_angle)
    sh = 0.19
    B = [("SKEL_ROOT", (0, 0, 0), (0, 0, 0.1), None), ("SKEL_Pelvis", (0, 0, 1.00), (0, 0, 1.10), "SKEL_ROOT"),
         ("SKEL_Spine0", (0, 0, 1.10), (0, 0, 1.25), "SKEL_Pelvis"), ("SKEL_Spine3", (0, 0, 1.25), (0, 0, 1.45), "SKEL_Spine0"),
         ("SKEL_Neck1", (0, 0, 1.50), (0, 0, 1.58), "SKEL_Spine3"), ("SKEL_Head", (0, 0, 1.58), (0, 0, 1.78), "SKEL_Neck1"),
         ("RB_L_ArmRoll", (sh, 0, 1.44), (sh + 0.1 * dx, 0, 1.44 + 0.1 * dz), "SKEL_Spine3")]
    for s, L in ((1, "L"), (-1, "R")):
        e = (s * (sh + 0.28 * dx), 0, 1.44 + 0.28 * dz)
        w = (s * (sh + 0.53 * dx), 0, 1.44 + 0.53 * dz)
        B += [(f"SKEL_{L}_UpperArm", (s * sh, 0, 1.44), e, "SKEL_Spine3"), (f"SKEL_{L}_Forearm", e, w, f"SKEL_{L}_UpperArm"),
              (f"SKEL_{L}_Thigh", (s * 0.1, 0, 1.00), (s * 0.1, 0, 0.55), "SKEL_Pelvis"),
              (f"SKEL_{L}_Calf", (s * 0.1, 0, 0.55), (s * 0.1, 0, 0.09), f"SKEL_{L}_Thigh"),
              (f"SKEL_{L}_Foot", (s * 0.1, 0, 0.09), (s * 0.1, 0.13, 0.0), f"SKEL_{L}_Calf")]
    arm = armature("ped", B)
    bm = bmesh.new()
    uv0 = bm.loops.layers.uv.new("UV0")
    uv1 = bm.loops.layers.uv.new("UV1")
    cyl(bm, (0, 0, 1.02), (0, 0, 1.48), 0.19, 40, 14, [uv0, uv1], (0, 0, 0.5, 1), tile=(0, 0, 2.4, 1.4))
    for s, k in ((1, 0), (-1, 1)):
        a = (s * (sh - 0.02 * dx), 0, 1.44 - 0.02 * dz)
        b = (s * (sh + 0.36 * dx), 0, 1.44 + 0.36 * dz)
        cyl(bm, a, b, 0.065, 16, 12, [uv0, uv1], (0.5 + 0.25 * k, 0, 0.75 + 0.25 * k, 1), tile=(2.6 + k * 0.6, 0, 0.5, 0.6))
    me = bpy.data.meshes.new("tshirt_fr1_test_full")
    bm.to_mesh(me)
    bm.free()
    g = bpy.data.objects.new("tshirt_fr1_test_full", me)
    bpy.context.scene.collection.objects.link(g)
    mat = material("ped_standard_muv_0", color=(0.6, 0.6, 0.6, 1))
    mat["shader_name"] = "ped_standard_muv"
    mat["ped_tint"] = {"preset": "8337d622", "per_vertex": False}
    me.materials.append(mat)
    skin_nearest(g, arm, B, only=[n for n, *_ in B if not n.startswith("RB_")])
    # GTA garments face -Z in glTF = +Y in Blender: turn the whole ped round
    arm.rotation_euler = (0, 0, math.pi)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, "garment.glb"), export_format="GLB", export_extras=True,
                              export_skins=True, export_apply=False)


if __name__ == "__main__":
    o = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else sys.argv[1]
    vrc(os.path.join(o, "vrc"))
    gta(os.path.join(o, "gta"))
