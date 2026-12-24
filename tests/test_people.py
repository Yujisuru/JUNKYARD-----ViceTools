"""The game's characters: what they wear, their models from the player's game, and swaps that show on them."""
import io
import json
import os
import sys

import numpy as np
import pytest
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_game  # noqa: E402
import kits_fixture as kf  # noqa: E402
from test_garments import asked, shelf  # noqa: E402,F401
from test_server import VRC, page  # noqa: E402,F401

from junkyard import gltf, kits, people  # noqa: E402

VICKI = {"i": "lucia/vicki", "w": "L", "m": "cs_vicki", "n": "Vicki", "s": "ce4dee0e 49ac91c5 d7ecebfc 4d156356", "c": "c679fde8 0505c0fb 614a8cef"}


def near(c, to=(0x78, 0x4e, 0x3a)):
    return all(abs(int(c[i:i + 2], 16) - v) < 4 for i, v in zip((1, 3, 5), to))


def test_the_list_is_whole():
    got = people.everyone()
    vicki = got["lucia/vicki"]
    assert vicki["m"] == "cs_vicki" and "c679fde8" in vicki["c"] and len(got) > 1800
    assert "lucia/bella" not in got  # given to Astra XO alone
    assert 1000 in got["jason/santino"]["x"]  # a look's number
    web = os.path.join(os.path.dirname(people.DATA))
    known = set()
    for f in ("wardrobe.json", "wardrobe-others.json"):
        with open(os.path.join(web, f), encoding="utf-8") as h:
            for g in json.load(h)["garments"]:
                known |= {c if isinstance(c, str) else c[0] for c in g["c"]}
    worn = [c.partition(".")[0] for p in got.values() for c in p["c"].split()]
    assert sum(c in known for c in worn) / len(worn) > 0.99
    with open(people.DATA, encoding="utf-8") as f:
        said = " ".join(json.load(f)["from"])
    assert "Astra XO by JazzBuzz (https://github.com/jazzbuzz/astraxo-gta6-save-editor) - Discord: https://discord.gg/vmpcVMerAN" in said and "Based on Save Garage by NotHGM" in said


def test_outfits_as_the_game_writes_them():
    one, two, three = people.outfits_in(kf.vicki())
    assert [c for c, _s in one] == ["ce4dee0e", "c679fde8", "0505c0fb", "d7ecebfc"]  # the head's own list is opened
    assert ("98a3197b", "44e21c90") in two and len(three) == 2


def test_a_character_from_the_game(shelf, tmp_path):  # noqa: F811
    cast = people.Cast(shelf.game, shelf)
    r = cast.look(VICKI)
    by = {x["c"]: x for x in r["parts"]}
    assert set(by) == {"c679fde8", "0505c0fb", "ce4dee0e", "49ac91c5", "d7ecebfc"} and r["without"] == ["614a8cef"] and r["own"]
    assert len(asked(shelf)) == 1  # the whole of her in one run of vicerpf
    assert by["ce4dee0e"]["skin"] and not by["0505c0fb"]["skin"] and by["0505c0fb"]["m"] == kf.TANK
    assert r["models"]["c679fde8"] == "shortsjeans_fr1_018"
    assert near(by["d7ecebfc"]["tone"]) and "tone" not in by["ce4dee0e"]  # her hands get her head's skin
    assert r["outfits"] == [["c679fde8", "0505c0fb", "614a8cef"], ["98a3197b", "c679fde8"]]  # the game's third is the second again
    second = cast.look(VICKI, 1)
    assert {x["m"] for x in second["parts"] if not x["skin"]} == {kf.HOODIE, kf.SHORTS} and second["outfit"] == 1
    p = tmp_path / "hair.glb"
    p.write_bytes(shelf.glb(by["49ac91c5"]["key"], None))
    doc = gltf.read(str(p))
    pic = Image.open(io.BytesIO(gltf.material_images(str(p))[doc[0].material]))
    assert pic.mode == "RGBA" and pic.getchannel("A").getextrema() == (0, 255)  # hair keeps the holes in its picture


