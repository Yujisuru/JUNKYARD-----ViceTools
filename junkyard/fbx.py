"""Binary FBX (7.x) meshes: the format VRChat clothing comes in.

Node records (FBX binary): end offset, property count, property bytes (u32 each before 7.5, u64 from
7.5), u8 name length, name, properties, children, then an empty record. Properties: Y i16, C bool,
I i32, F f32, D f64, L i64, S string, R raw, and arrays f d l i b (u32 count, u32 encoding, u32
byte length, data, zlib when encoding is 1).

Read here: every mesh Model with its Geometry (Vertices, PolygonVertexIndex, the first UV layer, the
material layer), its Materials in connection order and each one's diffuse texture file, the node
transforms as Blender's importer composes them (Maya-style, with pre/post rotation and pivots,
geometric transforms not inherited), and the file's axes and unit (GlobalSettings). Output is in glTF
axes (Y up, models facing +Z) and metres, with UVs top-down like glTF's.
"""
from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass, field

import numpy as np


class FbxError(Exception):
    pass


@dataclass
class Node:
    name: str
    props: list
    children: list = field(default_factory=list)

    def find(self, name: str):
        for c in self.children:
            if c.name == name:
                return c
        return None

    def all(self, name: str):
        return [c for c in self.children if c.name == name]


_ARR = {ord("f"): ("<f4", 4), ord("d"): ("<f8", 8), ord("l"): ("<i8", 8), ord("i"): ("<i4", 4), ord("b"): ("<u1", 1)}


def _read_props(b: bytes, p: int, n: int) -> tuple[list, int]:
    props = []
    for _ in range(n):
        t = b[p]
        p += 1
        if t == ord("Y"):
            props.append(struct.unpack_from("<h", b, p)[0]); p += 2
        elif t == ord("C"):
            props.append(bool(b[p])); p += 1
        elif t == ord("I"):
            props.append(struct.unpack_from("<i", b, p)[0]); p += 4
        elif t == ord("F"):
            props.append(struct.unpack_from("<f", b, p)[0]); p += 4
        elif t == ord("D"):
            props.append(struct.unpack_from("<d", b, p)[0]); p += 8
        elif t == ord("L"):
            props.append(struct.unpack_from("<q", b, p)[0]); p += 8
        elif t in (ord("S"), ord("R")):
            ln = struct.unpack_from("<I", b, p)[0]
            raw = b[p + 4:p + 4 + ln]
            p += 4 + ln
            props.append(raw.decode("utf-8", "replace") if t == ord("S") else raw)
        elif t in _ARR:
            count, enc, blen = struct.unpack_from("<III", b, p)
            p += 12
            data = b[p:p + blen]
            p += blen
            if enc == 1:
                data = zlib.decompress(data)
            dt, _sz = _ARR[t]
            props.append(np.frombuffer(data, dt, count=count))
        else:
            raise FbxError(f"unknown property type {chr(t)!r}")
    return props, p


def _read_node(b: bytes, p: int, wide: bool) -> tuple[Node | None, int]:
    if wide:
        end, nprops, _plen = struct.unpack_from("<QQQ", b, p)
        p += 24
    else:
        end, nprops, _plen = struct.unpack_from("<III", b, p)
        p += 12
    nlen = b[p]
    p += 1
    if end == 0:
        return None, p
    name = b[p:p + nlen].decode("ascii", "replace")
    p += nlen
    props, p = _read_props(b, p, nprops)
    node = Node(name, props)
    while p < end:
        child, p = _read_node(b, p, wide)
        if child is None:
            break
        node.children.append(child)
    return node, end


def parse(data: bytes) -> Node:
    if not data.startswith(b"Kaydara FBX Binary  \x00"):
        if data[:200].lstrip().startswith(b";") or b"FBXHeaderExtension:" in data[:4000]:
            raise FbxError("this is an ASCII FBX: save it as binary FBX (Blender's FBX export does by default)")
        raise FbxError("not an FBX file")
    version = struct.unpack_from("<I", data, 23)[0]
    wide = version >= 7500
    p = 27
    root = Node("", [])
    while p < len(data) - 13:
        node, p = _read_node(data, p, wide)
        if node is None:
            break
        root.children.append(node)
    return root


