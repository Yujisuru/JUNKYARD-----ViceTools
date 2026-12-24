"""Swap a GTA VI garment for a VRChat piece: the garment (the donor, as vicerpf `convert` wrote it) is reshaped
into the piece, keeping its triangles, so vicerpf can put it back (reshape.py, donor.py).

Frames: the donor (vicerpf) and the garment with the ped skeleton (SixNG `outfit`) are the same garment model, so
their rest-pose vertices coincide once both are in the same axes. Both write glTF axes, but that is checked: the
donor is turned by whichever of the 48 axis turns and flips puts its vertices on the garment's.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from . import align, donor as donor_mod, reshape, skeleton, slots


class SwapError(Exception):
    pass


@dataclass
class Frame:
    matrix: np.ndarray  # 3x3: garment = donor @ matrix.T
    residual_mm: float


def match_frame(donor_pos: np.ndarray, garment_pos: np.ndarray, tol_mm: float = 3.0) -> Frame:
    """The axis turn and flips that put the donor's vertices on the garment's (they are one model)."""
    tree = cKDTree(garment_pos)
    rng = np.random.default_rng(0)
    pick = donor_pos[rng.choice(len(donor_pos), min(3000, len(donor_pos)), replace=False)]
    found = []
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1, -1), repeat=3):
            m = np.zeros((3, 3))
            for r, (c, sgn) in enumerate(zip(perm, signs)):
                m[r, c] = sgn
            d, _ = tree.query(pick @ m.T)
            found.append(Frame(m, float(np.median(d)) * 1000))
    least = min(f.residual_mm for f in found)
    # a garment that is symmetric (left and right, front and back) fits mirrored too: of the ones that fit as well,
    # take the plainest (no turn first: vicerpf and SixNG both write glTF axes), then a turn over a mirror
    ties = [f for f in found if f.residual_mm <= least + 0.5]
    best = max(ties, key=lambda f: (round(float(np.trace(f.matrix))), np.linalg.det(f.matrix) > 0))
    if best.residual_mm > tol_mm:
        raise SwapError(f"the donor and the garment don't line up (closest {best.residual_mm:.1f} mm apart): give "
                        "--garment the same garment model as --donor (SixNG `outfit` of the same part)")
    return best


def donor_type(path: str) -> str | None:
    """The garment type from the entry's name: hoodiezip_fr1_008_..._full+hi.glb -> hoodiezip."""
    m = re.match(r"([a-z]+)_(fr1|mr1|[a-z]{2}\d)_\d{3}", path.replace("\\", "/").split("/")[-1].lower())
    return m.group(1) if m else None


def slot_of_type(t: str | None) -> str | None:
    for s, types in slots.SLOT_TYPES.items():
        if t in types:
            return s
    return None


def transfer(garment_pos: np.ndarray, donor_before: np.ndarray, donor_after: np.ndarray, frame: Frame) -> np.ndarray:
    """The garment's vertices moved as their matching donor vertices were (same model, same rest pose)."""
    before_g = donor_before @ frame.matrix.T
    after_g = donor_after @ frame.matrix.T
    d, i = cKDTree(before_g).query(garment_pos)
    return garment_pos + (after_g[i] - before_g[i]), d


def fit_piece(part, d_pos: np.ndarray, frame: Frame | None, dst_lm, fit: str = "auto", turn: str = "auto",
              arms: bool = True, scale: float | None = None, offset=(0.0, 0.0, 0.0)):
    """The piece's vertices in the donor's frame, lined up with the ped: by bones when the garment's skeleton is
    given, else by outline onto the donor itself. Returns (positions, alignment info)."""
    src_lm = part.landmarks()
    mode = fit
    if mode == "auto":
        mode = "bones" if (dst_lm is not None and src_lm is not None) else "box"
    if mode == "bones":
        if dst_lm is None:
            raise SwapError("--fit bones needs --garment: the garment exported with SixNG `outfit`, which holds "
                            "the ped's skeleton")
        if src_lm is None:
            raise SwapError("--fit bones: the piece has no skeleton (bone names) to line it up by")
        t = 180 if turn == "auto" else int(turn)
        bf = align.fit_bones(part.positions, part.bones, part.skin, src_lm, dst_lm, t, arms, scale, offset)
        pos = bf.positions.astype(np.float64)
        if frame is not None:
            pos = pos @ frame.matrix  # garment frame -> donor frame (the matrix is a signed permutation)
        return pos, bf.info
    tgt = d_pos if frame is None else d_pos @ frame.matrix.T
    f = align.fit(part.positions, tgt.astype(np.float32), turn=turn, fit_mode=mode, scale=scale, offset=offset)
    pos = align.apply(f.matrix, part.positions).astype(np.float64)
    if frame is not None:
        pos = pos @ frame.matrix
    return pos, {"method": f.method, "turn_degrees": f.turn, "residual_m": round(float(f.residual), 4)}
