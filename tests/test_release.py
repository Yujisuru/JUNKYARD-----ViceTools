"""What the Publish button needs: a text for this version, names that the updater knows, and parts that can be checked."""
import importlib.util
import json
import os
import re

from junkyard import __version__

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")


def load(*at):
    spec = importlib.util.spec_from_file_location(at[-1][:-3] + "_src", os.path.join(ROOT, *at))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_text_of_this_version():
    said = load("tools", "release_notes.py").notes()
    assert said.startswith("## New\n\n- ") and f"JUNKYARD-{__version__}-Windows.zip" in said and "Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)" in said
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
        assert f'version = "{__version__}"' in f.read()
    more = load("tools", "release_notes.py").notes(("v0.22.0", "v0.21.3"))  # 0.23.0 was never a release of its own
    assert more.count("### Also new, from ") >= 1 and "from 0.23.0" in more and "from 0.22.0" not in more and "Also new" not in said


def test_the_updater_knows_the_names(tmp_path):
    u = load("tools", "windows", "update.py")
    rows = [{"tag_name": f"v{__version__}", "assets": [{"name": f"JUNKYARD-{__version__}-{x}", "browser_download_url": f"https://x/{x}"} for x in ("Linux-x86_64.tar.xz", "Windows.zip", "macOS.zip")]}]

    def get(url, to, *more):
        with open(to, "w", encoding="utf-8") as f:
            json.dump(rows, f)
    u.WORK = str(tmp_path)
    for linux, want in ((False, "Windows.zip"), (True, "Linux-x86_64.tar.xz")):
        u.LINUX = linux
        assert u.newest_release("a/b", get)[:2] == (__version__, "https://x/" + want)
    with open(os.path.join(ROOT, ".github", "workflows", "publish.yml"), encoding="utf-8") as f:
        text = f.read()
    assert all(f'"out/JUNKYARD-$V-{x}"' in text for x in ("Linux-x86_64.tar.xz", "Windows.zip", "macOS.zip")) and "push:" not in text  # only when it is pressed


def test_every_part_has_its_checksum():
    with open(os.path.join(ROOT, "tools", "parts.json"), encoding="utf-8") as f:
        rows = json.load(f)
    assert set(rows) == {"windows", "linux", "mac"}
    for files in rows.values():
        for name, (url, sha) in files.items():
            assert re.fullmatch("[0-9a-f]{64}", sha) and re.match(r"https://(?:conda\.anaconda\.org|files\.pythonhosted\.org|github\.com)/", url), name
