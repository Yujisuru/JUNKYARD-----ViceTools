"""A piece of clothing as a mesh, and what can be done to it: smooth, thicken, cut, mirror, join, thin out, give it the body's weights and a
flat layout for its picture. Everything here gives a new mesh back; axes are glTF's, metres."""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph
from scipy.spatial import cKDTree

from junkyard import fitting, meshopt, part, skeleton


class MeshError(ValueError):
    pass


@dataclass
class Mesh:
    p: np.ndarray  # (n, 3)
    f: np.ndarray  # (m, 3)
    uv: np.ndarray  # (n, 2), top-down
    names: list[str]  # bones
    bi: np.ndarray  # (n, 8) into names
    bw: np.ndarray  # (n, 8), adding up to 1

    def __post_init__(self):
        self.p, self.f = np.asarray(self.p, np.float64).reshape(-1, 3), np.asarray(self.f, np.int64).reshape(-1, 3)
        self.uv = np.asarray(self.uv, np.float64).reshape(-1, 2)
        self.bi, self.bw = np.asarray(self.bi, np.int64).reshape(len(self.p), -1 if len(self.p) else 8), np.asarray(self.bw, np.float64).reshape(len(self.p), -1 if len(self.p) else 8)

    @classmethod
    def bare(cls, p, f, uv=None) -> "Mesh":
        n = len(p)
        return cls(p, f, np.zeros((n, 2)) if uv is None else uv, ["SKEL_Pelvis"], np.zeros((n, 8), int), np.eye(1, 8).repeat(n, 0))

    def columns(self) -> np.ndarray:
        out = np.zeros((len(self.p), len(self.names)))
        for k in range(self.bi.shape[1]):
            np.add.at(out, (np.arange(len(out)), self.bi[:, k]), self.bw[:, k])
        return out

    def with_columns(self, names: list[str], cols: np.ndarray) -> "Mesh":
        live = np.nonzero(cols.max(0) > 1e-6)[0] if len(cols) else np.arange(1)
        live = live if len(live) else np.array([0])
        bi, bw = fitting._strongest(cols[:, live])
        return replace(self, names=[names[i] for i in live], bi=bi, bw=bw)

    def skin(self) -> dict[str, np.ndarray]:
        c = self.columns()
        return {n: c[:, i].astype(np.float32) for i, n in enumerate(self.names) if c[:, i].any()}

    def compact(self) -> "Mesh":
        """Without triangles that are none and points that no triangle uses."""
        f = self.f[(self.f[:, 0] != self.f[:, 1]) & (self.f[:, 1] != self.f[:, 2]) & (self.f[:, 0] != self.f[:, 2])]
        used, inv = np.unique(f, return_inverse=True)
        return replace(self, p=self.p[used], f=inv.reshape(-1, 3), uv=self.uv[used], bi=self.bi[used], bw=self.bw[used])