def _props70(node: Node | None) -> dict:
    out = {}
    if node is None:
        return out
    p70 = node.find("Properties70")
    if p70 is None:
        return out
    for p in p70.all("P"):
        if p.props:
            out[p.props[0]] = p.props[4:]
    return out


def _vec(props: dict, key: str, default):
    v = props.get(key)
    if not v or len(v) < 3:
        return np.array(default, float)
    return np.array(v[:3], float)


def _rot(deg, order: str = "XYZ") -> np.ndarray:
    rx, ry, rz = (math.radians(a) for a in deg)
    m = {
        "X": np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]]),
        "Y": np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]]),
        "Z": np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]]),
    }
    r = np.eye(3)
    for ax in order:  # 'XYZ': X first, so R = Rz @ Ry @ Rx
        r = m[ax] @ r
    out = np.eye(4)
    out[:3, :3] = r
    return out


def _t(v) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = v
    return m


def _s(v) -> np.ndarray:
    return np.diag([v[0], v[1], v[2], 1.0])


_ORDERS = {0: "XYZ", 1: "XZY", 2: "YZX", 3: "YXZ", 4: "ZXY", 5: "ZYX", 6: "XYZ"}


def _local(props: dict) -> tuple[np.ndarray, np.ndarray]:
    """(node matrix, geometric matrix) as Blender's import_fbx builds them."""
    loc = _vec(props, "Lcl Translation", (0, 0, 0))
    rot = _vec(props, "Lcl Rotation", (0, 0, 0))
    sca = _vec(props, "Lcl Scaling", (1, 1, 1))
    roff = _vec(props, "RotationOffset", (0, 0, 0))
    rpiv = _vec(props, "RotationPivot", (0, 0, 0))
    soff = _vec(props, "ScalingOffset", (0, 0, 0))
    spiv = _vec(props, "ScalingPivot", (0, 0, 0))
    active = bool((props.get("RotationActive") or [0])[0])
    if active:
        pre = _vec(props, "PreRotation", (0, 0, 0))
        post = _vec(props, "PostRotation", (0, 0, 0))
        order = _ORDERS.get(int((props.get("RotationOrder") or [0])[0]), "XYZ")
    else:
        pre = post = np.zeros(3)
        order = "XYZ"
    m = (_t(loc) @ _t(roff) @ _t(rpiv) @ _rot(pre) @ _rot(rot, order) @ np.linalg.inv(_rot(post))
         @ _t(-rpiv) @ _t(soff) @ _t(spiv) @ _s(sca) @ _t(-spiv))
    g = (_t(_vec(props, "GeometricTranslation", (0, 0, 0))) @ _rot(_vec(props, "GeometricRotation", (0, 0, 0)))
         @ _s(_vec(props, "GeometricScaling", (1, 1, 1))))
    return m, g


# Blender's fbx_utils.RIGHT_HAND_AXES: (up, forward) -> FBX ((UpAxis, sign), (FrontAxis, sign), (CoordAxis, sign))
_RIGHT_HAND_AXES = {
    ('X', '-Y'): ((0, 1), (1, 1), (2, 1)), ('X', 'Y'): ((0, 1), (1, -1), (2, -1)),
    ('X', '-Z'): ((0, 1), (2, 1), (1, -1)), ('X', 'Z'): ((0, 1), (2, -1), (1, 1)),
    ('-X', '-Y'): ((0, -1), (1, 1), (2, -1)), ('-X', 'Y'): ((0, -1), (1, -1), (2, 1)),
    ('-X', '-Z'): ((0, -1), (2, 1), (1, 1)), ('-X', 'Z'): ((0, -1), (2, -1), (1, -1)),
    ('Y', '-X'): ((1, 1), (0, 1), (2, -1)), ('Y', 'X'): ((1, 1), (0, -1), (2, 1)),
    ('Y', '-Z'): ((1, 1), (2, 1), (0, 1)), ('Y', 'Z'): ((1, 1), (2, -1), (0, -1)),
    ('-Y', '-X'): ((1, -1), (0, 1), (2, 1)), ('-Y', 'X'): ((1, -1), (0, -1), (2, -1)),
    ('-Y', '-Z'): ((1, -1), (2, 1), (0, -1)), ('-Y', 'Z'): ((1, -1), (2, -1), (0, 1)),
    ('Z', '-X'): ((2, 1), (0, 1), (1, 1)), ('Z', 'X'): ((2, 1), (0, -1), (1, -1)),
    ('Z', '-Y'): ((2, 1), (1, 1), (0, -1)), ('Z', 'Y'): ((2, 1), (1, -1), (0, 1)),
    ('-Z', '-X'): ((2, -1), (0, 1), (1, -1)), ('-Z', 'X'): ((2, -1), (0, -1), (1, 1)),
    ('-Z', '-Y'): ((2, -1), (1, 1), (0, 1)), ('-Z', 'Y'): ((2, -1), (1, -1), (0, -1)),
}


