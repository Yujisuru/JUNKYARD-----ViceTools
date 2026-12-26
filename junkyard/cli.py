"""junkyard: outfits between The Sims 4, VRChat and GTA VI. With no command it opens the JUNKYARD window.

  junkyard list    <file>...                          outfits in Sims 4 packages; meshes and textures in
                                                     .unitypackage / .fbx / .glb / .obj
  junkyard export  <package>... --out DIR             one Sims outfit as .glb + .png
  junkyard bake    --package P | --source S --garment SIXNG_DIR --out DIR
                                                     an outfit's print onto a GTA VI garment
  junkyard fit-avatar --package P --avatar A.fbx --out DIR
                                                     a Sims outfit onto a VRChat avatar (runs Blender)
  junkyard mod     --bake DIR/bake.json --store data/ttdb/....ttpf --name NAME --out MODS
                  [--library-xml LIB.xml --library-entry data.rpf/... --preset HEX]
  junkyard slots   <outfit> [--save-garage DIR]       the GTA VI outfit slot of each piece, and Lucia's
                                                     garments to swap it for
  junkyard swap    --source S --object PIECE --donor ENTRY.glb [--garment SIXNG.glb] --name NAME --out MODS
                                                     reshape a GTA VI garment into the piece (a vicerpf
                                                     model mod) and bake the piece's print for it
  junkyard hash    <name>...                          name64 and joaat of names
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

from . import __version__, align, bake, dbpf, fbx, garment, gltf, preview, simspart, skeleton, source, unitypkg, vicemod
from . import donor as donor_mod
from . import reshape, slots, swap


def _pkgs(paths: list[str]) -> list[dbpf.Package]:
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, _d, files in os.walk(p):
                for f in sorted(files):
                    if f.lower().endswith(".package"):
                        out.append(dbpf.Package(os.path.join(root, f)))
        else:
            out.append(dbpf.Package(p))
    if not out:
        raise SystemExit("no .package files given")
    return out


def cmd_list(a) -> int:
    others = [p for p in a.packages if not (os.path.isdir(p) or p.lower().endswith(".package"))]
    for p in others:
        print(source.describe(p))
    a.packages = [p for p in a.packages if p not in others]
    if not a.packages:
        return 0
    pk = _pkgs(a.packages)
    infos = simspart.list_parts(pk)
    if a.json:
        print(json.dumps([{
            "number": i.number, "key": str(i.key), "name": i.part.name if i.part else None,
            "body": i.part.body_name if i.part else None, "who": i.part.who if i.part else None,
            "meshes": [{"lod": l, "key": str(k), "here": f} for l, k, f in i.meshes],
            "texture": {"key": str(i.diffuse[0]), "here": i.diffuse[1]} if i.diffuse else None,
            "note": i.part.note if i.part else i.error} for i in infos], indent=2))
        return 0
    if not infos:
        loose = simspart.loose_resources(pk)
        print("No CAS parts (outfits) in these packages.")
        print(f"Meshes: {len(loose['meshes'])}" + "".join(f"\n  {k}" for k in loose["meshes"]))
        print(f"Images: {len(loose['images'])}" + "".join(f"\n  {k}" for k in loose["images"]))
        print("Use them with --mesh and --texture.")
        return 0
    for i in infos:
        print(i.label())
        if a.verbose and i.part:
            for l, k, f in i.meshes:
                print(f"     LOD {l}: {k} {'here' if f else 'missing'}")
            if i.diffuse:
                print(f"     texture: {i.diffuse[0]} {'here' if i.diffuse[1] else 'missing'}")
            if i.part.note:
                print(f"     note: {i.part.note}")
    return 0


def _load_outfit(a) -> source.Outfit:
    if a.source:
        return source.load(a.source, a.object, a.image, a.material, variant=a.variant,
                           keep_hardware=a.keep_hardware, skip_material=a.skip_material)
    if not a.package:
        raise SystemExit("give --package (Sims 4) or --source (.unitypackage, .fbx, .glb, .obj)")
    pk = _pkgs(a.package)
    out = source.from_sims(simspart.load(pk, a.part, a.lod, a.mesh, a.texture))
    if a.image:
        with open(a.image, "rb") as f:
            out.textures = [source._rgba(f.read())]
    return out


def cmd_export(a) -> int:
    pk = _pkgs(a.packages)
    part = simspart.load(pk, a.part, a.lod, a.mesh, a.texture)
    info = simspart.export(part, a.out)
    print(json.dumps(info, indent=2))
    return 0


def cmd_bake(a) -> int:
    part = _load_outfit(a)
    g = garment.load(a.garment, a.shader, a.all_meshes, a.mesh_name)
    gpos, gfaces = g.positions_faces()
    guv = g.uv(a.uv)
    dst_lm = skeleton.landmarks(g.bones) if g.bones else None
    src_lm = part.landmarks()
    mode = a.fit
    if mode == "auto":
        mode = "bones" if (dst_lm and src_lm) else "box"
    if mode == "bones":
        if not dst_lm:
            raise SystemExit("--fit bones: the garment file has no ped skeleton. Export it with `sixng outfit ... "
                             "--parts` (the whole skeleton comes with it), or use --fit box.")
        if not src_lm:
            raise SystemExit("--fit bones: the outfit has no skeleton with recognisable bone names; use --fit box")
        turn = 180 if a.turn == "auto" else int(a.turn)
        bf = align.fit_bones(part.positions, part.bones, part.skin, src_lm, dst_lm, turn, not a.no_arms, a.scale,
                             tuple(a.offset))
        spos = bf.positions
        alignment = bf.info
    else:
        fit = align.fit(part.positions, gpos, turn=a.turn, fit_mode=mode, icp=a.icp, scale=a.scale,
                        offset=tuple(a.offset))
        spos = align.apply(fit.matrix, part.positions)
        alignment = {"method": fit.method, "turn_degrees": fit.turn, "mean_gap_m": round(fit.residual, 4),
                     "matrix": fit.matrix.round(6).tolist()}
    return _bake_out(a, part, g, gpos, gfaces, guv, spos, alignment)


def _bake_out(a, part, g, gpos, gfaces, guv, spos, alignment, quiet_fit: bool = False) -> int:
    """Bake the lined-up outfit (spos) onto the garment (gpos) and write print.png, previews and bake.json to a.out."""
    size = (a.size, a.size) if a.height is None else (a.size, a.height)
    maxd = a.max_distance
    if maxd is None:
        lo, hi = np.percentile(gpos, 0.5, axis=0), np.percentile(gpos, 99.5, axis=0)
        maxd = float(max(hi - lo)) * 0.06  # 6 % of the garment's size
    res = bake.bake(gpos, gfaces, guv, spos, part.faces, part.uvs, part.textures, size, maxd, s_face_tex=part.face_tex)
    os.makedirs(a.out, exist_ok=True)
    png = simspart.png_bytes(res.image)
    with open(os.path.join(a.out, "print.png"), "wb") as f:
        f.write(png)
    preview.sheet(res.points, res.point_rgba).save(os.path.join(a.out, "preview.png"))
    # the garment with the print on it, as the pattern layer would place it
    w = gltf.Writer()
    w.add_mesh("garment_with_print", gpos, gfaces,
               [guv * np.array(res.scale, np.float32) + np.array(res.translation, np.float32)], png=png)
    w.save(os.path.join(a.out, "preview_garment.glb"))
    w = gltf.Writer()
    w.add_mesh("gta_garment", gpos, gfaces, color=(0.55, 0.55, 0.6, 1.0))
    for ti, tex in enumerate(part.textures):
        sel = part.face_tex == ti
        if sel.any():
            w.add_mesh(f"outfit_aligned_{ti}", spos, part.faces[sel], [part.uvs], png=simspart.png_bytes(tex))
    w.save(os.path.join(a.out, "preview_alignment.glb"))
    report = {
        "tool": f"junkyard {__version__}",
        "sims": {"name": part.name, "textures": part.texture_names, "triangles": int(len(part.faces)),
                 "source": os.path.abspath(a.source) if a.source else [os.path.abspath(p) for p in a.package],
                 "notes": part.notes},
        "garment": {"glb": os.path.abspath(g.glb), "meshes": [p.mesh_name for p in g.prims],
                    "shaders": sorted({s for s in (g.shader_of.get(p.mesh_name) for p in g.prims) if s is not None}),
                    "presets": {str(k): v for k, v in g.presets.items()}, "stores": g.stores, "notes": g.notes},
        "alignment": alignment,
        "uv_set": a.uv, "size": list(size), "uv_min": res.uv_min, "uv_max": res.uv_max,
        "pattern": {"scale": res.scale, "translation": res.translation, "rotation": 0.0},
        "coverage": round(res.covered, 4), "uv_overlap": round(res.overlap, 4), "texels": res.texels,
        "max_distance_m": round(maxd, 4), "gap_p95_m": round(res.distance_p95, 4),
        "print_png": os.path.abspath(os.path.join(a.out, "print.png")),
    }
    with open(os.path.join(a.out, "bake.json"), "w") as f:
        json.dump(report, f, indent=2)
    for n in ([] if quiet_fit else part.notes):
        print("Note: " + n)
    if quiet_fit:
        pass
    elif alignment["method"] == "bones":
        arms = alignment.get("arms", {})
        turned = ", ".join(f"{k} arm turned {v['turned']} deg" for k, v in arms.items() if isinstance(v, dict))
        print(f"Lined up by bones ({', '.join(alignment['landmarks'])}){'; ' + turned if turned else ''}.")
        if "note" in arms:
            print("Note: " + arms["note"])
    else:
        print(f"Lined up by outline ({alignment['method']}).")
    print(f"Baked '{part.name}' onto {len(g.prims)} garment mesh(es): {res.covered:.0%} of the garment's "
          f"texels got the print (gap 95th percentile {res.distance_p95 * 100:.1f} cm).")
    if res.overlap > 0.05:
        print(f"Note: {res.overlap:.0%} of UV set {a.uv} is drawn twice (mirrored or stacked pieces): "
              "those pieces share one part of the print.")
    if res.distance_p95 > maxd or res.covered < 0.5:
        if alignment.get("method") == "bones":
            print(f"Note: {1 - res.covered:.0%} of the garment has no outfit near it. If the outfit is cut "
                  "differently (open front, off the shoulder, cropped), those parts keep the garment's own "
                  "colour in game; --max-distance 0.5 fills them from the nearest outfit surface instead. If "
                  "it looks misplaced, check preview_alignment.glb and try --turn, --scale or --offset.")
        else:
            print("Note: the outfit and the garment line up poorly; check preview_alignment.glb and try "
                  "--turn, --fit, --icp, --scale or --offset.")
    print(f"Wrote {a.out}: print.png, preview.png, preview_garment.glb, preview_alignment.glb, bake.json")
    return 0


def cmd_mod(a) -> int:
    with open(a.bake) as f:
        rep = json.load(f)
    with open(rep["print_png"], "rb") as f:
        png = f.read()
    tex_name = a.texture_name or vicemod.texture_name(a.name)
    th = vicemod.name64(tex_name)
    patch = None
    report = None
    if a.library_xml:
        preset = a.preset
        if not preset:
            ps = sorted(set(rep["garment"]["presets"].values()))
            if len(ps) != 1:
                raise SystemExit("give --preset: the garment's model.json names "
                                 + (", ".join(ps) if ps else "no preset"))
            preset = ps[0]
        if not a.library_entry:
            raise SystemExit("give --library-entry: the library's path as vicerpf names it (data.rpf/...)")
        subs = [0] if a.subs == "auto" else [int(s) for s in a.subs.split(",")]
        if a.subs == "auto":
            probe = vicemod.preset_patch(a.library_xml, preset, [])[1]
            subs = probe["subs"] or [0]
        params = vicemod.pattern_params(th, rep["pattern"]["scale"], rep["pattern"]["translation"], subs,
                                        a.opacity, a.clear_layers)
        patch, report = vicemod.preset_patch(a.library_xml, preset, params)
        report["subs_patched"] = subs
    info = {"bake": rep, "texture_name": tex_name, "texture_hash": f"{th:016x}", "store": a.store,
            "preset_patch": report}
    files = vicemod.write_mod(a.out, a.name, a.store, tex_name, png, info, patch, a.library_entry, a.build,
                              f"{rep['sims']['name']} print (junkyard)")
    print("Wrote:")
    for p in files:
        print("  " + p)
    print(f"Texture '{tex_name}' = hash {th:016x}.")
    if patch is None:
        print("No preset patch (no --library-xml): the print is added to the store, but no garment uses it yet.")
    else:
        print(f"Preset {report['preset']}: {report['set']} values changed, {report['added']} added, "
              f"sub-materials {report['subs_patched']}.")
    folder = os.path.join(a.out, vicemod.mod_slug(a.name))
    print(f"Next: vicerpf mod check <game folder> \"{folder}\"   then   vicerpf mod install <game folder> \"{folder}\"")
    return 0


def find_blender(given: str | None) -> str | None:
    import glob
    import shutil
    if given:
        return given if os.path.exists(given) else None
    env = os.environ.get("JUNKYARD_BLENDER")
    if env and os.path.exists(env):
        return env
    from .system import blender
    return shutil.which("blender") or blender() or None


def cmd_fit_avatar(a) -> int:
    import subprocess
    os.makedirs(a.out, exist_ok=True)
    if a.outfit:
        glb = a.outfit
    else:
        if not a.package:
            raise SystemExit("give --package (and --part) or --outfit")
        part = simspart.load(_pkgs(a.package), a.part, a.lod, a.mesh, a.texture)
        info = simspart.export(part, os.path.join(a.out, "outfit"))
        glb = info["files"][0]
        print(f"Exported '{part.name}' ({part.body}) to {glb}")
    bl = find_blender(a.blender)
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fit_to_avatar.py")
    args = ["--outfit", glb, "--avatar", a.avatar, "--out", a.out, "--offset", str(a.offset),
            "--lift", str(a.lift), "--scale", str(a.scale), "--turn", str(a.turn)]
    if a.arm_angle is not None:
        args += ["--arm-angle", str(a.arm_angle)]
    if a.body:
        args += ["--body", a.body]
    if bl is None:
        print("Blender wasn't found (give --blender PATH). Run this yourself:")
        print("  blender -b -P \"" + script + "\" -- " + " ".join(f'"{x}"' if " " in x else x for x in args))
        return 1
    cmd = [bl, "-b", "--factory-startup", "-P", script, "--", *args] if "blender" in os.path.basename(bl).lower() \
        else [bl, script, "--", *args]
    p = subprocess.run(cmd, capture_output=True, text=True)
    for line in p.stdout.splitlines():
        if line.startswith("[fit_to_avatar]"):
            print(line[len("[fit_to_avatar] "):])
    if p.returncode != 0:
        print((p.stdout + p.stderr)[-4000:], file=sys.stderr)
        return p.returncode
    return 0


def cmd_hash(a) -> int:
    for n in a.names:
        print(f"{n}: name64 {vicemod.name64(n):016x}  joaat {vicemod.joaat(n):08x}")
    return 0


def _pieces(path: str, variant: str | None = None):
    """(piece name, positions, material names, landmarks) of each mesh of an outfit file."""
    k = source.kind(path)
    out = []
    if k in ("unity", "fbx"):
        if k == "unity":
            pkg = unitypkg.Package(path)
            assets = [x for x in pkg.meshes() if x.ext == ".fbx"]
            files = [(x.path, x.data) for x in assets]
        else:
            pkg = None
            with open(path, "rb") as f:
                files = [(path, f.read())]
        for fpath, data in files:
            sc = fbx.load(data)
            lm = skeleton.landmarks([skeleton.Bone(b.name, b.head, b.parent) for b in sc.bones]) if sc.bones else None
            rends = {}
            if pkg is not None:
                pre = pkg.variant(variant, [m.name for m in sc.meshes])
                rends = pkg.prefab_renderers(pre) if pre is not None else {}
            for m in sc.meshes:
                mats = list(m.materials)
                for g in rends.get(m.name, []):
                    a = pkg.assets.get(g) if g else None
                    if a is not None:
                        mats.append(pkg.material_name(a))
                label = m.name if len(files) == 1 else f"{os.path.basename(fpath)}:{m.name}"
                out.append((label, m.positions, mats, lm))
        return out
    if k == "gltf":
        prims = gltf.read(path)
        bones = gltf.read_skeleton(path)
        lm = skeleton.landmarks(bones) if bones else None
        for p in prims:
            out.append((p.mesh_name, p.positions, [], lm))
        return out
    if k == "obj":
        o = source.load(path, ".*")
        return [(o.name, o.positions, [], None)]
    raise SystemExit("slots reads .unitypackage, .fbx, .glb and .obj outfits")


def cmd_slots(a) -> int:
    rows = []
    for name, pos, mats, lm in _pieces(a.source, a.variant):
        p = slots.place(name.split(":")[-1], pos, lm, mats)
        row = {"piece": name, "slot": p.slot, "how": p.how, "types": p.types[:6], "candidates": []}
        if a.save_garage and p.slot:
            for c in slots.suggest(a.save_garage, p.slot, p.types, a.who, a.limit):
                row["candidates"].append({"model": c.model, "type": c.type, "names": c.names, "pattern": c.pattern,
                                          "tested": c.tested,
                                          "colours": [{"item": i, "colour": col, "tag": t} for i, col, t in c.colours]})
        rows.append(row)
    if a.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    for r in rows:
        print(f"{r['piece']}: {r['slot'] or 'no slot'}  ({r['how']})")
        if r["slot"] and not r["candidates"]:
            print("    garment types to swap it for: " + ", ".join(r["types"][:4]))
        for c in r["candidates"]:
            cols = ", ".join(x["colour"] or x["item"] for x in c["colours"][:4]) + (
                f" (+{len(c['colours']) - 4})" if len(c["colours"]) > 4 else "")
            nm = " / ".join(c["names"][:3]) + (" / ..." if len(c["names"]) > 3 else "") if c["names"] else c["type"]
            print(f"    {c['model']:<26} {nm} [{cols}]"
                  f"{'' if c['tested'] else '  (not seen in a game save)'}")
    if a.save_garage:
        print("\nTo swap a piece for one of these, find its model file and convert it with vicerpf:\n"
              "  vicerpf find <game folder> \"<model>_*+hi.zdd\"\n"
              "  vicerpf convert <the entry's path, as find gives it> -o donor\n"
              "then: junkyard swap --source <outfit> --object <piece> --donor donor/.../<entry>.glb ...")
    elif any(r["slot"] for r in rows):
        print("\nGive --save-garage <your Save Garage folder> to list Lucia's garments in each slot.")
    return 0


def cmd_swap(a) -> int:
    part = _load_outfit(a)
    piece = part.name.split(": ")[-1]
    place = slots.place(piece, part.positions, part.landmarks())
    d = donor_mod.load(a.donor)
    wpos, wfaces, winv = d.weld()
    dtype = swap.donor_type(a.donor)
    dslot = swap.slot_of_type(dtype)
    notes = []
    if place.slot and dslot and place.slot != dslot:
        notes.append(f"the piece looks like a {place.slot.lower()} ({place.how}) but the donor {dtype} is a "
                     f"{dslot.lower()}: in game it takes the {dslot.lower()} slot")
    g = frame = dst_lm = None
    if a.garment:
        g = garment.load(a.garment, a.shader, a.all_meshes, a.mesh_name)
        gpos, gfaces = g.positions_faces()
        frame = swap.match_frame(wpos, gpos.astype(np.float64))
        dst_lm = skeleton.landmarks(g.bones) if g.bones else None
    spos, alignment = swap.fit_piece(part, wpos, frame, dst_lm, a.fit, a.turn, not a.no_arms, a.scale,
                                     tuple(a.offset))
    r = reshape.reshape(wpos, wfaces, spos, part.faces.astype(np.int64), reach=a.reach, max_inward=a.max_inward)
    new_pos = r.positions[winv]
    new_nrm = reshape.carry_normals(d.normals, winv, wpos, r.positions, wfaces)
    name = vicemod.mod_slug(a.name)
    root = os.path.join(a.out, name)
    entry = donor_mod.entry_path(a.donor)
    mpath = os.path.join(root, *entry.split("/"))
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    d.save(mpath, new_pos, new_nrm)
    vicemod.write_manifest(root, name, [mpath], a.build, f"{piece} in place of {os.path.basename(a.donor)} "
                                                        f"(made with junkyard)")
    work = os.path.join(a.out, f"{name}.junkyard")
    os.makedirs(work, exist_ok=True)
    # previews: the donor as it was (left), reshaped (middle), the piece (right)
    w = gltf.Writer()
    dx = float(np.ptp(wpos[:, 0])) * 1.3 + 0.2
    w.add_mesh("donor_before", (wpos - [dx, 0, 0]).astype(np.float32), wfaces, color=(0.6, 0.62, 0.68, 1.0))
    w.add_mesh("donor_reshaped", r.positions.astype(np.float32), wfaces, color=(0.35, 0.55, 0.95, 1.0))
    for ti, tex in enumerate(part.textures):
        sel = part.face_tex == ti
        if sel.any():
            w.add_mesh(f"piece_{ti}", (spos + [dx, 0, 0]).astype(np.float32), part.faces[sel], [part.uvs],
                       png=simspart.png_bytes(tex))
    w.save(os.path.join(work, "swap_preview.glb"))
    report = {"tool": f"junkyard {__version__}", "piece": part.name, "slot": place.slot, "slot_how": place.how,
              "donor": {"glb": os.path.abspath(a.donor), "entry": entry, "type": dtype, "slot": dslot,
                        "vertices": int(len(d.positions)), "triangles": int(len(d.faces))},
              "frame": None if frame is None else {"matrix": frame.matrix.tolist(), "residual_mm": frame.residual_mm},
              "alignment": alignment, "reshape": r.info, "model": os.path.abspath(mpath),
              "notes": part.notes + notes}
    for n in part.notes + notes:
        print("Note: " + n)
    how = alignment.get("method")
    print(f"Slot: {place.slot or 'none'} ({place.how}); donor {dtype or '?'}"
          f"{' (' + dslot + ')' if dslot else ''}.")
    print(f"Lined up by {'bones' if how == 'bones' else 'outline (no --garment skeleton)'}; reshaped "
          f"{r.info['vertices']} vertices, {r.info['triangles']} triangles kept: {r.info['on_piece']:.0%} of the "
          f"garment now lies on the piece, {r.info['piece_covered']:.0%} of the piece is covered "
          f"(gap: half within {r.info['gap_p50_cm']} cm, 95% within {r.info['gap_p95_cm']} cm).")
    if r.info["piece_covered"] < 0.6:
        print("Note: much of the piece is not covered: the piece is bigger than the donor can stretch to, or cut "
              "differently. A donor closer to the piece's shape covers more; --reach lets the garment look farther.")
    print(f"Wrote the model: {mpath}")
    if g is not None and not a.no_print:
        gnew, gd = swap.transfer(gpos.astype(np.float64), wpos, r.positions, frame)
        if np.percentile(gd, 95) > 0.003:
            print("Note: some of the garment's vertices have no donor vertex in their place; the print may be "
                  "off there (is --garment the same model as --donor?)")
        ns = argparse.Namespace(**vars(a))
        ns.out = os.path.join(work, "print")
        _bake_out(ns, part, g, gnew.astype(np.float32), gfaces, g.uv(a.uv),
                  (spos @ frame.matrix.T).astype(np.float32), alignment, quiet_fit=True)
        report["print"] = os.path.abspath(os.path.join(ns.out, "bake.json"))
        print(f"Add the print to the same mod:  junkyard mod --bake \"{report['print']}\" --store <store .ttpf> "
              f"--name {name} --out \"{a.out}\"")
    elif g is None:
        print("No print: give --garment (the same garment exported with SixNG `outfit`) for the bone fit and the "
              "print. Without it the garment keeps its own colours.")
    with open(os.path.join(work, "swap.json"), "w") as f:
        json.dump(report, f, indent=2)
    print(f"Previews and report: {work}")
    return 0


def cmd_app(a) -> int:
    from . import app
    return app.run(getattr(a, "port", 0), not getattr(a, "no_window", False))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="junkyard", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"junkyard {__version__}")
    ap.set_defaults(fn=cmd_app)
    sub = ap.add_subparsers(dest="cmd")

    s = sub.add_parser("app", help="open the window (the same as giving no command)")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--no-window", action="store_true", help="only run the service and say its address")
    s.set_defaults(fn=cmd_app)

    s = sub.add_parser("list", help="outfits in Sims 4 packages; meshes and textures in .unitypackage / .fbx / .glb / .obj")
    s.add_argument("packages", nargs="+")
    s.add_argument("-v", "--verbose", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_list)

    def part_args(p, positional: bool):
        if positional:
            p.add_argument("packages", nargs="+")
        else:
            p.add_argument("--package", action="append", help="Sims 4 .package (repeat for more)")
        p.add_argument("--part", help="outfit: number from 'list', name or CAS part instance")
        p.add_argument("--lod", type=int, help="mesh detail level (default: the most detailed)")
        p.add_argument("--mesh", help="GEOM key or instance, instead of the outfit's")
        p.add_argument("--texture", help="image key or instance, instead of the outfit's diffuse")

    s = sub.add_parser("export", help="one outfit as .glb + .png")
    part_args(s, True)
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_export)

    s = sub.add_parser("bake", help="bake an outfit's print onto a SixNG-exported garment")
    part_args(s, False)
    s.add_argument("--source", help="instead of --package: VRChat clothing (.unitypackage or .fbx), or .glb / .obj")
    s.add_argument("--object", help="which meshes of --source (name or pattern; in a .unitypackage with several FBX "
                   "files, \"File.fbx:Mesh\")")
    s.add_argument("--material", help="in a .unitypackage: use this one material's texture on every part")
    s.add_argument("--keep-hardware", action="store_true",
                   help="also bake metal trims (zips, chains, buttons; left out by default: they print as flat white)")
    s.add_argument("--skip-material", help="leave out materials whose name matches this pattern")
    s.add_argument("--variant", help="in a .unitypackage: take materials from the prefab whose name holds this "
                                     "(a colour variant, e.g. \"003 Black\"); default the first")
    s.add_argument("--image", help="use this image as the outfit's texture (a file, or a path in the .unitypackage)")
    s.add_argument("--garment", required=True, help="SixNG export folder (model.glb + model.json) or .glb")
    s.add_argument("--out", required=True)
    s.add_argument("--uv", type=int, default=1, help="garment UV set the print is laid on (default 1: tiling set)")
    s.add_argument("--size", type=int, default=1024, help="print width in pixels (default 1024)")
    s.add_argument("--height", type=int, help="print height (default: same as width)")
    s.add_argument("--max-distance", type=float, help="metres; farther garment points get no print "
                   "(default 6%% of the garment's size)")
    s.add_argument("--turn", default="auto", help="'auto', 180 or 0: degrees to turn the outfit about Y")
    s.add_argument("--fit", default="auto", choices=["auto", "bones", "box", "uniform", "none"],
                   help="auto (default): by bones when both sides have a skeleton (VRChat outfits; garments "
                   "exported with `sixng outfit`; Sims outfits use the Sims body's known proportions), else by outline")
    s.add_argument("--no-arms", action="store_true", help="with --fit bones: don't turn the outfit's arms to the ped's")
    s.add_argument("--icp", action="store_true", help="refine the fit by closest points")
    s.add_argument("--scale", type=float, help="extra scale on top of the fit")
    s.add_argument("--offset", type=float, nargs=3, default=[0.0, 0.0, 0.0], metavar=("X", "Y", "Z"))
    s.add_argument("--shader", type=int, action="append", help="only meshes of this shader index (repeat)")
    s.add_argument("--all-meshes", action="store_true", help="every mesh, not only ped_standard_muv clothing")
    s.add_argument("--mesh-name", help="only meshes whose name matches this pattern (for whole-outfit .glb files)")
    s.set_defaults(fn=cmd_bake)

    s = sub.add_parser("mod", help="write a vicerpf mod folder from a bake")
    s.add_argument("--bake", required=True, help="bake.json that 'bake' wrote")
    s.add_argument("--store", required=True, help="texture store to add the print to, its path in the game "
                   "folder (data/ttdb/....ttpf); it must hold a texture of the print's size")
    s.add_argument("--name", required=True, help="mod name (folder)")
    s.add_argument("--out", required=True)
    s.add_argument("--texture-name", help="name of the added texture (default v2g_<mod name>)")
    s.add_argument("--library-xml", help="the clothing library as `vicerpf convert` wrote it (XML)")
    s.add_argument("--library-entry", help="its entry path, as vicerpf names it (data.rpf/...)")
    s.add_argument("--preset", help="garment preset, 8 hex digits (default: the one model.json names)")
    s.add_argument("--subs", default="auto", help="sub-materials to print on: 'auto' (all the preset uses) or 0,1,...")
    s.add_argument("--opacity", type=float, default=1.0)
    s.add_argument("--clear-layers", action="store_true", help="also hide the garment's own tint-mask layers")
    s.add_argument("--build", default="1.0.2.1", help="game build the mod is for (vicerpf-mod.json 'build')")
    s.set_defaults(fn=cmd_mod)

    s = sub.add_parser("fit-avatar", help="fit a Sims 4 outfit onto a VRChat avatar (runs Blender)")
    part_args(s, False)
    s.add_argument("--outfit", help="instead of --package: an outfit .glb that `export` wrote")
    s.add_argument("--avatar", required=True, help="the avatar's .fbx (or .glb)")
    s.add_argument("--out", required=True)
    s.add_argument("--body", help="the avatar's body mesh name (default: found by itself)")
    s.add_argument("--arm-angle", type=float, help="the outfit's sleeve angle below horizontal, if the avatar is "
                   "in T-pose and the sleeves hang down (e.g. 45)")
    s.add_argument("--offset", type=float, default=3.0, help="gap kept outside the body, mm (default 3)")
    s.add_argument("--lift", type=float, default=0.0, help="move the outfit up, metres")
    s.add_argument("--scale", type=float, default=1.0, help="extra width and depth scale")
    s.add_argument("--turn", type=int, default=0, choices=[0, 180])
    s.add_argument("--blender", help="path to blender (default: found by itself)")
    s.set_defaults(fn=cmd_fit_avatar)

    s = sub.add_parser("slots", help="the GTA VI outfit slot of each piece of an outfit, and garments to swap")
    s.add_argument("source", help="the outfit: .unitypackage, .fbx, .glb or .obj")
    s.add_argument("--variant", help="in a .unitypackage: the colour variant's prefab (for material names)")
    s.add_argument("--save-garage", help="your Save Garage folder: list Lucia's garments in each slot")
    s.add_argument("--who", default="lucia", choices=["lucia", "jason"])
    s.add_argument("--limit", type=int, default=5, help="garment models listed per piece (default 5)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_slots)

    s = sub.add_parser("swap", help="reshape a GTA VI garment into a VRChat piece (vicerpf model mod) and bake its print")
    s.add_argument("--source", required=True, help="the VRChat outfit (.unitypackage, .fbx, .glb or .obj)")
    s.add_argument("--object", help="the piece (mesh name or pattern; in a .unitypackage with several FBX files, "
                   "\"File.fbx:Mesh\")")
    s.add_argument("--variant", help="in a .unitypackage: the colour variant's prefab")
    s.add_argument("--material", help="in a .unitypackage: use this one material's texture on every part")
    s.add_argument("--image", help="use this image as the piece's texture")
    s.add_argument("--keep-hardware", action="store_true", help="keep metal trims (zips, chains, buttons)")
    s.add_argument("--skip-material", help="leave out materials whose name matches this pattern")
    s.add_argument("--donor", required=True, help="the GTA VI garment to reshape: its <entry>.glb as `vicerpf "
                   "convert` wrote it, in the folder convert made (its path in the package is kept)")
    s.add_argument("--garment", help="the same garment exported with SixNG `outfit` (ped skeleton and print UVs): "
                   "for the bone fit and the print")
    s.add_argument("--name", required=True, help="mod name (folder)")
    s.add_argument("--out", required=True, help="mods folder")
    s.add_argument("--reach", type=float, default=0.08, help="farthest a garment point looks for the piece, metres "
                   "(default 0.08)")
    s.add_argument("--max-inward", type=float, default=0.01, help="farthest a garment point may move inward of "
                   "where it was, metres (default 0.01): keeps it off the body")
    s.add_argument("--no-print", action="store_true", help="only the model, no print")
    s.add_argument("--fit", default="auto", choices=["auto", "bones", "box", "uniform", "none"])
    s.add_argument("--turn", default="auto", help="'auto', 180 or 0")
    s.add_argument("--no-arms", action="store_true")
    s.add_argument("--scale", type=float)
    s.add_argument("--offset", type=float, nargs=3, default=[0.0, 0.0, 0.0], metavar=("X", "Y", "Z"))
    s.add_argument("--uv", type=int, default=1, help="garment UV set of the print (default 1)")
    s.add_argument("--size", type=int, default=1024)
    s.add_argument("--height", type=int)
    s.add_argument("--max-distance", type=float, help="print: farthest a garment point takes the piece's colour")
    s.add_argument("--shader", type=int, action="append", help=argparse.SUPPRESS)
    s.add_argument("--all-meshes", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--mesh-name", help=argparse.SUPPRESS)
    s.add_argument("--build", default="1.0.2.1")
    s.set_defaults(fn=cmd_swap, package=None, part=None, lod=None, mesh=None, texture=None, icp=False)

    from . import render
    render.command(sub)

    s = sub.add_parser("hash", help="name64 and joaat of names")
    s.add_argument("names", nargs="+")
    s.set_defaults(fn=cmd_hash)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (simspart.PartError, garment.GarmentError, vicemod.PatchError, dbpf.PackageError, source.SourceError,
            fbx.FbxError, unitypkg.UnityPackageError, donor_mod.DonorError, swap.SwapError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