def weld(p: np.ndarray, digits: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """(the place each point is, a point of each place): the points along a seam of the picture lie at one place."""
    _, first, inv = np.unique(np.round(p, digits), axis=0, return_index=True, return_inverse=True)
    return inv.reshape(-1), first


def normals(p: np.ndarray, f: np.ndarray) -> np.ndarray:
    return part.vertex_normals(p, f)


def borders(f: np.ndarray, inv: np.ndarray) -> np.ndarray:
    """(k, 3) the open edges: (point, point, the triangle), in the triangle's own direction."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    t = np.tile(np.arange(len(f)), 3)
    k = np.sort(inv[e], axis=1)
    _, at, many = np.unique(k, axis=0, return_inverse=True, return_counts=True)
    m = (many[at.reshape(-1)] == 1) & (k[:, 0] != k[:, 1])
    return np.concatenate([e[m], t[m, None]], 1)


def cut_out(m: Mesh, keep: np.ndarray, rounds: int = 14) -> Mesh:
    """Only these triangles, with the fresh edges drawn even: cut along triangles they would be a saw blade."""
    inv = weld(m.p)[0]
    old = np.zeros(inv.max() + 1, bool)
    old[inv[borders(m.f, inv)[:, :2]]] = True
    keep = np.array(keep, bool)
    for _ in range(3):  # teeth: triangles that hang on by one side
        f = m.f[keep]
        if not len(f):
            raise MeshError("That would leave nothing of the piece.")
        b = borders(f, inv)
        new = ~(old[inv[b[:, 0]]] & old[inv[b[:, 1]]])
        teeth = np.bincount(b[new, 2], minlength=len(f)) >= 2
        if not teeth.any() or teeth.sum() > len(f) * 0.5:
            break
        keep[np.nonzero(keep)[0][teeth]] = False
    f = m.f[keep]
    if not len(f):
        raise MeshError("That would leave nothing of the piece.")
    b = inv[borders(f, inv)[:, :2]]
    n = inv.max() + 1
    q = np.zeros((n, 3))
    q[inv] = m.p
    ways = np.bincount(b.reshape(-1), minlength=n)
    free = (ways == 2) & ~old  # corners where cuts meet, and the edges it had, stay
    was = q.copy()
    for i in range(rounds * 2):
        t = np.stack([np.bincount(b[:, 0], q[b[:, 1], k], n) + np.bincount(b[:, 1], q[b[:, 0], k], n) for k in range(3)], 1)
        q[free] += (t[free] / 2 - q[free]) * (0.6 if i % 2 == 0 else -0.62)
    nn = normals(m.p, m.f)
    p, uv = m.p.copy(), m.uv.copy()
    on = np.zeros(len(p), int) - 1  # a triangle of each point, to carry its place on the picture along
    on[f.reshape(-1)] = np.repeat(np.arange(len(f)), 3)
    v = np.nonzero(free[inv] & (on >= 0))[0]
    d = (q - was)[inv[v]]
    d -= nn[v] * (d * nn[v]).sum(1, keepdims=True)  # along the cloth, not into it
    far = np.linalg.norm(d, axis=1)
    e1, e2 = (m.p[f[on[v], k]] - m.p[f[on[v], 0]] for k in (1, 2))
    g11, g12, g22, r1, r2 = (e1 * e1).sum(1), (e1 * e2).sum(1), (e2 * e2).sum(1), (e1 * d).sum(1), (e2 * d).sum(1)
    det = g11 * g22 - g12 * g12
    ok = (det > 1e-16) & (far < 0.03)
    det = np.where(ok, det, 1)
    s, t = (r1 * g22 - r2 * g12) / det, (r2 * g11 - r1 * g12) / det
    ok &= (np.abs(s) < 4) & (np.abs(t) < 4)
    u1, u2 = (m.uv[f[on[v], k]] - m.uv[f[on[v], 0]] for k in (1, 2))
    v, d, s, t, u1, u2 = v[ok], d[ok], s[ok], t[ok], u1[ok], u2[ok]
    p[v] += d
    uv[v] += u1 * s[:, None] + u2 * t[:, None]
    return replace(m, p=p, uv=uv, f=f).compact()


def flat(p: np.ndarray, f: np.ndarray, uv: np.ndarray, rounds: int = 60) -> np.ndarray:
    """uv, in metres, eased until each triangle lies on the picture in its own size and shape as nearly as it can: "as rigid as possible"
    (Liu, Zhang, Xu, Gotsman, Gortler 2008), as cloth would lie flat on a table. The grain stays upright."""
    from scipy.sparse import coo_matrix, identity
    from scipy.sparse.linalg import splu
    e1, e2 = p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]
    long = np.linalg.norm(e1, axis=1)
    ok = (long > 1e-7) & (np.linalg.norm(np.cross(e1, e2), axis=1) > 1e-10)
    f, e1, e2, long = f[ok], e1[ok], e2[ok], long[ok]
    along = (e2 * e1).sum(1) / long
    x = np.zeros((len(f), 3, 2))  # each triangle laid flat by itself
    x[:, 1, 0], x[:, 2, 0], x[:, 2, 1] = long, along, np.linalg.norm(e2 - e1 * (along / long)[:, None], axis=1)
    # the way round it has on the picture already
    a, b, c = (uv[f[:, k]] for k in range(3))
    if ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])).sum() < 0:
        x[..., 1] *= -1
    n = len(p)
    pairs = [(0, 1, 2), (1, 2, 0), (2, 0, 1)]
    hold = []
    for i, j, k in pairs:  # how much each side counts: the cotangent of the angle across from it
        u, v = x[:, i] - x[:, k], x[:, j] - x[:, k]
        hold.append(np.clip((u * v).sum(1) / np.maximum(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]), 1e-12), 0.05, 6))
    rows = np.concatenate([f[:, i] for i, _, _ in pairs] + [f[:, j] for _, j, _ in pairs])
    cols = np.concatenate([f[:, j] for _, j, _ in pairs] + [f[:, i] for i, _, _ in pairs])
    w = np.concatenate(hold * 2)
    w_ = coo_matrix((w, (rows, cols)), (n, n)).tocsr()
    solve = splu((coo_matrix((np.asarray(w_.sum(1)).reshape(-1), (range(n), range(n))), (n, n)) - w_ + identity(n) * 1e-7).tocsc())
    q = uv.copy()
    for _ in range(rounds):
        s = np.zeros((len(f), 2, 2))
        for (i, j, _), h in zip(pairs, hold):
            s += h[:, None, None] * (q[f[:, i]] - q[f[:, j]])[:, :, None] * (x[:, i] - x[:, j])[:, None, :]
        turn = np.arctan2(s[:, 1, 0] - s[:, 0, 1], s[:, 0, 0] + s[:, 1, 1])
        co, si = np.cos(turn), np.sin(turn)
        to = q * 1e-7
        for (i, j, _), h in zip(pairs, hold):
            d = x[:, i] - x[:, j]
            r = np.stack([co * d[:, 0] - si * d[:, 1], si * d[:, 0] + co * d[:, 1]], 1) * h[:, None]
            for k in (0, 1):
                to[:, k] += np.bincount(f[:, i], r[:, k], n) - np.bincount(f[:, j], r[:, k], n)
        new = solve.solve(to)
        moved_ = np.abs(new - q).max()
        q = new
        if moved_ < 2e-5:
            break
    a, b = q - q.mean(0), uv - uv.mean(0)
    s = a.T @ b
    t = np.arctan2(s[0, 1] - s[1, 0], s[0, 0] + s[1, 1])
    return a @ np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])


def closed(m: Mesh, up_to: float = 0.09) -> Mesh:
    """Without small tears and pinholes: an opening less than this far around (metres) is filled."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    inv = weld(m.p)[0]
    e = borders(m.f, inv)[:, :2]
    if not len(e):
        return m
    n = inv.max() + 1
    _, lab = connected_components(coo_matrix((np.ones(len(e)), (inv[e[:, 0]], inv[e[:, 1]])), (n, n)), False)
    of = lab[inv[e[:, 0]]]
    long = np.bincount(of, np.linalg.norm(m.p[e[:, 0]] - m.p[e[:, 1]], axis=1))
    some = np.nonzero((long > 0) & (long < up_to))[0]
    if not len(some):
        return m
    from junkyard import atlas
    isle = atlas._islands(len(m.uv), m.f)
    p, uv, f, cols = [m.p], [m.uv], [m.f], [m.columns()]
    at = len(m.p)
    for i in some:
        mine = e[of == i]
        mid = m.p[mine[:, 0]].mean(0)
        for s in np.unique(isle[mine[:, 0]]):
            here = mine[isle[mine[:, 0]] == s]
            v = np.unique(here)
            p.append(mid[None])
            uv.append(m.uv[v].mean(0)[None])
            cols.append(cols[0][v].mean(0)[None])
            f.append(np.stack([here[:, 1], here[:, 0], np.full(len(here), at)], 1))
            at += 1
    return replace(m, p=np.concatenate(p), f=np.concatenate(f), uv=np.concatenate(uv), bi=np.zeros((at, 1), int), bw=np.ones((at, 1))).with_columns(m.names, np.concatenate(cols))


def join(meshes: list[Mesh]) -> Mesh:
    names = list(dict.fromkeys(n for m in meshes for n in m.names))
    off = np.cumsum([0] + [len(m.p) for m in meshes])
    wide = max(m.bi.shape[1] for m in meshes)
    pad = lambda a: np.pad(a, ((0, 0), (0, wide - a.shape[1])))  # noqa: E731
    return Mesh(np.concatenate([m.p for m in meshes]), np.concatenate([m.f + o for m, o in zip(meshes, off)]), np.concatenate([m.uv for m in meshes]), names,
                np.concatenate([pad(np.array([names.index(n) for n in m.names])[m.bi]) for m in meshes]), np.concatenate([pad(m.bw) for m in meshes]))


def pick(m: Mesh, faces: np.ndarray) -> Mesh:
    """Only these triangles (a mask or their numbers)."""
    out = replace(m, f=m.f[faces]).compact()
    if not len(out.f):
        raise MeshError("That would leave nothing of the piece.")
    return out


def pieces(m: Mesh) -> np.ndarray:
    """(triangles,) which loose part each triangle is of, the largest first."""
    inv, first = weld(m.p)
    e = inv[np.concatenate([m.f[:, [0, 1]], m.f[:, [1, 2]]])]
    n = len(first)
    _, lab = csgraph.connected_components(sparse.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (n, n)), directed=False)
    lab = lab[inv[m.f[:, 0]]]
    _, k, many = np.unique(lab, return_inverse=True, return_counts=True)
    rank = np.empty(len(many), int)
    rank[np.argsort(-many, kind="stable")] = np.arange(len(many))
    return rank[k.reshape(-1)]


