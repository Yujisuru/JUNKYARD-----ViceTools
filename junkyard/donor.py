"""A donor garment as vicerpf `convert` writes it (`<entry>.glb`), and the same file with its vertices moved.

vicerpf puts an edited model back into the game (`mod pack`, an `<entry>.glb` in the mod folder) when it keeps the
same triangles: its moved positions, normals and first texture coordinates are written into the entry's own vertex
data, and nothing else changes (vicerpf docs/REFERENCE.md, "Mods"; src/modeledit.rs). So this module changes nothing
but the bytes of the POSITION and NORMAL accessors, in place, and their min and max: the indices, texture
coordinates, joints, weights, materials, nodes and extras stay byte for byte, and so does the vertex order.

A garment converted by itself (no --skeleton) is written unskinned, in the ped's rest pose; with --skeleton its
skinned primitives hold rest-pose vertices too (glTF: a skinned mesh ignores its node's matrix).
"""
from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field

import numpy as np

COMPONENT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class DonorError(Exception):
    pass


@dataclass
class DonorPrim:
    mesh: int
    prim: int
    node: int | None
    world: np.ndarray  # 4x4, the node's world matrix (identity for a skinned primitive)
    pos_acc: int
    nrm_acc: int | None
    uv_acc: int | None
    idx_acc: int
    skinned: bool
    material: str | None
    extras: dict = field(default_factory=dict)


