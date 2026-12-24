"""The mods folder that the game really uses, and whether the game read what was installed."""
import json
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_game  # noqa: E402
from test_server import drop, outfit_files, page  # noqa: E402,F401

from junkyard import alert, files, game, launchers, project  # noqa: E402


def touch(path, text="", when=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if when:
        os.utime(path, (when, when))
    return path


# what vicerpf's loader writes (its logf calls), with the paths of a layer that gives the game a drive
READ = "vicerpf_mods: 2 rebuilt files under D:\\lmb\\mods\\rpf\n  packs.rpf\n  data\\ttdb\\ui\\ttdb_ui.ttpf\nloader notification: registered\ngame image at 0000000140000000\narchive signature check off at 0000\nopen G:\\common.rpf\nopen G:\\packs.rpf\n  -> D:\\lmb\\mods\\rpf\\packs.rpf\nread packs.rpf 0x0 +0x10\n"


def test_finding_it(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path / "local"), "APPDATA": str(tmp_path / "roaming")}
    local, now = tmp_path / "local", time.time()
    assert launchers.spots(env) == [] and launchers.best([]) is None
    (local / "victory" / "mods").mkdir(parents=True)
    rows = launchers.spots(env)
    assert [r.name for r in rows] == ["VIctory, foxhound or Ocean Drive"] and launchers.best(rows) is None  # a folder alone says nothing
    lmb = tmp_path / "games" / "larp-more-better"
    touch(lmb / "mods" / "Kerosene.asi")
    touch(local / "Kerosene" / "installs.txt", f"darner|vd|darner|{tmp_path}/gone\nlarp-more-better|larp|{lmb}|{lmb / 'mods'}\n")
    b = launchers.best(launchers.spots(env))
    assert (b.name, b.mods, b.layer) == ("larp-more-better", str(lmb / "mods"), "larp")
    touch(local / "darner" / "mods" / "ViceHook.log", when=now - 5000)  # a game that ran says more than an installed menu
    assert launchers.best(launchers.spots(env)).name == "darner"
    touch(lmb / "mods" / "ViceHook.log", when=now - 10)
    assert launchers.best(launchers.spots(env)).name == "larp-more-better"
    # one that no installer wrote down: the program that ran the game while the app was open
    other = tmp_path / "x" / "My Vodka"
    touch(other / "vodka.exe")
    (other / "mods").mkdir()
    b = launchers.best(launchers.spots(env, ran_with=f"{now:.0f}|{other / 'vodka.exe'}"))
    assert (b.name, b.mods, b.layer) == ("vodka", str(other / "mods"), "vodka")


def test_the_folder_of_a_program(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path / "local")}
    lmb = tmp_path / "larp-more-better"
    touch(lmb / "bin" / "larp.exe")
    assert launchers.folder_of(str(lmb / "bin" / "larp.exe"), env) == str(lmb / "mods")  # none yet: where Kerosene makes it
    (tmp_path / "local" / "larp" / "mods").mkdir(parents=True)
    assert launchers.folder_of(str(lmb / "bin" / "larp.exe"), env) == str(tmp_path / "local" / "larp" / "mods")
    (lmb / "mods").mkdir()
    assert launchers.folder_of(str(lmb / "bin" / "larp.exe"), env) == str(lmb / "mods")
    assert launchers.folder_of("C:/x/victory-nvidia.exe", env) == str(tmp_path / "local" / "victory" / "mods")
    # whatever of a launcher the player picks
    touch(lmb / "larp-launcher.exe")
    for x in (lmb, lmb / "mods", lmb / "bin", lmb / "larp-launcher.exe", lmb / "bin" / "larp.exe"):
        assert launchers.mods_in(str(x)) == str(lmb / "mods"), x
    touch(tmp_path / "S" / "Shadder.exe")
    assert launchers.mods_in(f'"{tmp_path / "S"}"') == str(tmp_path / "S" / "engine" / "mods")
    assert launchers.mods_in(str(tmp_path / "local")) == str(tmp_path / "local")


def test_what_the_log_says(tmp_path):
    mods, now = tmp_path / "mods", time.time()
    mods.mkdir()
    spot = lambda ran: [launchers.Spot("larp", str(mods), "larp", ran)]  # noqa: E731
    assert launchers.seen(str(mods), now, spot(0))["state"] == "waiting"
    assert launchers.seen(str(mods), now - 100, spot(now))["state"] == "ignored"
    log = touch(mods / launchers.LOG, READ)
    assert launchers.seen(str(mods), now - 100, spot(now))["state"] == "read"
    assert launchers.seen(str(mods), now + 100, spot(now))["state"] == "waiting"  # that was before this install
    log.write_text(READ.replace("  -> ", "  no "))
    assert launchers.seen(str(mods), now - 100, [])["state"] == "stopped"
    log.write_text(READ.replace("archive signature check off at 0000", "archive signature switch not found: rebuilt archives will be refused"))
    assert launchers.seen(str(mods), now - 100, [])["state"] == "refused"
    log.write_text("vicerpf_mods: 0 rebuilt files under x\nopen G:\\packs.rpf\n")
    assert launchers.seen(str(mods), now - 100, [])["state"] == "empty"
    assert any("not found" in x or "rebuilt" in x for x in launchers.log_lines(str(mods)))
    got = launchers.seen(str(tmp_path / "wrong"), now - 100, spot(now))
    assert got["state"] == "elsewhere" and got["mods"] == str(mods)


