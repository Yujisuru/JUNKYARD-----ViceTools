"""Mod packs: several mods in one file, a look at it before anything is added, choosing what to take, options made in JUNKYARD, and packs from 0.22."""
import io
import json
import os
import zipfile
from urllib.parse import urlencode

import numpy as np
import pytest
from PIL import Image

from junkyard import packs, project

from .test_server import Page, _zip, drop, page, ready_page  # noqa: F401

OLD = os.path.join(os.path.dirname(__file__), "data", "packs", "junkyard-0.22.v2gmod")


@pytest.fixture
def two(page):  # noqa: F811
    """Two mods of one outfit, each on a garment of its own; the first one with options."""
    oid, piece, put = ready_page(page)
    put()
    mat = piece["materials"][0]["name"]
    dye = lambda c: page.ok("/api/mod", {"id": oid, "settings": {"materials": {mat: {"dye": c, "amount": 1}}}})  # noqa: E731
    opt = lambda **k: page.ok("/api/options", {"id": oid, **k})  # noqa: E731
    opt(do="group", name="Colour")
    for n, c in (("Red", "#ff0000"), ("Blue", "#0000ff")):
        dye(c)
        opt(do="add", group="Colour", name=n)
    opt(do="add", group="Colour", name="Original", plain=True)
    b = page.ok("/api/mod/copy", {"id": oid})["id"]
    put(b, garment="L:b", gta="B", gta_model="m2")
    page.ok("/api/mod", {"id": b, "name": "Second", "settings": {"priority": 7}})
    return page, oid, b, mat, opt, dye


def pic(page, tmp_path, rgb):  # noqa: F811
    Image.new("RGB", (900, 1200), rgb).save(tmp_path / "x.png")
    return page.ok("/api/picture", {"path": str(tmp_path / "x.png")})["picture"]


def made(page, mods, **more):  # noqa: F811
    got = page.ok("/api/pack/make", {"mods": mods, "name": "Night market", "author": "me", "note": "Hello", "version": "2", **more})
    return page.ok("/api/pack/file?t=" + got["t"]), got


def materials(app, oid):
    return app.project.chosen(oid)["materials"]


# --- options ------------------------------------------------------------------------------------------------------------

def test_options_made_from_how_it_looks(two):
    page, oid, b, mat, opt, dye = two  # noqa: F811
    o, app = page.app.project.outfit(oid), page.app
    assert [(x["name"], x["materials"]) for x in o["groups"][0]["options"]] == [("Red", {mat: {"dye": "#ff0000", "amount": 1}}), ("Blue", {mat: {"dye": "#0000ff", "amount": 1}}), ("Original", {})]
    m = app.project.mod(oid)
    assert m["materials"] == {} and m["options"] == {"Colour": ["Original"]} and o["groups"][0]["start"] == ["Red"]  # the look belongs to the option now
    assert materials(app, oid) == {}
    page.ok("/api/mod", {"id": oid, "settings": {"options": {"Colour": ["Blue"]}}})
    assert materials(app, oid)[mat]["dye"] == "#0000ff"
    dye("#00ff00")
    opt(do="again", group="Colour", option="Blue")
    assert materials(app, oid)[mat]["dye"] == "#00ff00" and app.project.mod(oid)["materials"] == {}
    dye("#123456")
    opt(do="add", group="Colour", name="Nothing", plain=True)  # what is being worked on isn't lost
    assert app.project.mod(oid)["materials"][mat]["dye"] == "#123456" and app.project.mod(oid)["options"] == {"Colour": ["Blue"]}


