"""Start a download as a player does, and see that it works: python tools/check_download.py <the unpacked JUNKYARD folder>

Opens JUNKYARD and ViceTools with their own start files, brings in a small outfit, cuts a top and a skirt (which takes every library that
is in the package), and closes both. .github/workflows/downloads.yml runs it on real Windows, Linux and Macs. Python's own library is enough.
"""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def start(folder: str, name: str, env: dict) -> None:
    if os.name == "nt":
        subprocess.Popen([os.path.join(folder, name + ".exe")], cwd=folder, env=env)
    elif sys.platform == "darwin":  # the program inside the app: "open" would not hand over the data folder of this test
        subprocess.run([os.path.join(folder, name + ".app", "Contents", "MacOS", name)], env=env, check=True, timeout=120)
    else:
        subprocess.Popen([os.path.join(folder, name)], cwd=folder, env=env, start_new_session=True)


def why() -> None:
    """Start it once more, in sight, for what it says itself."""
    app = os.path.join(sys.argv[1], "JUNKYARD.app", "Contents", "Resources", "app") if sys.platform == "darwin" else os.path.join(sys.argv[1], "app")
    py = os.path.join(app, "python", *(("python.exe",) if os.name == "nt" else ("bin", "python3.12")))
    for words in (["-c", "import sys, platform; print(sys.version, platform.platform(), platform.machine())"], ["-c", "import numpy, scipy.sparse.linalg, scipy.spatial, scipy.ndimage, PIL.Image, mmh3; print('libraries')"],
                  [os.path.join(app, "start.pyw"), "--version"], [os.path.join(app, "start.pyw")]):
        try:
            r = subprocess.run([py, "-I", "-X", "utf8", *words], capture_output=True, timeout=25, env={**os.environ, "JUNKYARD_DATA": tempfile.mkdtemp()})
            print("  tried", words[-1][:60], "->", r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")[-2500:], flush=True)
        except (OSError, subprocess.TimeoutExpired) as e:
            print("  tried", words[-1][:60], "->", type(e).__name__, str(getattr(e, "stdout", "") or e)[-1500:], str(getattr(e, "stderr", "") or "")[-2500:], flush=True)


class Page:
    def __init__(self, at: str, wait: int = 90):
        end = time.time() + wait
        while time.time() < end:
            try:
                with open(os.path.join(at, "running.json"), encoding="utf-8") as f:
                    self.r = json.load(f)
                return
            except (OSError, ValueError):
                time.sleep(0.5)
        why()
        log = os.path.join(at, "log.txt")
        sys.exit("it didn't open" + (":\n" + open(log, encoding="utf-8", errors="replace").read()[-3000:] if os.path.exists(log) else ", and wrote no log"))

    def ask(self, path: str, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.r["port"], timeout=600)
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), {"Cookie": f"v2g{self.r['port']}={self.r['token']}", "X-JUNKYARD": "1"})
        a = c.getresponse()
        got = a.read()
        if a.status != 200:
            sys.exit(f"{path}: {a.status} {got[:500]!r}")
        return json.loads(got) if got[:1] in b"{[n" else got


def main(folder: str) -> None:
    folder, t = os.path.abspath(folder), time.time()
    data = tempfile.mkdtemp(prefix="junkyard-check-")
    env = {**os.environ, "JUNKYARD_DATA": data}
    start(folder, "JUNKYARD", env)
    j = Page(data)
    st = j.ask("/api/state")
    print(f"JUNKYARD {st['version']} for {st['system']} is open after {time.time() - t:.0f} s")
    got = j.ask("/api/import", {"path": os.path.join(HERE, "..", "tests", "data", "vrc", "Outfit.fbx")})
    print("brought in:", [o["name"] for o in got["state"]["outfits"]])
    if tuple(int(x) for x in st["version"].split(".")[:2]) >= (0, 24):  # older releases can be checked with this too
        cyber = os.path.join(HERE, "..", "tests", "data", "cyber")  # made up for the tests: it needs the library that unpacks, and on Windows and a Mac their own tar
        got = j.ask("/api/import", {"path": os.path.join(cyber, "neon_set.archive" if sys.platform == "linux" else "Neon Bomber-21110-1-2-1755000000.rar")})
        pieces = j.ask("/api/outfit?id=" + got["outfits"][0]["id"])["pieces"]
        print("and a Cyberpunk 2077 mod:", got["outfits"][0]["name"], [(p["name"], p["slot"], len(p["materials"][0]["paints"])) for p in pieces])
        if [p["name"] for p in pieces] != ["Neon jacket"]:
            sys.exit("that isn't what is in it")
    print(j.ask("/api/report")["text"].splitlines()[0])
    start(folder, "ViceTools", env)
    v = Page(os.path.join(data, "ViceTools"))
    for kind in ("top", "skirt"):
        t = time.time()
        p = v.ask("/api/new", {"what": "pattern", "kind": kind, "who": "lucia"})["project"]
        n = v.ask(f"/api/save?what=glb&id={p['id']}") if False else p
        print(f"ViceTools cut a {kind} in {time.time() - t:.0f} s:", {k: n["parts"][0].get(k) for k in ("points", "triangles")} if n.get("parts") else sorted(n))
    v.ask("/api/quit", {})
    j.ask("/api/quit", {})
    print("both work, and closed")
    if sys.platform == "darwin":  # and by a double-click, which goes through the Finder's way of opening apps
        time.sleep(3)
        for name, at in (("ViceTools", "ViceTools"), ("JUNKYARD", "")):
            subprocess.run(["/usr/bin/open", os.path.join(folder, name + ".app")], check=True, timeout=120)
            p = Page(os.path.join(os.path.expanduser("~/Library/Application Support/JUNKYARD"), at))
            time.sleep(12)
            seen = subprocess.run(["/bin/ps", "-axww", "-o", "command="], capture_output=True).stdout.decode("utf-8", "replace")
            window = next((x.split(".app/")[0].split("/")[-1] for x in seen.splitlines() if f"--app=http://127.0.0.1:{p.r['port']}" in x and "Helper" not in x), "none of its own")
            print(f"{name}.app opened by a double-click: {p.ask('/api/state')['version']}, its window: {window}")
            subprocess.run(["/usr/sbin/screencapture", "-x", f"{name}.png"], timeout=60)
            p.ask("/api/quit", {})


if __name__ == "__main__":
    main(sys.argv[1])