def smooth(m: Mesh, strength: float = 0.5, rounds: int = 6) -> Mesh:
    """Rounder, without shrinking (each step in is followed by one out). Open edges stay where they are."""
    a, inv, first = fitting._smoother(m.p, m.f)
    q = m.p[first].copy()
    edge = np.zeros(len(first), bool)
    edge[inv[borders(m.f, inv)[:, :2]].reshape(-1)] = True
    for _ in range(int(rounds)):
        for by in (strength, -strength * 1.04):
            q = np.where(edge[:, None], q, q + by * (a @ q - q))
    return replace(m, p=q[inv])


def inflate(m: Mesh, by: float) -> Mesh:
    """Outward (or inward) by so many metres."""
    return replace(m, p=m.p + normals(m.p, m.f) * by)


def thicken(m: Mesh, by: float) -> Mesh:
    """Cloth with an inside of its own, by metres behind the outside, closed along the open edges."""
    n = normals(m.p, m.f)
    k = len(m.p)
    inv, _ = weld(m.p)
    e = borders(m.f, inv)
    side = np.concatenate([np.stack([e[:, 1], e[:, 0], e[:, 0] + k], 1), np.stack([e[:, 1], e[:, 0] + k, e[:, 1] + k], 1)]) if len(e) else np.zeros((0, 3), int)
    return Mesh(np.concatenate([m.p, m.p - n * by]), np.concatenate([m.f, m.f[:, ::-1] + k, side]), np.concatenate([m.uv, m.uv]), m.names, np.concatenate([m.bi, m.bi]),
                np.concatenate([m.bw, m.bw]))