def _axis_vec(name: str) -> np.ndarray:
    v = np.zeros(3)
    v["XYZ".index(name[-1])] = -1.0 if name.startswith("-") else 1.0
    return v


def axis_matrix(settings: dict) -> np.ndarray:
    """File axes -> glTF axes, the way Blender's importer reads GlobalSettings and its glTF exporter writes
    (Blender: forward Y, up Z; glTF from Blender: (x, y, z) -> (x, z, -y))."""
    g = lambda k, d: int((settings.get(k) or [d])[0])  # noqa: E731
    key = ((g("UpAxis", 2), g("UpAxisSign", 1)), (g("FrontAxis", 1), g("FrontAxisSign", 1)),
           (g("CoordAxis", 0), g("CoordAxisSign", 1)))
    up, fwd = {v: k for k, v in _RIGHT_HAND_AXES.items()}.get(key, ("Z", "Y"))
    f, u = _axis_vec(fwd), _axis_vec(up)
    src = np.stack([np.cross(f, u), f, u], 1)  # columns: right, forward, up in file axes
    dst = np.eye(3)  # Blender: X right, Y forward, Z up
    to_blender = dst @ src.T
    blender_to_gltf = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)
    m = np.eye(4)
    m[:3, :3] = blender_to_gltf @ to_blender
    return m


@dataclass
class FbxBone:
    name: str
    head: np.ndarray  # (3,) glTF axes, metres, bind pose
    parent: str | None


@dataclass
class FbxMesh:
    name: str
    positions: np.ndarray  # (n, 3) metres, glTF axes; one vertex per polygon corner
    uvs: np.ndarray  # (n, 2), top-down (v = 0 at the image's top)
    faces: np.ndarray  # (m, 3)
    face_material: np.ndarray  # (m,) index into materials
    materials: list[str]
    textures: list[str | None]  # per material: the diffuse texture's file name, as written in the FBX
    skin: dict = field(default_factory=dict)  # bone name -> (n,) weight of each vertex
    shapes: dict = field(default_factory=dict)  # shape key -> (vertices, (k, 3) how far each moves at 100 %)
    shape_start: dict = field(default_factory=dict)  # shape key -> 0..1, as the file sets it


@dataclass
class FbxScene:
    meshes: list[FbxMesh]
    unit_m: float
    notes: list[str]
    bones: list[FbxBone] = field(default_factory=list)


def _clean_name(s: str) -> str:
    return s.split("\x00\x01")[0]


def normalize_weights(W: np.ndarray, max_bones: int = 4, min_weight: float = 0.001) -> tuple[np.ndarray, int]:
    """Per vertex (row): keep the max_bones strongest weights, drop tiny ones, rescale to add up to 1 - the
    rule Unity applies on import (maxBonesPerVertex 4, minBoneWeight 0.001) and Blender at deform time.
    Returns the weights and how many vertices' weights did not already add up to 1."""
    W = np.where(W >= min_weight, W, 0).astype(np.float32)
    if max_bones and W.shape[1] > max_bones:
        cut = np.argpartition(-W, max_bones - 1, axis=1)[:, max_bones:]
        np.put_along_axis(W, cut, 0, axis=1)
    tot = W.sum(1)
    off = int(((tot > 0) & (np.abs(tot - 1) > 0.01)).sum())
    ok = tot > 0
    W[ok] /= tot[ok, None]
    return W, off