def test_from_the_wrong_folder_to_the_right_one(page, tmp_path, monkeypatch):  # noqa: F811
    """0.11.0 put everything into VIctory's folder; this player's game runs with larp-more-better."""
    local, lmb = tmp_path / "local", tmp_path / "local" / "larp-more-better"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    oid = drop(page, outfit_files())["outfits"][0]["id"]
    piece = next(p for p in page.ok(f"/api/outfit?id={oid}")["pieces"] if p["slot"])
    page.ok("/api/swap", {"outfit": oid, "mesh": piece["mesh"], "who": "lucia", "fit": piece["slot"], "piece": piece["name"], "slot": "Sweater or hoodie",
                          "garment": "L:hoodiezip_fr1_008:x", "gta": "A hoodie", "gta_model": "hoodiezip_fr1_008", "items": ["98a3197b"]})
    page.ok("/api/settings", {"game": fake_game.make(str(tmp_path / "game")), "vicerpf": os.path.join(HERE, "fake_vicerpf.py"), "layer": "victory"})
    for job in ("names", "loader", "install"):
        page.ok("/api/job", {"do": job})
        assert not page.wait()["error"]
    wrong, right = local / "victory" / "mods", lmb / "mods"
    assert game.has_mod(str(wrong))
    # the way 0.11.0 left it: nothing chosen, and no word of where it went
    a = page.app
    a.project.save_settings()
    s = json.loads(open(os.path.join(a.folder, "settings.json"), encoding="utf-8").read())
    s.pop("picked"), s.pop("ran_with")
    open(os.path.join(a.folder, "settings.json"), "w", encoding="utf-8").write(json.dumps(s))
    a.project.installed.pop("mods")
    a.project.installed["when"] -= 50
    a.project.save()
    a.project = project.Project(a.folder)
    a._place_of_old_install()
    a.game_status = None
    assert a.project.settings["layer"] == "auto" and a.project.installed["mods"] == str(wrong)
    touch(right / "Kerosene.asi")
    assert page.ok("/api/seen")["state"] == "waiting"
    touch(right / "ViceHook.log")  # the game ran
    seen = page.ok("/api/state")["installed"]["seen"]
    assert (seen["state"], seen["name"], seen["mods"], seen["in"]) == ("elsewhere", "larp-more-better", str(right), str(wrong))
    st = page.ok("/api/status?fresh")
    assert st["launcher"] == "larp-more-better" and st["mods"] == str(right) and not st["loader"]
    text = page.ok("/api/report")["text"]
    assert "elsewhere (larp-more-better" in text and "Launchers: larp-more-better" in text
    page.ok("/api/job", {"do": "fix"})
    j = page.wait()
    assert not j["error"] and j["result"]["launcher"] == "larp-more-better" and j["result"]["into"] == str(right)
    assert any("doesn't use. It was taken out" in w for w in j["result"]["warnings"])
    assert game.has_mod(str(right)) and (right / game.LOADER).exists() and not game.has_mod(str(wrong)) and (right / "Kerosene.asi").exists()
    os.utime(right / "ViceHook.log", (time.time() - 500,) * 2)
    assert page.ok("/api/seen")["state"] == "waiting"
    touch(right / launchers.LOG, READ, time.time() + 2)
    assert page.ok("/api/seen")["state"] == "read"
    # the helper for launchers that start their mods late goes in by itself, also for what was installed by an older version
    monkeypatch.setattr(files, "FROM", str(touch(tmp_path / "app" / files.HELPER, "helper 1")))
    assert not files.there(str(right)) and page.ok("/api/state")["installed"]["seen"]["helper"] is True and (right / files.HELPER).read_text() == "helper 1"
    assert page.ok("/api/seen")["helper"] is True and "(helper: yes)" in page.ok("/api/report")["text"]
    # JUNKYARD in the game: it goes in by itself where ViceHook is, without another install
    monkeypatch.setattr(alert, "FROM", str(touch(tmp_path / "app" / "JUNKYARD.asi", "plugin 1")))
    assert page.ok("/api/status?fresh")["alert"] == "hook" and not (right / alert.PLUGIN).exists()
    touch(right / "ViceHook.dll")
    assert page.ok("/api/status?fresh")["alert"] == "on" and (right / alert.PLUGIN).read_text() == "plugin 1"
    assert (right / alert.LIST).read_text(encoding="utf-8") == f"L|{piece['name']}|A hoodie|98a3197b|Sweater or hoodie|{page.app.project.outfits[0]['name']}\n"
    assert page.ok("/api/status?fresh")["menu"] == "old"
    touch(right / "ViceHook.dll", "x\0pedWornEquip\0y")
    assert page.ok("/api/status?fresh")["menu"] == "yes" and "Kerosene's menu: yes" in page.ok("/api/report")["text"]
    (right / "Kerosene.asi").rename(right / "K")
    assert page.ok("/api/status?fresh")["menu"] == "none"
    (right / "K").rename(right / "Kerosene.asi")
    touch(tmp_path / "app" / "JUNKYARD.asi", "plugin 2")
    page.ok("/api/status?fresh")
    assert (right / alert.PLUGIN).read_text() == "plugin 2"  # a newer app brings a newer one
    touch(right / alert.LOG, f"swaps: 1, state: 0 (on)\n  L {piece['name']} on A hoodie (98a3197b): not owned\n")
    assert page.ok("/api/seen")["wear"] == {"98a3197b": "not owned"} and "not owned" in page.ok("/api/report")["text"]
    assert page.ok("/api/settings", {"alert": "off"})["alert"] == "off" and not (right / alert.PLUGIN).exists() and not (right / alert.LIST).exists()
    assert page.ok("/api/settings", {"alert": "on"})["alert"] == "on"
    sid = page.app.project.swaps[0]["id"]
    page.ok("/api/swap", {"id": sid, "adjust": {"size": 1.2}})  # not what is in the game: the list stays as it was installed
    assert page.ok("/api/status?fresh")["alert"] == "on"
    page.ok("/api/job", {"do": "install"})
    assert page.wait()["result"]["alert"] == "on"
    page.ok("/api/job", {"do": "uninstall"})
    assert not page.wait()["error"] and not game.has_mod(str(right))
    assert not files.there(str(right)) and not (right / alert.PLUGIN).exists() and (right / "ViceHook.dll").exists() and page.ok("/api/status?fresh")["alert"] == "wait"