def test_changing_groups_and_options(two):
    page, oid, b, mat, opt, dye = two  # noqa: F811
    p, o = page.app.project, page.app.project.outfit(oid)
    page.ok("/api/collection", {"do": "copy", "name": "Other"})
    opt(do="rename", group="Colour", option="Original", name="Plain")
    opt(do="rename_group", group="Colour", name="Tint")
    assert all(c["mods"][oid]["options"] == {"Tint": ["Plain"]} for c in p.collections)  # in every collection
    opt(do="note", group="Tint", option="Red", note=" very   red ")
    opt(do="start", group="Tint", option="Blue")
    opt(do="remove", group="Tint", option="Plain")
    g = o["groups"][0]
    assert (g["options"][0]["note"], g["start"], [x["name"] for x in g["options"]]) == ("very red", ["Blue"], ["Red", "Blue"]) and p.mod(oid)["options"] == {}
    opt(do="type", group="Tint", type="many")
    assert o["groups"][0]["start"] == [] and materials(page.app, oid) == {}
    opt(do="start", group="Tint", option="Red", on=True)
    assert materials(page.app, oid)[mat]["dye"] == "#ff0000"
    for bad in ({"do": "group", "name": "Tint"}, {"do": "group", "name": " "}, {"do": "add", "group": "gone"}, {"do": "again", "group": "Tint", "option": "gone"}, {"do": "x", "group": "Tint", "option": "Red"}):
        assert page.ask("/api/options", {"id": oid, **bad})[0] == 400
    again = project.Project(page.app.folder)  # all of it is kept
    assert again.outfit(oid)["groups"] == o["groups"]
    opt(do="remove_group", group="Tint")
    assert o["groups"] == [] and materials(page.app, oid) == {}


def test_an_option_that_leaves_a_piece_out(two):
    page, oid, b, mat, opt, dye = two  # noqa: F811
    s = next(s for s in page.app.project.swaps if s["outfit"] == oid)
    page.ok("/api/swap", {"id": s["id"], "on": False})
    opt(do="group", name="Extras", type="many")
    opt(do="add", group="Extras", name="No top")
    shows = lambda: s["id"] in {x["id"] for x in page.app.project.showing()}  # noqa: E731
    assert not shows() and next(x for x in page.app.project.swaps if x["id"] == s["id"])["on"]
    page.ok("/api/mod", {"id": oid, "settings": {"options": {"Extras": []}}})
    assert shows()


def test_an_option_brings_one_of_the_outfits_own_colours(tmp_path):
    p = project.Project(str(tmp_path / "p"))
    (tmp_path / "a.fbx").write_bytes(b"x")
    o = p.add_outfit(str(tmp_path / "a.fbx"))
    p.edit_options(o["id"], {"do": "group", "name": "Style"})
    for n, v in (("Day", "white"), ("Night", "black")):
        p.set_mod(o["id"], {"settings": {"variant": v, "colours": {"Top": v}}})
        p.edit_options(o["id"], {"do": "add", "group": "Style", "name": n})
    p.set_mod(o["id"], {"settings": {"options": {"Style": ["Day"]}}})
    assert (p.mod(o["id"])["variant"], p.mod(o["id"])["colours"]) == ("white", {"Top": "white"})
    p.set_mod(o["id"], {"settings": {"variant": "grey"}})  # still free to change
    assert p.mod(o["id"])["variant"] == "grey" and p.mod(o["id"])["options"] == {"Style": ["Day"]}


# --- packs --------------------------------------------------------------------------------------------------------------

