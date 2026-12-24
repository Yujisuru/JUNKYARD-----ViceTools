"""From the body an outfit was cut for to the body that will wear it.

Lining up the joints (align.fit_bones) puts a sleeve on the arm, but says nothing of how thick the arm is: a swimsuit cut for an avatar with
narrow shoulders and wide hips hangs centimetres off a lead's back. FFXIV's modders solve this with a deformer from each race's body to
each other's (TexTools applies the game's own). There is none for avatars, and an outfit's file seldom holds the avatar it was made for. So:

  1. a dress form is put on the outfit's own skeleton, with an avatar's usual proportions;
  2. where the outfit lies close to it, the form takes on the outfit's inside: tight pieces show the avatar's real shape (avatar_of);
  3. the same form, point for point, is wrapped round the lead's own skin (wrapped);
  4. the way of each of its points from the one body to the other carries the cloth near it along (carry).

Written for this project; the idea of carrying gear from body to body is that of FFXIV's racial deformers.
"""
from __future__ import annotations

import re

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from . import align, body as bodies, part, skeleton

# pieces made to lie on the skin
TIGHT = re.compile(r"bikini|swim|\bbra\b|brassi|pant(y|ies)|underwear|undies|lingerie|legging|tights|stocking|pantyhose|garter|bodysuit|body.?suit|leotard|catsuit|corset|glove|"
                   r"choker|spats|rash.?guard|水着|ビキニ|パンツ(?!ルック)|ブラ(?!ウス)|下着|タイツ|ストッキング|ニーハイ|ニーソ|靴下|レギンス|スパッツ|手袋|グローブ|チョーカー|스타킹|수영복|속옷|장갑", re.I)
ARMS_LEGS = (("arm", "L"), ("arm", "R"), ("leg", "L"), ("leg", "R"))


def form_of(who: str = "lucia"):
    """The dress form: (body, its weights by bone name)."""
    b = bodies.stand_in(who)
    skin = {}
    for i, n in enumerate(b.bone_names):
        w = np.where(b.bone_index == i, b.bone_weight, 0).sum(1)
        if w.any():
            skin[n] = w
    return b, skin


def _shares_of(bones, skin: dict, n: int) -> np.ndarray:
    """(n, 5) how much each point belongs to the arms, the legs and the trunk."""
    of = np.zeros((n, 5))
    limb = {b.name: 4 for b in bones}
    for i, (kind, s) in enumerate(ARMS_LEGS):
        for top in skeleton.find(bones, "upperarm" if kind == "arm" else "upperleg", s)[:1]:
            limb.update(dict.fromkeys(skeleton.subtree(bones, top.name), i))
    for name, w in skin.items():
        of[:, limb.get(name, 4)] += w
    of[of.sum(1) <= 0, 4] = 1
    return of / of.sum(1, keepdims=True)


class Axes:
    """Places round the limbs and the trunk of one body: how far along, which way round, how far from the middle."""

    def __init__(self, lm, form: np.ndarray, region: np.ndarray):
        self.lines = []
        for i, key in enumerate(ARMS_LEGS):
            chain = [np.asarray(j, float) for _, j in (lm.limbs or {}).get(key, [])]
            if len(chain) < 2:
                self.lines.append(None)
                continue
            if key[0] == "leg":
                chain = chain[:3]  # the foot points another way
            pts = [chain[0] - (chain[1] - chain[0]), *chain, chain[-1] + (chain[-1] - chain[-2])]
            self.lines.append(np.array(pts))
        # the trunk's middle, from its own front and back
        q = form[region == 4]
        ys = np.arange(q[:, 1].min(), q[:, 1].max() + 0.02, 0.02)
        rows = [(y, np.percentile(c[:, 2], 3), np.percentile(c[:, 2], 97)) for y in ys for c in [q[(np.abs(q[:, 1] - y) < 0.015) & (np.abs(q[:, 0]) < 0.12)]] if len(c) > 8]
        self.ys = np.array([r[0] for r in rows])
        z = np.array([(r[1] + r[2]) / 2 for r in rows])
        k = np.ones(5) / 5
        self.zs = np.convolve(np.pad(z, 2, mode="edge"), k, "valid") if len(z) > 5 else z

    def __call__(self, p: np.ndarray, region: np.ndarray):
        """(along, cosine, sine, distance, middle, outward) for each point."""
        n = len(p)
        t, c, s, r = (np.zeros(n) for _ in range(4))
        mid, out = np.zeros((n, 3)), np.zeros((n, 3))
        for i in np.unique(region):
            m = region == i
            q = p[m]
            line = self.lines[i] if i < 4 else None
            if line is None:
                a = np.stack([np.zeros(len(q)), q[:, 1], np.interp(q[:, 1], self.ys, self.zs)], 1)
                along, d = q[:, 1], np.tile([0.0, 1.0, 0.0], (len(q), 1))
            else:
                best, a, along, d, start = np.full(len(q), np.inf), np.zeros_like(q), np.zeros(len(q)), np.zeros_like(q), 0.0
                for k in range(len(line) - 1):
                    v = line[k + 1] - line[k]
                    size = float(np.linalg.norm(v))
                    u = np.clip((q - line[k]) @ v / size ** 2, 0, 1)
                    e = line[k] + u[:, None] * v
                    far = np.linalg.norm(q - e, axis=1)
                    near = far < best
                    best[near], a[near], along[near], d[near] = far[near], e[near], (start + u * size)[near], v / size
                    start += size
            e1 = np.array([0.0, 0.0, 1.0]) - d * d[:, 2:3]
            e1 /= np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-9)
            e2 = np.cross(d, e1)
            v = q - a
            v -= d * (v * d).sum(1, keepdims=True)
            far = np.linalg.norm(v, axis=1)
            t[m], r[m], mid[m] = along, far, a
            c[m], s[m] = (v * e1).sum(1) / np.maximum(far, 1e-9), (v * e2).sum(1) / np.maximum(far, 1e-9)
            out[m] = v / np.maximum(far, 1e-9)[:, None]
        return t, c, s, r, mid, out