LATE = "vicerpf_mods: 1 rebuilt files under D:\\m\\rpf\n  packs.rpf\ncommand line: larp.exe\nloader notification: registered\n"
HELPED = "JUNKYARD-files 1\nthe launcher started its mods after the game, too late for vicerpf's loader. 1 rebuilt files:\n  packs.rpf\nready: x\n"


def test_a_launcher_that_starts_its_mods_late(tmp_path):
    """larp-more-better maps the game first: vicerpf's loader does nothing there, and our helper does it."""
    now, mods = time.time(), tmp_path / "mods"
    state = lambda: launchers.seen(str(mods), now - 100, [])["state"]  # noqa: E731
    touch(mods / launchers.LOG, LATE, now)
    assert state() == "late"
    touch(mods / files.LOG, HELPED, now - 1)
    assert state() == "stopped"  # the helper was ready, and the game never came to the archive
    touch(mods / files.LOG, HELPED + "open D:\\G\\packs.rpf\n  -> D:\\m\\rpf\\packs.rpf\n", now - 1)
    assert state() == "read" and any("ready: x" in x for x in launchers.log_lines(str(mods)))
    touch(mods / files.LOG, HELPED.replace("ready: x", "archive signature switch not found: the game keeps its own files"), now - 1)
    assert state() == "refused"
    touch(mods / files.LOG, HELPED, now - 5000)  # of an earlier game
    assert state() == "late"
    touch(mods / files.LOG, "JUNKYARD-files 1\nnot needed: vicerpf's loader has the game\n", now)
    touch(mods / launchers.LOG, READ, now)
    assert state() == "read"


def test_a_folder_by_hand(page, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    touch(tmp_path / "lmb" / "larp-launcher.exe")
    st = page.ok("/api/settings", {"mods": str(tmp_path / "lmb" / "larp-launcher.exe")})
    assert st["mods"] == str(tmp_path / "lmb" / "mods") and os.path.isdir(st["mods"])
    assert page.app.place()[1] == "larp"
    assert page.ok("/api/settings", {"layer": "auto"})["mods"] is None and page.app.project.settings["mods"] == ""
    assert page.ask("/api/settings", {"mods": str(tmp_path / "nowhere")})[0] == 400


def test_the_list_for_the_game():
    rows = [{"who": "lucia", "piece": "A|b\nc", "gta": "", "items": ["0505c0fb", "97b8895a"]}, {"who": "jason", "mesh": "Cap", "gta": "Hat", "items": ["0aaaaaaa"]}, {"who": "jason", "gta": "x", "items": []}]
    rows[0].update(slot="Top", outfit="o1")
    assert alert.lines(rows, {"o1": "Sol|Paraiso"}) == "L|A b c|a garment|0505c0fb,97b8895a|Top|Sol Paraiso\nJ|Cap|Hat|0aaaaaaa||\n"
