"""meshoptimizer (Arseny Kapoulkine, MIT), called through ctypes: simplify a mesh onto its own vertices, and cut a
mesh into meshlets. The library is built from meshoptimizer v0.25's sources, unchanged (native/)."""
from __future__ import annotations

import ctypes
import os
import platform
import sys

import numpy as np

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "native")
_lib = None

UINT = ctypes.POINTER(ctypes.c_uint)
FLOAT = ctypes.POINTER(ctypes.c_float)
UBYTE = ctypes.POINTER(ctypes.c_ubyte)
SIZE = ctypes.c_size_t

LOCK_BORDER, SPARSE, ERROR_ABSOLUTE, PRUNE = 1, 2, 4, 8


class Meshlet(ctypes.Structure):
    _fields_ = [("vertex_offset", ctypes.c_uint), ("triangle_offset", ctypes.c_uint),
                ("vertex_count", ctypes.c_uint), ("triangle_count", ctypes.c_uint)]


class MeshoptError(RuntimeError):
    pass


def library():
    global _lib
    if _lib is None:
        arm = platform.machine().lower() in ("arm64", "aarch64")
        name = "meshopt_win64.dll" if sys.platform == "win32" else "libmeshopt_mac.dylib" if sys.platform == "darwin" else "libmeshopt_linux_arm64.so" if arm else "libmeshopt_linux64.so"
        path = os.environ.get("JUNKYARD_MESHOPT") or os.path.join(HERE, name)
        try:
            lib = ctypes.CDLL(path)
        except OSError as e:
            raise MeshoptError(f"the mesh simplifier could not be loaded ({path}): {e}") from None
        lib.meshopt_simplifyWithAttributes.restype = SIZE
        lib.meshopt_simplifyWithAttributes.argtypes = [
            UINT, UINT, SIZE, FLOAT, SIZE, SIZE, FLOAT, SIZE, FLOAT, SIZE, UBYTE, SIZE, ctypes.c_float,
            ctypes.c_uint, FLOAT]
        lib.meshopt_buildMeshletsBound.restype = SIZE
        lib.meshopt_buildMeshletsBound.argtypes = [SIZE, SIZE, SIZE]
        lib.meshopt_buildMeshlets.restype = SIZE
        lib.meshopt_buildMeshlets.argtypes = [ctypes.POINTER(Meshlet), UINT, UBYTE, UINT, SIZE, FLOAT, SIZE, SIZE,
                                              SIZE, SIZE, ctypes.c_float]
        _lib = lib
    return _lib


def _f(a):
    return a.ctypes.data_as(FLOAT)


def _u(a):
    return a.ctypes.data_as(UINT)


def simplify(positions: np.ndarray, faces: np.ndarray, attributes: np.ndarray | None, weights,
             target_triangles: int, max_error: float = 0.05, prune: bool = False) -> np.ndarray:
    """Faces with about target_triangles left, on a subset of the same vertices (so every vertex keeps its texture
    coordinates and bone weights). max_error: farthest the surface may move, relative to the mesh's size."""
    lib = library()
    pos = np.ascontiguousarray(positions, np.float32)
    idx = np.ascontiguousarray(faces, np.uint32).reshape(-1)
    if len(idx) <= target_triangles * 3:
        return np.asarray(faces, np.int64).reshape(-1, 3)
    if attributes is None:
        attributes, weights = np.zeros((len(pos), 1), np.float32), [0.0]
    att = np.ascontiguousarray(attributes, np.float32)
    w = np.ascontiguousarray(weights, np.float32)
    out = np.empty(len(idx), np.uint32)
    err = ctypes.c_float()
    n = lib.meshopt_simplifyWithAttributes(
        _u(out), _u(idx), len(idx), _f(pos), len(pos), 12, _f(att), att.shape[1] * 4, _f(w), att.shape[1], None,
        int(target_triangles) * 3, float(max_error), PRUNE if prune else 0, ctypes.byref(err))
    return out[:n].reshape(-1, 3).astype(np.int64)


def meshlets(positions: np.ndarray, faces: np.ndarray, max_vertices: int = 128, max_triangles: int = 128,
             cone_weight: float = 0.0) -> list[tuple[np.ndarray, np.ndarray]]:
    """[(vertex numbers, local triangles (n, 3))]: each at most max_vertices and max_triangles."""
    lib = library()
    pos = np.ascontiguousarray(positions, np.float32)
    idx = np.ascontiguousarray(faces, np.uint32).reshape(-1)
    # the library wants a triangle limit that is a multiple of 4
    max_triangles -= max_triangles % 4
    bound = lib.meshopt_buildMeshletsBound(len(idx), max_vertices, max_triangles)
    recs = (Meshlet * bound)()
    refs = np.empty(bound * max_vertices, np.uint32)
    tris = np.empty(bound * max_triangles * 3, np.uint8)
    n = lib.meshopt_buildMeshlets(recs, _u(refs), tris.ctypes.data_as(UBYTE), _u(idx), len(idx), _f(pos), len(pos),
                                  12, max_vertices, max_triangles, cone_weight)
    out = []
    for i in range(n):
        m = recs[i]
        out.append((refs[m.vertex_offset:m.vertex_offset + m.vertex_count].astype(np.int64),
                    tris[m.triangle_offset:m.triangle_offset + 3 * m.triangle_count].reshape(-1, 3).astype(np.int64)))
    return out
