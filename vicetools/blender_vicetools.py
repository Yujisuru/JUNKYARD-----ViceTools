"""ViceTools in Blender (3.6 and newer). ViceTools opens Blender with this script and the piece on the lead's body:

    blender --python blender_vicetools.py -- "for Blender.glb" "from Blender.glb"

It puts a "ViceTools" tab in the 3D view's side bar (press N): "Send to ViceTools" writes the pieces back, and ViceTools takes them in by itself.
Nothing is installed and no setting of Blender is changed. GPL-3.0-or-later.
"""
import os
import sys

import bpy

STATE = {"to": "", "said": ""}


def ours():
    """What goes back: every mesh but the lead's body."""
    shapes = {b.custom_shape.name for a in bpy.data.objects if a.type == "ARMATURE" for b in a.pose.bones if b.custom_shape}  # how Blender draws the bones
    return [o for o in bpy.data.objects if o.name not in shapes and o.type == "MESH" and not o.get("vicetools_body") and not (o.data and o.data.get("vicetools_body")) and "(body, not part of the piece)" not in o.name and not o.hide_get()]


def bring(path):
    for o in list(bpy.data.objects):  # Blender's own cube, light and camera
        if o.name in ("Cube", "Light", "Camera"):
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.ops.import_scene.gltf(filepath=path)
    for o in bpy.data.objects:
        if o.type == "MESH" and "(body, not part of the piece)" in o.name:
            o["vicetools_body"] = 1
            o.hide_select = True
        elif o.type == "ARMATURE":
            o.hide_set(True)
    for o in ours()[:1]:
        bpy.context.view_layer.objects.active = o
        o.select_set(True)


def send(path):
    rows = ours()
    if not rows:
        raise RuntimeError("There is no piece to send.")
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    rigs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    hidden = [o for o in rigs if o.hide_get()]
    for o in hidden:
        o.hide_set(False)
    try:
        bpy.ops.object.select_all(action="DESELECT")
        for o in rows + rigs:
            o.select_set(True)
        new = path + ".new.glb"
        bpy.ops.export_scene.gltf(filepath=new, export_format="GLB", use_selection=True, export_apply=not any(o.data.shape_keys for o in rows), export_animations=False, export_yup=True, export_def_bones=False, export_extras=True)
        os.replace(new, path)
    finally:
        for o in hidden:
            o.hide_set(True)
    return len(rows)


class VICETOOLS_OT_send(bpy.types.Operator):
    bl_idname = "vicetools.send"
    bl_label = "Send to ViceTools"
    bl_description = "Write the pieces back. ViceTools takes them in by itself"

    def execute(self, context):
        try:
            n = send(STATE["to"])
        except Exception as e:  # noqa: BLE001  (shown in Blender)
            self.report({"ERROR"}, f"Not sent: {e}")
            return {"CANCELLED"}
        STATE["said"] = f"Sent {n} piece{'s' if n != 1 else ''}"
        self.report({"INFO"}, STATE["said"])
        return {"FINISHED"}


class VICETOOLS_PT_panel(bpy.types.Panel):
    bl_label = "ViceTools"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ViceTools"

    def draw(self, context):
        c = self.layout.column()
        c.operator("vicetools.send", icon="EXPORT")
        c.label(text=STATE["said"] or "The body stays here.")
        c.label(text="Hide a mesh to leave it out.")


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(args) < 2:
        return
    STATE["to"] = args[1]
    for c in (VICETOOLS_OT_send, VICETOOLS_PT_panel):
        bpy.utils.register_class(c)
    bring(args[0])


if __name__ == "__main__":
    main()
