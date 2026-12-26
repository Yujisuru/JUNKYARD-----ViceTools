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
    assert (b.name, b.mods, b.layer) == ("VODKA", str(other / "mods"), "vodka")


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


# --- launchers with more than one mods folder --------------------------------------------------------------------------------

def far(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path / "local"), "APPDATA": str(tmp_path / "roaming")}
    return env, tmp_path / "local", tmp_path / "roaming"


def test_vodka_goes_through_two_folders(tmp_path):
    """Issue 1 on GitHub: the swaps went beside vodka.exe, and VODKA takes its mods from the folder in AppData."""
    env, local, _ = far(tmp_path)
    now, exe = time.time(), touch(tmp_path / "Games" / "Vodka" / "vodka.exe")
    beside, first = exe.parent / "mods", local / "VODKA" / "mods"
    ran = f"{now:.0f}|{exe}"
    best = lambda: launchers.best(launchers.spots(env, ran_with=ran))  # noqa: E731
    assert best().mods == str(beside) and not beside.exists()  # it has no folder yet: VODKA always looks beside itself, and it is made when something goes in
    beside.mkdir()
    first.mkdir(parents=True)
    assert best().mods == str(beside)  # an empty one says nothing
    touch(first / "Kerosene.asi")
    assert best().mods == str(first)  # that is where the player keeps mods
    # the logs know better than any guess
    touch(beside / "ViceHook.dll")
    touch(beside / "ViceHook.log", when=now - 60)
    assert best().mods == str(beside)
    touch(first / "ViceHook.log", when=now - 20)
    b = best()
    assert (b.name, b.mods, b.layer) == ("VODKA", str(first), "vodka") and b.ran >= int(now)
    # vicerpf's loader ran from there: what the game ran with, though the other folder has a newer log
    touch(beside / "vicerpf_mods.dll")
    touch(beside / launchers.LOG, READ, when=now - 40)
    assert best().mods == str(beside)
    touch(first / "vicerpf_mods.dll")
    touch(first / launchers.LOG, READ, when=now - 30)
    assert best().mods == str(first)
    # a log of last week with nothing beside it any more: everything was moved
    for n in ("vicerpf_mods.dll", "ViceHook.dll"):
        (beside / n).unlink()
    for n in ("ViceHook.log", launchers.LOG):
        (first / n).unlink()
    assert best().mods == str(first)
    # vodka.exe itself, or its folder, chosen by hand
    os.environ.update(env)
    try:
        assert launchers.mods_in(str(exe)) == launchers.mods_in(str(exe.parent)) == str(first) and launchers.mods_in(str(beside)) == str(beside)
        touch(exe.parent / "vodka-launcher.exe")
        assert launchers.mods_in(str(exe.parent / "vodka-launcher.exe")) == str(first)
    finally:
        for k in env:
            del os.environ[k]