def test_a_whole_look_in_one_file(two, tmp_path):
    page, oid, b, mat, opt, dye = two  # noqa: F811
    red, cover = pic(page, tmp_path, (200, 10, 10)), pic(page, tmp_path, (10, 10, 200))
    opt(do="shot", group="Colour", option="Red", shot=red)
    swap = {s["outfit"]: s["id"] for s in page.app.project.swaps}
    data, got = made(page, [{"id": oid, "files": True}, {"id": b}], cover=cover, shots={swap[b]: red, "x": "../../etc"})
    assert got["name"] == "Night market.junkpack" and got["left_out"] == []  # the second one is of the same outfit, whose files are in it
    z = zipfile.ZipFile(io.BytesIO(data))
    assert sum(n.endswith("Outfit.fbx") for n in z.namelist()) == 1 and {n for n in z.namelist() if n.startswith("shots/")} == {f"shots/{x[:16]}.webp" for x in (red, cover)}
    assert str(page.app.folder) not in z.read("pack.json").decode()  # no folder of the player's
    assert page.ok("/api/state")["pack"]["name"] == "Night market"  # filled in the next time

    other = Page(tmp_path / "other")
    try:
        p = drop(other, {"a.junkpack": data}, "aaaaaaaaaaaa")["packs"][0]
        assert other.app.project.outfits == []  # only looked at
        assert (p["name"], p["author"], p["note"], p["version"]) == ("Night market", "me", "Hello", "2") and [m["from"] for m in p["mods"]] == ["pack", "pack"]
        g = p["mods"][0]["groups"][0]
        assert g["start"] == ["Original"] and [x["swatch"].get("dye") for x in g["options"]] == ["#ff0000", "#0000ff", None] and p["mods"][1]["swaps"][0]["shot"]
        shown = Image.open(io.BytesIO(other.ok("/api/pack/picture?" + urlencode({"t": p["t"], "n": p["cover"]})))).convert("RGB")
        assert max(shown.size) == 1200 and np.asarray(shown)[0, 0, 2] > 150
        assert other.ask("/api/pack/picture?" + urlencode({"t": p["t"], "n": "../pack.json"}))[0] == 400
        r = other.ok("/api/pack/add", {"t": p["t"], "into": "new", "mods": [{"options": {"Colour": ["Red"], "Gone": ["x"]}}, {"off": [0]}]})
        a, c = r["outfits"]
        pr = other.app.project
        assert pr.collection["name"] == "Night market" and len(pr.collections) == 2 and r["skipped"] == []
        assert materials(other.app, a["id"])[mat]["dye"] == "#ff0000" and pr.mod(c["id"])["priority"] == 7 and [s["outfit"] for s in pr.swaps] == [a["id"]]  # the second one's piece was left out
        assert a["path"] == c["path"] and os.path.isfile(a["path"]) and os.path.isfile(os.path.join(other.app.pictures, pr.outfit(a["id"])["groups"][0]["options"][0]["shot"]))
        assert other.app.waiting == {} and not os.path.exists(os.path.join(other.app.folder, "imports", "aaaaaaaaaaaa"))  # the dropped copy is gone
        assert other.ask("/api/pack/add", {"t": p["t"]})[0] == 400
        assert any(x["slot"] for x in other.ok("/api/outfit?id=" + a["id"])["pieces"])
        # one mod of it, into the collection in use
        p = drop(other, {"a.junkpack": data}, "bbbbbbbbbbbb")["packs"][0]
        assert p["mods"][1]["from"] == "here" and p["mods"][1]["again"]
        r = other.ok("/api/pack/add", {"t": p["t"], "mods": [None, {}]})
        assert [o["name"] for o in r["outfits"]] == ["Second (2)"] and len(pr.collections) == 2 and len(pr.swaps) == 2 and pr.mod(r["outfits"][0]["id"])["priority"] == 0
    finally:
        other.srv.shutdown()


def test_an_outfit_that_doesnt_come_with_it(two, tmp_path):
    page, oid, b, mat, opt, dye = two  # noqa: F811
    data, got = made(page, [{"id": oid}, {"id": b}])
    assert got["left_out"] == ["Outfit.fbx"] and not [n for n in zipfile.ZipFile(io.BytesIO(data)).namelist() if n.startswith("outfit/")]
    mine = page.app.project.outfit(oid)["path"]
    other = Page(tmp_path / "other")
    try:
        # some sites only take a .zip
        t = (p := drop(other, {"a.zip": _zip({"read me.txt": "x", "in/a.junkpack": data})}, "aaaaaaaaaaaa")["packs"][0])["t"]
        assert [m["from"] for m in p["mods"]] == ["", ""] and p["mods"][0]["file"] == "Outfit.fbx"
        code, d = other.ask("/api/pack/add", {"t": t, "mods": [{}, {}]})
        assert code == 400 and "Outfit.fbx" in d["error"] and other.app.project.outfits == []
        (tmp_path / "other.obj").write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        code, d = other.ask("/api/pack/own", {"t": t, "i": 0, "path": str(tmp_path / "other.obj")})
        assert code == 400 and "isn't the outfit" in d["error"]
        p = other.ok("/api/pack/own", {"t": t, "i": 0, "path": mine})
        assert [m["from"] for m in p["mods"]] == ["own", "own"]  # both are of that outfit
        r = other.ok("/api/pack/add", {"t": t, "mods": [{}, None]})
        assert r["outfits"][0]["path"] == mine and len(other.app.project.swaps) == 1
    finally:
        other.srv.shutdown()


