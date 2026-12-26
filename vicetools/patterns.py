"""New clothes cut from the lead's own body: tops, dresses, trousers, skirts, swimwear, socks, gloves. Each kind has a few sliders.

The cloth is the body's surface (the dress form, wrapped on the lead's skin) cut along smooth lines, moved out from the skin as far as it is
loose, hung down from where it rests, turned in at its edges, and laid out flat for its picture with every panel at the same scale. Skirts
are rings hung on the hips. The weights are those of the skin under it. So a new piece fits and moves before anything is done by hand.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from junkyard import deform

from . import mesh as M
from .mesh import Mesh

P = lambda k, n, lo, hi, d, unit="%", **m: {"k": k, "n": n, "lo": lo, "hi": hi, "d": d, "u": unit, **m}  # noqa: E731
LOOSE = P("loose", "Looseness", 0, 1, 0.25)
NECK = [P("neck", "Neckline", 0, 0, "round", "", of=[["round", "Round"], ["v", "V"], ["square", "Square"], ["high", "High collar"], ["bare", "Off the shoulders"]]), P("neck_deep", "Neckline depth", 0, 1, 0.25),
        P("neck_wide", "Neckline width", 0, 1, 0.3)]
KINDS = {  # kind -> its name, the slot it goes to, and its sliders
    "top": {"n": "Top", "slot": "Top", "p": [P("sleeve", "Sleeves", 0, 1, 0.32), *NECK, P("back_deep", "Back depth", 0, 1, 0.08), P("length", "Length", 0, 1, 0.72), LOOSE, P("sleeve_loose", "Sleeve looseness", 0, 1, 0.3),
                                             P("hang", "Hangs straight", 0, 1, 0.5)]},
    "jacket": {"n": "Open jacket", "slot": "Jacket", "p": [P("sleeve", "Sleeves", 0, 1, 1.0), *NECK, P("open", "Open at the front", 0, 1, 0.25), P("length", "Length", 0, 1, 0.9), P("loose", "Looseness", 0, 1, 0.55),
                                                          P("sleeve_loose", "Sleeve looseness", 0, 1, 0.45), P("hang", "Hangs straight", 0, 1, 0.7)]},
    "dress": {"n": "Dress", "slot": "Full body", "p": [P("sleeve", "Sleeves", 0, 1, 0.0), *NECK, P("back_deep", "Back depth", 0, 1, 0.2), P("skirt", "Skirt length", 0, 1, 0.35), P("flare", "Flare", 0, 1, 0.35), P("pleats", "Pleats", 0, 40, 0, ""),
                                                      P("loose", "Looseness", 0, 1, 0.08), P("sleeve_loose", "Sleeve looseness", 0, 1, 0.2)]},
    "trousers": {"n": "Trousers", "slot": "Trousers, shorts or skirt", "p": [P("length", "Length", 0, 1, 1.0), P("waist", "Waist height", 0, 1, 0.5), P("loose", "Looseness", 0, 1, 0.3), P("flare", "Flare", 0, 1, 0.1)]},
    "leggings": {"n": "Leggings", "slot": "Leggings", "p": [P("length", "Length", 0, 1, 0.97), P("waist", "Waist height", 0, 1, 0.6)]},
    "skirt": {"n": "Skirt", "slot": "Trousers, shorts or skirt", "p": [P("skirt", "Length", 0, 1, 0.3), P("waist", "Waist height", 0, 1, 0.55), P("flare", "Flare", 0, 1, 0.4), P("pleats", "Pleats", 0, 40, 18, ""), P("loose", "Looseness", 0, 1, 0.1)]},
    "bodysuit": {"n": "Swimsuit or bodysuit", "slot": "Swimsuit", "p": [P("sleeve", "Sleeves", 0, 1, 0.0), *NECK, P("back_deep", "Back depth", 0, 1, 0.45), P("cut", "Leg cut", 0, 1, 0.45)]},
    "briefs": {"n": "Briefs", "slot": "Underwear", "p": [P("waist", "Waist height", 0, 1, 0.25), P("cut", "Leg cut", 0, 1, 0.4)]},
    "bandeau": {"n": "Bandeau or crop top", "slot": "Bra or bikini top", "p": [P("top", "Top edge", 0, 1, 0.5), P("bottom", "Bottom edge", 0, 1, 0.5)]},
    "socks": {"n": "Socks or stockings", "slot": "Socks", "p": [P("height", "Height", 0, 1, 0.45)]},
    "gloves": {"n": "Gloves", "slot": "Gloves", "p": [P("height", "Length", 0, 1, 0.25)]},
}
SEAMS = 0.06  # metres between the panels of the layout


def settings(kind: str, d: dict | None) -> dict:
    """The sliders of a kind, inside their limits."""
    out = {}
    for x in KINDS[kind]["p"]:
        v = (d or {}).get(x["k"], x["d"])
        out[x["k"]] = (v if v in [o[0] for o in x["of"]] else x["d"]) if "of" in x else float(np.clip(float(v), x["lo"], x["hi"])) if isinstance(v, (int, float)) else x["d"]
    return out


@dataclass
class Base:
    """The dress form on one lead: what every kind is cut from."""
    body: object
    m: Mesh  # with "weights" that are only the parts of the body: arms, legs, trunk
    axes: deform.Axes
    y: dict  # heights
    arms: list  # shoulder, elbow, wrist of each side
    crotch: float


_bases: dict = {}


def base(body) -> Base:
    got = _bases.get(id(body.positions))
    if got is not None and got.body.positions is body.positions:
        return got
    form, skin = deform.form_of()
    p = deform.wrapped(body)
    of = deform._shares_of(form.bones, skin, len(p))
    lm = body.landmarks
    region = of.argmax(1)
    axes = deform.Axes(lm, p, region)
    m = Mesh.bare(p, form.faces).with_columns(["armL", "armR", "legL", "legR", "trunk"], of)
    m = M.subdivide(m)
    y = dict(lm.heights)
    q = p[(np.abs(p[:, 0]) < 0.012) & (p[:, 1] > y["knee"]) & (p[:, 1] < y["hips"] + 0.05)]
    crotch = float(q[:, 1].min()) if len(q) else y["hips"] - 0.07
    arms = [np.array([j for _, j in lm.limbs["arm", s]][:3], float) for s in "LR"]
    b = Base(body, m, axes, y, arms, crotch)
    while len(_bases) > 3:
        _bases.pop(next(iter(_bases)))
    _bases[id(body.positions)] = b
    return b


def _of(m: Mesh) -> np.ndarray:
    c = np.zeros((len(m.p), 5))
    for i, n in enumerate(m.names):
        if n in ("armL", "armR", "legL", "legR", "trunk"):
            c[:, ("armL", "armR", "legL", "legR", "trunk").index(n)] = m.columns()[:, i]
    return c / np.maximum(c.sum(1, keepdims=True), 1e-9)


ease = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))  # noqa: E731


def _along_arm(b: Base, p: np.ndarray, of: np.ndarray) -> tuple[np.ndarray, float]:
    """(how far down its arm each point is from the shoulder joint, metres; the arm's length to the wrist)."""
    out, size = np.full(len(p), -9.0), 0.4
    for i in (0, 1):
        s, e, w = b.arms[i]
        up, low = np.linalg.norm(e - s), np.linalg.norm(w - e)
        size = up + low
        m = (p[:, 0] > 0) == (i == 0)
        q = p[m]
        t = (q - s) @ (e - s) / up
        far = of[m, i] > 0.5
        if far.any():
            along = b.axes(q[far], np.full(far.sum(), i))[0] - up
            t[far] = np.where(along > up * 0.5, along, t[far])
        out[m] = t
    return out, float(size)


def _sleeve(b: Base, p, of, s: float) -> np.ndarray:
    """0 along the sleeve's end. s: 0 none, 1 to the wrist."""
    t, size = _along_arm(b, p, of)
    end = -0.022 + 0.03 * min(s / 0.08, 1) + max(s - 0.08, 0) / 0.92 * (size - 0.02)
    x0, ux = abs(b.arms[0][0][0]), (b.arms[0][1] - b.arms[0][0])
    ux = abs(ux[0]) / np.linalg.norm(ux)
    pit = b.y["shoulders"] - 0.09
    trunk = x0 + end * ux - np.abs(p[:, 0]) + np.maximum(pit - p[:, 1], 0) * 1.4
    a = ease(of[:, :2].sum(1) * 1.6 - 0.2)
    return (end - t) * a + trunk * (1 - a)


def _neck(b: Base, p, o: dict) -> np.ndarray:
    top = b.y["neck"] + 0.004
    kind = o["neck"]
    if kind == "high":
        return top + 0.012 + 0.055 * o["neck_deep"] - p[:, 1]
    if kind == "bare":
        front = b.y["shoulders"] - 0.075 - 0.05 * o["neck_deep"]
        return front + 0.012 * np.cos(p[:, 0] * 18) - p[:, 1]
    mid = np.interp(p[:, 1], b.axes.ys, b.axes.zs)
    f = ease((p[:, 2] - mid) / 0.05 + 0.5)
    w = 0.062 + 0.075 * o["neck_wide"]
    d = (0.015 + 0.17 * o["neck_deep"]) * f + (0.008 + 0.24 * o.get("back_deep", 0.08)) * (1 - f)
    x, y = np.abs(p[:, 0]) / w, np.maximum(top + 0.012 - p[:, 1], 0) / np.maximum(d, 0.004)
    if kind == "v":
        g = x + y - 1
    elif kind == "square":
        g = (x ** 7 + y ** 7) ** (1 / 7) - 1
    else:
        g = np.sqrt(x * x + y * y) - 1
    return np.minimum(g * np.minimum(w, np.maximum(d, 0.02)), top + 0.012 - p[:, 1] + np.maximum(np.abs(p[:, 0]) - w, 0) * 0.2)


def _legs(b: Base, p, of, s: float) -> np.ndarray:
    """0 along the legs' ends. s: 0 as short as can be, 1 to the ankle."""
    lo, hi = b.y["feet"] + 0.012, b.crotch - 0.03
    return p[:, 1] - (hi + (lo - hi) * s)


def _cut_high(b: Base, p, cut: float) -> np.ndarray:
    """0 along the leg openings of briefs and swimsuits: from the crotch up to the hip's side."""
    side = np.abs(p[:, 0])
    back = p[:, 2] < np.interp(p[:, 1], b.axes.ys, b.axes.zs)
    rise = 0.03 + 0.17 * cut
    x = np.clip((side - np.where(back, 0.045, 0.024)) / 0.115, 0, 1.6)
    line = b.crotch - 0.022 + rise * x ** np.where(back, 1.5 + cut * 0.4, 1.05)
    return p[:, 1] - line


# --- the layout ------------------------------------------------------------------------------------------------------

def _crease(m: Mesh, field: np.ndarray) -> Mesh:
    """The same surface with its triangles divided along the line where the field is 0."""
    a, b = M.clip(m, field), M.clip(m, -field)
    both = M.join([x for x in (a, b) if len(x.f)])
    inv, first = M.weld(both.p, 6)
    return Mesh(both.p[first], inv[both.f], both.uv[first], both.names, both.bi[first], both.bw[first]).compact()


def _panels(b: Base, m: Mesh) -> tuple[Mesh, list[np.ndarray]]:
    """The mesh divided along its seams (armholes, the tops of the legs, one line down the back of each panel), its flat places in metres
    as its uv, and the triangles of each panel. Every line is cut through the whole of it first, so that both sides of a seam have the same
    points and it stays closed."""
    m = _crease(m, m.p[:, 0])
    for group in ((0, 1), (2, 3)):
        of = _of(m)[:, list(group)].sum(1)
        if of.max() > 0.5:
            m = _crease(m, of - 0.5)
    for r in range(4):
        if (_of(m)[:, r] > 0.5).any():
            t, c, s, far, _, _ = b.axes(m.p, np.full(len(m.p), r))
            m = _crease(m, s * far)
    ankle = b.y["feet"] + 0.055
    heel = abs(float(b.body.landmarks.limbs["leg", "L"][-1][1][0])) if m.p[:, 1].min() < b.y["feet"] - 0.02 else None
    if heel is not None:  # a foot doesn't lie flat with its leg: a panel for each side of it
        m = _crease(m, m.p[:, 1] - ankle)
        m = _crease(m, np.abs(m.p[:, 0]) - heel)
    of = _of(m)[m.f].mean(1)
    mid = m.p[m.f].mean(1)
    left = mid[:, 0] > 0
    region = np.where(of[:, :2].sum(1) > 0.5, np.where(left, 0, 1), np.where(of[:, 2:4].sum(1) > 0.5, np.where(left, 2, 3), 4))
    out, panels, n = [], [], 0
    if heel is not None:
        for side in (1, -1):
            for inner in (True, False):
                some = (mid[:, 1] < ankle) & (left == (side > 0)) & ((np.abs(mid[:, 0]) < heel) == inner)
                if not some.any():
                    continue
                region[some] = 9
                h = Mesh(m.p, m.f[some], m.uv, m.names, m.bi, m.bw).compact()
                h.uv = h.p[:, [2, 1]] * [side if inner else -side, -1]
                out.append(h)
                panels.append(np.arange(n, n + len(h.f)))
                n += len(h.f)
    for r in range(5):
        some = m.f[region == r]
        if not len(some):
            continue
        _, _, s, _, _, _ = b.axes(mid[region == r], np.full(len(some), r))
        halves = []
        for side in (1, -1):
            f = some[(s >= 0) if side > 0 else (s < 0)]
            if not len(f):
                continue
            h = Mesh(m.p, f, m.uv, m.names, m.bi, m.bw).compact()
            t, c, sn, far, _, _ = b.axes(h.p, np.full(len(h.p), r))
            turn = np.arctan2(np.where(np.abs(sn * far) < 1e-5, 0, sn), c)
            turn = np.where((c < 0) & (np.abs(turn) > np.pi - 1e-3), side * np.pi, np.where(np.abs(turn) < 1e-3, 0, turn))
            halves.append((h, turn, t, float(np.average(far))))
        wide = np.mean([h[3] for h in halves])
        for h, turn, t, _ in halves:
            h.uv = np.stack([turn * wide, -t if r == 4 else t], 1)
        one = M.join([h[0] for h in halves])
        # which way round is it? Read from outside, a print must not be mirrored
        a, bb, c3 = (one.uv[one.f[:, k]] for k in range(3))
        if np.sum((bb[:, 0] - a[:, 0]) * (c3[:, 1] - a[:, 1]) - (bb[:, 1] - a[:, 1]) * (c3[:, 0] - a[:, 0])) > 0:
            one.uv[:, 0] *= -1
        out.append(one)
        panels.append(np.arange(n, n + len(one.f)))
        n += len(one.f)
    return M.join(out), panels


def lay_out(m: Mesh, panels: list[np.ndarray]) -> tuple[Mesh, float]:
    """(with its panels side by side in 0..1, all at one scale; metres that the picture is wide)."""
    use = [np.unique(m.f[t]) for t in panels]
    lo = [m.uv[u].min(0) for u in use]
    size = [m.uv[u].max(0) - a + SEAMS / 2 for u, a in zip(use, lo)]
    order = sorted(range(len(use)), key=lambda i: -size[i][1])
    best = None
    for wide in np.arange(max(s[0] for s in size), sum(s[0] for s in size) + 0.02, 0.02):
        x = y = shelf = 0.0
        at = {}
        for i in order:
            if x + size[i][0] > wide + 1e-9:
                x, y, shelf = 0.0, y + shelf, 0.0
            at[i] = (x, y)
            x, shelf = x + size[i][0], max(shelf, size[i][1])
        side = max(wide, y + shelf)
        if best is None or side < best[0]:
            best = (side, at)
    side, at = best
    side += SEAMS / 2
    uv = m.uv.copy()
    for i, u in enumerate(use):
        uv[u] = (m.uv[u] - lo[i] + np.array(at[i]) + SEAMS / 2) / side
    return Mesh(m.p, m.f, uv, m.names, m.bi, m.bw), float(side)


def _one_a_place(m: Mesh, more: np.ndarray) -> tuple[Mesh, np.ndarray]:
    """Points that lie at one place on the cloth and on the picture become one. more: (n, k) values that go along."""
    key = np.round(np.concatenate([m.p, m.uv], 1), 5)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    return Mesh(m.p[first], inv[m.f], m.uv[first], m.names, m.bi[first], m.bw[first]), more[first]


# --- the cloth -------------------------------------------------------------------------------------------------------

def _hang(b: Base, q: np.ndarray, p: np.ndarray, w: np.ndarray, how: float, low: float) -> np.ndarray:
    """Cloth on the trunk falls from the shoulders and the bust instead of following the waist. q: where it lay on the skin, w: how much
    each point is the trunk's."""
    if how <= 0:
        return p
    z = np.interp(q[:, 1], b.axes.ys, b.axes.zs)
    v = np.stack([p[:, 0], p[:, 2] - z], 1)
    r, a = np.linalg.norm(v, axis=1), np.arctan2(v[:, 0], v[:, 1])
    m = w > 0.5
    top = b.y["shoulders"] - 0.05
    ys = np.arange(top, low - 0.03, -0.012)
    na = 96
    grid = np.full((len(ys), na), np.nan)
    k = np.round((top - q[m, 1]) / 0.012).astype(int)
    j = np.round((a[m] + np.pi) / (2 * np.pi) * na).astype(int) % na
    ok = (k >= 0) & (k < len(ys))
    flat = np.full(grid.size, -np.inf)
    np.maximum.at(flat, k[ok] * na + j[ok], r[m][ok])
    grid = np.where(np.isfinite(flat), flat, np.nan).reshape(grid.shape)
    for i in range(len(ys)):  # gaps round the ring
        row = grid[i]
        good = np.isfinite(row)
        if good.sum() > 6:
            x = np.nonzero(good)[0]
            grid[i] = np.interp(np.arange(na), np.concatenate([x - na, x, x + na]), np.tile(row[good], 3))
        else:
            grid[i] = grid[i - 1] if i else np.nan_to_num(row, nan=0.12)
    was = grid.copy()
    fall = 0.9 * (1 - how) ** 2 + 0.02
    for i in range(1, len(ys)):
        grid[i] = np.maximum(grid[i], grid[i - 1] - fall * 0.012)
    for i in range(len(ys) - 2, -1, -1):  # and over the hips it doesn't start at once
        grid[i] = np.maximum(grid[i], grid[i + 1] - (0.35 + 0.5 * (1 - how)) * 0.012)
    ring = np.array([0.25, 0.5, 0.25])
    for _ in range(14):  # one soft fall, without ridges, and never nearer than the cloth was
        g = sum(c * np.roll(grid, s, 1) for c, s in zip(ring, (-1, 0, 1)))
        tall = np.concatenate([g[:1], g, g[-1:]])
        grid = np.maximum(0.25 * tall[:-2] + 0.5 * tall[1:-1] + 0.25 * tall[2:], was)
    # read it back at each point: as high as it was on the skin, as far out as the cloth hangs there
    y, t = np.clip((top - q[:, 1]) / 0.012, 0, len(ys) - 1.001), (a + np.pi) / (2 * np.pi) * na % na
    i0, j0 = y.astype(int), np.floor(t).astype(int) % na
    fy, ft = y - i0, t - np.floor(t)
    g = grid[i0, j0] * (1 - fy) * (1 - ft) + grid[i0 + 1, j0] * fy * (1 - ft) + grid[i0, (j0 + 1) % na] * (1 - fy) * ft + grid[i0 + 1, (j0 + 1) % na] * fy * ft
    on = (ease(w * 1.6 - 0.4) * ease(how * 2.5) * ease((top - q[:, 1]) / 0.07))[:, None]
    u = v / np.maximum(r, 1e-6)[:, None]
    to = np.stack([u[:, 0] * g, q[:, 1], z + u[:, 1] * g], 1)
    out = p + (to - p) * on
    return out


def _shell(b: Base, field, o: dict, tight: bool = False, trousers: bool = False, low: float | None = None, edge: bool = True) -> tuple[Mesh, float]:
    """The body's surface where the field is 0 or more, as cloth."""
    m = M.clip(b.m, field(b.m.p, _of(b.m)))
    m = _without_crumbs(m)
    m, panels = _panels(b, m)
    of = _of(m)
    m, of = _one_a_place(m, of)
    q = m.p.copy()
    n = M.normals(q, m.f)
    near = 0.0036
    if tight:
        gap = np.full(len(q), near if not o.get("layer") else o["layer"])
    else:
        loose, arm = o.get("loose", 0.2), of[:, :2].sum(1)
        t, size = _along_arm(b, q, of)
        rests = np.clip(1 - np.maximum(n[:, 1], 0) * 1.25, 0.10, 1)  # on the shoulders cloth lies close, however wide it is
        if trousers:
            d = np.clip((b.y["hips"] + 0.04 - q[:, 1]) / 0.12, 0, 1)
            down = np.clip((b.crotch - q[:, 1]) / (b.crotch - b.y["feet"]), 0, 1)
            gap = near + loose * 0.034 * ease(d) + o.get("flare", 0) * 0.075 * np.clip((down - 0.42) / 0.58, 0, 1) ** 1.3
        else:
            gap = near + 0.0015 + loose * 0.036 * rests * (1 - arm) + o.get("sleeve_loose", 0) * 0.034 * arm * (0.55 + 0.45 * np.clip(t / size, 0, 1))
    p = q + n * gap[:, None]
    if trousers:  # one leg stays on its own side
        leg = of[:, 2:4].sum(1) > 0.6
        s = np.where(of[:, 2] > of[:, 3], 1, -1)
        p[leg, 0] = np.where(p[leg, 0] * s[leg] < 0.0025, 0.0025 * s[leg], p[leg, 0])
    if not tight and not trousers:
        p = _hang(b, q, p, of[:, 4], o.get("hang", 0) * np.clip(o.get("loose", 0) * 5, 0, 1), q[:, 1].min() if low is None else low)
    m = Mesh(p, m.f, m.uv, m.names, m.bi, m.bw)
    if not tight:
        m = M.smooth(m, 0.5, int(2 + 10 * max(o.get("loose", 0), o.get("sleeve_loose", 0) * 0.7)))
    uv = m.uv.copy()
    for t in panels:  # the cloth of each panel laid flat, as it is now
        u, f = np.unique(m.f[t], return_inverse=True)
        uv[u] = M.flat(m.p[u], f.reshape(-1, 3), m.uv[u])
    m, side = lay_out(Mesh(m.p, m.f, uv, m.names, m.bi, m.bw), panels)
    m = M.closed(m)
    if edge:
        k = len(m.p)
        m = M.hem(m)
        of = _of(m) if len(m.p) != k else of
    return m, side


def _without_crumbs(m: Mesh) -> Mesh:
    lab = M.pieces(m)
    many = np.bincount(lab)
    return M.pick(m, np.isin(lab, np.nonzero(many > max(40, many.max() * 0.03))[0]))


def _ring(b: Base, top: float, low: float, o: dict) -> tuple[Mesh, list[np.ndarray]]:
    """A skirt: rings from the waist down, each as wide as the body needs there and as the flare makes it. Cut in gores, as skirts are: the wider it
    gets, the more of them, so that the cloth lies on it with its grain upright. -> (the skirt, the triangles of each gore)"""
    rows, seg = max(int((top - low) / 0.016), 6), 144
    if o.get("pleats"):
        seg = max(seg, int(round(o["pleats"])) * 8)
    th = np.linspace(-np.pi, np.pi, seg + 1)
    d = np.stack([np.sin(th), np.cos(th)], 1)
    of = _of(b.m)
    skin = b.m.p[of[:, :2].sum(1) < 0.3]
    ys = np.linspace(top, low, rows)
    z0 = float(np.interp(top, b.axes.ys, b.axes.zs))
    gap, slope = 0.005 + o.get("loose", 0) * 0.03, -0.30 + 1.05 * o.get("flare", 0.3) ** 0.8
    rings, r = [], None
    for i, y in enumerate(ys):
        c = skin[np.abs(skin[:, 1] - y) < 0.014][:, [0, 2]] - [0, z0]
        need = (c @ d.T).max(0) + gap if len(c) else np.full(len(th), 0.05)
        r = need if r is None else np.maximum(need, r + slope * (ys[i - 1] - y))
        for _ in range(3):
            s = (np.roll(r[:-1], 1) + 2 * r[:-1] + np.roll(r[:-1], -1)) / 4
            r = np.maximum(np.append(s, s[0]), need)
        rings.append(r.copy())
    rings = np.array(rings)
    down = np.linspace(0, 1, rows)[:, None]
    if o.get("pleats"):
        n = int(round(o["pleats"]))
        wave = np.sin(th * n)
        rings = rings + (0.004 + 0.020 * down ** 0.8) * (np.sign(wave) * np.abs(wave) ** 0.6 + 1)[None] * np.clip(down * 5, 0, 1) * min(24 / max(n, 1), 1.2)
    p = np.stack([np.sin(th)[None] * rings, np.repeat(ys[:, None], seg + 1, 1), np.cos(th)[None] * rings + z0], 2).reshape(-1, 3)
    step = np.concatenate([np.zeros((1, seg + 1)), np.cumsum(np.hypot(np.diff(rings, axis=0), np.diff(ys)[:, None]), 0)])
    wide = float(rings.mean())
    uv = np.stack([np.repeat(th[None] * wide, rows, 0), step], 2).reshape(-1, 2)
    i, j = np.meshgrid(np.arange(rows - 1), np.arange(seg), indexing="ij")
    a, bb, c, e = (x.reshape(-1) for x in (i * (seg + 1) + j, (i + 1) * (seg + 1) + j, i * (seg + 1) + j + 1, (i + 1) * (seg + 1) + j + 1))
    f = np.concatenate([np.stack([a, bb, c], 1), np.stack([c, bb, e], 1)])
    m = _facing_out(Mesh.bare(p, f, uv))
    around = lambda r: np.linalg.norm(np.diff(np.stack([np.sin(th) * r, np.cos(th) * r], 1), axis=0), axis=1).sum()  # noqa: E731
    spread = (around(rings[-1]) - around(rings[0])) / max(top - low, 0.05)
    n = next((k for k in (2, 3, 4, 6, 8) if spread / k < 0.75), 9)
    gore = np.floor((np.tile(j.reshape(-1), 2) + 0.5 - seg / 2 + seg / n / 2) / (seg / n)).astype(int) % n  # one of them in the middle of the front
    parts = [Mesh(m.p, m.f[gore == k], m.uv, m.names, m.bi, m.bw).compact() for k in range(n)]
    for h in parts:
        if np.ptp(h.uv[:, 0]) > wide * np.pi * 1.2:  # it goes over the line at the back
            h.uv[:, 0] = np.where(h.uv[:, 0] < 0, h.uv[:, 0] + 2 * np.pi * wide, h.uv[:, 0])
        h.uv = M.flat(h.p, h.f, h.uv)
    ends = np.cumsum([0] + [len(h.f) for h in parts])
    return M.join(parts), [np.arange(a_, b_) for a_, b_ in zip(ends[:-1], ends[1:])]


def _facing_out(m: Mesh) -> Mesh:
    n = np.cross(m.p[m.f[:, 1]] - m.p[m.f[:, 0]], m.p[m.f[:, 2]] - m.p[m.f[:, 0]])
    mid = m.p[m.f].mean(1)
    mid = mid - [0, 0, mid[:, 2].mean()]
    return m if (n[:, 0] * mid[:, 0] + n[:, 2] * mid[:, 2]).sum() > 0 else Mesh(m.p, m.f[:, ::-1], m.uv, m.names, m.bi, m.bw)


def _waist(b: Base, s: float) -> float:
    return b.y["hips"] + 0.015 + 0.17 * s


def make(body, kind: str, d: dict | None = None) -> tuple[Mesh, float, dict]:
    """(the piece, metres that its picture is wide, its sliders)."""
    if kind not in KINDS:
        raise M.MeshError("not a kind of clothing that can be made here")
    o, b = settings(kind, d), base(body)
    slot = KINDS[kind]["slot"]
    lo_top = lambda s: b.y["shoulders"] - 0.20 + (b.crotch + 0.025 - (b.y["shoulders"] - 0.20)) * s  # noqa: E731  a top's hem
    if kind in ("top", "jacket"):
        low = lo_top(o["length"])

        def field(p, of):
            f = np.minimum(np.minimum(_sleeve(b, p, of, o["sleeve"]), _neck(b, p, o)), p[:, 1] - low + of[:, :2].sum(1) * 9)
            if kind == "jacket":
                mid = np.interp(p[:, 1], b.axes.ys, b.axes.zs)
                f = np.minimum(f, np.where(p[:, 2] > mid, np.abs(p[:, 0]) - 0.006 - 0.085 * o["open"], 9))
            return f

        m, side = _shell(b, field, o, low=low)
    elif kind == "dress":
        waist = b.y["hips"] + 0.13

        def field(p, of):
            return np.minimum(np.minimum(_sleeve(b, p, of, o["sleeve"]), _neck(b, p, o)), p[:, 1] - waist + 0.012 + of[:, :2].sum(1) * 9)

        m, _ = _shell(b, field, {**o, "hang": 0}, edge=False)
        low = b.crotch - 0.05 + (b.y["feet"] + 0.04 - (b.crotch - 0.05)) * o["skirt"]
        r, gores = _ring(b, waist, low, o)
        m, side = _with_a_skirt(m, r, gores)
        m = M.hem(m)
    elif kind == "skirt":
        top = _waist(b, o["waist"])
        low = b.crotch - 0.03 + (b.y["feet"] + 0.03 - (b.crotch - 0.03)) * o["skirt"]
        m, side = lay_out(*_ring(b, top, low, o))
        m = M.hem(m)
    elif kind in ("trousers", "leggings"):
        top = _waist(b, o["waist"])
        m, side = _shell(b, lambda p, of: np.minimum(np.minimum(top - p[:, 1], _legs(b, p, of, o["length"])), np.where(of[:, :2].sum(1) > 0.3, -9, 9)), o, tight=kind == "leggings", trousers=True)
    elif kind == "bodysuit":
        m, side = _shell(b, lambda p, of: np.minimum(np.minimum(_sleeve(b, p, of, o["sleeve"]), _neck(b, p, o)), np.where(of[:, :2].sum(1) > 0.5, 9, _cut_high(b, p, o["cut"]))), {**o, "layer": 0.003}, tight=True)
    elif kind == "briefs":
        top = b.y["hips"] - 0.005 + 0.13 * o["waist"]
        m, side = _shell(b, lambda p, of: np.minimum(np.minimum(top - p[:, 1], _cut_high(b, p, o["cut"])), np.where(of[:, :2].sum(1) > 0.3, -9, 9)), {**o, "layer": 0.0026}, tight=True)
    elif kind == "bandeau":
        hi, lo = b.y["shoulders"] - 0.055 - 0.05 * (1 - o["top"]), b.y["shoulders"] - 0.165 - 0.14 * o["bottom"]
        m, side = _shell(b, lambda p, of: np.minimum(np.minimum(hi - p[:, 1], p[:, 1] - lo), np.where(of[:, :2].sum(1) > 0.3, -0.05, 9)), {**o, "layer": 0.003}, tight=True)
    elif kind == "socks":
        hi = b.y["feet"] + 0.035 + (b.crotch - 0.035 - b.y["feet"] - 0.035) * o["height"]
        m, side = _shell(b, lambda p, of: np.minimum(hi - p[:, 1], np.where(of[:, :2].sum(1) > 0.3, -9, 9)), {**o, "layer": 0.0024}, tight=True)
    else:
        m, side = _gloves(b, o)
    m = M.closed(m, 0.07)  # turning in the edges can leave a tear
    of = M.shares(m, body, near=True) if kind in ("skirt",) else None
    if kind == "skirt":
        of[:] = [0, 0, 0, 0, 1]
    elif "trunk" in m.names or "armL" in m.names or "legL" in m.names:
        of = _of(m)
    m = M.dressed(m, body, slot, of)
    least = {"tight": 0.0022}.get("tight") if kind in ("bodysuit", "briefs", "bandeau", "socks", "leggings", "gloves") else 0.0035
    m, _ = M.out_of_the_skin(m, body, least, of)
    return m, side, o


def _with_a_skirt(top: Mesh, r: Mesh, gores: list[np.ndarray]) -> tuple[Mesh, float]:
    """A dress: its upper part and its skirt in one layout. The skirt's first rows lie over the upper part's hem."""
    r = Mesh.bare(r.p, r.f, r.uv).with_columns(["trunk"], np.ones((len(r.p), 1)))
    lab = _uv_islands(top)
    panels = [np.nonzero(lab == i)[0] for i in range(lab.max() + 1)]
    # the upper part back to metres: its layout is all at one scale
    e = top.f[:, [0, 1]]
    scale = np.median(np.linalg.norm(top.p[e[:, 0]] - top.p[e[:, 1]], axis=1) / np.maximum(np.linalg.norm(top.uv[e[:, 0]] - top.uv[e[:, 1]], axis=1), 1e-9))
    top = Mesh(top.p, top.f, top.uv * scale, top.names, top.bi, top.bw)
    k = len(top.f)
    m = M.join([top, r])
    return lay_out(m, [*panels, *(k + g for g in gores)])


def _uv_islands(m: Mesh) -> np.ndarray:
    from junkyard import atlas
    _, lab = np.unique(atlas._islands(len(m.uv), m.f)[m.f[:, 0]], return_inverse=True)
    return lab.reshape(-1)


def _gloves(b: Base, o: dict) -> tuple[Mesh, float]:
    """From the lead's own skin, which has fingers where the dress form has none. Laid out as two pictures of each hand: its back and its palm."""
    body = b.body
    m = Mesh.bare(body.positions, body.faces)
    of = M.shares(m, body, near=True)
    t, size = _along_arm(b, m.p, of)
    start = size - 0.03 - (size * 0.85) * o["height"]
    m = m.with_columns(["armL", "armR", "legL", "legR", "trunk"], of)
    m = M.clip(m, np.where(of[:, :2].sum(1) > 0.5, t - start, -9.0))
    m = _without_crumbs(m)
    parts, panels, n = [], [], 0
    for i in (0, 1):
        s, e, w = b.arms[i]
        down = (w - e) / np.linalg.norm(w - e)
        hand = M.clip(m, m.p[:, 0] * (1 if i == 0 else -1))
        out = np.cross(down, [0, 0, 1.0])
        out = out / np.linalg.norm(out) * (1 if (i == 0) == (np.cross(down, [0, 0, 1.0])[0] > 0) else -1)
        side = np.cross(out, down)
        for k in (1, -1):
            nn = M.normals(hand.p, hand.f)[hand.f].mean(1) @ out
            half = hand.f[nn >= 0] if k > 0 else hand.f[nn < 0]
            if not len(half):
                continue
            h = Mesh(hand.p, half, np.stack([(hand.p - w) @ side * k, (hand.p - w) @ down], 1), hand.names, hand.bi, hand.bw).compact()
            a, bb, c = (h.uv[h.f[:, j]] for j in range(3))
            if np.sum((bb[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (bb[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])) > 0:
                h.uv[:, 0] *= -1
            h.uv = M.flat(h.p, h.f, h.uv)
            parts.append(h)
            panels.append(np.arange(n, n + len(h.f)))
            n += len(h.f)
    m, wide = lay_out(M.join(parts), panels)
    m, _ = _one_a_place(m, np.zeros((len(m.p), 1)))
    p = m.p + M.normals(m.p, m.f) * 0.0028
    return M.hem(Mesh(p, m.f, m.uv, m.names, m.bi, m.bw)), wide
