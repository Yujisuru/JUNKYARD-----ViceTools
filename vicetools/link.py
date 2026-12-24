"""The way between ViceTools and JUNKYARD: two programs of one folder, each answering on this computer only. Each writes down where it is open
(running.json, which only the player's own account can read); a mod goes over as a pack in JUNKYARD's inbox."""
from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys

from junkyard import system

from . import store

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the unpacked download


def ask(folder: str, path: str, body: dict | None = None, wait: float = 4):
    """A question to the program whose running.json is in this folder; None when it isn't open."""
    try:
        with open(os.path.join(folder, "running.json"), encoding="utf-8") as f:
            r = json.load(f)
        port = int(r["port"])
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=wait)
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), {"Cookie": f"v2g{port}={r['token']}", "X-JUNKYARD": "1"})
        a = c.getresponse()
        data = json.loads(a.read() or b"null")
        if a.status == 200:
            return data
        raise store.StoreError((data or {}).get("error") or "it didn't answer")
    except store.StoreError:
        raise
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return None


def start(name: str, *args: str) -> None:
    """Open the other program."""
    script = os.path.join(ROOT, "app", {"ViceTools": "vicetools.pyw", "JUNKYARD": "start.pyw"}[name])
    if os.environ.get("VICETOOLS_NO_START"):
        return
    if os.name == "nt":
        py = os.path.join(ROOT, "app", "python", "pythonw.exe")
        if not os.path.isfile(script) or not os.path.isfile(py):
            raise store.StoreError(f"{name} isn't in this folder. Unzip the whole download again.")
        subprocess.Popen([py, "-I", "-X", "utf8", script, *args], cwd=ROOT, close_fds=True)
    elif os.path.isfile(script):  # the download for Linux, or inside JUNKYARD.app
        subprocess.Popen([sys.executable, "-I", "-X", "utf8", script, *args], cwd=ROOT, start_new_session=True, **system.QUIET)
    else:
        subprocess.Popen([sys.executable, "-m", {"ViceTools": "vicetools", "JUNKYARD": "junkyard.app"}[name], *args], cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_vicetools(data: str, what: dict) -> dict:
    """what: {} | {"project": id} | {"item": {...}}"""
    if ask(store.home(data), "/api/show", what) is not None:
        return {"open": True, "started": False}
    os.makedirs(store.home(data), exist_ok=True)
    with open(os.path.join(store.home(data), "show.json"), "w", encoding="utf-8") as f:
        json.dump(what, f)
    start("ViceTools")
    return {"open": True, "started": True}


def send(data: str, name: str, pack: bytes) -> dict:
    """Give JUNKYARD a mod. -> {"open": whether it is open and has it already}"""
    box = os.path.join(data, "inbox")
    os.makedirs(box, exist_ok=True)
    at = os.path.join(box, name)
    with open(at + ".new", "wb") as f:
        f.write(pack)
    os.replace(at + ".new", at)
    got = ask(data, "/api/inbox", {}, wait=60)
    return {"open": got is not None}
