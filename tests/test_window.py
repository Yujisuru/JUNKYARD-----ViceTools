"""Both windows, opened in a real browser and pressed: every page, a character of every kind, both looks. Nothing may say an error of the code.

Needs playwright with a Chromium (python -m pip install playwright, python -m playwright install chromium); left out without it.
"""
import json
import os
import re
import sys

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_game  # noqa: E402

from junkyard import project, six  # noqa: E402
from tests.test_server import VRC, Page  # noqa: E402
from tests.test_vicetools import Tools as ToolsPage  # noqa: E402

WRONG = re.compile(r"is not a function|undefined|Cannot (?:read|set)|not iterable|NaN|is not defined|\[object|of null|KeyError|TypeError|NoneType|Traceback|has no attribute|Internal", re.I)
WATCH = """window.open = () => null;
const slow = f => setTimeout(() => f(performance.now()), 250); window.requestAnimationFrame = slow; window.cancelAnimationFrame = clearTimeout;
new MutationObserver(m => { for (const x of m) for (const n of x.addedNodes) if (n.classList?.contains('toast')) (window.said ??= []).push(n.textContent.trim()); }).observe(document, {subtree: true, childList: true});"""
ROW = {"state": "ok", "name": "x", "files": {}, "codes": ["00000010", "0505c0fb"], "clothes": ["shoessneakers_fr1_003_low_full", "tanktopcasual_fr1_001_full"]}
MADE = {"cs_mandy": {"head": "head_fr1_a"}, "0xf713d8cb": {"head": "head_fr1_afr_029_y_full"}, "0x0007f78b": {"head": "head_mr1_cau_001_m_full"}, "hc_cs_mandy": {"head": "head_fr1_cau"}}


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = None
        for more in ({}, {"executable_path": "/usr/bin/google-chrome"}):
            try:
                b = p.chromium.launch(args=["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"], **more)
                break
            except sync_api.Error:
                pass
        if b is None:
            pytest.skip("no Chromium for playwright here")
        yield b
        b.close()


class Window:
    def __init__(self, browser, url):
        self.wrong = []
        self.c = c = browser.new_page(viewport={"width": 1400, "height": 900})
        c.on("pageerror", lambda e: self.wrong.append(str(e)))
        c.on("response", lambda r: self.wrong.append(f"{r.status} {r.url}") if r.status >= 500 else None)
        c.add_init_script(WATCH)
        c.goto(url)
        c.wait_for_timeout(1500)
        go = c.locator(".in-start:visible")  # "What's new" stands before the window
        if go.count():
            go.first.click()
        c.wait_for_timeout(1500)

    def press(self, what, n=0, wait=350):
        """By a click of the page's own, so that it needn't lie in sight."""
        assert self.c.evaluate("([q, n]) => { const x = document.querySelectorAll(q)[n]; x?.click(); return !!x; }", [what, n]), f"nothing to press: {what}"
        self.c.wait_for_timeout(wait)
        self.look(what)

    def look(self, where):
        for t in self.c.evaluate("() => { const s = window.said || []; window.said = []; return s; }"):
            assert not WRONG.search(t), f"{where}: {t}"
        shown = self.c.evaluate(r"() => /.{0,30}(undefined|NaN|\[object).{0,30}/.exec(document.body.innerText)?.[0]")
        assert not shown and not self.wrong, f"{where}: {shown or self.wrong}"


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("VICETOOLS_NO_START", "1")
    at = tmp_path / "Renders" / "characters"
    at.mkdir(parents=True)
    (at / "list.json").write_text(json.dumps({"rows": {m: {**ROW, **r} for m, r in MADE.items()}}), encoding="utf-8")
    d = str(tmp_path / "data")
    project.Project(d).note_renders(str(at.parent))
    return d


@pytest.mark.parametrize("joined", [True, False])
def test_junkyard(browser, data, tmp_path, joined):
    page = Page(data)
    if joined:
        page.ok("/api/settings", {"game": fake_game.make(str(tmp_path / "game")), "vicerpf": os.path.join(HERE, "fake_vicerpf.py")})
        page.ok("/api/job", {"do": "names"})
        page.wait()
    page.ok("/api/import", {"path": VRC})
    w = Window(browser, f"http://127.0.0.1:{page.port}/open?t={page.app.token}")
    c = w.c
    # someone is looked for before the list is there
    c.evaluate("() => { document.querySelector('[data-go=cast]').click(); const q = document.querySelector('#cq'); q.value = 'a'; q.dispatchEvent(new Event('input', {bubbles: true})); q.value = ''; q.dispatchEvent(new Event('input', {bubbles: true})); }")
    c.wait_for_selector("#cast-list [data-person]")
    w.look("the characters")
    for who in ("lucia", "jason"):
        w.press(f"[data-who={who}]")
        for kind in ("cast", "people", "looks"):
            w.press(f"[data-go={kind}]")
            n = c.locator("#cast-list [data-person]").count()
            assert n > 20
            for i in (0, 1, n - 1):
                w.press("#cast-list [data-person]", i, 700)
                assert c.locator("#cast-one h3").count() == 1, (who, kind, i)
    for one in ("demon boss", "f713d8cb", "sneakers", "mandy", "1000"):  # a creature, someone known by number, by what they wear, by name, by a look's number
        c.fill("#cq", one)
        c.wait_for_timeout(300)
        w.press("#cast-list [data-person]", 0, 700)
        assert c.locator("#cast-one h3").count() == 1, one
        if one == "mandy":
            assert c.locator("#cast-one h3").inner_text().lower() == "mandy"  # by name before what others wear
    if c.locator("#cast-place").count():
        w.press("#cast-place", 0, 900)
    for look in range(2):
        for i in range(c.locator(".nav").count()):
            w.press(".nav", i, 250)
            c.keyboard.press("Escape")
        w.press("[data-look-switch]")
    c.close()