def edges(f: np.ndarray) -> np.ndarray:
    return np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)


def laplacian(p: np.ndarray, f: np.ndarray) -> sparse.csr_matrix:
    """Neighbours pull on each other, the near ones more (one over the edge's length)."""
    e = edges(f)
    w = 1 / np.maximum(np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1), 1e-4)
    w = w / np.median(w)
    a = sparse.coo_matrix((np.concatenate([w, w]), (np.concatenate([e[:, 0], e[:, 1]]), np.concatenate([e[:, 1], e[:, 0]]))), (len(p), len(p))).tocsr()
    return sparse.diags(np.asarray(a.sum(1)).ravel()) - a


def spread(p, f, values: np.ndarray, trust: np.ndarray, stiff: float = 4.0, back: float = 0.0) -> np.ndarray:
    """The smooth values that keep to the given ones where they are trusted; back: how much they return to 0 elsewhere."""
    lap = laplacian(p, f)
    a = (sparse.diags(trust + back + 1e-6) + stiff * lap).tocsc()
    return splu(a).solve((values.reshape(len(p), -1) * trust[:, None]).astype(np.float64)).reshape(values.shape)


# How an avatar differs from the dress form on its skeleton: (part, along it, how much thicker at the front, the side, the back).
# Along: for the trunk by height from the hip joints (0) to the shoulders' (1), for arms and legs from the first joint (0) by joints.
USUAL = {
    "trunk": ((-0.30, 1.00, 1.20, 1.08), (0.0, 0.98, 1.28, 1.14), (0.12, 1.0, 1.32, 1.18), (0.28, 1.02, 1.12, 1.06), (0.45, 1.05, 1.02, 1.0), (0.62, 1.15, 1.0, 1.02),
              (0.80, 1.55, 1.0, 1.04), (0.92, 1.35, 1.0, 1.02), (1.0, 1.0, 0.96, 0.98), (1.12, 0.98, 0.98, 0.98)),
    "arm": ((0.0, 0.95, 0.95, 0.95), (0.5, 0.88, 0.88, 0.88), (1.0, 0.88, 0.88, 0.88), (2.0, 0.90, 0.90, 0.90)),
    "leg": ((0.0, 1.02, 1.12, 1.08), (0.5, 1.02, 1.05, 1.02), (1.0, 0.90, 0.90, 0.90), (1.5, 0.86, 0.86, 0.90), (2.0, 0.72, 0.72, 0.80)),
}


def _usual(lm, t, c, region, axes: Axes) -> np.ndarray:
    out = np.ones(len(t))
    for i in np.unique(region):
        m = region == i
        if i == 4:
            lo, hi = lm.heights["hips"], lm.heights["shoulders"]
            u, rows = (t[m] - lo) / max(hi - lo, 1e-3), np.array(USUAL["trunk"])
        else:
            line = axes.lines[i]
            if line is None:
                continue
            step = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
            u, rows = np.interp(t[m], step, np.arange(len(step)) - 1), np.array(USUAL[ARMS_LEGS[i][0]])
        f, s, b = (np.interp(u, rows[:, 0], rows[:, k]) for k in (1, 2, 3))
        x = c[m]
        out[m] = s + np.where(x > 0, f - s, b - s) * x * x
    return out