def hem(m: Mesh, back: float = 0.0022, deep: float = 0.010) -> Mesh:
    """The open edges turned in, as a hem is: cloth seen at its edge looks as thick as cloth is."""
    inv, first = weld(m.p)
    e = borders(m.f, inv)
    if not len(e):
        return m
    n = normals(m.p, m.f)
    # into the piece: from the edge to the middle of its triangles, across the edge
    inside = np.zeros((len(first), 3))
    way = m.p[e[:, 1]] - m.p[e[:, 0]]
    way /= np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)
    to = m.p[m.f[e[:, 2]]].mean(1) - m.p[e[:, 0]]
    to -= way * (to * way).sum(1, keepdims=True)
    to /= np.maximum(np.linalg.norm(to, axis=1, keepdims=True), 1e-9)
    for c in (0, 1):
        np.add.at(inside, inv[e[:, c]], to)
    size = np.linalg.norm(inside, axis=1, keepdims=True)
    inside = np.where(size > 0.4, inside / np.maximum(size, 1e-9), 0)
    use, at = np.unique(e[:, :2], return_inverse=True)
    at = at.reshape(-1, 2)
    k, r = len(m.p), len(use)
    ring1 = m.p[use] - n[use] * back
    ring2 = ring1 + inside[inv[use]] * deep - n[use] * back * 0.15
    a, b, a1, b1, a2, b2 = e[:, 0], e[:, 1], k + at[:, 0], k + at[:, 1], k + r + at[:, 0], k + r + at[:, 1]
    f = np.concatenate([np.stack(x, 1) for x in ((b, a, a1), (b, a1, b1), (b1, a1, a2), (b1, a2, b2))])
    uv = m.uv[use]
    return Mesh(np.concatenate([m.p, ring1, ring2]), np.concatenate([m.f, f]), np.concatenate([m.uv, uv, uv]), m.names, np.concatenate([m.bi, m.bi[use], m.bi[use]]),
                np.concatenate([m.bw, m.bw[use], m.bw[use]]))


