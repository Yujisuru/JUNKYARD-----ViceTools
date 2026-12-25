# Helping out

**Found a problem?** Open an issue with the help report (Setup, "Copy a help report"), a picture, and what you expected to see. Name the outfit and
where it is from, but don't attach its files: they belong to its creator.

**Want to change the code?**

1. Python 3.10 or newer. `pip install -e .[test]`, then `junkyard` or `vicetools`.
2. `python -m pytest` runs the tests. They need no game: `tests/fake_game.py` makes a small pretend one. Tests that need Blender, Wine or mingw-w64 are
   skipped where those are missing. For Blender set `JUNKYARD_BLENDER`.
3. For a bug, add a test that fails without your change.

**Where things are**

| | |
|---|---|
| `junkyard/` | The app: reading outfits (`source.py`, `fbx.py`, `unitypkg.py`, `dbpf.py`, `red.py` and `locker.py` for Cyberpunk 2077), fitting (`fitting.py`, `deform.py`, `cover.py`), writing garments (`part.py`, `kits.py`, `build.py`), the service behind the window (`server.py`) |
| `junkyard/web/` | Its window. Plain JavaScript modules and three.js, no build step |
| `vicetools/` | The workshop: patterns, mesh tools, fabrics, projects, packs, and its window |
| `tools/windows/` | The launcher, the updater, and the two small C programs that go into the game's mods folder |
| `junkyard/system.py`, `wine.py` | What Windows, Linux and a Mac do differently; where the launchers are inside Wine and Proton prefixes |
| `tools/unpack/` | The small Rust library that unpacks Cyberpunk 2077 archives; `build.py` there makes it for every system |
| `tools/linux/`, `tools/mac/` | What starts it there; `tools/make_unix.py` puts those downloads together |
| `tests/` | The tests and the pretend game |

**Publishing a new version** (for whoever keeps this repository)

1. Give it a new number in `junkyard/__init__.py` and `pyproject.toml`, and say what is new at the top of `CHANGELOG.md`.
2. On GitHub: **Actions**, **Publish**, **Run workflow**. GitHub builds the three downloads, opens them on Windows, Linux and Mac, makes the release with them, and lets an older
   copy update itself from it. If a step fails, nothing is published. "Only try it" does everything but publish.

It never runs by itself, and a version can be published once. `publish.yml` and `packages.yml` in `.github/workflows` say each step; `tools/parts.json` lists every part from elsewhere
with its address and SHA-256.

**What can't go in**

- Files, pictures or models of GTA VI, The Sims 4, Cyberpunk 2077, or an outfit that isn't yours to share.
- Code without a licence that fits GPL-3.0-or-later. Say in `CREDITS.md` where an idea or a format came from.
- Anything about children's bodies. The app refuses those models, and that stays.
- Changes to the lines that credit Save Garage and Astra XO: their licences ask for them word for word (`NOTICE-SaveGarage.txt`, `NOTICE-AstraXO.txt`).

By sending a change you agree that it is under GPL-3.0-or-later.