def load(data: bytes, max_bones: int = 4) -> FbxScene:
    root = parse(data)
    notes = []
    gs = _props70(root.find("GlobalSettings"))
    unit = float((gs.get("UnitScaleFactor") or [1.0])[0]) / 100.0  # metres per file unit
    axes = axis_matrix(gs)
    objects = root.find("Objects")
    if objects is None:
        raise FbxError("FBX has no Objects")
    by_id = {}
    for o in objects.children:
        if o.props and isinstance(o.props[0], int):
            by_id[o.props[0]] = o
    parent: dict[int, int] = {}
    children_of: dict[int, list[tuple[int, str | None]]] = {}
    conns = root.find("Connections")
    for c in (conns.all("C") if conns else []):
        kind, child, par = c.props[0], c.props[1], c.props[2]
        prop = c.props[3] if len(c.props) > 3 else None
        children_of.setdefault(par, []).append((child, prop))
        if kind == "OO" and child in by_id and by_id[child].name == "Model" and (
                par == 0 or (par in by_id and by_id[par].name == "Model")):
            parent[child] = par  # (a bone is also the child of its skin cluster: not a parent)

    world_cache: dict[int, np.ndarray] = {}

    def world(mid: int) -> np.ndarray:
        if mid in world_cache:
            return world_cache[mid]
        node = by_id.get(mid)
        if node is None or node.name != "Model":
            return np.eye(4)
        m, _g = _local(_props70(node))
        p = parent.get(mid, 0)
        w = (world(p) if p in by_id else np.eye(4)) @ m
        world_cache[mid] = w
        return w

    def texture_of(mat_id: int) -> str | None:
        best = None
        for cid, prop in children_of.get(mat_id, []):
            t = by_id.get(cid)
            if t is None or t.name != "Texture":
                continue
            fname = None
            for key in ("RelativeFilename", "FileName"):
                n = t.find(key)
                if n is not None and n.props and n.props[0]:
                    fname = n.props[0]
                    break
            if fname is None:  # the Video holds it
                for vid, _ in children_of.get(cid, []):
                    v = by_id.get(vid)
                    if v is not None and v.name == "Video":
                        for key in ("RelativeFilename", "Filename"):
                            n = v.find(key)
                            if n is not None and n.props and n.props[0]:
                                fname = n.props[0]
                                break
            if fname is None:
                continue
            if prop in ("DiffuseColor", "Diffuse", "Maps|base_color_map", "base_color_map"):
                return fname
            if best is None and (prop is None or "normal" not in str(prop).lower()):
                best = fname
        return best

    to_out = axes @ np.diag([unit, unit, unit, 1.0])

    def matrix(node, key):
        n = node.find(key)
        if n is None or not n.props or len(n.props[0]) != 16:
            return None
        return np.asarray(n.props[0], float).reshape(4, 4).T  # stored column by column

    # bind matrices: a skin cluster's TransformLink, else the bind pose, else the node's own
    bind: dict[int, np.ndarray] = {}
    for o in objects.children:
        if o.name == "Pose" and len(o.props) > 2 and o.props[2] == "BindPose":
            for pn in o.all("PoseNode"):
                nid = pn.find("Node").props[0] if pn.find("Node") is not None else None
                m = matrix(pn, "Matrix")
                if nid is not None and m is not None:
                    bind.setdefault(nid, m)
    clusters: dict[int, int] = {}  # cluster id -> bone id
    for cid, o in by_id.items():
        if o.name == "Deformer" and len(o.props) > 2 and o.props[2] == "Cluster":
            for bid, _p in children_of.get(cid, []):
                if bid in by_id and by_id[bid].name == "Model":
                    clusters[cid] = bid
                    m = matrix(o, "TransformLink")
                    if m is not None:
                        bind[bid] = m
    bone_ids = [i for i, o in by_id.items() if o.name == "Model" and len(o.props) > 2 and o.props[2] in ("LimbNode", "Root")]
    bones = []
    for bid in bone_ids:
        m = bind.get(bid)
        if m is None:
            m = world(bid)
        head = (to_out @ m)[:3, 3]
        par = parent.get(bid)
        pname = _clean_name(by_id[par].props[1]) if par in bone_ids else None
        bones.append(FbxBone(_clean_name(by_id[bid].props[1]), head.astype(np.float64), pname))

    def skin_of(geo_id: int) -> dict[int, tuple[np.ndarray, np.ndarray]]:
        out = {}
        for sid, _p in children_of.get(geo_id, []):
            sk = by_id.get(sid)
            if sk is None or sk.name != "Deformer" or len(sk.props) < 3 or sk.props[2] != "Skin":
                continue
            for cid, _p2 in children_of.get(sid, []):
                cl = by_id.get(cid)
                if cl is None or cid not in clusters:
                    continue
                ix, wt = cl.find("Indexes"), cl.find("Weights")
                if ix is None or wt is None:
                    continue
                out[clusters[cid]] = (np.asarray(ix.props[0], np.int64), np.asarray(wt.props[0], float))
        return out

    def shapes_of(geo_id: int):
        """(name, start 0..1, points, moves) of each shape key: BlendShape, its channels, each one's last Shape."""
        for did, _p in children_of.get(geo_id, []):
            d = by_id.get(did)
            if d is None or d.name != "Deformer" or len(d.props) < 3 or d.props[2] != "BlendShape":
                continue
            for cid, _p2 in children_of.get(did, []):
                ch = by_id.get(cid)
                if ch is None or len(ch.props) < 3 or ch.props[2] != "BlendShapeChannel":
                    continue
                last = [by_id[i] for i, _p3 in children_of.get(cid, []) if i in by_id and by_id[i].name == "Geometry"]
                if not last or last[-1].find("Indexes") is None or last[-1].find("Vertices") is None:
                    continue
                pc = ch.find("DeformPercent")
                pc = pc.props[0] if pc is not None and pc.props else (_props70(ch).get("DeformPercent") or [0])[0]
                yield (_clean_name(ch.props[1]).split(".", 1)[-1] if ".BS_" in ch.props[1] else _clean_name(ch.props[1]), float(pc) / 100,
                       np.asarray(last[-1].find("Indexes").props[0], np.int64), np.asarray(last[-1].find("Vertices").props[0], float).reshape(-1, 3))

    meshes = []
    for mid, node in by_id.items():
        if node.name != "Model" or len(node.props) < 3 or node.props[2] != "Mesh":
            continue
        geo = None
        mats = []
        for cid, _prop in children_of.get(mid, []):
            o = by_id.get(cid)
            if o is None:
                continue
            if o.name == "Geometry" and geo is None:
                geo = o
            elif o.name == "Material":
                mats.append(cid)
        if geo is None or geo.find("Vertices") is None:
            continue
        name = _clean_name(node.props[1])
        _m, gmat = _local(_props70(node))
        mesh = _mesh(geo, name)
        if mesh is None:
            notes.append(f"{name}: no polygons")
            continue
        corner_pos, faces, uv, face_mat, corner_cp = mesh
        full = to_out @ world(mid) @ gmat
        pos = corner_pos @ full[:3, :3].T + full[:3, 3]
        if uv is None:
            notes.append(f"{name}: no UVs")
            uv = np.zeros((len(pos), 2))
        names = [_clean_name(by_id[i].props[1]) for i in mats]
        texs = [texture_of(i) for i in mats]
        if not names:
            names, texs = ["(no material)"], [None]
        face_mat = np.clip(face_mat, 0, len(names) - 1)
        skin = {}
        geo_id = next(cid for cid, _p in children_of.get(mid, []) if by_id.get(cid) is geo)
        ncp = int(corner_cp.max()) + 1 if len(corner_cp) else 0
        raw = skin_of(geo_id)
        if raw:
            n = max([ncp] + [int(ix.max()) + 1 for ix, _w in raw.values() if len(ix)])
            bids = list(raw)
            W = np.zeros((n, len(bids)), np.float32)
            for j, bid in enumerate(bids):
                ix, wt = raw[bid]
                np.add.at(W[:, j], ix, wt)
            W, fixed = normalize_weights(W, max_bones)
            if fixed:
                notes.append(f"{name}: skin weights of {fixed} vertices did not add up to 1; kept the "
                             f"{max_bones} strongest bones per vertex and rescaled them, as Unity does")
            for j, bid in enumerate(bids):
                if W[:, j].any():
                    skin[_clean_name(by_id[bid].props[1])] = W[corner_cp, j]
        shapes, start = {}, {}
        for sname, at, ix, dv in shapes_of(geo_id):
            if not len(ix) or len(ix) != len(dv):
                continue
            row = np.full(max(ncp, int(ix.max()) + 1), -1)
            row[ix] = np.arange(len(ix))
            hit = np.nonzero(row[corner_cp] >= 0)[0]
            move = (dv @ full[:3, :3].T)[row[corner_cp][hit]].astype(np.float32)
            far = np.abs(move).max(1) > 1e-6
            if far.any():
                shapes[sname], start[sname] = (hit[far], move[far]), min(max(at, 0.0), 1.5)
        meshes.append(FbxMesh(name, pos.astype(np.float32), uv.astype(np.float32), faces.astype(np.uint32),
                              face_mat.astype(np.int32), names, texs, skin, shapes, start))
    if not meshes:
        raise FbxError("no meshes in the FBX")
    return FbxScene(meshes, unit, notes, bones)


