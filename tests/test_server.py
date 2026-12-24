"""The window's service: who may ask, what is kept, and the way from a dropped file to an installed swap."""
import http.client
import shutil
import subprocess
import io
import json
import os
import sys
import time
import zipfile
from urllib.parse import urlencode

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import fake_game  # noqa: E402

from junkyard import outfits, project, server  # noqa: E402

HERE = os.path.dirname(__file__)
VRC = os.path.join(HERE, "data", "bones", "vrc")


class Page:
    def __init__(self, folder):
        self.app = server.App(str(folder))
        self.srv = server.serve(self.app)
        self.port = self.srv.server_address[1]
        self.cookie = f"v2g{self.port}={self.app.token}"

    def ask(self, path, body=None, raw=False, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        h = {"Cookie": self.cookie, **({"X-JUNKYARD": "1"} if body is not None else {})}
        h.update({k.replace("_", "-"): v for k, v in headers.items()})
        h = {k: v for k, v in h.items() if v is not None}
        c.request("GET" if body is None else "POST", path, body if raw else None if body is None else json.dumps(body), h)
        r = c.getresponse()
        data = r.read()
        try:
            return r.status, json.loads(data)
        except ValueError:
            return r.status, data

    def ok(self, *a, **k):
        code, data = self.ask(*a, **k)
        assert code == 200, data
        return data

    def wait(self):
        for _ in range(600):
            j = self.ok("/api/job")
            if j["done"]:
                return j
            time.sleep(0.05)
        raise AssertionError("still running")


@pytest.fixture
def page(tmp_path):
    p = Page(tmp_path / "data")
    yield p
    p.srv.shutdown()


def drop(page, files, batch="0123456789ab"):
    for name, data in files.items():
        page.ok("/api/upload?" + urlencode({"batch": batch, "name": name}), data, raw=True)
    return page.ok("/api/import", {"batch": batch})


def outfit_files():
    out = {}
    for r, _, fs in os.walk(VRC):
        for f in fs:
            with open(os.path.join(r, f), "rb") as h:
                out[os.path.relpath(os.path.join(r, f), VRC).replace(os.sep, "/")] = h.read()
    return out


def test_only_its_own_page_may_ask(page):
    assert page.ask("/api/state", Cookie=None)[0] == 403
    assert page.ask("/api/state", Cookie=f"v2g{page.port}=nope")[0] == 403
    assert page.ask("/api/state", Host=f"evil.example:{page.port}")[0] == 403  # a name pointed at this computer
    assert page.ask("/api/quit", {}, X_JUNKYARD=None)[0] == 403  # another site's form
    assert page.ask("/open?t=nope", Cookie=None)[0] == 403
    assert page.ask(f"/open?t={page.app.token}", Cookie=None)[0] == 303
    assert page.ask("/api/state")[0] == 200
    for p in ("/../server.py", "/%2e%2e/server.py", "/..%2fserver.py", "/vendor/../../server.py", "//etc/passwd"):
        assert page.ask(p)[0] == 404, p
    assert page.ask("/api/open", {"link": "https://evil.example"})[0] == 400
    assert b"<title>JUNKYARD" in page.ok("/")


def test_the_credit_line_is_on_the_page(page):
    line = "Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)"
    html = page.ok("/").decode()
    assert line in html and "not the official one" in html and line in page.ok("/app.js").decode()
    w = page.ok("/wardrobe.json")
    assert w["from"] == line and sum(len(g["c"]) for g in w["garments"]) > 5600
    codes = [c[0] for g in w["garments"] for c in g["c"]]
    assert len(codes) == len(set(codes)) and all(0 <= g["s"] < len(w["slots"]) for g in w["garments"])


def test_from_a_dropped_outfit_to_the_game_and_back(page, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    got = drop(page, outfit_files())
    oid = got["outfits"][0]["id"]
    o = page.ok(f"/api/outfit?id={oid}")
    piece = next(p for p in o["pieces"] if p["slot"])
    q = urlencode({"outfit": oid, "mesh": piece["mesh"], "who": "lucia", "fit": piece["slot"], "adjust": json.dumps({"up": 0.02})})
    assert page.ok("/api/fit.glb?" + q)[:4] == b"glTF" and page.ok("/api/body.glb?who=jason")[:4] == b"glTF"
    base = {"outfit": oid, "mesh": piece["mesh"], "who": "lucia", "fit": piece["slot"], "piece": piece["name"], "slot": "Sweater or hoodie"}
    s = page.ok("/api/swap", {**base, "garment": "L:hoodiezip_fr1_008:x", "gta": "A hoodie", "gta_model": "hoodiezip_fr1_008", "items": ["98a3197b"], "adjust": {"up": 0.02, "size": 1.0}})["swap"]
    assert s["adjust"] == {"up": 0.02}
    # a garment holds one piece: a second one on the same model takes the first one's place
    s2 = page.ok("/api/swap", {**base, "garment": "L:hoodiezip_fr1_008:y", "gta": "Same model", "gta_model": "hoodiezip_fr1_008", "items": ["98A3197B"]})
    assert [x["id"] for x in s2["state"]["swaps"]] == [s2["swap"]["id"]] and s2["swap"]["items"] == ["98a3197b"]
    assert page.ask("/api/swap", {**base, "garment": "g", "items": ["zz"]})[0] == 400

    page.ok("/api/job", {"do": "install"})
    assert "Connect your game" in page.wait()["error"]
    folder = fake_game.make(str(tmp_path / "game"))
    code, bad = page.ask("/api/settings", {"game": str(tmp_path)[:1] + "nowhere"})
    assert code == 400 and "packs.rpf" in bad["error"]
    st = page.ok("/api/settings", {"game": folder, "vicerpf": os.path.join(HERE, "fake_vicerpf.py")})
    assert st["vicerpf"] and not st["ready"] and st["mods"] is None
    page.ok("/api/job", {"do": "loader"})
    assert "which launcher" in page.wait()["error"]  # nothing is guessed
    page.ok("/api/settings", {"layer": "victory"})
    for job in ("names", "loader"):
        page.ok("/api/job", {"do": job})
        assert not page.wait()["error"]
    page.ok("/api/job", {"do": "install"})
    j = page.wait()
    assert not j["error"] and j["result"]["swaps"][0]["garments"] == 2, j
    state = page.ok("/api/state")
    assert state["installed"]["current"] and page.ok("/api/status")["installed"]
    page.ok("/api/swap", {"id": s2["swap"]["id"], "adjust": {"size": 1.1}})
    assert not page.ok("/api/state")["installed"]["current"]
    # what was chosen is still there after a restart
    again = project.Project(page.app.folder)
    assert again.swaps[0]["adjust"] == {"size": 1.1} and again.settings["game"] == folder and again.mod(oid)["model"] == o["model"]
    page.ok("/api/job", {"do": "uninstall"})
    assert not page.wait()["error"] and page.ok("/api/state")["installed"] is None
    # removing the outfit removes the copy that was made, never a file of the player's
    kept = page.app.project.outfit(oid)["path"]
    page.ok("/api/outfit/remove", {"id": oid})
    assert not os.path.exists(kept) and page.ok("/api/state")["swaps"] == []


def test_the_players_own_file_stays(page, tmp_path):
    mine = tmp_path / "mine"
    mine.mkdir()
    for n, d in outfit_files().items():
        (mine / os.path.basename(n)).write_bytes(d)
    got = page.ok("/api/import", {"path": str(mine / "Outfit.fbx")})
    page.ok("/api/outfit/remove", {"id": got["outfits"][0]["id"]})
    assert (mine / "Outfit.fbx").exists()


def test_a_booth_zip(page):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, d in outfit_files().items():
            z.writestr("../../衣装/" + n, d)
        z.writestr("readme.txt", "hello")
    got = drop(page, {"outfit.zip": buf.getvalue()}, "aaaaaaaaaaaa")
    at = os.path.realpath(got["outfits"][0]["path"])
    assert at.startswith(os.path.realpath(os.path.join(page.app.folder, "imports")) + os.sep)
    assert "衣装" in at


def test_names_that_would_leave_the_folder(page):
    page.ok("/api/upload?" + urlencode({"batch": "bbbbbbbbbbbb", "name": "../../../../x/evil.fbx"}), b"x", raw=True)
    assert os.path.exists(os.path.join(page.app.folder, "imports", "bbbbbbbbbbbb", "x", "evil.fbx"))
    assert page.ask("/api/upload?" + urlencode({"batch": "../../..", "name": "a.fbx"}), b"x", raw=True)[0] == 400


def test_what_is_no_outfit(page, tmp_path):
    code, d = page.ask("/api/import", {"path": str(tmp_path / "none.fbx")})
    assert code == 400 and "nothing at" in d["error"]
    (tmp_path / "a.txt").write_text("x")
    code, d = page.ask("/api/import", {"path": str(tmp_path / "a.txt")})
    assert code == 400 and ".txt" in d["error"]
    (tmp_path / "broken.fbx").write_bytes(b"not an fbx at all")
    code, d = page.ask("/api/import", {"path": str(tmp_path / "broken.fbx")})
    assert code == 400 and "broken.fbx" in d["error"], d


def test_piece_names_for_people():
    assert outfits.tidy("1-a.Bikini.Tops") == "Bikini Tops" and outfits.tidy("Cute_Skirt") == "Cute Skirt" and outfits.tidy("帽子") == "帽子"


def ready_page(page):
    got = drop(page, outfit_files())
    oid = got["outfits"][0]["id"]
    piece = next(p for p in page.ok(f"/api/outfit?id={oid}")["pieces"] if p["slot"])
    return oid, piece, lambda o=oid, **k: page.ok("/api/swap", {"outfit": o, "mesh": piece["mesh"], "who": "lucia", "fit": piece["slot"], "piece": "Top", "slot": "Top",
                                                                "garment": "L:a", "gta": "A", "gta_model": "m1", "items": ["98a3197b"], **k})["swap"]


def test_priorities_and_conflicts(page):
    oid, piece, put = ready_page(page)
    a = put()
    two = page.ok("/api/mod/copy", {"id": oid})["id"]
    b = put(two)
    eff = lambda: {e["id"]: (e["shows"], e["by"], e["over"], e["off"]) for e in page.ok("/api/state")["effective"]}  # noqa: E731
    assert eff() == {a["id"]: (False, b["id"], [], False), b["id"]: (True, None, [a["id"]], False)}  # the same priority: the last one placed
    page.ok("/api/mod", {"id": oid, "settings": {"priority": 5}})
    assert eff()[a["id"]] == (True, None, [b["id"]], False) and eff()[b["id"]][1] == a["id"]
    page.ok("/api/mod", {"id": oid, "settings": {"on": False}})
    assert eff() == {a["id"]: (False, None, [], True), b["id"]: (True, None, [], False)}
    page.ok("/api/mod", {"id": oid, "settings": {"on": True}})
    page.ok("/api/swap", {"id": a["id"], "on": False})
    assert eff()[b["id"]][0] and page.app.project.showing()[0]["id"] == b["id"]
    # the same garment on the other lead is no conflict, and a second piece of one mod takes the first one's place
    put(two, who="jason")
    c = put(two, mesh="other")
    assert [x["id"] for x in page.app.project.swaps if x["outfit"] == two and x["who"] == "lucia"] == [c["id"]]


def test_collections(page):
    oid, piece, put = ready_page(page)
    put()
    page.ok("/api/mod", {"id": oid, "settings": {"materials": {"M": {"dye": "#FF0000", "amount": 9, "bad": 1}, "N": {"picture": "../../x.png"}}, "shapes": {"Big": 7, "x": "no"}}})
    m = page.app.project.mod(oid)
    assert m["materials"] == {"M": {"dye": "#ff0000", "amount": 1}} and m["shapes"] == {"Big": 1.5}
    st = page.ok("/api/collection", {"do": "copy", "name": "Beach"})
    first, second = st["collections"][0]["id"], st["collection"]
    assert [c["name"] for c in st["collections"]] == ["My look", "Beach"] and len(st["swaps"]) == 1
    page.ok("/api/mod", {"id": oid, "settings": {"materials": {"M": None}, "priority": 3}})
    page.ok("/api/swap/remove", {"id": st["swaps"][0]["id"]})
    st = page.ok("/api/collection", {"do": "use", "id": first})
    assert len(st["swaps"]) == 1 and st["outfits"][0]["set"]["materials"] and st["outfits"][0]["set"]["priority"] == 0  # the first one is as it was
    st = page.ok("/api/collection", {"do": "new"})
    assert st["swaps"] == [] and st["outfits"][0]["set"]["model"] == m["model"]
    page.ok("/api/collection", {"do": "rename", "name": "beach"})
    assert page.ok("/api/state")["collections"][-1]["name"] == "beach 2"
    again = project.Project(page.app.folder)
    assert [c["name"] for c in again.collections] == ["My look", "Beach", "beach 2"] and again.current == st["collection"]
    for c in (st["collection"], second):
        page.ok("/api/collection", {"do": "delete", "id": c})
    assert page.ask("/api/collection", {"do": "delete"})[0] == 400


def test_a_project_of_the_last_version_opens(tmp_path):
    (tmp_path / "project.json").write_text(json.dumps({"outfits": [{"id": "o1", "path": "x.unitypackage", "name": "Sol", "model": "M", "variant": "014"}],
                                                       "swaps": [{"id": "s1", "outfit": "o1", "mesh": "Top", "who": "lucia", "variant": "014", "items": ["98a3197b"], "garment": "g", "on": True, "adjust": {"up": 0.1}, "fit": "Top"}],
                                                       "installed": {"when": 1, "signature": "x", "swaps": ["a"]}}))
    p = project.Project(str(tmp_path))
    assert p.collection["name"] == "My look" and p.mod("o1")["variant"] == "014" and p.mod("o1")["model"] == "M" and p.swaps[0]["adjust"] == {"up": 0.1}
    assert "variant" not in p.outfit("o1") and p.showing()[0]["id"] == "s1" and p.installed["when"] == 1


def test_editing_a_material(page, tmp_path):
    oid, piece, put = ready_page(page)
    mat = piece["materials"][0]["name"]
    q = {"outfit": oid, "mesh": piece["mesh"], "material": mat}
    img = lambda **k: np.asarray(Image.open(io.BytesIO(page.ok("/api/material.png?" + urlencode({**q, **k})))))  # noqa: E731
    was = img()
    page.ok("/api/mod", {"id": oid, "settings": {"materials": {mat: {"dye": "#0000ff", "amount": 1}}}})
    now = img(edited=1)
    assert now[..., 2].astype(int).mean() > now[..., 0].astype(int).mean() + 20 and (img() == was).all()
    Image.new("RGB", (64, 64), (10, 200, 10)).save(tmp_path / "mine.jpg")
    name = page.ok("/api/picture", {"path": str(tmp_path / "mine.jpg")})["picture"]
    page.ok("/api/mod", {"id": oid, "settings": {"materials": {mat: {"picture": name}}}})
    assert abs(img(edited=1)[0, 0, 1].astype(int) - 200) < 6
    assert page.ask("/api/picture", {"path": __file__})[0] == 400
    f = urlencode({"outfit": oid, "mesh": piece["mesh"], "who": "lucia", "fit": piece["slot"]})
    assert page.ok("/api/fit.glb?" + f)[:4] == b"glTF"
    page.ok("/api/mod", {"id": oid, "settings": {"materials": {m["name"]: {"hide": True} for m in piece["materials"]}}})
    code, d = page.ask("/api/fit.glb?" + f)
    assert code == 400 and "hidden" in d["error"]


def test_a_mod_pack_and_back(page, tmp_path):
    oid, piece, put = ready_page(page)
    Image.new("RGB", (32, 32), (1, 2, 3)).save(tmp_path / "p.png")
    pic = page.ok("/api/picture", {"path": str(tmp_path / "p.png")})["picture"]
    mat = piece["materials"][0]["name"]
    page.ok("/api/mod", {"id": oid, "name": "My / Top?", "note": "hello", "author": "me", "settings": {"priority": 4, "materials": {mat: {"picture": pic, "light": 0.5}}}})
    put(adjust={"up": 0.05})
    small, full = page.ok(f"/api/pack?id={oid}"), page.ok(f"/api/pack?id={oid}&files=1")
    names = lambda d: zipfile.ZipFile(io.BytesIO(d)).namelist()  # noqa: E731
    assert names(small) == ["mod.json", "pictures/" + pic] and any(n.endswith("Outfit.fbx") for n in names(full))
    assert str(page.app.folder) not in zipfile.ZipFile(io.BytesIO(small)).read("mod.json").decode()  # no folder of the player's
    st = drop(page, {"a.v2gmod": small}, "cccccccccccc")  # the same outfit is here: found by its fingerprint
    new = st["outfits"][0]
    assert new["id"] != oid and new["name"] == "My / Top? (2)" and new["author"] == "me" and st["pack"]
    mine = [s for s in page.app.project.swaps if s["outfit"] == new["id"]]
    assert mine[0]["adjust"] == {"up": 0.05} and page.app.project.mod(new["id"])["priority"] == 0 and page.app.project.mod(new["id"])["materials"] == {mat: {"picture": pic, "light": 0.5}}
    other = Page(tmp_path / "other")
    try:
        code, d = other.ask("/api/upload?" + urlencode({"batch": "dddddddddddd", "name": "a.v2gmod"}), small, raw=True)
        code, d = other.ask("/api/import", {"batch": "dddddddddddd"})
        assert code == 400 and "Outfit.fbx" in d["error"] and other.app.project.outfits == []
        got = drop(other, {"b.v2gmod": full}, "eeeeeeeeeeee")["outfits"][0]
        assert any(p["mesh"] == piece["mesh"] for p in other.ok(f"/api/outfit?id={got['id']}")["pieces"]) and os.path.exists(os.path.join(other.app.pictures, pic))
        for bad in (b"no zip", _zip({"mod.json": "[]"}), _zip({"mod.json": json.dumps({"format": "v2gmod", "version": 9, "outfit": {}})})):
            code, d = other.ask("/api/upload?" + urlencode({"batch": "ffffffffffff", "name": "c.v2gmod"}), bad, raw=True)
            assert other.ask("/api/import", {"batch": "ffffffffffff"})[0] == 400
        with zipfile.ZipFile(io.BytesIO(full)) as z:  # names that would leave the folder
            evil = _zip({"mod.json": z.read("mod.json").decode().replace(json.loads(z.read("mod.json"))["outfit"]["sha256"], "0" * 64).replace('"outfit/Outfit.fbx"', '"outfit/../../../../evil.fbx"'), "outfit/../../../../evil.fbx": b"x"})
        other.ask("/api/upload?" + urlencode({"batch": "abababababab", "name": "e.v2gmod"}), evil, raw=True)
        other.ask("/api/import", {"batch": "abababababab"})
        assert not [f for r, _, fs in os.walk(tmp_path) for f in fs if f == "evil.fbx" and "imports" not in r]
    finally:
        other.srv.shutdown()


def _zip(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return b.getvalue()


def test_the_help_report_names_no_private_folder(page):
    oid, piece, put = ready_page(page)
    put()
    t = page.ok("/api/report")["text"]
    assert "1 swaps, 1 showing" in t and "Top (lucia" in t and os.path.expanduser("~") + os.sep not in t


class Asked:
    """What `wait_for_the_page` looks at."""
    def __init__(self):
        import threading
        self.asked, self.bye, self.quit, self.job = 0, False, threading.Event(), None


def test_the_app_stays_as_long_as_its_page(monkeypatch):
    import threading
    from junkyard import app as start
    a = Asked()
    got = []
    t = threading.Thread(target=lambda: got.append(start.wait_for_the_page(a, tick=0.002)))
    t.start()
    for _ in range(60):  # an open page, whatever its browser's process does: far longer than the silence that ends it
        a.asked += 1
        time.sleep(0.02)
    assert t.is_alive()
    a.bye = True  # a reload: goodbye, and there again
    a.asked += 1
    a.bye = False
    time.sleep(0.05)
    assert t.is_alive()
    a.job = server.Job("install")  # nothing ends an install
    a.bye = True
    time.sleep(1)
    assert t.is_alive()
    a.job.done = True
    t.join(3)
    assert got == ["its window was closed"]
    b = Asked()
    b.asked = 3
    assert "a while" in start.wait_for_the_page(b, tick=0.0005)


def test_a_late_ping_doesnt_undo_the_goodbye(page):
    page.ok("/api/ping?page=one")
    page.ok("/api/bye", {"page": "one"})
    page.ok("/api/ping?page=one")  # sent before the goodbye, handled after it
    assert page.app.bye == "one"
    page.ok("/api/ping?page=two")  # the page was loaded again, or there is a second window
    assert page.app.bye is False


def test_a_spoiled_project_file_is_set_aside(tmp_path):
    (tmp_path / "project.json").write_text("{ not json")
    p = project.Project(str(tmp_path))
    assert p.swaps == [] and (tmp_path / "project.json.unreadable").exists()


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to read the page's scripts")
def test_the_pages_scripts_can_be_read():
    for name in ("app.js", "viewer.js", "shapes.js"):  # a name used twice stops the whole page
        with open(os.path.join(server.WEB, name), encoding="utf-8") as f:
            r = subprocess.run(["node", "--input-type=module", "--check"], stdin=f, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