def test_closing_a_pack_leaves_nothing(two, tmp_path):
    page, oid, b, mat, opt, dye = two  # noqa: F811
    data, _ = made(page, [{"id": oid, "files": True}])
    n = len(page.app.project.outfits)
    p = drop(page, {"a.junkpack": data}, "cccccccccccc")["packs"][0]
    page.ok("/api/pack/close", {"t": p["t"]})
    assert len(page.app.project.outfits) == n and not os.path.exists(os.path.join(page.app.folder, "imports", "cccccccccccc"))
    page.ok("/api/pack/close", {"t": "nope"})


def test_packs_from_0_22_still_open(page, tmp_path):  # noqa: F811
    p = page.ok("/api/import", {"path": OLD})["packs"][0]
    assert (p["name"], p["author"], p["version"], len(p["mods"]), p["mods"][0]["from"]) == ("Made in 0.22", "me", "1.2", 1, "pack")
    o = page.ok("/api/pack/add", {"t": p["t"], "mods": [{}]})["outfits"][0]
    s = page.app.project.swaps[0]
    assert (o["name"], o["note"], s["adjust"], s["gta"]) == ("Made in 0.22", "An old pack", {"up": 0.05}, "A") and next(iter(materials(page.app, o["id"]).values()))["dye"] == "#ff0000"
    assert os.path.isfile(OLD)  # a file of the player's isn't touched


def test_what_isnt_a_pack(page, two, tmp_path):  # noqa: F811
    _, oid, *_ = two
    data, _ = made(page, [{"id": oid, "files": True}])
    z = zipfile.ZipFile(io.BytesIO(data))
    info = json.loads(z.read("pack.json"))
    for bad in (b"no zip", _zip({"pack.json": "[]"}), _zip({"pack.json": json.dumps({**info, "format_version": 9})}), _zip({"pack.json": json.dumps({**info, "mods": [1]})}),
                _zip({"mod.json": json.dumps({"format": "v2gmod", "version": 9, "outfit": {}})}), _zip({"x": "y"})):
        (tmp_path / "bad.junkpack").write_bytes(bad)
        assert page.ask("/api/import", {"path": str(tmp_path / "bad.junkpack")})[0] == 400
    # names that would leave the folder, and settings of any kind
    m = info["mods"][0]
    m["outfit"].update(sha256="0" * 64, included="outfit/0/../../../../evil.fbx")
    m.update(groups={"a": 1}, hidden=5, settings=[], swaps=[1, {"mesh": 5}, *m["swaps"]])
    other = Page(tmp_path / "other")
    try:
        (tmp_path / "evil.junkpack").write_bytes(_zip({"pack.json": json.dumps(info), "outfit/0/../../../../evil.fbx": b"x"}))
        p = other.ok("/api/import", {"path": str(tmp_path / "evil.junkpack")})["packs"][0]
        r = other.ok("/api/pack/add", {"t": p["t"]})
        assert "2 of its swaps" in r["skipped"][0]
        assert not [f for r, _, fs in os.walk(tmp_path) for f in fs if f == "evil.fbx" and "imports" not in r]
    finally:
        other.srv.shutdown()
    assert page.ask("/api/pack/make", {"mods": []})[0] == 400


def test_a_game_garments_model_is_named_as_such():
    assert [packs.needs(o) for o in ({}, {"vt": "a"}, {"vt": "a", "from_game": True})] == ["terms", "", "game"]
