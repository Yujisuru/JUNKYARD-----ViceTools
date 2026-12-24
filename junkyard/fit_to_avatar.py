"""Fit a Sims 4 outfit (exported by `junkyard export`) onto a VRChat avatar, in Blender.

Run it from a terminal (Blender 4.2 or newer):

    blender -b -P fit_to_avatar.py -- --outfit "Stripy Top.glb" --avatar MyAvatar.fbx --out fitted

or let `junkyard fit-avatar` export the outfit and run Blender for you, or open this file in Blender's
Scripting tab, fill in SETTINGS below and press Run.

What it does:
1. Loads the avatar (FBX or GLB) and finds its body mesh and armature.
2. Loads the outfit and places it on the avatar: scaled by height, with the Sims body's landmarks
   (knees, hips, waist, chest, neck) mapped onto the avatar's bones, so a top sits on the chest and
   trousers on the legs even when the avatar's proportions differ.
3. Optionally poses the avatar's arms to the outfit's sleeve angle (--arm-angle).
4. Pushes the outfit out of the body wherever it goes inside (--offset mm), with the push smoothed.
5. Copies the bone weights from the nearest point of the body onto the outfit.
6. If the arms were posed, brings the outfit back to the avatar's own rest pose with those weights.
7. Writes <out>/<outfit>.fbx (the avatar's armature + the outfit, skinned), its texture, a .blend to
   fix things by hand, and front / back preview images.

In Unity, put the FBX in the avatar's project, drag it onto the avatar, and use Modular Avatar's
"Setup Outfit" (or merge the armature by hand) so its bones follow the avatar's.

GPL-3.0-or-later, part of junkyard.
"""
import argparse
import json
import math
import os
import re
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

SIMS_HEIGHT = 1.87  # an adult Sim measured in Blender, feet at 0 (metres)
# Landmarks of the Sims body as parts of its height. Estimates from human proportions; adjust with
# --lift and --scale if an outfit sits too high or low.
SIMS_LANDMARKS = {"knee": 0.27, "hips": 0.50, "waist": 0.60, "chest": 0.71, "neck": 0.82}
DEFAULT_AVATAR = {"knee": 0.28, "hips": 0.50, "waist": 0.58, "chest": 0.68, "neck": 0.80}

# For Blender's Scripting tab (used when the script gets no command-line arguments): fill in and Run.
SETTINGS = {
    "outfit": r"",   # the .glb that `junkyard export` wrote
    "avatar": r"",   # your avatar's .fbx
    "out": r"",      # a folder for the results
    "arm_angle": "",  # e.g. "45" when the outfit's sleeves hang down and the avatar is in T-pose
}

BONE_WORDS = {
    "hips": ["hips", "hip", "pelvis"],
    "waist": ["spine"],
    "chest": ["upperchest", "chest", "spine2", "spine1"],
    "neck": ["neck"],
    "upperleg": ["upperleg", "upleg", "thigh", "legupper"],
    "lowerleg": ["lowerleg", "knee", "calf", "shin", "leglower"],
    "upperarm": ["upperarm", "armupper", "uparm"],
}


def log(*a):
    print("[fit_to_avatar]", *a, flush=True)


# --- loading ---------------------------------------------------------------------------------------
def import_any(path):
    before = set(bpy.data.objects)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise SystemExit(f"can't import {path}: give .fbx, .glb, .gltf or .obj")
    return [o for o in bpy.data.objects if o not in before]


def norm_name(n):
    return re.sub(r"[^a-z0-9左右]", "", n.lower())


def side_of(name):
    n = name.lower()
    if "左" in name or re.search(r"(^|[._\s-])(l|left)([._\s-]|$)", n) or n.startswith("left") or n.endswith(".l"):
        return "L"
    if "右" in name or re.search(r"(^|[._\s-])(r|right)([._\s-]|$)", n) or n.startswith("right") or n.endswith(".r"):
        return "R"
    if "left" in n:
        return "L"
    if "right" in n:
        return "R"
    return ""


def find_bones(arm, key):
    words = BONE_WORDS[key]
    out = []
    for b in arm.data.bones:
        nn = norm_name(b.name)
        if any(w in nn for w in words):
            if key == "waist" and any(w in nn for w in ("spine1", "spine2", "upperchest")):
                continue
            if key == "upperarm" and ("lower" in nn or "fore" in nn):
                continue
            if key in ("upperleg",) and ("lower" in nn):
                continue
            out.append(b)
    out.sort(key=lambda b: len(b.name))
    return out


