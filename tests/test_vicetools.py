"""ViceTools: cutting clothes from the body, its tools, packs with options, and the way to JUNKYARD and back."""
import base64
import http.client
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from urllib.parse import urlencode

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import fake_game  # noqa: E402

from vicetools import cloth, exchange, items, link, mesh as M, pack, patterns, server, store  # noqa: E402
from junkyard import body, fitting, outfits, packs, project  # noqa: E402

from .test_blender import BL, run  # noqa: E402
from .test_server import Page  # noqa: E402

B = {w: body.stand_in(w) for w in ("lucia", "jason")}


class Tools(Page):
    def __init__(self, folder):
        os.makedirs(store.home(str(folder)), exist_ok=True)
        self.app = server.App(str(folder))
        self.srv = server.serve(self.app)
        self.port = self.srv.server_address[1]
        self.cookie = f"v2g{self.port}={self.app.token}"

    def new(self, kind="top", who="lucia", **more):
        return self.ok("/api/new", {"what": "pattern", "kind": kind, "who": who, **more})["project"]


def written_down(p, folder):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "running.json"), "w") as f:
        json.dump({"port": p.port, "token": p.app.token}, f)


@pytest.fixture
def tools(tmp_path):
    p = Tools(tmp_path / "data")
    yield p
    p.srv.shutdown()


@pytest.fixture
def both(tmp_path, monkeypatch):
    monkeypatch.setenv("VICETOOLS_NO_START", "1")
    d = tmp_path / "data"
    a, b = Page(d), Tools(d)
    written_down(a, str(d))
    written_down(b, store.home(str(d)))
    yield a, b
    a.srv.shutdown()
    b.srv.shutdown()


def whole(m, uv=True):
    assert len(m.p) == len(m.uv) == len(m.bi) == len(m.bw) and m.f.max() < len(m.p) and np.isfinite(m.p).all()
    assert np.allclose(m.bw.sum(1), 1, atol=1e-3) and m.bi.max() < len(m.names)
    if uv:
        assert m.uv.min() > -1e-3 and m.uv.max() < 1.001


@pytest.fixture(scope="module")
def top():
    return patterns.make(B["lucia"], "top", {})[0]


# --- cutting clothes ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("who", ["lucia", "jason"])
@pytest.mark.parametrize("kind", list(patterns.KINDS))
def test_every_kind_is_cut_to_the_body(kind, who):
    m, wide, sliders = patterns.make(B[who], kind, {})
    whole(m)
    d = fitting.surface_of(B[who]).closest(m.p)[2]
    assert (d < -0.0005).mean() < 0.004 and len(m.f) > 500 and 0.1 < wide < 6
    assert set(m.names) <= set(B[who].bone_names) and set(sliders) == {p["k"] for p in patterns.KINDS[kind]["p"]}


def test_sliders_change_the_cut_and_stay_inside_their_limits():
    long, short = (patterns.make(B["lucia"], "top", {"length": v, "sleeve": 0.3})[0] for v in (1.0, 0.0))
    assert long.p[:, 1].min() < short.p[:, 1].min() - 0.05
    assert patterns.make(B["lucia"], "top", {"length": 99, "neck": "nonsense", "other": 1})[2]["length"] == 1.0


def test_the_tools_keep_a_mesh_whole(top):
    for m in (M.smooth(top), M.inflate(top, 0.003), M.thicken(top, 0.002), M.hem(top), M.subdivide(top), M.simplify(top, 0.4), M.mirror(top), M.flip(top), M.moved(top, (1.1, 1, 1), (0, 0.1, 0), (0, 30, 0)), M.dressed(top, B["lucia"], "Top")):
        whole(m)
    assert len(M.subdivide(top).f) == 4 * len(top.f) and len(M.simplify(top, 0.4).f) < 0.5 * len(top.f) and len(M.thicken(top, 0.002).f) > 2 * len(top.f)
    a = M.flip(top)
    assert np.allclose(np.sort(a.p[:, 0]), np.sort(-top.p[:, 0]))
    left = top.columns()[:, top.names.index("SKEL_L_UpperArm")]
    assert left[top.p[:, 0] > 0.2].mean() > left[top.p[:, 0] < -0.2].mean() or left[top.p[:, 0] < -0.2].mean() > left[top.p[:, 0] > 0.2].mean()


def test_a_straight_cut_is_straight(top):
    y = float(np.median(top.p[:, 1]))
    m = M.clip(top, top.p[:, 1] - y)
    whole(m)
    e = M.borders(m.f, M.weld(m.p)[0])[:, :2]
    on = np.abs(m.p[e].mean(1)[:, 1] - y) < 1e-6
    assert m.p[:, 1].min() > y - 1e-6 and on.sum() > 20