def subdivide(m: Mesh, rounder: bool = True) -> Mesh:
    """Each triangle in four. rounder: the new points are drawn onto the curve the cloth has there."""
    if len(m.f) * 4 > 260000:
        raise MeshError("This piece has very many triangles already. Thin it out first.")
    e = np.concatenate([m.f[:, [0, 1]], m.f[:, [1, 2]], m.f[:, [2, 0]]])
    key, at = np.unique(np.sort(e, axis=1), axis=0, return_inverse=True)
    at = at.reshape(3, -1).T + len(m.p)
    a, b = key.T
    mid = (m.p[a] + m.p[b]) / 2
    if rounder:  # Phong tessellation: half way to where the two ends' tangent planes would put it
        n = normals(m.p, m.f)
        pa = mid - n[a] * ((mid - m.p[a]) * n[a]).sum(1, keepdims=True)
        pb = mid - n[b] * ((mid - m.p[b]) * n[b]).sum(1, keepdims=True)
        flat = np.clip(((n[a] * n[b]).sum(1, keepdims=True) - 0.3) / 0.4, 0, 1)  # not over a sharp edge
        mid = mid + ((pa + pb) / 2 - mid) * 0.75 * flat
    c = m.columns()
    f = m.f
    out = np.concatenate([np.stack([f[:, 0], at[:, 0], at[:, 2]], 1), np.stack([f[:, 1], at[:, 1], at[:, 0]], 1), np.stack([f[:, 2], at[:, 2], at[:, 1]], 1), at])
    return Mesh.bare(np.concatenate([m.p, mid]), out, np.concatenate([m.uv, (m.uv[a] + m.uv[b]) / 2])).with_columns(m.names, np.concatenate([c, (c[a] + c[b]) / 2]))