def _inside_of(pieces, axes: Axes):
    """Points all over the pieces' cloth: (part of the body, along, cosine, sine, distance from its middle)."""
    rows = []
    for o in pieces:
        p, f = np.asarray(o.positions, float), np.asarray(o.faces, np.int64)
        if not o.skin or not len(f):
            continue
        of = _shares_of(o.bones, o.skin, len(p))
        area = np.linalg.norm(np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]), axis=1) / 2
        many = np.clip(np.ceil(area / 0.00008), 1, 40).astype(int)
        tri = np.repeat(np.arange(len(f)), many)
        rng = np.random.default_rng(0)
        u = rng.random((len(tri), 2))
        flip = u.sum(1) > 1
        u[flip] = 1 - u[flip]
        bary = np.concatenate([1 - u.sum(1, keepdims=True), u], 1)
        q = np.concatenate([p, (bary[:, :, None] * p[f[tri]]).sum(1)])
        w = np.concatenate([of, (bary[:, :, None] * of[f[tri]]).sum(1)])
        region = w.argmax(1)
        t, c, s, r, _, _ = axes(q, region)
        rows.append(np.stack([region, t, c, s, r], 1))
    return np.concatenate(rows) if rows else np.zeros((0, 5))


def avatar_of(pieces, lm, bones, who: str = "lucia", usual: bool = True):
    """(points, faces, weights by the avatar's bones, facts) of the body the pieces were cut for. pieces: every piece of the outfit, on one skeleton."""
    form, skin = form_of(who)
    p = align.fit_bones(form.positions, form.bones, skin, form.landmarks, lm, 0).positions.astype(np.float64)
    of = _shares_of(form.bones, skin, len(p))
    region = of.argmax(1)
    axes = Axes(lm, p, region)
    t, c, s, r, mid, out = axes(p, region)
    guess = _usual(lm, t, c, region, axes) if usual else np.ones(len(p))
    body_only = (p[:, 1] < lm.heights.get("neck", 9) + 0.04)
    ratio, trust, near = np.zeros(len(p)), np.zeros(len(p)), np.full(len(p), np.inf)
    turn = 2.4  # a sixteenth of the way round counts as much as 2 cm along
    size = max(lm.heights["shoulders"] - lm.heights["hips"], 0.1) / 0.32
    feel = np.stack([t / (0.018 * size), c * turn, s * turn], 1)
    surely = []
    for o in pieces:
        surely.append(0.0)
        cloth = _inside_of([o], axes)
        far = np.full(len(p), np.inf)
        for i in range(5):
            m, k = np.nonzero((region == i) & body_only)[0], cloth[cloth[:, 0] == i]
            if not len(m) or len(k) < 20:
                continue
            d, j = cKDTree(np.stack([k[:, 1] / (0.018 * size), k[:, 2] * turn, k[:, 3] * turn], 1)).query(feel[m], k=min(24, len(k)), distance_upper_bound=1.0)
            ok = np.isfinite(d).sum(1) >= 3
            if ok.any():
                far[m[ok]] = np.nanpercentile(np.where(np.isfinite(d), k[np.minimum(j, len(k) - 1), 4], np.nan)[ok], 12, axis=1)
        on = np.isfinite(far)
        if not on.any():
            continue
        room = far - r * guess
        # cut to lie on the skin? By its name, or because it touches the usual body, or goes into it, over much of what it covers
        close = float((room[on] < 0.006 * size).mean())
        own = bool(re.match(r"(body|karada)(_base|_all|\d*)?$", o.name, re.I))  # the avatar itself
        sure = 1.0 if own or TIGHT.search(o.name) else float(np.clip((close - 0.25) / 0.3, 0, 1))
        surely[-1] = round(sure, 2)
        reach = (0.12 if own else 0.018 + 0.040 * sure) * size
        # inside the usual body: the avatar is thinner there. A little outside: cloth on the skin of one that is thicker. Far outside: loose
        lies = np.where(room < 0, 1.0, np.clip((reach + 0.006 * size - room) / (0.010 * size), 0, 1)) * on
        first = (lies > 0.05) & (far < near)
        # what a loose piece says of a thicker body counts for little beside a tight one, but no cloth lies in the avatar
        near[first], trust[first] = far[first], (lies * np.where(room < 0, 1.0, 0.12 + 0.88 * sure))[first] * 12
    on = trust > 0
    ratio[on] = np.clip((near[on] - 0.0015 * size) / np.maximum(r[on], 1e-4) / guess[on], 0.5, 2.0) - 1
    more = spread(p, form.faces, ratio, trust, 2.0, 0.02)
    thick = guess * (1 + more)
    thick = np.where(body_only, thick, 1.0)
    thick = spread(p, form.faces, thick - 1, np.ones(len(p)), 0.3) + 1
    # places by both parts they belong to near a joint would tear: move along each vertex's own outward way, then smooth
    way = out * (r * (thick - 1))[:, None]
    way = spread(p, form.faces, way, np.ones(len(p)), 0.4)
    chains = {k: [n for n, _ in v] for k, v in (lm.limbs or {}).items()}
    limbs = set().union(*(skeleton.subtree(bones, v[0]) for v in chains.values() if v))
    hips = next((b.name for b in skeleton.find(bones, "hips") if b.name not in limbs), None) or next(b.name for b in bones if b.name not in limbs)
    named = {}
    ours = {n: (k, i) for k, v in (form.landmarks.limbs or {}).items() for i, (n, _) in enumerate(v)}
    for n, w in skin.items():
        k = ours.get(n)
        to = chains[k[0]][min(k[1], len(chains[k[0]]) - 1)] if k and k[0] in chains else hips
        named[to] = named.get(to, 0) + w
    facts = {"tight": surely, "seen": round(float((trust > 1).mean()), 3), "thicker": round(float(np.percentile(thick[body_only], 95)), 2), "thinner": round(float(np.percentile(thick[body_only], 5)), 2)}
    return p + way, form.faces, named, facts