def test_what_is_rubbed_out_leaves_an_even_edge(top):
    front = top.p[np.argmax(top.p[:, 2] - np.abs(top.p[:, 0]) - np.abs(top.p[:, 1] - 0.05))]
    keep = np.linalg.norm(top.p[top.f].mean(1) - front, axis=1) > 0.07
    rough, even = M.pick(top, keep), M.cut_out(top, keep)
    whole(even)

    def round_it(m):
        e = M.borders(m.f, M.weld(m.p)[0])[:, :2]
        near = np.linalg.norm(m.p[e].mean(1) - front, axis=1) < 0.09
        return np.linalg.norm(m.p[e[near, 0]] - m.p[e[near, 1]], axis=1).sum()
    assert round_it(even) < 0.85 * round_it(rough) and round_it(even) < 1.15 * 2 * np.pi * 0.07
    assert np.abs(fitting.surface_of(B["lucia"]).closest(even.p)[2]).max() < 0.2
    with pytest.raises(M.MeshError):
        M.cut_out(top, np.zeros(len(top.f), bool))


def test_out_of_the_skin(top):
    low = M.inflate(top, -0.02)
    m, was = M.out_of_the_skin(low, B["lucia"])
    assert was > 0.2 and (fitting.surface_of(B["lucia"]).closest(m.p)[2] < -0.001).mean() < 0.01


@pytest.mark.parametrize("kind", [f[0] for f in cloth.FABRICS if f[0] != "tiedye"])  # a tie-dye is one swirl over the whole piece
def test_fabrics_repeat_without_a_seam(kind):
    pic, high = cloth.fabric(kind, 256, 1.0, "#c23344", "#101820")
    assert pic.shape == (256, 256, 4) and pic[..., 3].min() == 255 and high.shape == (256, 256)
    x = pic[..., :3].astype(int)
    for axis in (0, 1):  # from the last line to the first is no greater step than somewhere inside
        steps = np.abs(np.roll(x, -1, axis) - x).mean(axis=(1 - axis, 2))
        assert steps[-1] < 1.25 * steps[:-1].max() + 4


# --- packs, and what JUNKYARD makes of them ----------------------------------------------------------------------------

def options(t, pid, part):
    P = lambda path, **d: t.ok(path, {"id": pid, **d})  # noqa: E731
    P("/api/fabric", part=part, fabric={"kind": "plain", "a": "#c02030", "side": 512})
    P("/api/options", do="group", name="Colour")
    P("/api/options", do="add", group="Colour", name="Red")
    P("/api/material", part=part, look={"dye": "#2040c0", "amount": 1})
    P("/api/options", do="add", group="Colour", name="Blue")
    return P("/api/options", do="show", group="Colour", option="Red")["project"]


def folders(top):
    """New empty folders, one for each thing that a pack brings."""
    n = iter(range(99))
    return lambda: str(top / str(next(n)))


def test_a_pack_becomes_a_mod_that_lies_exactly_as_made(tools, tmp_path):
    p = tools.new()
    pid, part = p["id"], p["parts"][0]["id"]
    g = {"garment": "L:x", "gta": "Some Shirt", "gta_model": "tshirtcrewneck_fr1_001", "items": ["0000abcd"], "slot": "Top"}
    tools.ok("/api/about", {"id": pid, "garment": g, "name": "My Shirt", "author": "Me", "note": "Hello"})
    options(tools, pid, part)
    w = tools.app.work_on(pid)
    name, data = pack.write(w, tools.app.body("lucia"))
    assert name == "My Shirt.junkpack"
    at = tmp_path / name
    at.write_bytes(data)
    pr = project.Project(str(tmp_path / "other"))
    got = packs.add(pr, str(at), str(tmp_path / "pics"), folders(tmp_path / "in"))
    o = got["outfits"][0]
    assert (o["name"], o["author"], o["vt"], got["left_out"]) == ("My Shirt", "Me", pid, 0) and [s["gta"] for s in pr.swaps] == ["Some Shirt"]
    assert [(g["name"], g["type"], [x["name"] for x in g["options"]], g["start"]) for g in o["groups"]] == [("Colour", "one", ["Red", "Blue"], ["Red"])]
    assert pr.chosen(o["id"])["materials"] == {}
    pr.set_mod(o["id"], {"settings": {"options": {"Colour": ["Blue"]}}})
    blue = pr.chosen(o["id"])["materials"]["Top"]["picture"]
    im = np.asarray(Image.open(tmp_path / "pics" / blue).convert("RGB")).reshape(-1, 3).mean(0)
    assert im[2] > im[0] + 60
    # sent again: the same mod, and the player's choice stays
    tools.ok("/api/about", {"id": pid, "name": "My Shirt 2"})
    at.write_bytes(pack.write(w, tools.app.body("lucia"))[1])
    again = packs.add(pr, str(at), str(tmp_path / "pics"), folders(tmp_path / "in2"))
    assert len(pr.outfits) == len(pr.swaps) == 1 and again["outfits"][0]["id"] == o["id"] and pr.outfits[0]["name"] == "My Shirt 2" and pr.mod(o["id"])["options"] == {"Colour": ["Blue"]}