def _layer_values(layer: Node, data_name: str, index_name: str, width: int, poly_vertex: np.ndarray,
                  corner_poly: np.ndarray) -> np.ndarray | None:
    d = layer.find(data_name)
    if d is None or not d.props:
        return None
    vals = np.asarray(d.props[0], float).reshape(-1, width)
    mapping = (layer.find("MappingInformationType").props[0] if layer.find("MappingInformationType") else "ByPolygonVertex")
    ref = (layer.find("ReferenceInformationType").props[0] if layer.find("ReferenceInformationType") else "Direct")
    if mapping in ("ByPolygonVertex",):
        n = len(poly_vertex)
        idx = np.arange(n)
    elif mapping in ("ByVertice", "ByVertex", "ByControlPoint"):
        idx = poly_vertex
    elif mapping == "ByPolygon":
        idx = corner_poly
    elif mapping == "AllSame":
        idx = np.zeros(len(poly_vertex), np.int64)
    else:
        return None
    if ref in ("IndexToDirect", "Index"):
        ii = layer.find(index_name)
        if ii is None:
            return None
        idx = np.asarray(ii.props[0], np.int64)[idx]
    idx = np.clip(idx, 0, len(vals) - 1)
    return vals[idx]


def _mesh(geo: Node, name: str):
    verts = np.asarray(geo.find("Vertices").props[0], float).reshape(-1, 3)
    pvi_node = geo.find("PolygonVertexIndex")
    if pvi_node is None:
        return None
    pvi = np.asarray(pvi_node.props[0], np.int64)
    ends = pvi < 0
    poly_vertex = np.where(ends, -pvi - 1, pvi)
    # polygon of each corner, and corner ranges
    poly_id = np.concatenate([[0], np.cumsum(ends)[:-1]])
    starts = np.concatenate([[0], np.nonzero(ends)[0][:-1] + 1])
    stops = np.nonzero(ends)[0] + 1
    tris = []
    tri_poly = []
    for pi, (s, e) in enumerate(zip(starts, stops)):
        for k in range(s + 1, e - 1):  # fan
            tris.append((s, k, k + 1))
            tri_poly.append(pi)
    if not tris:
        return None
    faces = np.array(tris, np.int64)
    corner_pos = verts[poly_vertex]
    uv = None
    uvl = geo.find("LayerElementUV")
    if uvl is not None:
        uv = _layer_values(uvl, "UV", "UVIndex", 2, poly_vertex, poly_id)
        if uv is not None:
            uv = np.stack([uv[:, 0], 1.0 - uv[:, 1]], 1)  # FBX UVs run bottom-up
    face_mat = np.zeros(len(faces), np.int64)
    ml = geo.find("LayerElementMaterial")
    if ml is not None:
        mnode = ml.find("Materials")
        mapping = ml.find("MappingInformationType").props[0] if ml.find("MappingInformationType") else "AllSame"
        if mnode is not None and len(mnode.props[0]):
            m = np.asarray(mnode.props[0], np.int64)
            if mapping == "ByPolygon":
                face_mat = m[np.minimum(np.array(tri_poly), len(m) - 1)]
            else:
                face_mat[:] = m[0]
    return corner_pos, faces, uv, face_mat, poly_vertex