def head_world(arm, bone):
    return arm.matrix_world @ bone.head_local


def skinned_meshes(arm):
    out = []
    for o in bpy.data.objects:
        if o.type == "MESH" and (o.parent == arm or any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers)):
            out.append(o)
    return out


def pick_body(arm, name):
    meshes = skinned_meshes(arm)
    if name:
        hits = [o for o in meshes if o.name == name] or [o for o in meshes if name.lower() in o.name.lower()]
        if not hits:
            raise SystemExit(f"no mesh '{name}' on the avatar's armature; meshes: {[o.name for o in meshes]}")
        return hits[0]
    named = [o for o in meshes if "body" in o.name.lower()]
    pool = named or meshes
    if not pool:
        raise SystemExit("the avatar has no mesh on its armature")
    return max(pool, key=lambda o: len(o.data.vertices))


# --- geometry helpers ------------------------------------------------------------------------------
def world_mesh(obj):
    """Evaluated (posed) mesh in world space: vertices (n, 3), triangles (m, 3)."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    mw = np.array(obj.matrix_world)
    v = np.array([vv.co[:] for vv in me.vertices], float)
    v = v @ mw[:3, :3].T + mw[:3, 3]
    tris = np.array([t.vertices[:] for t in me.loop_triangles], np.int64)
    ev.to_mesh_clear()
    return v, tris


def barycentric(p, a, b, c):
    v0, v1, v2 = b - a, c - a, p - a
    d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
    d20, d21 = v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-20:
        return np.array([1.0, 0, 0])
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    bc = np.clip(np.array([1 - v - w, v, w]), 0, 1)
    return bc / max(bc.sum(), 1e-12)


def adjacency(n, faces):
    nb = [set() for _ in range(n)]
    for f in faces:
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            nb[a].add(b)
            nb[b].add(a)
    return [np.fromiter(s, np.int64) if s else np.zeros(0, np.int64) for s in nb]


def smooth_field(field, nbrs, iterations):
    f = field.copy()
    for _ in range(iterations):
        g = f.copy()
        for i, nb in enumerate(nbrs):
            if len(nb):
                g[i] = 0.5 * f[i] + 0.5 * f[nb].mean(0)
        f = g
    return f


# --- main steps ------------------------------------------------------------------------------------
def landmarks_avatar(arm, body_v):
    floor, top = body_v[:, 2].min(), body_v[:, 2].max()
    h = top - floor
    lm = {}
    found = {}
    for key, bone_key in (("hips", "upperleg"), ("waist", "waist"), ("chest", "chest"), ("neck", "neck"),
                          ("knee", "lowerleg")):
        bones = find_bones(arm, bone_key)
        if bone_key == "upperleg" and not bones:
            bones = find_bones(arm, "hips")
        if bones:
            zs = [head_world(arm, b).z for b in bones[:2]]
            lm[key] = float(np.mean(zs))
            found[key] = [b.name for b in bones[:2]]
    for k, f in DEFAULT_AVATAR.items():
        if k not in lm or not (floor < lm[k] < top):
            lm[k] = floor + f * h
            found[k] = "estimated"
    return floor, top, lm, found


def place_outfit(outfit, arm, body_v, args, info):
    """Sims space -> avatar space: piecewise height mapping through landmarks, uniform scale across."""
    floor, top, lm, found = landmarks_avatar(arm, body_v)
    log("avatar landmarks (m above the feet):", {k: round(float(v - floor), 3) for k, v in lm.items()}, "from", found)
    h_av = top - floor
    src_h = args.source_height
    s = h_av / src_h * args.scale
    keys = ["knee", "hips", "waist", "chest", "neck"]
    src = [0.0] + [SIMS_LANDMARKS[k] * src_h for k in keys] + [src_h]
    dst = [floor] + [lm[k] for k in keys] + [top]
    pairs = sorted(zip(src, dst))
    xs = np.array([p[0] for p in pairs])
    ys = np.maximum.accumulate(np.array([p[1] for p in pairs]))  # keep it rising
    me = outfit.data
    mw = np.array(outfit.matrix_world)
    v = np.array([vv.co[:] for vv in me.vertices], float) @ mw[:3, :3].T + mw[:3, 3]
    if args.turn == 180:
        v[:, 0] *= -1
        v[:, 1] *= -1
    hips_bones = find_bones(arm, "hips")
    cx, cy = (head_world(arm, hips_bones[0]).x, head_world(arm, hips_bones[0]).y) if hips_bones else (
        float(np.median(body_v[:, 0])), float(np.median(body_v[:, 1])))
    z = v[:, 2]
    zi = np.interp(z, xs, ys)
    lo, hi = z < xs[0], z > xs[-1]
    zi[lo] = ys[0] + (z[lo] - xs[0]) * s
    zi[hi] = ys[-1] + (z[hi] - xs[-1]) * s
    out = np.stack([v[:, 0] * s + cx, v[:, 1] * s + cy, zi + args.lift], 1)
    outfit.matrix_world = Matrix.Identity(4)
    for i, vv in enumerate(me.vertices):
        vv.co = out[i]
    me.update()
    info["scale"] = s
    info["landmarks"] = {k: (round(float(lm[k] - floor), 3), found[k]) for k in lm}


def pose_arms(arm, angle_deg):
    """Pose the upper arms to `angle_deg` below horizontal; returns how much each turned."""
    turned = {}
    inv = arm.matrix_world.inverted()
    for b in find_bones(arm, "upperarm"):
        side = side_of(b.name)
        if not side:
            continue
        pb = arm.pose.bones[b.name]
        d = (arm.matrix_world @ b.tail_local) - (arm.matrix_world @ b.head_local)
        cur = math.degrees(math.atan2(-d.z, math.hypot(d.x, d.y)))
        delta = angle_deg - cur
        # turn about the avatar's forward axis (world Y), downwards on both sides
        sign = 1 if d.x > 0 else -1
        rot_w = Matrix.Rotation(math.radians(delta * sign), 4, "Y")
        head = arm.matrix_world @ b.head_local
        m_w = Matrix.Translation(head) @ rot_w @ Matrix.Translation(-head) @ (arm.matrix_world @ pb.matrix)
        pb.matrix = inv @ m_w
        bpy.context.view_layer.update()
        turned[b.name] = round(delta, 1)
    return turned


def push_out(outfit_v, faces, body_v, body_t, offset, smooth_iter):
    tree = BVHTree.FromPolygons([Vector(p) for p in body_v], body_t.tolist())
    disp = np.zeros_like(outfit_v)
    moved = 0
    for i, p in enumerate(outfit_v):
        loc, nrm, _idx, dist = tree.find_nearest(Vector(p))
        if loc is None:
            continue
        loc, nrm = np.array(loc), np.array(nrm)
        depth = (p - loc) @ nrm
        if depth < offset:
            disp[i] = nrm * (offset - depth)
            moved += 1
    nbrs = adjacency(len(outfit_v), faces)
    if smooth_iter:
        sm = smooth_field(disp, nbrs, smooth_iter)
        disp = np.where(np.linalg.norm(sm, axis=1, keepdims=True) > np.linalg.norm(disp, axis=1, keepdims=True), sm, disp)
    return outfit_v + disp, moved


def transfer_weights(outfit_v, body, body_v, body_t):
    groups = {g.index: g.name for g in body.vertex_groups}
    n = len(body.data.vertices)
    if len(body_v) != n:
        raise SystemExit("the body's modifiers change its vertices; apply them first")
    w = np.zeros((n, max(groups) + 1 if groups else 1), np.float32)
    for v in body.data.vertices:
        for g in v.groups:
            w[v.index, g.group] = g.weight
    tree = BVHTree.FromPolygons([Vector(p) for p in body_v], body_t.tolist())
    out = np.zeros((len(outfit_v), w.shape[1]), np.float32)
    for i, p in enumerate(outfit_v):
        loc, _n, ti, _d = tree.find_nearest(Vector(p))
        if loc is None:
            continue
        a, b, c = body_t[ti]
        bc = barycentric(np.array(loc), body_v[a], body_v[b], body_v[c])
        out[i] = bc[0] * w[a] + bc[1] * w[b] + bc[2] * w[c]
    return out, groups


def deform_matrices(arm, names):
    """World-space skinning matrix of each bone: posed @ rest^-1."""
    mw = arm.matrix_world
    out = {}
    for n in names:
        pb = arm.pose.bones.get(n)
        if pb is None:
            continue
        out[n] = np.array(mw @ pb.matrix @ arm.data.bones[n].matrix_local.inverted() @ mw.inverted())
    return out


def unpose(outfit_v, weights, groups, mats):
    """Posed positions back to rest: invert each vertex's blended skinning matrix."""
    names = [groups[i] for i in range(weights.shape[1]) if i in groups]
    cols = [i for i in range(weights.shape[1]) if i in groups and groups[i] in mats]
    W = weights[:, cols].astype(np.float64)
    s = W.sum(1, keepdims=True)
    W = np.where(s > 1e-6, W / np.maximum(s, 1e-12), 0)
    M = np.stack([mats[groups[i]] for i in cols])  # (k, 4, 4)
    blended = np.einsum("nk,kij->nij", W, M)
    lone = s[:, 0] <= 1e-6
    blended[lone] = np.eye(4)
    inv = np.linalg.inv(blended)
    hp = np.hstack([outfit_v, np.ones((len(outfit_v), 1))])
    _ = names
    return np.einsum("nij,nj->ni", inv, hp)[:, :3]