def test_an_option_can_switch_a_part_on_or_off(tools, tmp_path):
    p = tools.new()
    pid, first = p["id"], p["parts"][0]["id"]
    r = tools.ok("/api/pattern", {"id": pid, "kind": "gloves"})
    second = r["part"]
    P = lambda path, **d: tools.ok(path, {"id": pid, **d})["project"]  # noqa: E731
    P("/api/options", do="group", name="Extras", type="many")
    P("/api/material", part=first, on=False)
    P("/api/options", do="add", group="Extras", name="Only gloves")
    P("/api/material", part=first, on=True)
    P("/api/options", do="add", group="Extras", name="With gloves")
    P("/api/material", part=second, on=False)
    at = tmp_path / "x.junkpack"
    at.write_bytes(pack.write(tools.app.work_on(pid), tools.app.body("lucia"))[1])
    pr = project.Project(str(tmp_path / "other"))
    o = packs.add(pr, str(at), str(tmp_path / "pics"), folders(tmp_path / "in"))["outfits"][0]
    names = {x["id"]: x["name"] for x in tools.ok("/api/project?id=" + pid)["parts"]}
    hidden = lambda: {k for k, v in pr.chosen(o["id"])["materials"].items() if v.get("hide")}  # noqa: E731
    assert hidden() == {names[second]}
    pr.set_mod(o["id"], {"settings": {"options": {"Extras": ["With gloves"]}}})
    assert hidden() == set()
    pr.set_mod(o["id"], {"settings": {"options": {"Extras": ["Only gloves"]}}})
    assert hidden() == {names[first]}
    # and through a pack of JUNKYARD's own
    packs.write(pr, [{"id": o["id"], "files": True}], str(tmp_path / "pics"), str(tmp_path / "y.junkpack"))
    pr2 = project.Project(str(tmp_path / "third"))
    o2 = packs.add(pr2, str(tmp_path / "y.junkpack"), str(tmp_path / "pics3"), folders(tmp_path / "in3"))["outfits"][0]
    assert o2["hidden"] == [names[second]] and pr2.chosen(o2["id"]) == pr.chosen(o["id"])


def test_a_fabric_option_follows_a_new_cut_and_the_look_is_compared(tools):
    p = tools.new()
    pid, part = p["id"], p["parts"][0]["id"]
    options(tools, pid, part)
    w = tools.app.work_on(pid)
    assert not pack.unseen(w)
    r = tools.ok("/api/pattern", {"id": pid, "part": part, "sliders": {"length": 0.2}})["project"]
    assert not pack.unseen(w) and r["parts"][0]["fabric"]["a"] == "#c02030"
    z = zipfile.ZipFile(io.BytesIO(pack.write(w, tools.app.body("lucia"))[1]))
    info = json.loads(z.read("pack.json"))["mods"][0]
    assert info["groups"][0]["options"][0]["materials"] == {} and len([n for n in z.namelist() if n.startswith("pictures/")]) == 1
    tools.ok("/api/fabric", {"id": pid, "part": part, "fabric": {"a": "#00ff00"}})
    assert pack.unseen(w)
    back = tools.ok("/api/options", {"id": pid, "do": "show", "group": "Colour", "option": "Blue"})["project"]["parts"][0]
    assert back["fabric"]["a"] == "#c02030" and back["look"]["dye"] == "#2040c0" and not back["painted"]


# --- the window's service ----------------------------------------------------------------------------------------------

def test_only_its_own_window_may_ask(tools):
    assert tools.ask("/api/state", Cookie=None)[0] == 403 and tools.ask("/api/new", {"what": "empty"}, X_JUNKYARD=None)[0] == 403
    for bad in ("..", "../../x", "0" * 11, "z" * 12, ""):
        assert tools.ask("/api/project?" + urlencode({"id": bad}))[0] in (400, 404)
    assert tools.ask("/api/picture.png?" + urlencode({"id": tools.new()["id"], "name": "../project"}))[0] in (400, 404)
    c = http.client.HTTPConnection("127.0.0.1", tools.port)
    for path in ("/app.js", "/stage.js", "/style.css", "/app.css", "/tools.svg", "/icons.svg", "/wardrobe.json", "/shapes.js", "/logo.svg", "/icon.svg", "/shapes.css", "/tokens.css"):
        c.request("GET", path, headers={"Cookie": tools.cookie})
        r = c.getresponse()
        assert r.status == 200 and r.read(), path


