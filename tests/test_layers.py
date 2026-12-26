"""ViceTools: paint layers, and "Check my mod"."""
import io
import os
from urllib.parse import urlencode

import numpy as np
import pytest
from PIL import Image

from . import red_fixture as rf
from .test_vicetools import Tools, both, tools  # noqa: F401  (fixtures)
from junkyard import body, outfits
from vicetools import check, cloth, layers, mesh as M, patterns, store

B = {w: body.stand_in(w) for w in ("lucia", "jason")}


@pytest.fixture(scope="module")
def neon(tmp_path_factory):
    return rf.archive(str(tmp_path_factory.mktemp("neon") / "neon_set.archive"), rf.neon_set())


def do(tools, p, what, **more):  # noqa: F811
    return tools.ok("/api/layers", {"id": p["id"], "part": p["parts"][0]["id"], "do": what, **more})


def picture(tools, p, i=0):  # noqa: F811
    return tools.app.work_on(p["id"]).picture(p["parts"][i]["picture"])


# --- layers --------------------------------------------------------------------------------------------------------------

def test_a_cyberpunk_garment_opens_in_the_layers_it_was_painted_in(tools, neon):  # noqa: F811
    p = tools.ok("/api/new", {"what": "import", "path": neon, "meshes": ["Neon jacket"], "who": "lucia"})["project"]
    j = next(x for x in p["parts"] if x.get("layers"))
    p["parts"].sort(key=lambda x: x is not j)
    assert p["slot"] == "Jacket" and [x["name"] for x in p["parts"]] == ["Neon jacket", "Neon jacket, zip"]
    assert [(x["name"], x["colour"], x["where"]) for x in j["layers"]] == [("Nylon", "#1c1c1e", "all"), ("Nylon 2", "#a51f24", "shape"), ("Steel", "#8b8f94", "shape")]
    assert np.abs(picture(tools, p).astype(int) - outfits.OpenOutfit(neon).load("Neon jacket", "f").textures[0]).max() <= 2  # the layers make the picture that it had
    r = do(tools, p, "set", layer=j["layers"][1]["id"], set={"colour": "#00ff00"})["project"]
    r["parts"].sort(key=lambda x: x["id"] != j["id"])
    a = picture(tools, r)
    assert tuple(a[5, 10, :3]) == (0, 255, 0) and tuple(a[100, 10, :3]) == (0x1C, 0x1C, 0x1E) and tuple(a[5, 70, :3]) == (0x8B, 0x8F, 0x94)
    r = do(tools, r, "set", layer=j["layers"][2]["id"], set={"on": False})["project"]  # what lies under the metal shows
    r["parts"].sort(key=lambda x: x["id"] != j["id"])
    assert tuple(picture(tools, r)[5, 70, :3]) == (0, 255, 0) and tuple(picture(tools, r)[100, 70, :3]) == (0x1C, 0x1C, 0x1E)
    r = do(tools, r, "first", layer=j["layers"][1]["id"])["project"]
    assert next(x for x in r["parts"] if x["id"] == j["id"])["layers"][1]["colour"] == "#a51f24"


def test_the_colour_that_was_chosen(tools, neon):  # noqa: F811
    p = tools.ok("/api/new", {"what": "import", "path": neon, "meshes": ["Neon jacket"], "who": "lucia", "colours": {"Neon jacket": "white"}})["project"]
    j = next(x for x in p["parts"] if x.get("layers"))
    assert [x["colour"] for x in j["layers"]] == ["#e9e8e4", "#e9e8e4"] and j["layers"][0]["paint"] == j["layers"][1]["paint"] and j["layers"][1]["shade"] == 1  # one paint twice; its metal is switched off
    p["parts"].sort(key=lambda x: x is not j)
    r = do(tools, p, "set", layer=j["layers"][0]["id"], set={"colour": "#336699"}, together=True)["project"]
    assert [x["colour"] for x in next(x for x in r["parts"] if x["id"] == j["id"])["layers"]] == ["#336699", "#336699"]
    men = tools.ok("/api/new", {"what": "import", "path": neon, "who": "jason", "meshes": ["Neon jacket, for men"]})["project"]
    assert men["parts"] and tools.ok("/api/look", {"path": neon, "who": "jason"})["meshes"][0]["mesh"] == "Neon jacket, for men"


