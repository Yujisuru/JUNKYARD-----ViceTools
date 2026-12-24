"""tests/data/shapes.fbx: a skinned tube with two shape keys, one of them on. Run with Blender's Python (bpy)."""
import os

import bpy

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
arm = bpy.data.armatures.new("Armature")
rig = bpy.data.objects.new("Armature", arm)
sc.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
last = None
for n, z in (("Hips", 0.9), ("Spine", 1.0), ("Chest", 1.15), ("Neck", 1.4), ("Head", 1.5)):
    b = arm.edit_bones.new(n)
    b.head, b.tail, b.parent = (0, 0, z), (0, 0, z + 0.08), last
    last = b
for s, x in (("L", 1), ("R", -1)):
    p = arm.edit_bones["Chest"]
    for n, d in (("Shoulder", 0.03), ("Upper_arm", 0.12), ("Lower_arm", 0.35), ("Hand", 0.58)):
        b = arm.edit_bones.new(f"{n}.{s}")
        b.head, b.tail, b.parent = (d * x, 0, 1.36), ((d + 0.05) * x, 0, 1.36), p
        p = b
    p = arm.edit_bones["Hips"]
    for n, z in (("Upper_leg", 0.85), ("Lower_leg", 0.48), ("Foot", 0.09)):
        b = arm.edit_bones.new(f"{n}.{s}")
        b.head, b.tail, b.parent = (0.09 * x, 0, z), (0.09 * x, 0, z - 0.05), p
        p = b
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.16, depth=0.4, location=(0, 0, 1.15))
o = bpy.context.object
o.name = o.data.name = "Top"
bpy.ops.object.transform_apply()
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.subdivide(number_cuts=3)
bpy.ops.uv.smart_project()
bpy.ops.object.mode_set(mode="OBJECT")
for n in ("Cloth", "Trim"):
    o.data.materials.append(bpy.data.materials.new(n))
for p in o.data.polygons:
    p.material_index = 1 if p.center.z > 1.25 else 0
for n in ("Hips", "Spine", "Chest"):
    o.vertex_groups.new(name=n)
for v in o.data.vertices:
    t = (v.co.z - 0.95) / 0.4
    o.vertex_groups["Hips"].add([v.index], max(0, 1 - 2 * t), "REPLACE")
    o.vertex_groups["Spine"].add([v.index], 1 - abs(2 * t - 1), "REPLACE")
    o.vertex_groups["Chest"].add([v.index], max(0, 2 * t - 1), "REPLACE")
o.shape_key_add(name="Basis")
for n, move, on in (("Breast_Big", 0.05, 0.0), ("Long", 0.1, 0.4)):
    k = o.shape_key_add(name=n)
    k.value = on
    for i, v in enumerate(o.data.vertices):
        if n == "Breast_Big" and v.co.y < -0.05 and v.co.z > 1.1:
            k.data[i].co.y = v.co.y - move
        if n == "Long" and v.co.z < 1.0:
            k.data[i].co.z = v.co.z - move
m = o.modifiers.new("Armature", "ARMATURE")
m.object = rig
o.parent = rig
bpy.ops.export_scene.fbx(filepath=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "shapes.fbx"), add_leaf_bones=False, use_mesh_modifiers=False)