def test_work_on_a_project_and_undo_all_of_it(tools):
    p = tools.new("dress")
    pid, part = p["id"], p["parts"][0]["id"]
    first = p["parts"][0]["mesh"]
    P = lambda path, **d: tools.ok(path, {"id": pid, **d})["project"]  # noqa: E731
    n = 0
    for do in ({"do": "smooth"}, {"do": "inflate", "by": 0.003}, {"do": "hem"}, {"do": "lighter", "share": 0.5}, {"do": "mirror"}, {"do": "move", "y": 0.01}, {"do": "out"}, {"do": "skin_weights"}, {"do": "inside_out"}, {"do": "copy"}, {"do": "cut", "at": [0, 0, 0], "way": [0, 1, 0]}):
        r = P("/api/change", part=part, **do)
        n += 1
        assert r["undo"] >= 1 and r["parts"][0]["triangles"] > 50, do
    assert len(r["parts"]) == 2
    data = tools.ok(f"/api/part.bin?id={pid}&part={part}")
    k, f = np.frombuffer(data[4:12], "<u4")
    assert data[:4] == b"VTM1" and len(data) == 16 + k * 20 + f * 12 + k * 4
    keep = np.ones(f, bool)
    keep[: f // 3] = False
    r = P("/api/change", part=part, do="faces", keep=base64.b64encode(np.packbits(keep, bitorder="little").tobytes()).decode())
    assert r["parts"][0]["triangles"] <= f - f // 3
    pos = np.frombuffer(tools.ok(f"/api/part.bin?id={pid}&part={part}")[16:16 + 12 * r["parts"][0]["points"]], "<f4")
    r = tools.ok(f"/api/shape?id={pid}&part={part}", (pos + 0.01).astype("<f4").tobytes(), raw=True)["project"]
    assert tools.ask(f"/api/shape?id={pid}&part={part}", b"\0" * 36, raw=True)[0] == 400
    b = io.BytesIO()
    Image.new("RGBA", (300, 200), (10, 200, 30, 255)).save(b, "PNG")
    r = tools.ok(f"/api/texture?id={pid}&part={part}&what=file", b.getvalue(), raw=True)["project"]
    im = Image.open(io.BytesIO(tools.ok(f"/api/texture?id={pid}&part={part}")))
    assert im.getpixel((5, 5))[:3] == (10, 200, 30) and r["parts"][0]["painted"]
    assert tools.ask(f"/api/texture?id={pid}&part={part}&what=file", b"no picture", raw=True)[0] == 400
    for _ in range(60):
        r = P("/api/undo", forward=False)
        if not r["undo"]:
            break
    assert len(r["parts"]) in (0, 1) and (not r["parts"] or r["parts"][0]["mesh"] == first)
    for _ in range(60):
        r = P("/api/undo", forward=True)
        if not r["redo"]:
            break
    assert len(r["parts"]) == 2 and r["parts"][0]["painted"]


def test_saving_and_bringing_back(tools):
    p = tools.new("skirt")
    pid = p["id"]
    for kind, head in (("glb", b"glTF"), ("obj", b"#"), ("pack", b"PK")):
        data = tools.ok(f"/api/export?id={pid}&kind={kind}")
        assert (data if isinstance(data, bytes) else data.encode())[: len(head)] == head
        if kind == "pack":
            continue
        batch = {"glb": "0123456789ab", "obj": "0123456789cd"}[kind]
        tools.ok("/api/upload?" + urlencode({"batch": batch, "name": f"Skirt.{kind}"}), data, raw=True)
        got = tools.ok("/api/look", {"batch": batch})
        assert [m["body"] for m in got["meshes"]] == [False]
        r = tools.ok("/api/new", {"what": "import", "name": "Back", "who": "lucia", "path": got["path"], "how": "there" if kind == "obj" else "auto"})
        q = r["project"]["parts"][0]
        a, b = tools.app.work_on(pid).mesh(p["parts"][0]["mesh"]), tools.app.work_on(r["project"]["id"]).mesh(q["mesh"])
        assert r["how"] != ["fit"] and np.allclose(a.p.min(0), b.p.min(0), atol=2e-3) and np.allclose(a.p.max(0), b.p.max(0), atol=2e-3), kind
        whole(b, uv=False)
    big = tools.ok(f"/api/export?id={pid}&kind=glb&body=1")
    tools.ok("/api/upload?" + urlencode({"batch": "0123456789ef", "name": "Both.glb"}), big, raw=True)
    assert sorted(m["body"] for m in tools.ok("/api/look", {"batch": "0123456789ef"})["meshes"]) == [False, True]


def test_the_other_leads_version_fits_the_other_body(tools):
    p = tools.new("leggings")
    r = tools.ok("/api/other-lead", {"id": p["id"]})["project"]
    assert r["who"] == "jason" and r["id"] != p["id"]
    m = tools.app.work_on(r["id"]).mesh(r["parts"][0]["mesh"])
    d = fitting.surface_of(B["jason"]).closest(m.p)[2]
    assert (d < -0.001).mean() < 0.02 and np.percentile(d, 90) < 0.03
    whole(m, uv=False)


def test_projects_can_be_copied_and_deleted(tools):
    p = tools.new()
    c = tools.ok("/api/copy", {"id": p["id"]})
    assert c["id"] != p["id"] and {r["name"] for r in c["projects"]} == {"Top", "Top (2)"}
    left = tools.ok("/api/delete", {"id": p["id"]})["projects"]
    assert [r["id"] for r in left] == [c["id"]] and tools.ok("/api/project?id=" + c["id"])["parts"]


# --- the two programs together -----------------------------------------------------------------------------------------

def test_a_piece_goes_over_and_comes_back(both):
    v, t = both
    p = t.new()
    assert t.ok("/api/state")["junkyard"] and v.ok("/api/ping")["news"]["n"] == 0
    r = t.ok("/api/send", {"id": p["id"]})
    assert r["open"] and not r["unseen"]
    news, st = v.ok("/api/ping")["news"], v.ok("/api/state")
    o = st["outfits"][0]
    assert news["n"] == 1 and news["ids"] == [o["id"]] and o["vt"] == p["id"]
    i = v.ok("/api/outfit?id=" + o["id"])
    mesh = i["pieces"][0]["mesh"]
    assert i["pieces"][0]["slot"] == "Top"
    q = v.app.prepared({"outfit": o["id"], "model": "", "mesh": mesh, "who": "lucia", "fit": "Top", "adjust": {}})
    m = t.app.work_on(p["id"]).mesh(p["parts"][0]["mesh"])  # it lies exactly as it was made
    assert np.allclose([q.positions.min(0), q.positions.max(0)], [m.p.min(0), m.p.max(0)], atol=1e-4)
    assert v.ok("/api/vicetools", {"what": "piece", "outfit": o["id"], "model": "", "mesh": mesh, "who": "lucia", "fit": "Top", "adjust": {}, "name": "Top"})["open"]
    s = t.ok("/api/state")
    assert s["asked"] == 1 and s["wanted"] == {"project": p["id"]}  # the project it was made in
    v.ok("/api/vicetools", {"what": "garment", "g": "L:x:1", "code": "0000abcd", "who": "lucia"})
    assert t.ok("/api/state")["wanted"]["item"]["code"] == "0000abcd"
    at = os.path.join(t.app.data, "inbox")
    assert os.listdir(at) == []


def test_a_top_goes_over_what_is_worn_under_it(both):
    v, t = both
    rows = []
    for kind, slot in (("bandeau", "Bra or bikini top"), ("top", "Top")):
        p = t.new(kind)
        if kind == "bandeau":
            for _ in range(2):
                t.ok("/api/change", {"id": p["id"], "part": p["parts"][0]["id"], "do": "inflate", "by": 0.006})
        g = {"garment": "L:" + kind, "gta": kind, "gta_model": kind + "_fr1_001", "items": ["0000abcd"], "slot": slot}
        t.ok("/api/about", {"id": p["id"], "slot": slot, "garment": g})
        t.ok("/api/send", {"id": p["id"]})
        o = next(o for o in v.ok("/api/state")["outfits"] if o["vt"] == p["id"])
        rows.append({"outfit": o["id"], "model": "", "mesh": v.ok("/api/outfit?id=" + o["id"])["pieces"][0]["mesh"], "who": "lucia", "fit": slot, "adjust": {}})
    bra, alone, over = v.app.prepared(rows[0], []), v.app.prepared(rows[1], []), v.app.prepared(rows[1], rows[:1])
    out = lambda x: (fitting.Surface(x.positions, x.faces).closest(bra.positions)[2] > 0.0005).mean()  # noqa: E731
    assert out(alone) > 0.3 and out(over) < 0.03


def test_a_piece_of_any_mod_becomes_a_project(both):
    from .test_server import drop, outfit_files
    v, t = both
    o = drop(v, outfit_files())
    oid = (o.get("outfits") or [o["outfit"]])[0]["id"] if isinstance(o, dict) and (o.get("outfits") or o.get("outfit")) else v.ok("/api/state")["outfits"][0]["id"]
    i = v.ok("/api/outfit?id=" + oid)
    q = next(x for x in i["pieces"] if not x["body"])
    v.ok("/api/vicetools", {"what": "piece", "outfit": oid, "model": i["model"], "mesh": q["mesh"], "who": "lucia", "fit": q["slot"], "adjust": {}, "name": q["name"]})
    pid = t.ok("/api/state")["wanted"]["project"]
    r = t.ok("/api/project?id=" + pid)
    assert r["parts"] and r["slot"] == (q["slot"] or "") and all(x["triangles"] for x in r["parts"])


def test_without_junkyard_open_it_waits_in_the_inbox(tools, tmp_path, monkeypatch):
    monkeypatch.setenv("VICETOOLS_NO_START", "1")
    p = tools.new()
    assert tools.ok("/api/send", {"id": p["id"]})["open"] is False
    v = Page(tmp_path / "data")
    try:
        assert len(v.app.inbox()) == 1 and v.ok("/api/state")["outfits"][0]["name"] == "Top"
    finally:
        v.srv.shutdown()


def test_a_note_waits_until_vicetools_is_open(tmp_path, monkeypatch):
    monkeypatch.setenv("VICETOOLS_NO_START", "1")
    d = str(tmp_path / "data")
    assert link.open_vicetools(d, {"project": "0123456789ab"})["started"]
    t = Tools(d)
    try:
        assert t.ok("/api/state")["wanted"] == {"project": "0123456789ab"} and not os.path.exists(os.path.join(store.home(d), "show.json"))
    finally:
        t.srv.shutdown()


# --- the game's own clothes ---------------------------------------------------------------------------------------------

@pytest.fixture
def connected(both, tmp_path, monkeypatch):
    v, t = both
    connect(v, t, tmp_path, monkeypatch)
    return v, t


def connect(v, t, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    fake_game.make(str(tmp_path / "game"))
    v.ok("/api/settings", {"game": str(tmp_path / "game"), "vicerpf": os.path.join(os.path.dirname(__file__), "fake_vicerpf.py"), "layer": "larp"})
    v.ok("/api/job", {"do": "names"})
    assert not v.wait()["error"]
    for _ in range(100):
        if t.ok("/api/state?again")["game"]["ready"]:
            break
        time.sleep(0.05)


def test_connecting_the_game_later_moves_a_piece_to_the_real_body(both, tmp_path, monkeypatch):
    v, t = both
    p = t.new()
    q = t.new("skirt")
    t.ok("/api/change", {"id": q["id"], "part": q["parts"][0]["id"], "do": "smooth"})  # no pattern any more
    assert p["body"] == "stand-in"

    def home(pid):
        at = tmp_path / "x.glb"
        at.write_bytes(t.ok(f"/api/export?id={pid}&kind=glb"))
        o = outfits.OpenOutfit(str(at))
        return fitting.made_on(o.load(o.pieces()[0]["mesh"]))
    assert home(p["id"]) == ("lucia", False)
    connect(v, t, tmp_path, monkeypatch)
    for x in (p, q):
        r = t.ok("/api/project?id=" + x["id"])
        assert r["body"] == "real" and r["same_body"] and r["undo"] and home(x["id"]) == ("lucia", True)
        d = fitting.surface_of(t.app.body("lucia")).closest(t.app.work_on(x["id"]).mesh(r["parts"][0]["mesh"]).p)[2]
        assert (d < -0.002).mean() < 0.03


def test_a_garment_of_the_game_becomes_a_project(connected):
    v, t = connected
    rows = t.ok("/api/files?q=")["rows"]
    assert rows and not any("_fk" in n or "_mk" in n for n in rows)
    name = next(n for n in rows if n.startswith("tshirtcrewneck_fr1_001"))
    assert t.ok("/api/raw?" + urlencode({"name": name}))
    r = t.ok("/api/new", {"what": "file", "file": name})["project"]
    assert r["from_game"] and r["parts"][0]["triangles"]
    r = t.ok("/api/new", {"what": "item", "g": "L:tshirtcrewneck_fr1_001:1", "code": "31833b07", "items": ["31833b07"], "m": "tshirtcrewneck_fr1_001", "who": "lucia", "colour": "#333333", "name": "Tee", "slot": "Top"})["project"]
    assert r["garment"]["gta_model"] == "tshirtcrewneck_fr1_001" and r["slot"] == "Top" and r["body"] == "real"
    t.ok("/api/send", {"id": r["id"]})
    assert v.ok("/api/state")["swaps"][0]["gta_model"] == "tshirtcrewneck_fr1_001"


def test_a_new_piece_gets_into_the_game(connected):
    v, t = connected
    p = t.new("top")
    t.ok("/api/about", {"id": p["id"], "garment": {"garment": "L:hoodiezip_fr1_008:x", "gta": "A hoodie", "gta_model": "hoodiezip_fr1_008", "items": ["98a3197b"], "slot": "Sweater or hoodie"}})
    options(t, p["id"], p["parts"][0]["id"])
    t.ok("/api/send", {"id": p["id"]})
    v.ok("/api/job", {"do": "loader"})
    assert not v.wait()["error"]
    v.ok("/api/job", {"do": "install"})
    j = v.wait()
    assert not j["error"], j
    st = v.ok("/api/state")
    assert st["installed"]["current"]
    o = st["outfits"][0]["id"]
    v.ok("/api/mod", {"id": o, "settings": {"options": {"Colour": ["Blue"]}}})  # another option is another look: install again
    assert not v.ok("/api/state")["installed"]["current"]


def test_cloth_lies_on_its_picture_as_it_was_woven():
    for kind in patterns.KINDS:
        m, wide, _ = patterns.make(B["lucia"], kind, {})
        a, b, c = (m.p[m.f[:, k]] for k in range(3))
        u = m.uv * wide
        x, y = u[m.f[:, 1]] - u[m.f[:, 0]], u[m.f[:, 2]] - u[m.f[:, 0]]
        flat = np.abs(x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0]) / 2
        area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
        on = flat > 1e-9  # the turned-in edges have no place of their own
        assert 0.8 < flat[on].sum() / area[on].sum() < 1.1, kind
        for e, d in ((b - a, x), (c - a, y)):
            r = np.linalg.norm(d[on], axis=1) / np.maximum(np.linalg.norm(e[on], axis=1), 1e-9)
            o = np.argsort(r)
            w = np.cumsum(area[on][o]) / area[on].sum()
            assert r[o][np.searchsorted(w, 0.05)] > 0.6 and r[o][np.searchsorted(w, 0.95)] < 1.45, kind


def test_real_people_from_the_players_own_game(connected):
    v, t = connected
    assert not t.ok("/api/state")["game"]["six"]
    cast = {p["i"]: p for p in t.ok("/characters.json")["people"]}
    assert "lucia/vicki" in cast
    r = t.ok("/api/person", {"id": "lucia/vicki", "outfit": 0})
    assert r["parts"] and t.ok("/api/person/real", {"id": "lucia/vicki", "codes": [], "files": {}}) == {"none": True}
    assert t.ok("/api/garment.glb?key=" + r["parts"][0]["key"])[:4] == b"glTF"
    v.app.project.settings["six"] = os.path.join(os.path.dirname(__file__), "fake_six.py")
    v.app.project.save_settings()
    v.ok("/api/job", {"do": "six"})
    assert not v.wait()["error"]
    assert t.ok("/api/state?again")["game"]["six"]
    x = t.ok("/api/person/real", {"id": "lucia/vicki", "codes": r["outfits"][0], "files": r["files"]})
    assert t.ok("/api/person.glb?key=" + x["key"])[:4] == b"glTF" and any(q["skin"] for q in x["parts"].values())
    assert t.ask("/api/person.glb?key=../../x")[0] == 400 and t.ask("/api/person", {"id": "nobody"})[0] == 400
    assert t.ok("/api/keep", {"model": "lucia/vicki"})["kept"]["model"] == "lucia/vicki"


def test_no_children(connected):
    _, t = connected
    for name in ("tshirtcrewneck_fk1_001", "head_mk2_000"):
        assert t.ask("/api/new", {"what": "file", "file": name})[0] == 400
    with pytest.raises(Exception, match="isn't available"):
        items._refuse_children(["tshirtcrewneck_fk1_001"])


# --- Blender ------------------------------------------------------------------------------------------------------------

@pytest.mark.skipif(BL is None, reason="no Blender here")
def test_to_blender_and_back(tools, tmp_path):
    p = tools.new("bandeau")
    w = tools.app.work_on(p["id"])
    there, back = os.path.join(w.folder, "for.glb"), os.path.join(w.folder, exchange.FROM_BLENDER)
    with open(there, "wb") as f:
        f.write(exchange.glb(pack.rows_of(w), tools.app.body("lucia"), {"project": w.id}, lead=True))
    drive = tmp_path / "drive.py"
    drive.write_text("import sys, runpy\nsys.argv = ['x', '--', sys.argv[-2], sys.argv[-1]]\nm = runpy.run_path(%r)\nimport bpy\nm['bring'](sys.argv[-2])\nrows = m['ours']()\nassert len(rows) == 1, rows\nfor v in rows[0].data.vertices:\n    v.co.x += 0.01\nm['send'](sys.argv[-1])\n" % os.path.join(os.path.dirname(exchange.__file__), "blender_vicetools.py"))
    r = run(str(drive), there, back)
    assert r.returncode == 0 and os.path.isfile(back), r.stdout[-2000:] + r.stderr[-2000:]
    assert tools.ok(f"/api/blender?id={p['id']}")["there"]
    before = w.mesh(p["parts"][0]["mesh"])
    got = tools.ok("/api/from-blender", {"id": p["id"]})
    after = w.mesh(got["project"]["parts"][0]["mesh"])
    assert got["got"] == 1 and len(got["project"]["parts"]) == 1 and np.allclose(after.p.max(0)[0], before.p.max(0)[0] + 0.01, atol=1e-3) and set(after.names) <= set(before.names)


# --- weights made by hand (issue 1 on GitHub) --------------------------------------------------------------------------

def _repaint(path, out, change):
    """What Blender does to a file, without Blender: other weights, and none of the labels that ViceTools puts in."""
    import json
    import struct
    d = open(path, "rb").read()
    n = struct.unpack("<I", d[12:16])[0]
    doc, body = json.loads(d[20:20 + n]), bytearray(d[28 + n:])
    doc["asset"].pop("extras", None)
    for m in doc["meshes"]:
        m.pop("extras", None)
        if "(body" in m["name"]:
            continue
        for q in m["primitives"]:
            a = [doc["accessors"][q["attributes"][k]] for k in ("JOINTS_0", "WEIGHTS_0")]
            at = [doc["bufferViews"][x["bufferView"]].get("byteOffset", 0) + x.get("byteOffset", 0) for x in a]
            joints = np.frombuffer(body, np.uint16, a[0]["count"] * 4, at[0]).reshape(-1, 4).copy()
            weights = np.frombuffer(body, np.float32, a[1]["count"] * 4, at[1]).reshape(-1, 4).copy()
            change([doc["nodes"][i]["name"] for i in doc["skins"][0]["joints"]], joints, weights)
            body[at[0]:at[0] + joints.nbytes], body[at[1]:at[1] + weights.nbytes] = joints.tobytes(), weights.tobytes()
    j = json.dumps(doc).encode()
    j += b" " * (-len(j) % 4)
    with open(out, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(j) + len(body)) + struct.pack("<I4s", len(j), b"JSON") + j + struct.pack("<I4s", len(body), b"BIN\0") + body)