def test_from_junkyard_with_the_colours_chosen_there(both, neon, tmp_path):  # noqa: F811
    a, _b = both
    o, = a.app.do_import({"path": neon})["outfits"]
    a.app.set_mod({"id": o["id"], "settings": {"materials": {"Neon jacket": {"paints": {"black_red/0": "#2266ff"}, "dye": "#ffcc00", "amount": 0.3, "light": 0.1}}}})
    a.app.to_vicetools({"what": "piece", "outfit": o["id"], "mesh": "Neon jacket", "model": "f", "who": "lucia", "fit": "Jacket"})
    w = store.Work(a.app.folder, store.rows(a.app.folder)[0]["id"])
    p = next(p for p in w.now["parts"] if p.get("layers"))
    assert [(x["name"], x["kind"], x["colour"]) for x in p["layers"]] == [("Nylon", "colour", "#2266ff"), ("Nylon 2", "colour", "#a51f24"), ("Steel", "colour", "#8b8f94"), ("Your dye", "tint", "#ffcc00"), ("Brightness", "tint", "#808080")]
    assert np.abs(layers.compose(w, p)[0].astype(int) - w.picture(p["picture"])).mean() < 2


def test_layers_of_ones_own(tools):  # noqa: F811
    p = tools.new("top", fabric={"kind": "plain", "a": "#ffffff", "seams": False})
    r = do(tools, p, "add", kind="colour", name="Trim", set={"colour": "#ff0000", "where": "edge", "width": 0.03, "soft": 0})
    x = r["project"]["parts"][0]["layers"]
    assert [y["kind"] for y in x] == ["fabric", "colour"] and r["layer"] == x[1]["id"]
    w = tools.app.work_on(p["id"])
    a, m = w.picture(r["project"]["parts"][0]["picture"]), w.mesh(p["parts"][0]["mesh"])
    on, at = layers.places(m, a.shape[0])
    from scipy.spatial import cKDTree
    far = cKDTree(layers.edge_points(m)).query(at)[0]
    red = a[on][:, 1] < 128
    assert red[far < 0.027].mean() > 0.98 and red[far > 0.033].mean() < 0.02  # three centimetres all along the hems, on every panel
    one = r["layer"]
    r = do(tools, r["project"], "set", layer=one, set={"kind": "fabric", "fabric": {"kind": "denim", "a": "#3b5a86", "b": "#c9d6e6"}, "opacity": 0.5, "nonsense": 1, "width": 99})["project"]
    y = r["parts"][0]["layers"][1]
    assert (y["kind"], y["opacity"], y["width"], y["fabric"]["seams"]) == ("fabric", 0.5, 0.3, False) and "nonsense" not in y
    r = do(tools, r, "copy", layer=one)["project"]
    r = do(tools, r, "move", layer=one, up=True)["project"]
    assert [z["name"] for z in r["parts"][0]["layers"]] == ["Plain", "Trim copy", "Trim"]
    r = do(tools, r, "remove", layer=one)["project"]
    r = do(tools, r, "set", layer=r["parts"][0]["layers"][1]["id"], set={"opacity": 1, "kind": "tint", "colour": "#0000ff", "where": "below", "up": 0.5, "soft": 0.0})["project"]
    a = picture(tools, r)
    on, at = layers.places(m, a.shape[0])
    low = (at[:, 1] - m.p[:, 1].min()) / np.ptp(m.p[:, 1])
    assert a[on][low < 0.45][:, 0].mean() < 20 and a[on][low > 0.55][:, 0].mean() > 240
    n = len(r["parts"][0]["layers"])
    assert "isn't there" in tools.ask("/api/layers", {"id": p["id"], "part": p["parts"][0]["id"], "do": "remove", "layer": "nobody"})[1]["error"]
    assert len(tools.ok("/api/project?id=" + p["id"])["parts"][0]["layers"]) == n
    flat = do(tools, r, "flat")["project"]["parts"][0]
    assert "layers" not in flat and flat["picture"] == r["parts"][0]["picture"]