def simplify(m: Mesh, share: float) -> Mesh:
    """Fewer triangles, on points that are there already."""
    n = normals(m.p, m.f)
    size = float(np.ptp(m.p, axis=0).max())
    f = meshopt.simplify(m.p, m.f, np.concatenate([m.uv, n * 0.02], 1), [size * 1.5] * 2 + [size] * 3, max(int(len(m.f) * share), 24), 0.12, prune=False)
    return replace(m, f=f).compact()


OTHER = {"L": "R", "R": "L"}


def other_side(name: str) -> str:
    """SKEL_L_Hand -> SKEL_R_Hand."""
    s = skeleton.side(name)
    return "_".join(OTHER.get(w, w) for w in name.split("_")) if s else name


def flip(m: Mesh) -> Mesh:
    """The mirror image, left for right."""
    return replace(m, p=m.p * [-1, 1, 1], f=m.f[:, ::-1], names=[other_side(n) for n in m.names])


def mirror(m: Mesh, keep: str = "L") -> Mesh:
    """One half and its mirror image: both sides alike. keep: the half that stays as it is."""
    s = 1 if keep == "L" else -1
    half = clip(m, m.p[:, 0] * s)
    if not len(half.f):
        raise MeshError("There is nothing on that side.")
    near = np.abs(half.p[:, 0]) < 0.0004
    half.p[near, 0] = 0
    return join([half, flip(half)])


def clip(m: Mesh, field: np.ndarray, keep_all: bool = False) -> Mesh:
    """What lies where the field is 0 or more, cut clean along 0: triangles that cross it are divided."""
    v = np.asarray(field, np.float64).copy()
    v[np.abs(v) < 1e-9] = 0
    inv, first = weld(m.p)
    v = v[first][inv]  # one value a place, so a seam is cut the same on both sides
    on = v >= 0
    count = on[m.f].sum(1)
    if count.min(initial=3) == 3:
        return m.compact() if not keep_all else m
    whole = m.f[count == 3]
    cols = m.columns()
    p, uv, w = [m.p], [m.uv], [cols]
    made: dict = {}
    total = len(m.p)

    def cut(a, b):
        nonlocal total
        key, back = np.unique(np.sort(np.stack([a, b], 1), axis=1), axis=0, return_inverse=True)
        x, y = key.T
        t = (v[x] / (v[x] - v[y]))[:, None]
        p.append(m.p[x] + (m.p[y] - m.p[x]) * t)
        uv.append(m.uv[x] + (m.uv[y] - m.uv[x]) * t)
        w.append(cols[x] + (cols[y] - cols[x]) * t)
        out = back.reshape(-1) + total
        total += len(key)
        return out

    faces = [whole]
    one, two = m.f[count == 1], m.f[count == 2]
    if len(one):  # turn each so that the point that stays is first
        k = on[one].argmax(1)
        r = np.arange(len(one))
        a, b, c = one[r, k], one[r, (k + 1) % 3], one[r, (k + 2) % 3]
        ab, ac = np.split(cut(np.concatenate([a, a]), np.concatenate([b, c])), 2)
        faces.append(np.stack([a, ab, ac], 1))
    if len(two):  # and here so that the one that goes is first
        k = (~on[two]).argmax(1)
        r = np.arange(len(two))
        a, b, c = two[r, k], two[r, (k + 1) % 3], two[r, (k + 2) % 3]
        ab, ac = np.split(cut(np.concatenate([a, a]), np.concatenate([b, c])), 2)
        faces += [np.stack([ab, b, c], 1), np.stack([ab, c, ac], 1)]
    del made
    out = Mesh.bare(np.concatenate(p), np.concatenate(faces), np.concatenate(uv))
    f = out.f
    area = np.linalg.norm(np.cross(out.p[f[:, 1]] - out.p[f[:, 0]], out.p[f[:, 2]] - out.p[f[:, 0]]), axis=1)
    out = replace(out, f=f[area > 1e-10])
    cols = np.concatenate(w)
    used, inv2 = np.unique(out.f, return_inverse=True)
    if not len(used):
        return Mesh.bare(np.zeros((0, 3)), np.zeros((0, 3), int), np.zeros((0, 2)))
    return Mesh.bare(out.p[used], inv2.reshape(-1, 3), out.uv[used]).with_columns(m.names, cols[used])