@pytest.fixture
def windows_names(monkeypatch, tmp_path):
    """%LOCALAPPDATA% and %APPDATA% of a test, gone afterwards."""
    env, local, roaming = far(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for k in ("LARP_MODS_DIR", "VICTORY_HOME", "DARNER_HOME", "KOVAK_MODS_DIR"):
        monkeypatch.delenv(k, raising=False)
    return env, local, roaming


def test_folders_that_a_launcher_was_told(windows_names, tmp_path):
    env, local, roaming = windows_names
    exe, now = touch(tmp_path / "v" / "vodka.exe"), time.time()
    extra, moved = tmp_path / "my extra mods", tmp_path / "D" / "vodka"
    touch(extra / "Kerosene.asi")
    touch(moved / "mods" / "ViceHook.dll")
    assert launchers.spots(env) == []
    # VODKA's own launcher keeps an extra mods folder in its settings, AmericasLauncher the folder it installs VODKA in
    said = touch(roaming / "app.skuza.vodka" / "launcher-config.json", json.dumps({"paths": {"modsDir": str(extra), "larpExe": str(exe)}}))
    assert [(r.name, r.mods) for r in launchers.spots(env)] == [("VODKA", str(extra))]
    assert launchers.folder_of(str(exe), env) == str(extra)
    ours = touch(local / "AmericasLauncher" / "config.json", "\ufeff" + json.dumps({"VodkaInstallDir": str(moved), "CnfCommunityFolder": str(tmp_path / "cnf"), "CustomRunnersDir": 5}))
    (tmp_path / "cnf" / "mods").mkdir(parents=True)
    assert {(r.name, r.mods) for r in launchers.spots(env)} == {("VODKA", str(extra)), ("VODKA", str(moved / "mods")), ("larp (CNF, from AmericasLauncher)", str(tmp_path / "cnf" / "mods"))}
    assert [p for p, _ in launchers.chain(str(exe), env)] == [str(extra), str(moved / "mods"), str(local / "VODKA" / "mods"), str(exe.parent / "mods")]
    assert [p for p, _ in launchers.chain(str(exe), {**env, "LARP_MODS_DIR": str(tmp_path / "x")})][0] == str(tmp_path / "x")
    touch(moved / "mods" / "ViceHook.log", when=now)
    assert launchers.folder_of(str(exe), env, now) == str(moved / "mods")
    # settings that can't be read are left out
    for text in ("{", "[]", '{"paths": 3}', '{"paths": {"modsDir": 7}}', '{"paths": {"modsDir": "a\\u0000b"}}', '{"paths": {"modsDir": "  "}}', "[" * 100000):
        said.write_text(text)
        ours.write_text(text)
        assert launchers.folder_of(str(exe), env) == str(exe.parent / "mods"), text[:40]


def test_every_launcher_has_its_folder(windows_names, tmp_path):
    env, local, roaming = windows_names
    at = lambda *p: launchers.folder_of(str(tmp_path.joinpath(*p)), env)  # noqa: E731
    beside = lambda *p: str(tmp_path.joinpath(*p[:-1], "mods"))  # noqa: E731
    for exe in ("victory.exe", "victory-nvidia.exe", "foxhound.exe", "Foxhound.exe", "OceanDrive.exe"):
        assert at("x", exe) == str(local / "victory" / "mods"), exe
    assert at("local", "VIctoryBogdy", "victory-amd.exe") == beside("local", "VIctoryBogdy", "victory-amd.exe")
    assert at("local", "VIctoryBogdy", "launcher", "versions", "1.2", "victory.exe") == beside("local", "VIctoryBogdy", "launcher", "versions", "1.2", "victory.exe")
    assert at("x", "darner.exe") == str(local / "darner" / "mods") and at("x", "revictory.exe") == str(local / "revictory" / "mods")
    assert at("x", "MiniXS.exe") == str(local / "larp" / "mods")
    assert at("x", "vodka.exe") == beside("x", "vodka.exe") and at("x", "tequila.exe") == beside("x", "tequila.exe")
    assert at("local", "vodka-continued", "vodka-continued.exe") == str(local / "vodka-continued" / "mods")
    assert at("local", "AmericasLauncher", "sources", "vodka-rdna", "target", "release", "vodka.exe") == str(roaming / "app.vglalala.vodka-rdna" / "mods")
    assert at("x", "kovak.exe") == str(roaming / "app.kovak" / "mods")
    assert at("local", "tequila", "runner", "bin", "tequila.exe") == str(local / "tequila" / "runner" / "mods")
    assert at("Nerr", "runtime", "bin", "larp.exe") == str(tmp_path / "Nerr" / "runtime" / "mods")
    assert at("local", "CNF-Larp-Community", "bin", "larp.exe") == str(local / "CNF-Larp-Community" / "mods")
    assert at("x", "larp.exe") == beside("x", "larp.exe") and at("b", "bandaid.exe") == beside("b", "bandaid.exe")
    # moved with a variable, or in darner's own note
    away = {**env, "VICTORY_HOME": str(tmp_path / "vh"), "DARNER_HOME": str(tmp_path / "dh"), "KOVAK_MODS_DIR": str(tmp_path / "km")}
    assert launchers.folder_of("/x/victory.exe", away) == str(tmp_path / "vh" / "mods") and launchers.folder_of("/x/foxhound.exe", away) == str(local / "victory" / "mods")
    assert launchers.folder_of("/x/darner.exe", away) == str(tmp_path / "dh" / "mods") and launchers.folder_of("/x/kovak.exe", away) == str(tmp_path / "km")
    touch(local / "darner" / "folders.txt", f"# x\nDARNER_HOME={tmp_path / 'moved'}\n")
    assert at("x", "darner.exe") == str(tmp_path / "moved" / "mods")
    # larp-more-better 0.9.0: larp.exe is the game itself, in the launcher's own folder
    assert at("lmb9", "larp.exe") == beside("lmb9", "larp.exe") and [os.path.relpath(p, tmp_path) for p, _ in launchers.chain(str(tmp_path / "lmb9" / "larp.exe"), env)] == [os.path.join("lmb9", "mods"), "mods", os.path.join("local", "larp", "mods")]
    assert launchers.is_game(r"C:\x\Native-VI.exe")
    # ReVIctory: the game's folder first, when mods are kept there
    game_dir = tmp_path / "GTA VI"
    touch(game_dir / "mods" / "ViceHook.dll")
    assert launchers.folder_of("/x/revictory.exe", env, game=str(game_dir)) == str(game_dir / "mods")
    # the ones that go through larp's own folder too: only when their own holds nothing
    touch(local / "larp" / "mods" / "Kerosene.asi")
    touch(tmp_path / "x" / "mods" / "a.asi")
    assert at("x", "MiniXS.exe") == at("x", "larp.exe") == str(local / "larp" / "mods")
    touch(tmp_path / "x" / "mods" / "Kerosene.asi")
    assert at("x", "larp.exe") == beside("x", "larp.exe")
    for n in ("vodka-continued.exe", "tequila.exe", "larp-nerr.exe", "larp-amd.exe", "vodka-rdna.exe", "revictory.exe"):
        assert launchers.is_game(rf"C:\x\{n}"), n
    assert not launchers.is_game(r"C:\x\vodka-launcher.exe")
    names = {"local/VIctoryBogdy/victory-amd.exe": "Bogdy's VIctory", "local/vodka-continued/vodka-continued.exe": "Vodka Continued", "a/larp-more-better/bin/larp.exe": "larp-more-better", "x/vodka.exe": "VODKA", "x/larp-launcher.exe": "larp", "x/shadder-engine.exe": "shadder-engine"}
    assert {k: launchers.name_of(k) for k in names} == names
    assert launchers.family(r"C:\Users\Bogdy\Kovak\vodka.exe") == "kovak" and launchers.family(r"C:\Users\Bogdy\x\vodka.exe") == "vodka"  # the player's own name isn't a launcher's


def test_a_launcher_picked_by_hand(windows_names, tmp_path):
    env, local, _ = windows_names
    touch(tmp_path / "vic" / "victory-nvidia.exe")
    touch(tmp_path / "vic" / "readme.txt")
    assert launchers.mods_in(str(tmp_path / "vic")) == str(local / "victory" / "mods")  # VIctory never looks beside its program
    touch(tmp_path / "Nerr" / "Nerr Launcher.exe")
    touch(tmp_path / "Nerr" / "runtime" / "bin" / "larp.exe")
    assert launchers.mods_in(str(tmp_path / "Nerr" / "Nerr Launcher.exe")) == str(tmp_path / "Nerr" / "runtime" / "mods")
    touch(tmp_path / "t" / "launch.exe")
    touch(tmp_path / "t" / "runner" / "bin" / "x.dll")
    assert launchers.mods_in(str(tmp_path / "t")) == str(tmp_path / "t" / "runner" / "mods")
    touch(tmp_path / "bare" / "bin" / "larp.exe")
    assert launchers.mods_in(str(tmp_path / "bare")) == str(tmp_path / "bare" / "mods")
    touch(local / "larp" / "mods" / "ViceHook.log")  # another larp's, newer: the one that was picked keeps its own
    touch(tmp_path / "bare" / "mods" / "Kerosene.asi")
    assert launchers.mods_in(str(tmp_path / "bare")) == str(tmp_path / "bare" / "mods")
    # as people write it down
    assert launchers.expand('"%LOCALAPPDATA%/VODKA/mods" ', env) == str(local / "VODKA" / "mods") and launchers.expand("%localappdata%", env) == str(local)
    assert launchers.expand("%NOBODY%/x", env) == "%NOBODY%/x" and launchers.expand("", env) == "" and launchers.expand(str(tmp_path), env) == str(tmp_path)


def test_from_beside_vodka_into_appdata(page, windows_names, tmp_path, monkeypatch):  # noqa: F811
    """The whole way: installed beside vodka.exe by 0.24.0, the game runs without it, "Fix it" brings it to the right folder."""
    env, local, _ = windows_names
    oid = drop(page, outfit_files())["outfits"][0]["id"]
    piece = next(p for p in page.ok(f"/api/outfit?id={oid}")["pieces"] if p["slot"])
    page.ok("/api/swap", {"outfit": oid, "mesh": piece["mesh"], "who": "lucia", "fit": piece["slot"], "piece": piece["name"], "slot": "Sweater or hoodie",
                          "garment": "L:hoodiezip_fr1_008:x", "gta": "A hoodie", "gta_model": "hoodiezip_fr1_008", "items": ["98a3197b"]})
    exe = touch(tmp_path / "Vodka" / "vodka.exe")
    beside, first = exe.parent / "mods", local / "VODKA" / "mods"
    first.mkdir(parents=True)
    page.ok("/api/settings", {"game": fake_game.make(str(tmp_path / "game")), "vicerpf": os.path.join(HERE, "fake_vicerpf.py"), "mods": str(exe)})
    assert page.app.place()[0] == str(beside)
    for job in ("names", "loader", "install"):
        page.ok("/api/job", {"do": job})
        assert not page.wait()["error"]
    assert game.has_mod(str(beside)) and page.ok("/api/seen")["state"] == "waiting"
    # VODKA had a mod loader in AppData already: that one runs, and never looks beside vodka.exe
    page.app.project.installed["when"] -= 100
    now = time.time()
    touch(first / game.LOADER, "x")
    touch(first / launchers.LOG, "vicerpf_mods: 0 rebuilt files under x\n", when=now - 5)
    touch(first / "ViceHook.dll")
    touch(first / "ViceHook.log", when=now - 4)
    page.app.project.settings["ran_with"] = f"{now:.0f}|{exe}"
    seen = page.ok("/api/seen")
    assert (seen["state"], seen["name"], seen["mods"], seen["in"]) == ("elsewhere", "VODKA", str(first), str(beside))
    st = page.ok("/api/status?fresh")
    assert [(x["mods"], x["used"]) for x in st["spots"]][:2] == [(str(first), False), (str(beside), True)]
    text = page.ok("/api/report")["text"]
    assert "It goes through: " in text and "elsewhere (VODKA" in text
    page.ok("/api/job", {"do": "fix"})
    j = page.wait()
    assert not j["error"] and j["result"]["into"] == str(first) and game.has_mod(str(first)) and not game.has_mod(str(beside))
    assert [x["used"] for x in page.ok("/api/status?fresh")["spots"]][:1] == [True]
    # the other way round: the game read them beside vodka.exe, ViceHook's newer log is in AppData. Nothing has to move
    inst = page.app.project.installed
    inst["mods"], inst["when"] = str(beside), now - 100
    touch(beside / game.LOADER, "x")
    touch(beside / launchers.LOG, READ, when=now - 3)
    (first / launchers.LOG).unlink()
    (first / game.LOADER).unlink()
    touch(first / "ViceHook.log", when=now + 60)
    assert page.ok("/api/seen")["state"] == "read" and page.app.place()[0] == str(beside)
    page.app.project.settings["ran_with"] = ""
    assert page.app.place()[0] == str(beside)  # nobody saw which program it was, but both are VODKA's
    touch(beside / launchers.LOG, READ, when=now - 2 * launchers.HALF_A_DAY)  # that was long ago: the newest log counts
    assert page.app.place()[0] == str(first)


def test_the_launcher_chosen_from_the_list(page, windows_names, tmp_path):  # noqa: F811
    env, local, _ = windows_names
    st = page.ok("/api/settings", {"layer": "vodka"})
    assert st["mods"] is None and st["spots"] == []
    touch(local / "VODKA" / "mods" / "readme.txt")
    assert page.ok("/api/status?fresh")["mods"] == str(local / "VODKA" / "mods")
    assert page.ok("/api/settings", {"layer": "victory"})["mods"] == str(local / "victory" / "mods")
    assert page.ok("/api/settings", {"layer": "larp"})["mods"] == str(local / "larp" / "mods")
    touch(local / "larp-more-better" / "mods" / "Kerosene.asi")
    assert page.ok("/api/settings", {"layer": "larp"})["mods"] == str(local / "larp-more-better" / "mods")
    # a folder that is written down as in a guide, and one that isn't there yet
    (local / "minixs").mkdir()
    assert page.ok("/api/settings", {"mods": "%LOCALAPPDATA%\\VODKA\\mods"})["mods"] == str(local / "VODKA" / "mods")
    assert page.ok("/api/settings", {"mods": str(local / "minixs" / "mods")})["mods"] == str(local / "minixs" / "mods") and (local / "minixs" / "mods").is_dir()
    assert page.ask("/api/settings", {"mods": "%LOCALAPPDATA%\\nobody\\mods"})[0] == 400
    assert page.ok("/api/settings", {"layer": "vodka"})["mods"] == str(local / "VODKA" / "mods")  # the folder goes with the launcher


def test_one_folder_written_in_two_ways(page, windows_names, tmp_path):  # noqa: F811
    """The tidying up after an install must never take it out of the folder it just went into."""
    env, local, _ = windows_names
    real = tmp_path / "Real" / "mods"
    real.mkdir(parents=True)
    touch(tmp_path / "Real" / "vodka.exe")
    try:
        os.symlink(tmp_path / "Real", local.parent / "Link", target_is_directory=True)
    except OSError:
        pytest.skip("no links for this user")
    link = local.parent / "Link" / "mods"
    assert launchers.same(str(real), str(link)) and not launchers.same(str(real), str(local)) and launchers.same("/no/x", "/no/y/../x")
    oid = drop(page, outfit_files())["outfits"][0]["id"]
    piece = next(p for p in page.ok(f"/api/outfit?id={oid}")["pieces"] if p["slot"])
    page.ok("/api/swap", {"outfit": oid, "mesh": piece["mesh"], "who": "lucia", "fit": piece["slot"], "piece": piece["name"], "slot": "Sweater or hoodie",
                          "garment": "L:hoodiezip_fr1_008:x", "gta": "A hoodie", "gta_model": "hoodiezip_fr1_008", "items": ["98a3197b"]})
    page.app.project.settings["ran_with"] = f"{time.time():.0f}|{tmp_path / 'Real' / 'vodka.exe'}"
    page.ok("/api/settings", {"game": fake_game.make(str(tmp_path / "game")), "vicerpf": os.path.join(HERE, "fake_vicerpf.py"), "mods": str(link)})
    for job in ("names", "loader", "install", "install"):
        page.ok("/api/job", {"do": job})
        j = page.wait()
        assert not j["error"]
    assert game.has_mod(str(real)) and j["result"]["warnings"] == [w for w in j["result"]["warnings"] if "older copy" not in w]
    assert [x["used"] for x in page.ok("/api/status?fresh")["spots"] if "Real" in x["mods"] or "Link" in x["mods"]] == [True]


def test_pictures_left_out(page, windows_names, tmp_path):  # noqa: F811
    """What the log of issue 2 says: the helper gave the game packs.rpf, and the pictures lay beside it."""
    env, local, _ = windows_names
    mods, now = local / "larp-more-better" / "mods", time.time()
    for n in ("packs.rpf", "data/ttdb/peds/ttdb_peds_3_3.ttpf", "cut.rpf", "notes.txt"):
        touch(mods / "rpf" / n, "x")
    said = "JUNKYARD-files 0.24.1\nnot used, it is empty or cut off: cut.rpf\nthe launcher started its mods after the game, too late for vicerpf's loader. {}\nthe game's folder: D:\\game\nready: x\nopen D:\\game\\packs.rpf\n  -> D:\\mods\\rpf\\packs.rpf\n"
    touch(mods / "JUNKYARD-files.log", said.format("1 rebuilt files:\n  packs.rpf"), when=now)
    got = launchers.seen(str(mods), now - 100, [])
    assert got["state"] == "part" and got["left"] == ["data\\ttdb\\peds\\ttdb_peds_3_3.ttpf"]
    page.app.project.installed = {"when": int(now - 100), "signature": page.app.project.signature(), "collection": "", "swaps": [], "mods": str(mods), "fitting": 4}
    st = page.ok("/api/state")["installed"]
    assert st["seen"]["state"] == "part" and st["current"] and not st["refit"]  # nothing from a .glb: no need to install again
    touch(mods / "JUNKYARD-files.log", said.format("2 rebuilt files:\n  data\\ttdb\\peds\\ttdb_peds_3_3.ttpf\n  packs.rpf"), when=now)
    assert launchers.seen(str(mods), now - 100, [])["state"] == "read"
    # swaps from a .glb look better when they are installed again
    oid = page.ok("/api/import", {"path": os.path.join(HERE, "data", "glb", "hat.glb")})["outfits"][0]["id"]
    page.ok("/api/swap", {"outfit": oid, "mesh": "Knit", "who": "lucia", "fit": "Hat", "piece": "Knit", "slot": "Hat", "garment": "L:hat_fr1_001:x", "gta": "A hat", "gta_model": "hat_fr1_001", "items": ["98a3197b"]})
    page.app.project.installed["signature"] = page.app.project.signature()
    st = page.ok("/api/state")["installed"]
    assert st["refit"] and not st["current"]
