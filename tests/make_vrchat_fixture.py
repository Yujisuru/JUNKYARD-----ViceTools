"""Run with Blender's Python (bpy): a VRChat-style outfit FBX (an avatar body, a top and a skirt, on an
armature), with its textures, the way creators export them for Unity (forward -Z, up Y).

    python make_vrchat_fixture.py <out folder>
"""
import math
import os
import sys

import bpy
import numpy as np


def image(path, rgb, band=None):
    w = h = 64
    img = bpy.data.images.new(os.path.basename(path), w, h)
    px = np.zeros((h, w, 4), np.float32)
    px[..., :3] = rgb
    px[..., 3] = 1
    if band:
        px[h - 16:, :, :3] = band  # a band along the image's top (bpy rows run bottom-up)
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


def tube(name, z, depth, r_top, r_bottom, segments=48):
    bpy.ops.mesh.primitive_cone_add(vertices=segments, radius1=r_bottom, radius2=r_top, depth=depth,
                                    location=(0, 0, z), end_fill_type="NOTHING")
    o = bpy.context.active_object
    o.name = name
    o.data.name = name
    return o


def main(out):
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex = os.path.join(out, "Textures")
    os.makedirs(tex, exist_ok=True)
    body = tube("Body", 0.95, 1.5, 0.12, 0.15, 32)
    body.data.materials.append(material("Body", image(os.path.join(tex, "Body.png"), (0.9, 0.75, 0.65))))
    top = tube("Top", 1.15, 0.38, 0.15, 0.17)
    top.data.materials.append(material("Top_Front", image(os.path.join(tex, "Top_Front_Black.png"), (0.05, 0.05, 0.05),
                                                       band=(1, 0.1, 0.6))))
    top.data.materials.append(material("Top_Back", image(os.path.join(tex, "Top_Back_Black.png"), (0.05, 0.05, 0.05))))
    for p in top.data.polygons:
        p.material_index = 0 if p.center.y < 0 else 1  # front faces -Y in Blender
    image(os.path.join(tex, "Top_Front_White.png"), (0.95, 0.95, 0.95), band=(0.1, 0.5, 1))
    image(os.path.join(tex, "Top_Back_White.png"), (0.95, 0.95, 0.95))
    skirt = tube("Skirt", 0.78, 0.3, 0.16, 0.26)
    skirt.data.materials.append(material("Skirt", image(os.path.join(tex, "Skirt.png"), (0.2, 0.6, 0.3))))
    bpy.ops.object.armature_add(location=(0, 0, 0.9))
    arm = bpy.context.active_object
    arm.name = "Armature"
    arm.data.bones[0].name if arm.data.bones else None
    for o in (body, top, skirt):
        o.parent = arm
        o.matrix_parent_inverse = arm.matrix_world.inverted()
        o.vertex_groups.new(name="Bone").add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
        o.modifiers.new("Armature", "ARMATURE").object = arm
    top.rotation_euler = (0, 0, math.radians(5))
    bpy.ops.export_scene.fbx(filepath=os.path.join(out, "Outfit.fbx"), axis_forward="-Z", axis_up="Y",
                             path_mode="STRIP")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else sys.argv[1])