def test_a_new_cut_keeps_its_trim(tools):  # noqa: F811
    p = tools.new("top", fabric={"kind": "plain", "a": "#ffffff", "seams": False})
    r = do(tools, p, "add", kind="colour", set={"colour": "#ff0000", "where": "edge", "width": 0.02, "soft": 0})["project"]
    r = tools.ok("/api/pattern", {"id": p["id"], "part": p["parts"][0]["id"], "sliders": {"length": 0.3}})["project"]
    q = r["parts"][0]
    w = tools.app.work_on(p["id"])
    m, a = w.mesh(q["mesh"]), w.picture(q["picture"])
    on, at = layers.places(m, a.shape[0])
    low = at[:, 1] < m.p[:, 1].min() + 0.01
    assert q["mesh"] != p["parts"][0]["mesh"] and len(q["layers"]) == 2 and (a[on][low][:, 1] < 128).mean() > 0.95


def test_a_print_taken_apart_by_its_colours(tools):  # noqa: F811
    p = tools.new("top", fabric={"kind": "checks", "a": "#c02020", "b": "#2d56a8", "seams": False})
    r = do(tools, p, "colours")
    x = r["project"]["parts"][0]["layers"]
    assert r["said"].startswith("2 colours") and [y["kind"] for y in x] == ["picture", "tint", "tint"] and {y["name"] for y in x[1:]} == {"Red", "Blue"}
    assert r["project"]["parts"][0]["picture"] == p["parts"][0]["picture"] or np.abs(picture(tools, r["project"]).astype(int) - picture(tools, p)).max() == 0  # nothing has changed yet
    blue = next(y for y in x if y["name"] == "Blue")
    a = picture(tools, do(tools, r["project"], "set", layer=blue["id"], set={"colour": "#20c040"})["project"]).reshape(-1, 4)[:, :3].astype(int)
    was = picture(tools, p).reshape(-1, 4)[:, :3].astype(int)
    b = was[:, 2] > was[:, 0] + 40
    assert (a[b][:, 1] > a[b][:, 2] + 40).mean() > 0.95 and np.abs(a[~b] - was[~b]).max(1).mean() < 12
    q = tools.new("top", fabric={"kind": "plain", "a": "#808080", "seams": False})
    assert "one colour only" in tools.ask("/api/layers", {"id": q["id"], "part": q["parts"][0]["id"], "do": "colours"})[1]["error"] and "layers" not in tools.ok("/api/project?id=" + q["id"])["parts"][0]


def png(a):
    b = io.BytesIO()
    Image.fromarray(a).save(b, "PNG")
    return b.getvalue()


def paint(tools, p, data, **q):  # noqa: F811
    return tools.ok("/api/texture?" + urlencode({"id": p["id"], "part": p["parts"][0]["id"], **q}), data, raw=True)


