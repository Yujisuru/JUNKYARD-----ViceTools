"""Run with Blender's Python (bpy): writes FBX files of a test outfit the way Blender exports them, and a
glTF export of the same scene as the reference for positions and UVs.

    python make_fbx_fixtures.py <out folder>
"""
import math
import os
import sys

import bpy
import numpy as np


def image(path, rgb):
    w = h = 64
    img = bpy.data.images.new(os.path.basename(path), w, h)
    px = np.zeros((h, w, 4), np.float32)
    px[..., :3] = rgb
    px[..., 3] = 1
    px[:16, :, :3] = (1, 1, 0)  # a yellow band at the image's TOP row (bpy stores bottom-up: rows 0.. are bottom)
    img.pixels = px.ravel()
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    return img


def material(name, img):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def main(out):
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    front = material("Front", image(os.path.join(out, "front.png"), (1, 0, 0)))
    back = material("Back", image(os.path.join(out, "back.png"), (0, 0, 1)))
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.18, depth=0.5, location=(0, 0, 1.3))
    shirt = bpy.context.active_object
    shirt.name = "Shirt"
    shirt.data.materials.append(front)
    shirt.data.materials.append(back)
    for poly in shirt.data.polygons:
        poly.material_index = 0 if poly.center.y < 0 else 1  # Blender characters face -Y
    # some transforms left unapplied, to test the node maths
    shirt.rotation_euler = (0, 0, math.radians(20))
    shirt.scale = (1.1, 1.1, 0.9)
    bpy.ops.object.armature_add(location=(0, 0, 0.9))
    arm = bpy.context.active_object
    arm.name = "Armature"
    arm.rotation_euler = (0, 0, math.radians(-20))
    shirt.parent = arm
    shirt.matrix_parent_inverse = arm.matrix_world.inverted()
    vg = shirt.vertex_groups.new(name="Bone")
    vg.add(list(range(len(shirt.data.vertices))), 1.0, "REPLACE")
    shirt.modifiers.new("Armature", "ARMATURE").object = arm
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, "reference.glb"), export_format="GLB",
                              export_apply=True, export_skins=False, use_selection=False)
    bpy.ops.export_scene.fbx(filepath=os.path.join(out, "unity.fbx"), axis_forward="-Z", axis_up="Y")
    bpy.ops.export_scene.fbx(filepath=os.path.join(out, "blender_axes.fbx"), axis_forward="Y", axis_up="Z")
    bpy.ops.export_scene.fbx(filepath=os.path.join(out, "cm_units.fbx"), apply_unit_scale=False,
                             global_scale=100.0)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else sys.argv[1])