def known(body, o) -> tuple[np.ndarray, np.ndarray, dict, dict]:
    """As avatar_of, for a piece that was modelled on this very body."""
    from . import fitting
    form, skin = form_of()
    p = wrapped(body)
    have = {b.name for b in body.bones}
    named: dict = {}
    for n, w in skin.items():
        while n not in have:
            n = next((b.parent for b in form.bones if b.name == n), None) or "SKEL_Pelvis"
            if n == "SKEL_Pelvis":
                break
        named[n] = named.get(n, 0) + w
    d = np.abs(fitting.surface_of(body).closest(np.asarray(o.positions, np.float64))[2])
    return p, form.faces, named, {"tight": [round(float(np.clip((0.016 - np.median(d)) / 0.008, 0, 1)), 2)], "seen": 1.0}


_wraps: dict = {}


def wrapped(body, who: str = "lucia"):
    """The dress form's points on the lead's own skin."""
    got = _wraps.get((id(body.positions), who))
    if got is not None and got[0] is body.positions:
        return got[1]
    from . import fitting
    form, skin = form_of(who)
    if body.positions is form.positions:
        p = form.positions.copy()
    else:
        p = align.fit_bones(form.positions, form.bones, skin, form.landmarks, body.landmarks, 0).positions.astype(np.float64)
        surf = fitting.Regions(body, fitting.surface_of(body), _shares_of(form.bones, skin, len(p)))
        for stiff in (12.0, 5.0, 2.0, 0.8):  # first as a whole, then closer and closer
            pt, _, d, _, _ = surf.closest(p)
            n = part.vertex_normals(p, form.faces)
            _, sn, _, _, _ = surf.closest(p)
            fair = np.clip((n * sn).sum(1), 0, 1) * np.clip((0.10 - np.abs(d)) / 0.05, 0, 1)
            p = p + spread(p, form.faces, pt - p, fair + 0.02, stiff)
        pt = surf.closest(p)[0]
        p = pt
    while len(_wraps) > 6:
        _wraps.pop(next(iter(_wraps)))
    _wraps[(id(body.positions), who)] = (body.positions, p)
    return p


def carry(cloth: np.ndarray, of: np.ndarray, form: np.ndarray, form_of_: np.ndarray, way: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(how far each point of the cloth goes, its distance from the form): as the form near it does, asking only its own parts of the body."""
    out, dist, total = np.zeros_like(cloth), np.full(len(cloth), np.inf), np.zeros(len(cloth))
    for i in range(5):
        m = np.nonzero(of[:, i] > 0.02)[0]
        k = np.nonzero(form_of_[:, i] > 0.12)[0]
        if not len(m) or len(k) < 12:
            continue
        d, j = cKDTree(form[k]).query(cloth[m], k=12)
        w = 1 / (d ** 2 + (0.006 + 0.35 * d[:, :1]) ** 2)
        w /= w.sum(1, keepdims=True)
        out[m] += of[m, i][:, None] * (w[:, :, None] * way[k[j]]).sum(1)
        total[m] += of[m, i]
        dist[m] = np.minimum(dist[m], d[:, 0])
    return out / np.maximum(total, 1e-9)[:, None], dist