def moved(m: Mesh, size=(1.0, 1.0, 1.0), by=(0.0, 0.0, 0.0), turn=(0.0, 0.0, 0.0), about=None) -> Mesh:
    """Sized, turned (degrees round x, y, z) and moved, about its own middle."""
    mid = (m.p.min(0) + m.p.max(0)) / 2 if about is None else np.asarray(about, float)
    r = np.eye(3)
    for axis, deg in enumerate(turn):
        a, (i, j) = np.radians(deg), ((1, 2), (2, 0), (0, 1))[axis]
        q = np.eye(3)
        q[i, i] = q[j, j] = np.cos(a)
        q[i, j], q[j, i] = -np.sin(a), np.sin(a)
        r = q @ r
    return replace(m, p=((m.p - mid) * np.asarray(size, float)) @ r.T + mid + np.asarray(by, float))


# --- on the body -----------------------------------------------------------------------------------------------------

def shares(m: Mesh, body, near: bool = False) -> np.ndarray:
    """(n, 5) how much each point belongs to the arms, the legs and the trunk: by its own weights, or by the skin nearest to it."""
    limb = fitting._shares(body.bones)
    if near:
        names, cols, _ = fitting._body_weights(m.p, body, fitting.surface_of(body))
    else:
        names, cols = m.names, m.columns()
    out = np.zeros((len(m.p), 5))
    for i, n in enumerate(names):
        out[:, limb.get(n, 4)] += cols[:, i]
    out[out.sum(1) <= 0, 4] = 1
    return out / out.sum(1, keepdims=True)


def dressed(m: Mesh, body, slot: str | None = None, of: np.ndarray | None = None) -> Mesh:
    """With the weights of the skin under it, so that it moves as the body does."""
    surf = fitting.surface_of(body)
    if surf is None or body.bone_index is None:
        names, cols = fitting._bones_near(m.p, body)
        return m.with_columns(names, cols)
    if of is None:
        of = shares(m, body, near=True)
        # one part of the body for cloth that belongs together: an arm beside the hip must not take the hip's
        a, inv, first = fitting._smoother(m.p, m.f)
        q = of[first]
        for _ in range(8):
            q = a @ q
        of = q[inv]
    hung = fitting._with_the_legs(of, m.p, body, surf) if slot in fitting.HANGS else of
    hangs = np.clip(hung - of, 0, 1) / np.maximum(hung, 1e-9)
    near = fitting._body_weights(m.p, body, surf)
    names, cols, _ = fitting.with_the_skin(m.p, m.f, fitting.Regions(body, surf, hung), body, slot, near[0], near[1], hangs)
    return m.with_columns(names, cols)


def out_of_the_skin(m: Mesh, body, gap: float = 0.0035, of: np.ndarray | None = None) -> tuple[Mesh, float]:
    """(moved out of the body where it is in it, how much of it was in it)."""
    surf = fitting.surface_of(body)
    if surf is None:
        return m, 0.0
    reg = fitting.Regions(body, surf, shares(m, body) if of is None else of)
    p, facts = fitting._follow_skin(m.p, m.f, reg, 0.0, 0.0, False, max(gap, 0.001))
    return replace(m, p=p), facts["inside_before"]


def onto(m: Mesh, source: Mesh, far: float = 0.03) -> Mesh:
    """The weights of another mesh, from its nearest points (the same garment in another file)."""
    d, j = cKDTree(source.p).query(m.p)
    if np.median(d) > far:
        raise MeshError("The two meshes don't lie at the same place.")
    return replace(m, names=source.names, bi=source.bi[j], bw=source.bw[j])