def render_previews(out_dir, name, objs):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.color_type = "TEXTURE"
    scene.display.shading.light = "STUDIO"
    scene.render.resolution_x = 600
    scene.render.resolution_y = 900
    scene.render.film_transparent = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("preview")
    scene.world.color = (0.82, 0.82, 0.85)
    pts = np.concatenate([world_mesh(o)[0] for o in objs if o.type == "MESH"])
    lo, hi = pts.min(0), pts.max(0)
    c = (lo + hi) / 2
    cam_data = bpy.data.cameras.new("preview")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = float(max(hi[2] - lo[2], hi[0] - lo[0]) * 1.1)
    cam = bpy.data.objects.new("preview", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    files = []
    for label, y, rz in (("front", lo[1] - 3, 0.0), ("back", hi[1] + 3, math.pi)):
        cam.location = (c[0], y, c[2])
        cam.rotation_euler = (math.pi / 2, 0, rz)
        p = os.path.join(out_dir, f"{name}_preview_{label}.png")
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        files.append(p)
    bpy.data.objects.remove(cam)
    return files


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not argv and SETTINGS["outfit"]:
        argv = ["--outfit", SETTINGS["outfit"], "--avatar", SETTINGS["avatar"], "--out", SETTINGS["out"]]
        if SETTINGS.get("arm_angle"):
            argv += ["--arm-angle", str(SETTINGS["arm_angle"])]
    ap = argparse.ArgumentParser(prog="fit_to_avatar")
    ap.add_argument("--outfit", required=True, help="the outfit: .glb from `junkyard export` (or .fbx / .obj)")
    ap.add_argument("--avatar", required=True, help="the avatar: .fbx or .glb with its armature")
    ap.add_argument("--out", required=True, help="output folder")
    ap.add_argument("--body", help="the avatar's body mesh (default: the biggest skinned mesh named like 'Body')")
    ap.add_argument("--source-height", type=float, default=SIMS_HEIGHT,
                    help=f"height of the body the outfit was made for, metres (Sims 4 adult: {SIMS_HEIGHT})")
    ap.add_argument("--scale", type=float, default=1.0, help="extra scale across (width and depth)")
    ap.add_argument("--lift", type=float, default=0.0, help="move the outfit up (metres; negative: down)")
    ap.add_argument("--turn", type=int, default=0, choices=[0, 180], help="turn the outfit 180 if it faces backwards")
    ap.add_argument("--arm-angle", type=float, help="the outfit's sleeve angle, degrees below horizontal "
                    "(e.g. 45): the avatar's arms are posed to it while fitting")
    ap.add_argument("--offset", type=float, default=3.0, help="gap kept outside the body, millimetres")
    ap.add_argument("--smooth", type=int, default=4, help="smoothing passes for the push out of the body")
    ap.add_argument("--no-preview", action="store_true")
    args = ap.parse_args(argv)

    if bpy.app.background:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    else:  # in Blender's window: start from an empty scene without closing Blender
        bpy.ops.wm.read_homefile(use_empty=True)
    os.makedirs(args.out, exist_ok=True)
    info = {"outfit": args.outfit, "avatar": args.avatar}
    meta_path = os.path.splitext(args.outfit)[0] + ".json"
    if os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            info["sims"] = json.load(f)

    av_objs = import_any(args.avatar)
    arms = [o for o in av_objs if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("the avatar file has no armature")
    arm = max(arms, key=lambda a: len(a.data.bones))
    body = pick_body(arm, args.body)
    log(f"avatar armature '{arm.name}' ({len(arm.data.bones)} bones), body '{body.name}'")

    of_objs = [o for o in import_any(args.outfit) if o.type == "MESH"]
    if not of_objs:
        raise SystemExit("the outfit file has no mesh")
    for o in bpy.data.objects:
        o.select_set(False)
    for o in of_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = of_objs[0]
    if len(of_objs) > 1:
        bpy.ops.object.join()
    outfit = bpy.context.view_layer.objects.active
    for o in list(bpy.data.objects):  # armatures or empties that came with the outfit
        if o not in av_objs and o is not outfit and o.type != "MESH":
            bpy.data.objects.remove(o)
    outfit.parent = None
    outfit.name = os.path.splitext(os.path.basename(args.outfit))[0]

    body_v, body_t = world_mesh(body)
    place_outfit(outfit, arm, body_v, args, info)

    if args.arm_angle is not None:
        info["arms_turned"] = pose_arms(arm, args.arm_angle)
        log("arms posed:", info["arms_turned"])
        body_v, body_t = world_mesh(body)

    ov = np.array([v.co[:] for v in outfit.data.vertices], float)
    faces = [list(p.vertices) for p in outfit.data.polygons]
    ov, moved = push_out(ov, faces, body_v, body_t, args.offset / 1000.0, args.smooth)
    info["vertices_pushed_out"] = moved
    log(f"pushed {moved} of {len(ov)} vertices out of the body")

    weights, groups = transfer_weights(ov, body, body_v, body_t)
    if args.arm_angle is not None:
        mats = deform_matrices(arm, list(groups.values()))
        ov = unpose(ov, weights, groups, mats)
        for pb in arm.pose.bones:
            pb.matrix_basis = Matrix.Identity(4)
        bpy.context.view_layer.update()

    for i, v in enumerate(outfit.data.vertices):
        v.co = ov[i]
    outfit.data.update()
    for g in list(outfit.vertex_groups):
        outfit.vertex_groups.remove(g)
    used = 0
    for gi, gname in sorted(groups.items()):
        col = weights[:, gi]
        nz = np.nonzero(col > 1e-4)[0]
        if not len(nz):
            continue
        vg = outfit.vertex_groups.new(name=gname)
        for vi in nz:
            vg.add([int(vi)], float(col[vi]), "REPLACE")
        used += 1
    info["bone_groups"] = used
    outfit.parent = arm
    outfit.matrix_parent_inverse = arm.matrix_world.inverted()
    mod = outfit.modifiers.new("Armature", "ARMATURE")
    mod.object = arm

    # texture beside the FBX
    for slot in outfit.material_slots:
        tree = getattr(slot.material, "node_tree", None) if slot.material else None
        if tree is not None:
            for n in tree.nodes:
                if n.type == "TEX_IMAGE" and n.image:
                    p = os.path.join(args.out, f"{outfit.name}_{n.image.name}".replace(" ", "_"))
                    if not p.lower().endswith(".png"):
                        p += ".png"
                    n.image.filepath_raw = p
                    n.image.file_format = "PNG"
                    n.image.save()
    base = os.path.join(args.out, outfit.name)
    if not args.no_preview:
        info["previews"] = render_previews(args.out, outfit.name, [body, outfit])
    bpy.ops.wm.save_as_mainfile(filepath=base + ".blend")
    for o in bpy.data.objects:
        o.select_set(o in (arm, outfit))
    bpy.context.view_layer.objects.active = arm
    bpy.ops.export_scene.fbx(filepath=base + ".fbx", use_selection=True, object_types={"ARMATURE", "MESH"},
                             add_leaf_bones=False, bake_anim=False, axis_forward="-Z", axis_up="Y",
                             apply_scale_options="FBX_SCALE_ALL", path_mode="RELATIVE")
    info["fbx"] = base + ".fbx"
    with open(base + "_fit.json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2, default=str)
    log("wrote", base + ".fbx", base + ".blend")


if __name__ == "__main__":
    main()
