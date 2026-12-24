"""The plugin in the game (its messages, and its page in Kerosene's menu): run against a pretend ViceHook, Kerosene and wardrobe (needs mingw, and Wine
off Windows)."""
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_launchers import READ  # noqa: E402

CC = shutil.which("x86_64-w64-mingw32-gcc")
WINE = next((w for w in ("/usr/lib/wine/wine64", shutil.which("wine64"), shutil.which("wine")) if w and os.path.exists(w)), None)
pytestmark = pytest.mark.skipif(not CC or (os.name != "nt" and not WINE), reason="needs mingw-w64 and Wine")
SWAPS = ("L|Bikini Tops|Cropped tank|0505c0fb,97b8895a\nL|Bikini Bottom|Denim shorts|c679fde8\nL|サンダル|Shoes Flip-Flops|2bef8f94\nJ|Cap|Baseball cap|0aaaaaaa\n")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("alert")
    src = os.path.join(HERE, "..", "tools", "windows", "alert", "alert.c")
    for a in (["-shared", "-O2", "-s", "-static", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type", src, "-o", out / "JUNKYARD.asi"],
              ["-shared", "-O2", "-static", "-Wno-cast-function-type", "-DNO_LOOK", os.path.join(HERE, "alert", "fake_hook.c"), "-o", out / "ViceHook-old.dll"],
              ["-shared", "-O2", "-static", "-Wno-cast-function-type", os.path.join(HERE, "alert", "fake_hook.c"), "-o", out / "ViceHook.dll"],
              ["-shared", "-static", "-x", "c", os.devnull, "-o", out / "JUNKYARD-files.dll"],
              ["-municode", "-O2", "-static", os.path.join(HERE, "alert", "play.c"), "-o", out / "play.exe"]):
        subprocess.run([CC, *map(str, a)], check=True)
    return out


@pytest.fixture
def play(built, tmp_path):
    mods = tmp_path / "Mods (ü)"
    mods.mkdir()
    shutil.copy(built / "JUNKYARD.asi", mods)

    def go(swaps=SWAPS, log=READ, how="", old_log=None, helper=None, fresh=False, **env):
        if fresh:  # nothing is kept on from an earlier run
            (mods / "JUNKYARD.ini").unlink(missing_ok=True)
        shutil.copy(built / ("ViceHook.dll" if "FAKE_ON" in env else "ViceHook-old.dll"), mods / "ViceHook.dll")
        (mods / "JUNKYARD.txt").write_text(swaps, encoding="utf-8") if swaps is not None else None
        if helper:
            shutil.copy(built / "JUNKYARD-files.dll", mods)
            (mods / "JUNKYARD-files.log").write_text(helper, encoding="utf-8", newline="\r\n")
        for f in ("log.txt", "vicerpf_mods.log"):
            (mods / f).unlink(missing_ok=True)
        if log is not None:
            (mods / "log.txt").write_bytes(b"\xef\xbb\xbf" + log.replace("\n", "\r\n").encode())
        if old_log:
            (mods / "vicerpf_mods.log").write_text(old_log, encoding="utf-8")
            os.utime(mods / "vicerpf_mods.log", (1.7e9, 1.7e9))
        e = {**(os.environ if os.name == "nt" else {k: os.environ[k] for k in ("HOME", "PATH") if k in os.environ}), "LC_ALL": "C.UTF-8", "WINEDEBUG": "-all", "WINEPREFIX": os.environ.get("WINEPREFIX", "/tmp/wineprefix"), **env}
        cmd = [str(built / "play.exe"), str(mods), how] if os.name == "nt" else [WINE, str(built / "play.exe"), "Z:" + str(mods).replace("/", "\\"), how]
        r = subprocess.run(cmd, capture_output=True, timeout=120, env=e)
        text = r.stdout.decode("utf-8", "replace").replace("\r", "")
        assert "BAD" not in text and "hangs" not in text, text
        found = mods / "JUNKYARD.log"
        return [x[5:] for x in text.splitlines() if x.startswith("SAY: ")], text, found.read_text(encoding="utf-8") if found.exists() else ""

    return go


def test_what_is_worn(play):
    said, text, log = play(FAKE_OWN="0505c0fb,97b8895a,c679fde8", FAKE_WEAR="97b8895a")
    assert said == ["JUNKYARD: your 4 swaps are on", "Wearing: Bikini Tops", "Not in Lucia's wardrobe yet: Shoes Flip-Flops"]
    assert "done" in text and "wardrobes read: 2, garments in them: 6008" in log and "Bikini Tops on Cropped tank (0505c0fb, ...): worn" in log and "サンダル on Shoes Flip-Flops (2bef8f94): not owned" in log


def test_put_on_while_playing(play):
    said, _, _ = play(FAKE_OWN="0505c0fb,c679fde8,2bef8f94", FAKE_LATER="c679fde8,2bef8f94")
    assert said == ["JUNKYARD: your 4 swaps are on", "To see them, Lucia has to wear: Cropped tank, Denim shorts, Shoes Flip-Flops", "Bikini Bottom, サンダル are on"]


def test_the_other_lead(play):
    said, _, _ = play(FAKE_LEAD="J", FAKE_OWN="0aaaaaaa,0505c0fb", FAKE_WEAR="0505c0fb")
    assert said == ["JUNKYARD: your 4 swaps are on", "To see them, Jason has to wear: Baseball cap"]


LATE = "vicerpf_mods: 1 rebuilt files under D:\\m\\rpf\n  packs.rpf\nloader notification: registered\n"
HELPED = ("JUNKYARD-files 1\nthe launcher started its mods after the game, too late for vicerpf's loader. 1 rebuilt files:\n  packs.rpf\nthe game's folder: D:\\G\n"
          "ready: the archive signature check is off, and the game gets the files above\nopen D:\\G\\packs.rpf\n  -> D:\\m\\rpf\\packs.rpf\n")


def test_with_the_helper(play):
    """larp-more-better: vicerpf's loader never gets the game, our helper does its job."""
    assert "NOT on" in play(log=LATE)[0][0]
    assert play(log=LATE, helper=HELPED)[0][0] == "JUNKYARD: your 4 swaps are on"
    assert "NOT on, the mod loader doesn't know this game version" in play(log=LATE, helper=HELPED.split("ready")[0] + "archive signature switch not found: the game keeps its own files\n")[0][0]
    assert play(helper="JUNKYARD-files 1\nnot needed: vicerpf's loader has the game\n")[0][0] == "JUNKYARD: your 4 swaps are on"


def test_not_on(play):
    said, _, log = play(log=None)
    assert len(said) == 1 and "NOT on, the mod loader didn't start" in said[0] and "state: 1" in log
    assert "the mod loader didn't start" in play(log=None, old_log=READ)[0][0]  # a log of an earlier game
    assert "found no swaps" in play(log="vicerpf_mods: 0 rebuilt files under x\nopen G:\\packs.rpf\n")[0][0]
    assert "never opened them" in play(log=READ.replace("  -> ", "  no "))[0][0]
    assert "this game version" in play(log=READ.replace("signature check off at 0000", "signature switch not found: rebuilt archives will be refused"))[0][0]


def test_many_and_one(play):
    many = "".join(f"L|Piece {i}|Garment {i}|{0x20000000 + i:08x}\n" for i in range(6))
    said, _, _ = play(many, FAKE_OWN=",".join(f"{0x20000000 + i:08x}" for i in range(6)))
    assert said[1] == "To see them, Lucia has to wear: Garment 0, Garment 1, Garment 2 and 3 more"
    assert play("L|A|B|0505c0fb\n", FAKE_OLD="1")[0] == ["JUNKYARD: your swap is on"]  # a game that doesn't say what is worn


def test_quiet_when_there_is_nothing(play):
    assert play(swaps=None)[0] == [] and play("")[0] == [] and play("nonsense\nL|a\n|||\nL|x|y|zz\n")[0] == []
    assert play(how="nohook")[1].strip().endswith("quiet")
    assert play(how="late", FAKE_OWN="c679fde8")[0][0] == "JUNKYARD: your 4 swaps are on"  # loaded before ViceHook


# --- the page in Kerosene's menu ---------------------------------------------------------------------------------------------
OUTFIT = ("L|Bikini Tops|Cropped tank|0505c0fb,97b8895a|Top|Sol Paraiso\nL|Bikini Bottom|Denim shorts|c679fde8|Trousers, shorts or skirt|Sol Paraiso\n"
          "L|サンダル|Flip-Flops|2bef8f94|Shoes|Sol Paraiso\n")
TWO = OUTFIT + "L|Dress|Wrap dress|0d0d0d0d|Full body|Evening\nJ|Cap|Baseball cap|0aaaaaaa|Hat|His look\n"
WORN = "11111111=tshirts,22222222=pants,33333333=shoes,44444444=jackets,55555555=bras,66666666=hair,77777777=basetops"
PLACE = "0505c0fb=tanktops,97b8895a=tanktops,c679fde8=shorts,2bef8f94=shoes,0d0d0d0d=dress,0aaaaaaa=hats"
OWN_ON = "11111111 22222222 33333333 44444444 55555555 66666666 77777777"


def looks(text):
    return [x[4:] for x in text.splitlines() if x.startswith("ON:")]


def rows(text):
    return [x[5:].split(" | ")[0] for x in text.splitlines() if x.startswith("ROW: ")]


def test_wear_it_all_and_back(play):
    said, text, log = play(OUTFIT, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_OWN="97b8895a", FAKE_DO="100:see;110:Wear Sol Paraiso;160:see;170:My Own Clothes Back;230:see")
    assert looks(text) == [OWN_ON, "2bef8f94 55555555 66666666 77777777 97b8895a c679fde8", OWN_ON]  # in the colour that is owned; the jacket over it is off too
    assert said == ["JUNKYARD: your 3 swaps are on", "To put them on: Kerosene's menu, Addons, JUNKYARD", "Lucia now wears: Bikini Tops, Bikini Bottom, サンダル"]
    r = rows(text)
    assert r[:8] == [f"JUNKYARD > {x}" for x in ("Modded Clothes: On", "Wear Sol Paraiso", "My Own Clothes Back", "Keep Them On [on]", "Pieces", "Bikini Tops [off]", "Bikini Bottom [off]", "サンダル [off]")]
    assert r[13:16] == [f"JUNKYARD > {x} [on]" for x in ("Bikini Tops", "Bikini Bottom", "サンダル")] and r[21:] == r[5:8]
    assert "putting on from the menu: yes" in log and "the page is in Kerosene's menu" in log and "own 11111111 back: yes" in log


def test_one_piece(play):
    said, text, _ = play(OUTFIT, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:Bikini Tops;140:see;150:Bikini Tops;200:see")
    assert looks(text) == ["0505c0fb 22222222 33333333 44444444 55555555 66666666 77777777", OWN_ON]  # her jacket stays over a top
    assert said[2:] == ["Lucia now wears: Bikini Tops"]


def test_several_presses_at_once(play):
    said, text, _ = play(OUTFIT.replace("サンダル", "Sandals"), FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:Bikini Tops;100:Sandals;100:Bikini Bottom;101:Bikini Tops;160:see")
    assert looks(text) == ["11111111 2bef8f94 44444444 55555555 66666666 77777777 c679fde8"]
    assert play(OUTFIT, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="42:Bikini Tops;43:see;160:see")[0][-1] == "Lucia now wears: Bikini Tops"  # before anything was read


def test_outfits_take_turns(play):
    said, text, _ = play(TWO, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:Wear Sol Paraiso;160:Wear Evening;200:see;210:Dress;260:see;270:lead J;360:see;370:Cap;400:see")
    assert looks(text) == ["0d0d0d0d 2bef8f94 55555555 66666666 77777777", "11111111 22222222 2bef8f94 44444444 55555555 66666666 77777777", "", "0aaaaaaa"]
    r = rows(text)
    assert "JUNKYARD > Wear Evening" in r[:12] and "JUNKYARD > Wear His look" not in r[:12] and "Evening > Dress [on]" in r[:20] and "JUNKYARD > Wear His look" in r[-12:] and "JUNKYARD > Wear Evening" not in r[-12:]
    assert "Jason now wears: Cap" in said


def test_kept_on(play):
    said, text, _ = play(OUTFIT, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:Wear Sol Paraiso;150:respawn;151:see;230:see")
    assert looks(text) == [OWN_ON, "0505c0fb 2bef8f94 55555555 66666666 77777777 c679fde8"] and said[-1] == "Back on: Bikini Tops, Bikini Bottom, サンダル"
    said, text, _ = play(OUTFIT, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:see")  # the next time the game is started
    assert looks(text) == ["0505c0fb 2bef8f94 55555555 66666666 77777777 c679fde8"] and said == ["JUNKYARD: your 3 swaps are on", "Back on: Bikini Tops, Bikini Bottom, サンダル"]
    said, text, _ = play(OUTFIT, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:Keep Them On;150:respawn;250:see")  # switched off
    assert looks(text) == [OWN_ON]


def test_changed_in_the_wardrobe(play):
    """Somebody who picks another top in the game keeps it: it isn't taken off again after a respawn."""
    said, text, log = play(OUTFIT, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_WAITS="520", FAKE_DO="100:Wear Sol Paraiso;150:wardrobe 88888888=tanktops;300:respawn;400:see")
    assert looks(text) == ["11111111 2bef8f94 44444444 55555555 66666666 77777777 c679fde8"] and "Bikini Tops was changed for something else" in log


def test_what_the_game_refuses(play):
    said, text, _ = play(OUTFIT, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_REFUSE="c679fde8,0505c0fb", FAKE_DO="100:Wear Sol Paraiso;170:see")
    assert looks(text) == ["22222222 2bef8f94 55555555 66666666 77777777 97b8895a"]  # the other colour, and her own trousers stay
    assert said[-2:] == ["Lucia now wears: Bikini Tops, サンダル", "The game didn't put these on: Denim shorts. Wear them from the wardrobe instead."]


def test_who_the_player_is(play):
    """0.14.0 only asked the ped itself, which mostly says nothing: Lucia was told to switch to Lucia."""
    for i, who in enumerate(("record", "ped", "itself", "player", "body"), 1):
        said, text, log = play(OUTFIT, fresh=True, FAKE_WHO=who, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:Wear Sol Paraiso;160:see")
        assert said[-1].startswith("Lucia now wears") and "0505c0fb" in looks(text)[0] and f"the player is Lucia (answer {i})" in log, who
    for who in ("record", "player", "body"):
        said, text, _ = play("J|Cap|Baseball cap|0aaaaaaa|Hat|His look\n", fresh=True, FAKE_WHO=who, FAKE_LEAD="J", FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:Cap;160:see;170:My Own Clothes Back;230:see")
        assert "0aaaaaaa" in looks(text)[0] and "0aaaaaaa" not in looks(text)[1], who


def test_known_only_later(play):
    said, text, log = play(OUTFIT, FAKE_KNOWN="150", FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="100:see;120:Bikini Tops;260:Wear Sol Paraiso;320:see")
    assert "playing as somebody else" in said[1] and said[-1].startswith("Lucia now wears") and "0505c0fb" in looks(text)[1]
    assert "the player is somebody else" in log and "JUNKYARD > Wear Sol Paraiso" in rows(text)[:3]


def test_never_bare(play):
    """What covers her stays on when there is nothing to put in its place."""
    said, text, _ = play(OUTFIT, FAKE_ON="0505c0fb=tanktops,22222222=pants,2bef8f94=shoes", FAKE_PLACE=PLACE, FAKE_DO="100:My Own Clothes Back;150:see")
    assert looks(text) == ["0505c0fb 22222222"] and said[-1].startswith("Still on: Bikini Tops.")


def test_when_it_cannot(play):
    said, text, _ = play(OUTFIT, FAKE_OWN="97b8895a", FAKE_DO="80:Wear Sol Paraiso;400:see")  # an older ViceHook
    assert any("needs Kerosene 0.14.5 or newer" in x for x in said) and "To see them, Lucia has to wear: Cropped tank" in said
    said, _, log = play(OUTFIT, FAKE_ON=WORN, FAKE_NEWGAME="1", FAKE_DO="80:Bikini Tops")
    assert any("doesn't know this game version" in x for x in said) and "from the menu: not in this game version" in log
    said, text, _ = play(OUTFIT, log=None, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_DO="80:Wear Sol Paraiso;140:see")  # worn all the same, but told
    assert "NOT on" in said[0] and said[-1].startswith("They will still look like the game's own") and "JUNKYARD > Modded Clothes: NOT on" in rows(text) and "the mod loader didn't start. Close the game" in text
    said, _, _ = play(OUTFIT, FAKE_LEAD="X", FAKE_ON=WORN, FAKE_DO="80:Wear Sol Paraiso")
    assert "playing as somebody else" in said[-1]
    said, _, _ = play(OUTFIT, FAKE_LEAD="J", FAKE_ON=WORN, FAKE_KEROSENE="old", FAKE_DO="80:Wear Sol Paraiso")
    assert "Lucia's. Switch to her first" in said[-1]
    _, text, _ = play(OUTFIT, FAKE_LEAD="J", FAKE_ON=WORN, FAKE_DO="80:see")
    assert "all for Lucia. Switch to her" in text and "JUNKYARD > Wear Sol Paraiso" not in rows(text)


def test_an_older_kerosene(play):
    said, text, _ = play(TWO, FAKE_ON=WORN, FAKE_PLACE=PLACE, FAKE_KEROSENE="old", FAKE_DO="100:Wear Sol Paraiso;150:Cap;180:see")
    assert looks(text) == ["0505c0fb 2bef8f94 55555555 66666666 77777777 c679fde8"] and "JUNKYARD: that one is Jason's. Switch to him first." in said and "His look > Cap [off]" in rows(text)