@dataclass
class Donor:
    path: str
    doc: dict
    bin: bytearray
    prims: list[DonorPrim]
    # every vertex of the file once (a POSITION accessor shared by two primitives counts once), in world space
    positions: np.ndarray  # (n, 3)
    normals: np.ndarray  # (n, 3), zero where the file has none
    uvs: np.ndarray  # (n, 2), TEXCOORD_0, zero where none
    faces: np.ndarray  # (m, 3) into positions
    face_prim: np.ndarray  # (m,) index into prims
    # where each accessor's vertices start in `positions`
    acc_start: dict[int, int] = field(default_factory=dict)

    # --- welding: copies of a vertex at one position (UV and normal seams) must move together ---------------------
    def weld(self, tol: float = 1e-5) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(welded positions, welded faces, vertex -> welded index)."""
        key = np.round(self.positions / tol).astype(np.int64)
        uniq, inv = np.unique(key, axis=0, return_inverse=True)
        inv = inv.reshape(-1)
        wpos = np.zeros((len(uniq), 3))
        np.add.at(wpos, inv, self.positions)
        cnt = np.bincount(inv, minlength=len(uniq))[:, None]
        wpos /= np.maximum(cnt, 1)
        wf = inv[self.faces]
        keep = (wf[:, 0] != wf[:, 1]) & (wf[:, 1] != wf[:, 2]) & (wf[:, 0] != wf[:, 2])
        return wpos, wf[keep], inv

    def save(self, path: str, positions: np.ndarray, normals: np.ndarray | None = None) -> None:
        """Write the file again with these world-space positions (and normals), in the vertex order of `positions`."""
        if positions.shape != self.positions.shape:
            raise DonorError("the moved vertices are not the donor's vertices")
        bin_ = bytearray(self.bin)
        doc = json.loads(json.dumps(self.doc))
        done: set[int] = set()
        for p in self.prims:
            if p.pos_acc in done:
                continue
            done.add(p.pos_acc)
            s = self.acc_start[p.pos_acc]
            n = int(self.doc["accessors"][p.pos_acc]["count"])
            if np.array_equal(p.world, np.eye(4)):
                local = positions[s:s + n]
            else:
                inv = np.linalg.inv(p.world)
                local = positions[s:s + n] @ inv[:3, :3].T + inv[:3, 3]
            local = local.astype(np.float32)
            orig = _read(self.doc, self.bin, p.pos_acc)
            same = (local == orig).all(1)  # an unmoved vertex keeps its bytes (and the sign of a zero)
            local[same] = orig[same]
            _write(doc, bin_, p.pos_acc, local)
            if normals is not None and p.nrm_acc is not None:
                # a world normal is M^-T times the local one, so the local one is M^T times the world one
                nl = normals[s:s + n] @ p.world[:3, :3]
                nl /= np.maximum(np.linalg.norm(nl, axis=1, keepdims=True), 1e-12)
                nl = nl.astype(np.float32)
                orig = _read(self.doc, self.bin, p.nrm_acc).astype(np.float32)
                keep = same | (np.abs(nl - orig).max(1) < 1e-6)  # unmoved, or turned by less than a rounding
                nl[keep] = orig[keep]
                _write(doc, bin_, p.nrm_acc, nl, minmax=False)
        _save_glb(path, doc, bytes(bin_))


def _parse_glb(data: bytes) -> tuple[dict, bytearray]:
    if len(data) < 20 or data[:4] != b"glTF":
        raise DonorError("not a glTF binary (.glb)")
    off, doc, bin_ = 12, None, bytearray()
    while off + 8 <= len(data):
        ln, kind = struct.unpack_from("<I4s", data, off)
        chunk = data[off + 8: off + 8 + ln]
        if kind == b"JSON":
            doc = json.loads(chunk.decode("utf-8"))
        elif kind == b"BIN\x00":
            bin_ = bytearray(chunk)
        off += 8 + ln
    if doc is None:
        raise DonorError("the .glb has no JSON chunk")
    return doc, bin_


def _save_glb(path: str, doc: dict, bin_: bytes) -> None:
    js = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    b = bytes(bin_) + b"\x00" * (-len(bin_) % 4)
    total = 12 + 8 + len(js) + (8 + len(b) if b else 0)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total))
        f.write(struct.pack("<I4s", len(js), b"JSON") + js)
        if b:
            f.write(struct.pack("<I4s", len(b), b"BIN\x00") + b)


def _view(doc: dict, acc_i: int) -> tuple[int, int, int, np.dtype, int]:
    """(byte offset, stride, count, dtype, width) of an accessor."""
    a = doc["accessors"][acc_i]
    if "bufferView" not in a:
        raise DonorError(f"accessor {acc_i} has no buffer view (sparse or empty): not a file `convert` wrote")
    if "sparse" in a:
        raise DonorError(f"accessor {acc_i} is sparse: not a file `convert` wrote")
    v = doc["bufferViews"][a["bufferView"]]
    if v.get("buffer", 0) != 0:
        raise DonorError("the donor's data is not in the .glb itself")
    dt = np.dtype(COMPONENT[a["componentType"]])
    w = WIDTH[a["type"]]
    stride = v.get("byteStride") or dt.itemsize * w
    return v.get("byteOffset", 0) + a.get("byteOffset", 0), stride, int(a["count"]), dt, w


def _read(doc: dict, bin_: bytes, acc_i: int) -> np.ndarray:
    off, stride, n, dt, w = _view(doc, acc_i)
    a = doc["accessors"][acc_i]
    if n == 0:
        return np.zeros((0, w), dt)
    arr = np.ndarray((n, w), dt, buffer=bytes(bin_), offset=off, strides=(stride, dt.itemsize)).copy()
    if a.get("normalized") and dt.kind in "iu":
        arr = arr.astype(np.float64) / np.iinfo(dt).max
    return arr


def _write(doc: dict, bin_: bytearray, acc_i: int, arr: np.ndarray, minmax: bool = True) -> None:
    off, stride, n, dt, w = _view(doc, acc_i)
    if dt != np.float32 or w != 3 or arr.shape != (n, 3):
        raise DonorError(f"accessor {acc_i} is not float VEC3 of {n} (the donor is not as `convert` wrote it)")
    raw = np.asarray(arr, np.float32)
    if stride == 12:
        bin_[off:off + 12 * n] = raw.tobytes()
    else:
        for i in range(n):
            bin_[off + i * stride: off + i * stride + 12] = raw[i].tobytes()
    if minmax:
        doc["accessors"][acc_i]["min"] = [float(x) for x in raw.min(0)]
        doc["accessors"][acc_i]["max"] = [float(x) for x in raw.max(0)]


def _node_matrix(n: dict) -> np.ndarray:
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    t = np.array(n.get("translation", [0, 0, 0]), float)
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    s = np.array(n.get("scale", [1, 1, 1]), float)
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = r * s
    m[:3, 3] = t
    return m


def load(path: str) -> Donor:
    with open(path, "rb") as f:
        doc, bin_ = _parse_glb(f.read())
    nodes = doc.get("nodes", [])
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i

    def world(i):
        m = _node_matrix(nodes[i])
        while i in parent:
            i = parent[i]
            m = _node_matrix(nodes[i]) @ m
        return m

    mesh_node: dict[int, int] = {}
    for i, n in enumerate(nodes):
        if "mesh" in n:
            if n["mesh"] in mesh_node:
                raise DonorError(f"mesh {n['mesh']} is drawn by two nodes: not a file `convert` wrote")
            mesh_node[n["mesh"]] = i
    prims: list[DonorPrim] = []
    mats = doc.get("materials", [])
    for mi, mesh in enumerate(doc.get("meshes", [])):
        ni = mesh_node.get(mi)
        skinned = ni is not None and "skin" in nodes[ni]
        w = np.eye(4) if (ni is None or skinned) else world(ni)
        for pi, p in enumerate(mesh.get("primitives", [])):
            if p.get("mode", 4) != 4:
                continue
            at = p.get("attributes", {})
            if "POSITION" not in at or "indices" not in p:
                raise DonorError(f"mesh {mi} primitive {pi} has no positions or no indices")
            prims.append(DonorPrim(mi, pi, ni, w, at["POSITION"], at.get("NORMAL"), at.get("TEXCOORD_0"),
                                   p["indices"], skinned,
                                   mats[p["material"]].get("name") if "material" in p and p["material"] < len(mats)
                                   else None, (p.get("extras") or {}).get("vicerpf", {})))
    if not prims:
        raise DonorError("the donor has no triangles")
    pos_l, nrm_l, uv_l, faces_l, fp_l = [], [], [], [], []
    acc_start: dict[int, int] = {}
    acc_world: dict[int, np.ndarray] = {}
    total = 0
    for k, p in enumerate(prims):
        if p.pos_acc in acc_start:
            if not np.allclose(acc_world[p.pos_acc], p.world):
                raise DonorError("a vertex accessor is shared by two primitives under different matrices")
            start = acc_start[p.pos_acc]
        else:
            start = acc_start[p.pos_acc] = total
            acc_world[p.pos_acc] = p.world
            lp = _read(doc, bin_, p.pos_acc).astype(np.float64)
            n = len(lp)
            pos_l.append(lp if np.array_equal(p.world, np.eye(4)) else lp @ p.world[:3, :3].T + p.world[:3, 3])
            if p.nrm_acc is not None:
                ln = _read(doc, bin_, p.nrm_acc).astype(np.float64)
                wn = ln @ np.linalg.inv(p.world[:3, :3])  # rows: n_world = n_local M^-1 (M^-T on columns)
                wn /= np.maximum(np.linalg.norm(wn, axis=1, keepdims=True), 1e-12)
                nrm_l.append(wn)
            else:
                nrm_l.append(np.zeros((n, 3)))
            uv_l.append(_read(doc, bin_, p.uv_acc).astype(np.float64)[:, :2] if p.uv_acc is not None
                        else np.zeros((n, 2)))
            total += n
        idx = _read(doc, bin_, p.idx_acc).reshape(-1).astype(np.int64)
        if len(idx) % 3:
            raise DonorError("a primitive's index count is not a multiple of 3")
        faces_l.append(idx.reshape(-1, 3) + start)
        fp_l.append(np.full(len(idx) // 3, k, np.int32))
    return Donor(path, doc, bin_, prims, np.concatenate(pos_l), np.concatenate(nrm_l), np.concatenate(uv_l),
                 np.concatenate(faces_l), np.concatenate(fp_l), acc_start)


def entry_path(path: str) -> str:
    """The donor's path inside the package, from the folder `convert` wrote: from its first `*.rpf` folder on
    (packs.rpf/packs/base/models/metapeds_t.rpf/<entry>.glb), else the file name alone."""
    parts = path.replace("\\", "/").split("/")
    for i, part in enumerate(parts):
        if part.lower().endswith(".rpf"):
            return "/".join(parts[i:])
    return parts[-1]