def test_the_brush_paints_on_a_layer_of_its_own_and_on_masks(tools):  # noqa: F811
    p = do(tools, tools.new("top", fabric={"kind": "plain", "a": "#ffffff", "seams": False}), "add", kind="colour", name="Red", set={"colour": "#ff0000", "where": "below", "up": 0})["project"]
    a = picture(tools, p).copy()
    h = a.shape[0]
    a[:h // 4, :, :3] = (0, 128, 255)
    a[h // 4:h // 2, :, :3] = (a[h // 4:h // 2, :, :3] * 0.5 + np.array([0, 128, 255]) * 0.5).astype(np.uint8)
    r = paint(tools, p, png(a), what="paint", colour="#0080ff")["project"]
    x = r["parts"][0]["layers"]
    assert [y["name"] for y in x] == ["Plain", "Red", "Painted"]
    w = tools.app.work_on(p["id"])
    k = w.picture(x[2]["picture"])[..., 3]
    assert k[10].min() == 255 and 118 < np.median(k[h // 4 + 10]) < 138 and k[-10].max() == 0  # half a stroke is half a colour, so that what lies under it can change
    b = picture(tools, r).copy()
    b[-h // 4:, :, :3] = (0, 200, 80)
    r = paint(tools, r, png(b), what="paint", colour="#00c850")["project"]
    assert len(r["parts"][0]["layers"]) == 3  # the same layer goes on
    # where the red one shows, with the brush
    c = picture(tools, r).copy()
    c[h // 2:h // 2 + 40, :, :3] = (255, 0x2F, 0xB0)
    r = paint(tools, r, png(c), what="paint", colour="#ff2fb0", to=x[1]["id"], way="add")["project"]
    a = picture(tools, r)
    assert tuple(a[h // 2 + 20, 5, :3]) == (255, 0, 0) and a[h // 2 + 60, 5, 1] > 200 and r["parts"][0]["layers"][1]["where"] == "shape"
    c = a.copy()
    c[h // 2 + 10:h // 2 + 30, :, :3] = (0x19, 0xE0, 0xD8)
    r = paint(tools, r, png(c), what="paint", colour="#19e0d8", to=x[1]["id"], way="take")["project"]
    assert picture(tools, r)[h // 2 + 20, 5, 1] > 200 and tuple(picture(tools, r)[h // 2 + 5, 5, :3]) == (255, 0, 0)
    # a picture of one's own on top, then a black and white one for where it shows
    r = paint(tools, r, png(np.full((64, 64, 3), (250, 220, 0), np.uint8)), what="layer", name="Sun")
    assert r["layer"] == r["project"]["parts"][0]["layers"][-1]["id"] and tuple(picture(tools, r["project"])[h // 2, 5, :3]) == (250, 220, 0)
    half = np.zeros((64, 64, 3), np.uint8)
    half[:, :32] = 255
    r = paint(tools, r["project"], png(half), what="mask", layer=r["layer"])["project"]
    a = picture(tools, r)
    assert tuple(a[h - 200, 20, :3]) == (250, 220, 0) and tuple(a[h - 200, h - 20, :3]) == (0, 200, 80)
    small = tools.ask("/api/layer.png?" + urlencode({"id": p["id"], "part": p["parts"][0]["id"], "layer": r["parts"][0]["layers"][-1]["id"]}))
    lit = tools.ask("/api/found.png?" + urlencode({"id": p["id"], "part": p["parts"][0]["id"], "layer": r["parts"][0]["layers"][-1]["id"]}))
    assert small[0] == lit[0] == 200


def test_a_dye_under_the_brush_becomes_a_layer(tools):  # noqa: F811
    p = do(tools, tools.new("top", fabric={"kind": "checks", "a": "#c02020", "b": "#2d56a8", "seams": False}), "begin")["project"]
    p = tools.ok("/api/material", {"id": p["id"], "part": p["parts"][0]["id"], "look": {"dye": "#20c040", "amount": 1.0, "light": 0.2}})["project"]
    a = cloth.shown(picture(tools, p), p["parts"][0]["look"]).copy()  # as the window shows it
    a[:100, :, :3] = 255
    r = paint(tools, p, png(a), what="paint", colour="#ffffff", baked=1)["project"]["parts"][0]
    assert [x["name"] for x in r["layers"]] == ["Checks", "Dye", "Brightness", "Painted"] and not r["look"]["dye"] and not r["look"]["light"]
    now = tools.app.work_on(p["id"]).picture(r["picture"])
    assert np.abs(now.astype(int) - a)[..., :3].mean() < 1.5


def test_options_undo_and_packs_know_nothing_of_layers(tools, tmp_path):  # noqa: F811
    p = do(tools, tools.new("top", fabric={"kind": "plain", "a": "#ffffff", "seams": False}), "add", kind="colour", set={"colour": "#ff0000", "where": "edge"})["project"]
    one = p["parts"][0]["layers"][1]["id"]
    tools.ok("/api/options", {"id": p["id"], "do": "group", "name": "Trim"})
    tools.ok("/api/options", {"id": p["id"], "do": "add", "group": "Trim", "name": "Red"})
    q = do(tools, p, "set", layer=one, set={"colour": "#0000ff"})["project"]
    tools.ok("/api/options", {"id": p["id"], "do": "add", "group": "Trim", "name": "Blue"})
    r = tools.ok("/api/options", {"id": p["id"], "do": "show", "group": "Trim", "option": "Red"})["project"]
    assert r["parts"][0]["layers"][1]["colour"] == "#ff0000" and r["parts"][0]["picture"] == p["parts"][0]["picture"] != q["parts"][0]["picture"]
    r = tools.ok("/api/fabric", {"id": p["id"], "part": p["parts"][0]["id"], "fabric": {"kind": "denim"}})["project"]
    assert "layers" not in r["parts"][0]
    r = tools.ok("/api/undo", {"id": p["id"]})["project"]
    assert r["parts"][0]["layers"][1]["colour"] == "#ff0000"
    w = tools.app.work_on(p["id"])
    w.tidy()
    assert all(os.path.isfile(w.picture_path(x[k])) for x in r["parts"][0]["layers"] for k in ("mask", "picture") if x[k])
    st, data = tools.ask(f"/api/export?id={p['id']}&kind=pack")[:2]
    assert st == 200
    j = tools.ok("/api/other-lead", {"id": p["id"]})["project"]
    assert j["who"] == "jason" and [x["colour"] for x in j["parts"][0]["layers"]] == ["#ffffff", "#ff0000"]
    do(tools, j, "set", layer=j["parts"][0]["layers"][1]["id"], set={"colour": "#00ff00"})


# --- "Check my mod" ----------------------------------------------------------------------------------------------------------

def titles(tools, p):  # noqa: F811
    return {r["title"]: r for r in tools.ok("/api/check", {"id": p["id"]})["rows"]}


@pytest.mark.parametrize("who", ["lucia", "jason"])
def test_what_the_app_cuts_itself_is_in_order(who, tmp_path):
    for k in patterns.KINDS:
        m, wide, _ = patterns.make(B[who], k, {})
        w = store.Work.new(str(tmp_path), k, who, B[who].real, slot=patterns.KINDS[k]["slot"])
        w.add(k, m, cloth.fabric("denim", 512, wide, "#3b5a86", "#c9d6e6")[0], None, {"inside": True}, wide=wide)
        rows = check.look(w, B[who])
        assert not [r for r in rows["rows"] if r["level"] != "tip" or "hole" in r["title"]], (k, rows)
        assert len(rows["fine"]) == 4


def broken(w, m):
    w.now["parts"][0]["mesh"] = w.put_mesh(m)
    w.save()


def test_what_is_wrong_and_the_button_that_puts_it_right(tools):  # noqa: F811
    p = tools.new("top")
    pid, w = p["parts"][0]["id"], tools.app.work_on(p["id"])
    m = w.mesh(p["parts"][0]["mesh"])
    assert not {r["title"] for r in titles(tools, p).values() if r["level"] != "tip"}

    def fixed(title):
        r = titles(tools, p)[title]
        assert r["part"] == pid and r["text"]
        tools.ok(r["fix"]["path"], {"id": p["id"], "part": pid, **r["fix"]["body"]})
        assert title not in titles(tools, p)

    bw = m.bw.copy()
    bw[m.p[:, 1] > np.percentile(m.p[:, 1], 80)] = 0
    broken(w, M.Mesh(m.p, m.f, m.uv, m.names, m.bi, bw))
    fixed("Parts of it hang on no bone")
    one = M.Mesh.bare(m.p, m.f, m.uv)
    broken(w, one)
    fixed("It moves as one stiff piece")
    cols = np.zeros((len(m.p), 2))
    cols[np.arange(len(m.p)), (np.arange(len(m.p)) % 2)] = 1  # every other point on the arm
    broken(w, m.with_columns(["SKEL_Spine2", "SKEL_L_Forearm"], cols))
    t = [r for r in titles(tools, p).values() if r["title"].startswith("It tears when she")]
    assert t and t[0]["level"] == "stop" and t[0]["pose"] in check.SAID
    fixed(t[0]["title"])
    c = m.p[m.f].mean(1)
    keep = np.ones(len(m.f), bool)
    for k in (0.3, 0.5, 0.7):
        keep[np.abs(c - c[np.argsort(c[:, 1])[int(len(c) * k)]]).sum(1).argmin()] = False
    broken(w, M.pick(m, keep))
    fixed("It has 3 small holes")
    bit = M.Mesh(np.array([[0.5, 0.3, 0.4], [0.51, 0.3, 0.4], [0.5, 0.31, 0.4]]), [[0, 1, 2]], np.zeros((3, 2)), ["SKEL_Pelvis"], np.zeros((3, 8), int), np.eye(1, 8).repeat(3, 0))
    broken(w, M.join([m, bit]))
    fixed("A bit floats beside it")
    broken(w, M.Mesh(m.p, m.f[:, ::-1], m.uv, m.names, m.bi, m.bw))
    fixed("It is inside out")
    mid = B["lucia"].positions.mean(0) * [1, 0, 1] if hasattr(B["lucia"], "positions") else np.zeros(3)
    broken(w, M.Mesh((m.p - mid) * [0.8, 1, 0.8] + mid, m.f, m.uv, m.names, m.bi, m.bw))
    fixed("Skin would poke through")
    broken(w, M.Mesh(m.p + [0, 0, 1.0], m.f, m.uv, m.names, m.bi, m.bw))
    assert titles(tools, p)["It isn't on the body"]["go"] == "model"


def test_its_pictures_its_page_and_its_weight(tools):  # noqa: F811
    p = tools.new("top")
    pid, w = p["parts"][0]["id"], tools.app.work_on(p["id"])
    a = np.full((1024, 1024, 4), 200, np.uint8)
    a[::2, :, 0] = 20
    a[..., 3] = 255
    a[:, ::4, 3] = 0
    w.now["parts"][0].update(picture=w.put_picture(a), painted=True)
    w.now["parts"][0]["look"]["holes"] = False
    w.save()
    r = titles(tools, p)["Clear parts would be solid"]
    tools.ok(r["fix"]["path"], {"id": p["id"], "part": pid, **r["fix"]["body"]})
    assert "Clear parts would be solid" not in titles(tools, p) and w.now["parts"][0]["look"]["holes"]
    a[..., 3] = 0
    w.now["parts"][0]["picture"] = w.put_picture(a)
    assert titles(tools, p)["All of it is cut out"]["level"] == "stop"
    a[..., 3] = 128
    w.now["parts"][0]["picture"] = w.put_picture(a)
    assert "Half see-through cloth becomes solid" in titles(tools, p)
    a[..., 3] = 255
    w.now["parts"][0]["picture"] = w.put_picture(a[:64, :64])
    assert "Its picture is coarse" in titles(tools, p)
    os.remove(w.picture_path(w.now["parts"][0]["picture"]))
    assert titles(tools, p)["Its picture can't be read"]["level"] == "stop"
    p = tools.new("dress")
    pid, w = p["parts"][0]["id"], tools.app.work_on(p["id"])
    m = w.mesh(p["parts"][0]["mesh"])
    while len(m.f) <= check.MOST:
        m = M.subdivide(m)
    broken(w, m)
    r = next(r for t, r in titles(tools, p).items() if t.endswith("triangles"))
    tools.ok(r["fix"]["path"], {"id": p["id"], "part": pid, **r["fix"]["body"]})
    assert not [t for t in titles(tools, p) if t.endswith("triangles")]
    w.now["slot"] = ""
    w.save()
    got = titles(tools, p)
    assert got["It has no slot yet"]["go"] == "wear" and got["Its page is still empty"]["level"] == "tip"
    tools.ok("/api/options", {"id": p["id"], "do": "group", "name": "Colour"})
    tools.ok("/api/options", {"id": p["id"], "do": "add", "group": "Colour", "name": "One"})
    assert '"Colour" has one option only' in titles(tools, p)
    tools.ok("/api/options", {"id": p["id"], "do": "add", "group": "Colour", "name": "Two"})
    assert "Two options look the same: One and Two" in titles(tools, p)
    tools.ok("/api/material", {"id": p["id"], "part": pid, "on": False})
    assert list(titles(tools, p)) == ["There is nothing to send"]
