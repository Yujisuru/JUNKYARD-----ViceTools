"""Pictures of the game's own clothes: taken in batches through vicerpf, kept, coloured, and shown to the page."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_game  # noqa: E402
import kits_fixture as kf  # noqa: E402
from test_server import page  # noqa: E402,F401  (a running app)

from junkyard import game, garments, gltf  # noqa: E402

HOOD, SHIRT = {"g": "hood", "items": ["98a3197b"], "m": "hoodiezip_fr1_008"}, {"g": "shirt", "items": [], "m": "tshirtcrewneck_fr1_001"}


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    folder = fake_game.make(str(tmp_path / "game"))
    g = game.Game(folder, os.path.join(HERE, "fake_vicerpf.py"), str(tmp_path / "cache"))
    g.build_names()
    return garments.Shelf(g, str(tmp_path / "cache" / "garments"))


def asked(shelf):
    at = os.path.join(shelf.game.folder, "asked.txt")
    return open(at, encoding="utf-8").read().splitlines() if os.path.exists(at) else []


def colour_of(shelf, key, c, tmp_path):
    from PIL import Image
    import io
    p = tmp_path / "x.glb"
    p.write_bytes(shelf.glb(key, c))
    pic = gltf.material_images(str(p))
    return np.asarray(Image.open(io.BytesIO(pic[0])).convert("RGB")).astype(float) if pic else None


def test_batches_are_taken_once(shelf, tmp_path):
    r = shelf.take([HOOD, SHIRT, {"g": "gone", "items": ["12345678"], "m": "nothing_fr1_001"}])
    assert set(r["made"]) == {"hood", "shirt"} and "no model" in r["failed"]["gone"]
    assert len(asked(shelf)) == 1 and kf.HOODIE + ".zdd" in asked(shelf)[0] and kf.SHIRT + ".zdd" in asked(shelf)[0]  # one run of vicerpf for both
    again = garments.Shelf(shelf.game, shelf.folder).take([HOOD, SHIRT])
    assert again["made"] == r["made"] and len(asked(shelf)) == 1  # kept from then on


def test_colours(shelf, tmp_path):
    k = shelf.take([HOOD, SHIRT])["made"]
    red = colour_of(shelf, k["hood"], "#b82727", tmp_path)
    assert np.ptp(red[:, :, 0]) > 25 and abs(red[4, 4, 0] - 190) < 12  # its own picture already shows that colour
    green = colour_of(shelf, k["hood"], "#2a9a4a", tmp_path)
    assert green[4, 4, 1] > green[4, 4, 0] + 60 and np.ptp(green[:, :, 1]) > 15  # dyed, its weave stays
    left = colour_of(shelf, k["shirt"], "#2a9a4a", tmp_path)
    assert np.abs(left[10, 8] - left[10, 56]).max() > 25  # a print doesn't become one flat colour
    assert colour_of(shelf, k["hood"], None, tmp_path) is not None


def test_what_isnt_joined_is_asked_for_alone(shelf, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_WATCH", "hoodiezip")
    r = shelf.take([HOOD, SHIRT])
    assert set(r["made"]) == {"hood", "shirt"} and len(asked(shelf)) == 2
    assert colour_of(shelf, r["made"]["hood"], "#2a9a4a", tmp_path) is None and shelf.glb(r["made"]["hood"], "#2a9a4a")[:4] == b"glTF"  # no picture: plain colour


def test_vicerpf_that_fails(shelf, monkeypatch):
    shelf.game.index()
    shelf.models(["98a3197b"])
    monkeypatch.setenv("FAKE_FAIL", "convert")
    r = shelf.take([HOOD])
    assert not r["made"] and "couldn't read" in r["failed"]["hood"]
    monkeypatch.delenv("FAKE_FAIL")
    assert shelf.take([HOOD])["made"]


def test_through_the_app(page, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    code, r = page.ask("/api/garments", {"want": [HOOD]})
    assert code == 400 and "Connect your game" in r["error"]
    folder = fake_game.make(str(tmp_path / "game"))
    page.ok("/api/settings", {"game": folder, "vicerpf": os.path.join(HERE, "fake_vicerpf.py")})
    page.ok("/api/job", {"do": "names"})
    page.wait()
    r = page.ok("/api/garments", {"want": [HOOD, {"g": "x", "items": ["zz", 5], "m": "../../secret"}]})
    assert set(r["made"]) == {"hood"} and set(r["failed"]) == {"x"}
    assert page.ok(f"/api/garment.glb?key={r['made']['hood']}&c=%232a9a4a")[:4] == b"glTF"
    assert page.ask("/api/garment.glb?key=../../x&c=")[0] == 400
    # the player's own pictures
    at = page.app.own_pictures
    os.makedirs(at)
    from PIL import Image
    Image.new("RGB", (8, 8), (1, 2, 3)).save(os.path.join(at, "98A3197B.png"))
    open(os.path.join(at, "notes.txt"), "w").close()
    assert page.ok("/api/state")["own"] == ["98a3197b"]
    os.makedirs(os.path.join(at, "from a friend"))
    Image.new("RGB", (8, 8), (9, 2, 3)).save(os.path.join(at, "from a friend", "Hoodie_0x11E2B7F9 (front).png"))
    st = page.ok("/api/state")  # by the hash in its name, and from a folder in the folder
    assert "11e2b7f9" in st["own"] and st["own_files"] == 2 and page.ok("/api/own.png?n=11e2b7f9")[:4] == b"\x89PNG"
    assert page.ok("/api/own.png?n=98a3197b")[:4] == b"\x89PNG" and page.ask("/api/own.png?n=../settings")[0] == 404
