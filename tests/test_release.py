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


def test_whats_new_is_about_this_version():
    """The page before the window says what this version brings: with each release its list is written anew."""
    web = os.path.join(ROOT, "junkyard", "web")
    with open(os.path.join(web, "news.js"), encoding="utf-8") as f:
        news = f.read()
    assert f"VERSION = '{__version__}'" in news
    icons = "".join(open(p, encoding="utf-8").read() for p in (os.path.join(web, "icons.svg"), os.path.join(ROOT, "vicetools", "web", "tools.svg")))
    rows = re.findall(r"^    \[+'([\w-]+)', '", news, re.M)
    assert len(rows) == 10 and all(f'id="{n}"' in icons for n in rows), rows
    with open(os.path.join(web, "news.css"), encoding="utf-8") as f:
        css = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
    pictures = set(re.findall(r"news/([\w-]+)\.svg", news + css)) | {"c-" + n for n in ("jeans", "aloha", "sock", "dress", "tee", "shorts", "tank", "hoodie")} | {f"patch{n}" for n in range(1, 6)}
    assert pictures == {n[:-4] for n in os.listdir(os.path.join(web, "news"))}
    # its own names for its styles: a plain one can meet the window's, as "rail" and "over" did
    loose = [x.strip() for rule in re.findall(r"([^{}]+)\{", css) for x in re.split(r",(?![^()]*\))", rule) if x.strip().startswith(".") and not re.search(r"\.in-|\.neon", x)]
    named = {n for text in re.findall(r"""class="([^"$]+)""", news) + re.findall(r"classList\.add\('([^']+)'", news) + re.findall(r"className = \w+ \? '([^']+)'", news) for n in text.split()}
    assert not loose and not {n for n in named if not n.startswith("in-")} - {"i", "t", "lit"}, (loose, named)
    for page in ("junkyard", "vicetools"):
        with open(os.path.join(ROOT, page, "web", "index.html"), encoding="utf-8") as f:
            html = f.read()
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))
        line = "Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)"  # at the top, and in the footer, where its licence wants it
        assert '<script src="news.js"></script>' in html and text.count(line) == 2 and line in html and "A modified version, not the official one" in text
        assert all(html.count(x) == 1 for x in ('id="loud"', 'id="simple" disabled', '<script src="theme.js"></script>')) and "data-look-switch" in html and html.index('id="loud"') < html.index('theme.js') < html.index("<body")
        assert "JUNKYARD + ViceTools Features and Development by 3ˣ‿ˣSTYLE" in text and "Base UI inspiration by Boyley1996's LeonidaLabsSE (https://github.com/Boyley1996)" in text


def test_an_installed_copy_has_every_file_of_the_windows():
    """pyproject.toml names the folders one by one: a new one that is left out is missing only from what people download."""
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
        text = f.read()
    for app in ("junkyard", "vicetools"):
        folders = {p.rpartition("/")[0] for p in re.findall(r'"([^"]+)"', re.search(rf"^{app} = \[(.*)\]", text, re.M)[1])}
        rules = [re.compile(re.escape(p).replace(r"\*", "[^/]+")) for p in folders]
        for at, _, files in os.walk(os.path.join(ROOT, app, "web")):
            here = os.path.relpath(at, os.path.join(ROOT, app)).replace(os.sep, "/")
            assert not files or any(r.fullmatch(here) for r in rules), f"{app}/{here} is not in pyproject.toml"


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