def test_hair_the_game_draws_itself(shelf, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FAKE_WATCH", "hairlong")  # vicerpf leaves a stand-in out of the whole
    r = people.Cast(shelf.game, shelf).look(VICKI)
    assert "49ac91c5" not in {x["c"] for x in r["parts"]} and r["without"] == ["614a8cef"]
    assert len(asked(shelf)) == 1  # and it isn't fetched on its own: that would be a box on her head


def test_a_character_without_a_file(shelf):  # noqa: F811
    cast = people.Cast(shelf.game, shelf)
    r = cast.look({**VICKI, "m": "cs_nobody"})
    assert not r["own"] and {x["c"] for x in r["parts"]} == {"c679fde8", "0505c0fb"} and len(r["outfits"]) == 1  # what the wardrobe data holds
    look = cast.look({"i": "look/1", "w": "L", "n": "A look", "c": "98a3197b c679fde8"})
    assert {x["m"] for x in look["parts"] if x["skin"]} == {"hand_fr1_000_nude_cull", "feet_fr1_000_nude_cull", "player_story000_00_head_fr1_lat_000_m"}


def test_a_shape_of_its_own(shelf):  # noqa: F811
    assert shelf.worn("0505c0fb", "0ca9532a") == [kf.TANK_ALT] and shelf.worn("0505c0fb") == [kf.TANK] and shelf.worn("0505c0fb", "12345678") == [kf.TANK]


@pytest.fixture
def joined(page, tmp_path, monkeypatch):  # noqa: F811
    """The app with the stand-in game connected."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    folder = fake_game.make(str(tmp_path / "game"))
    page.ok("/api/settings", {"game": folder, "vicerpf": os.path.join(HERE, "fake_vicerpf.py")})
    page.ok("/api/job", {"do": "names"})
    page.wait()
    return page


def test_a_swap_shows_on_her(joined):
    page = joined
    assert page.ask("/api/person", {"id": "nobody"})[0] == 400
    r = page.ok("/api/person", {"id": "lucia/vicki"})
    keys = {x["c"]: x["key"] for x in r["parts"]}
    assert {"c679fde8", "0505c0fb"} <= set(keys)
    code, glb = page.ask(f"/api/garment.glb?key={keys['0505c0fb']}&c=")
    assert code == 200 and glb[:4] == b"glTF"
    o = page.ok("/api/import", {"path": VRC})["outfits"][0]
    info = page.ok(f"/api/outfit?id={o['id']}")
    piece = next(p for p in info["pieces"] if not p["body"])
    s = {"outfit": o["id"], "model": info["model"], "mesh": piece["mesh"], "who": "lucia", "garment": "x:0505c0fb", "items": ["0505c0fb"], "gta": "Cropped tank", "gta_model": "tanktopcropped_fr1_004", "slot": "Top",
         "piece": piece["name"], "fit": "Top", "wearers": [["cs_vicki", "Vicki"], ["../x", "Bad"], "nonsense"]}
    got = page.ok("/api/swap", s)
    assert got["swap"]["wearers"] == [["cs_vicki", "Vicki"]]
    before = page.app.project.signature()
    page.ok("/api/job", {"do": "build"})
    j = page.wait()
    assert not j["error"], j
    folder = j["result"]["folder"]
    with open(os.path.join(folder, *f"{kits.OUTFITS}/cs_vicki.zkit.xml".split("/")), encoding="utf-8") as f:
        her = kits.Kits.of(f.read(), [kf.nm(kf.TANK)])
    tank = her.kits["ee000002"]
    block = "\n".join(her.lines[tank.first:tank.last])
    assert kits.swap_hex(kits.COLOUR) in block and her.kits["0505c0fb"].look == "00000000"
    shorts = her.kits["ee000001"]
    assert kits.swap_hex(kits.COLOUR) not in "\n".join(her.lines[shorts.first:shorts.last])  # nothing else of hers changes
    assert "<_0x9BCF5F90" in her.xml and j["result"]["swaps"][0]["wearers"] == ["Vicki"]
    page.ok("/api/swap", {"id": got["swap"]["id"], "wearers": []})
    assert page.app.project.signature() != before
    page.ok("/api/job", {"do": "build"})
    page.wait()
    assert not os.path.exists(os.path.join(folder, *f"{kits.OUTFITS}/cs_vicki.zkit.xml".split("/")))


def test_a_wearer_the_game_has_no_file_for(joined):
    page = joined
    o = page.ok("/api/import", {"path": VRC})["outfits"][0]
    info = page.ok(f"/api/outfit?id={o['id']}")
    piece = next(p for p in info["pieces"] if not p["body"])
    page.ok("/api/swap", {"outfit": o["id"], "model": info["model"], "mesh": piece["mesh"], "who": "lucia", "garment": "x:0505c0fb", "items": ["0505c0fb"], "gta": "Cropped tank", "slot": "Top", "piece": "P", "fit": "Top",
                          "wearers": [["cs_gone", "Gone"]]})
    page.ok("/api/job", {"do": "build"})
    j = page.wait()
    assert not j["error"] and any("Gone's own outfit file" in w for w in j["result"]["warnings"]), j


def test_a_head_gives_its_tone(shelf):  # noqa: F811
    k = shelf.take([{"g": "h", "names": [kf.HEAD]}])["made"]["h"]
    assert near(shelf.mean(k)) and np.load(shelf.path(k))["positions"].shape[1] == 3


def test_names_in_place_of_hashes():
    """vicerpf writes a name where it knows one: a kit, its parent, a layer, the kind of wear."""
    from junkyard.vicemod import joaat
    text = kf.sample().replace("0xEE000002", "tank_base").replace("0x0505C0FB", "tank_item").replace("0xC1C1C1C1", "a_look")
    k = kits.Kits.of(text, [kf.nm(kf.TANK)])
    item = f"{joaat('tank_item'):08x}"
    assert k.pieces([item])[0] == kf.nm(kf.TANK)
    did = k.show_picture([kf.nm(kf.TANK)])
    assert did["variants"] == 1 and did["items"] == 1 and "a_look" not in k.xml and kits.key("Base") == "0x44E21C90" and kits.key("0x1a") == "0x0000001A"