def test_when_no_picture_is_left_to_take(browser, data, tmp_path):
    """With SixNG, the wardrobe's pictures come by themselves. When there is none left, the window has to go on answering."""
    folder, fake = fake_game.make(str(tmp_path / "game")), os.path.join(HERE, "fake_six.py")
    p = project.Project(data)
    p.settings.update(game=folder, vicerpf=os.path.join(HERE, "fake_vicerpf.py"), six=fake)
    p.save_settings()
    six.Six(folder, fake, os.path.join(data, "sixng")).prepare(lambda share, text: None)
    page = Page(data)
    page.ok("/api/job", {"do": "names"})
    page.wait()
    assert page.ok("/api/real")["ready"]
    w = Window(browser, f"http://127.0.0.1:{page.port}/open?t={page.app.token}")
    c = w.c
    c.wait_for_timeout(2500)
    c.evaluate("() => { document.querySelector('#setup-open').click(); }")
    c.wait_for_selector("#real-all", state="attached")
    c.evaluate("() => { document.querySelector('#real-all').click(); document.querySelector('#setup [data-close], dialog[open] [data-close]')?.click(); }")
    for slot in (0, 3, 9):
        c.evaluate("n => { document.querySelectorAll('[data-slot]')[n].click(); const g = document.querySelector('#grid-wrap'); g.scrollTop = 200; }", slot)
        for tick in range(3):  # and pictures switched off in the middle
            c.wait_for_timeout(700)
            c.wait_for_function("() => true", timeout=20000)
        c.evaluate("() => { document.querySelector('#photos').click(); document.querySelector('#photos').click(); document.querySelector('#grid-wrap').scrollTop = 0; }")
    w.look("the wardrobe")
    c.close()


def test_the_3d_view_fits_its_place(browser, data):
    """Also with Windows' display scaling, where a canvas has more pixels than it is wide."""
    page, tools = Page(data), ToolsPage(data)
    for scale, size in ((1, (1500, 900)), (1.5, (1280, 680)), (1.25, (1536, 780))):
        for p, pages in ((page, (".nav",)), (tools, ("[data-mode=library]", "[data-mode=workshop]"))):
            context = browser.new_context(viewport=dict(zip(("width", "height"), size)), device_scale_factor=scale)
            c = context.new_page()
            c.goto(f"http://127.0.0.1:{p.port}/open?t={p.app.token}")
            c.wait_for_timeout(2500)
            for q in pages:
                c.evaluate("q => document.querySelector(q).click()", q)
                c.wait_for_timeout(900)
                over = c.evaluate("""() => [...document.querySelectorAll('.stage canvas')].filter(x => x.getBoundingClientRect().width).map(x => {
                    const a = x.getBoundingClientRect(), b = x.closest('.stage').getBoundingClientRect(); return [x.id, Math.round(a.width - b.width), Math.round(a.height - b.height)]; })""")
                assert over and all(abs(w) < 14 and abs(h) < 14 for _i, w, h in over), (scale, q, over)
            context.close()


def test_vicetools(browser, data, tmp_path):
    page = Page(data)
    page.ok("/api/settings", {"game": fake_game.make(str(tmp_path / "game")), "vicerpf": os.path.join(HERE, "fake_vicerpf.py")})
    page.ok("/api/job", {"do": "names"})
    page.wait()
    tools = ToolsPage(data)
    w = Window(browser, f"http://127.0.0.1:{tools.port}/open?t={tools.app.token}")
    c = w.c
    for look in range(2):
        for cat in c.evaluate("[...document.querySelectorAll('[data-cat]')].map(x => x.dataset.cat)"):
            w.press(f"[data-cat={cat}]", 0, 500)
            n = c.locator(".card2 .face").count()
            for i in {0, n // 2, n - 1} if n else ():
                w.press(".card2 .face", i, 350)
        w.press("[data-look-switch]")
    w.press("[data-mode=learn]")
    w.press("[data-mode=workshop]", 0, 700)
    for kind in ("top", "trousers"):
        w.press("[data-ltab=make]")
        w.press(f"[data-kind={kind}]", 0, 1200)
        if c.locator("dialog[open] [data-answer]").count():
            w.press("dialog[open] [data-answer]", 0, 1200)
    for tab in ("model", "picture", "wear", "options", "pack"):
        w.press(f"[data-rtab={tab}]", 0, 500)
        c.evaluate("""() => { for (const t of [...document.querySelectorAll('#right input[type=range]')].slice(0, 6)) { t.value = (+t.min + +t.max) / 2; t.dispatchEvent(new Event('input', {bubbles: true})); } }""")
        c.wait_for_timeout(700)
        w.look(tab)
    c.keyboard.press("Control+z")
    c.wait_for_timeout(800)
    w.press("[data-ltab=mine]")
    w.press("[data-project]", 0, 1000)
    w.press("#check-btn", 0, 1500)
    c.close()