def _share(p, bone):
    return np.where(np.asarray(p.bones)[p.bone_index] == bone, p.bone_weight, 0).sum(1)


@pytest.fixture
def weighted(both, tmp_path):
    """An outfit on an avatar's bones, saved on the lead's bones, its weights changed by hand, and brought in again."""
    from .test_server import drop, outfit_files
    v, t = both
    drop(v, outfit_files())
    oid = v.ok("/api/state")["outfits"][0]["id"]
    q = next(x for x in v.ok("/api/outfit?id=" + oid)["pieces"] if not x["body"])
    first = {"outfit": oid, "model": "", "mesh": q["mesh"], "who": "lucia", "fit": q["slot"], "adjust": {}}
    there, back = tmp_path / "there.glb", tmp_path / "Mine.glb"
    there.write_bytes(v.app.weights_glb(first))

    def change(names, joints, weights):
        joints[:], weights[:] = 0, 0
        joints[:, 0], weights[:, 0] = names.index("SKEL_Head"), 1  # nobody would, so it can't come from anywhere else
        weights[: len(weights) // 10] = 0  # and some points were forgotten
    _repaint(there, back, change)
    oid = v.ok("/api/import", {"path": str(back)})["outfits"][0]["id"]
    q = [x for x in v.ok("/api/outfit?id=" + oid)["pieces"] if not x["body"]]
    assert len(q) == 1  # the body that lies in the file isn't a piece
    return v, first, {**first, "outfit": oid, "mesh": q[0]["mesh"]}


def test_weights_made_by_hand_stay(weighted):
    v, first, mine = weighted
    was, p = v.app.prepared(first), v.app.prepared(mine)
    head = _share(p, "SKEL_Head")
    assert p.info["weights"] == "file" and (head > 0.99).mean() > 0.8  # as painted
    assert 0 < p.info["weights_added"] < 0.2 * len(head) and np.allclose(p.bone_weight.sum(1), 1, atol=1e-3)  # the forgotten ones hold on to the body
    assert np.allclose([p.positions.min(0), p.positions.max(0)], [was.positions.min(0), was.positions.max(0)], atol=2e-3)  # and it lies where it lay
    body = v.app.prepared({**mine, "adjust": {"weights": "body"}})
    assert body.info["weights"] == "body" and (_share(body, "SKEL_Head") > 0.99).mean() < 0.2


def test_the_other_lead_takes_them_too(weighted):
    v, first, mine = weighted
    p = v.app.prepared({**mine, "who": "jason"})
    assert (_share(p, "SKEL_Head") > 0.99).mean() > 0.8


def test_an_avatars_own_weights_only_when_asked(weighted):
    v, first, mine = weighted
    auto, own = v.app.prepared(first), v.app.prepared({**first, "adjust": {"weights": "file"}})
    assert auto.info["weights"] == "body" and own.info["weights"] == "file"
    assert v.app.project is not None and fitting.Adjust.of({"weights": "x"}).weights == "auto"


def test_its_file_for_blender(weighted):
    import urllib.parse
    v, first, mine = weighted
    got = v.ok("/api/weights.glb?" + urllib.parse.urlencode({**first, "adjust": "{}"}))
    assert got[:4] == b"glTF" and b"SKEL_Pelvis" in got and b"not part of the piece" in got


def test_sliders_of_a_part_that_was_changed(tools):
    """A slider that was on its way when the part was changed by hand: said plainly, and the part stays as it is."""
    p = tools.new("top")
    part = p["parts"][0]["id"]
    now = tools.ok("/api/change", {"id": p["id"], "part": part, "do": "finer"})["project"]
    assert not now["parts"][0].get("pattern")
    code, r = tools.ask("/api/pattern", {"id": p["id"], "part": part, "sliders": {"length": 0.5}})
    assert code == 400 and "changed by hand" in r["error"]


def test_stitches_without_a_layout():
    """A model that came without a picture layout has no edges to stitch: the fabric is left as it is."""
    b = body.stand_in("lucia")
    m = patterns.make(b, "top")[0]
    cloth_ = np.full((64, 64, 4), 200, np.uint8)
    assert (cloth.seams(cloth_, M.Mesh(m.p, m.f, np.zeros_like(m.uv), m.names, m.bi, m.bw), 1.0) == cloth_).all()
