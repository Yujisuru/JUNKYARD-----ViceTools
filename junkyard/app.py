"""Starts the window: the local service, and Edge or Chrome showing it as a window of its own."""
from __future__ import annotations

import http.client
import json
import os
import shutil
import sys
import time
import traceback
import webbrowser

from . import project, server, system


def show(url: str, data: str) -> None:
    """Open the page as a window of its own, or in the usual browser."""
    if not system.open_window(url, data):
        webbrowser.open(url)


def already_running(data: str) -> str | None:
    """The address of a JUNKYARD (or a ViceTools) that is open with the same data folder."""
    try:
        with open(os.path.join(data, "running.json"), encoding="utf-8") as f:
            r = json.load(f)
        c = http.client.HTTPConnection("127.0.0.1", int(r["port"]), timeout=2)
        c.request("GET", "/api/ping", headers={"Cookie": f"v2g{r['port']}={r['token']}"})
        if c.getresponse().status == 200:
            return f"http://127.0.0.1:{r['port']}/open?t={r['token']}"
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        pass
    return None


def wait_for_the_page(app, window: bool = True, tick: float = 1.0) -> str:
    """Stay open for as long as the page is, and say why it ended.

    The browser's process says nothing about its window: Edge hands the window to another copy of itself when it
    updates, runs as administrator or is open already, and ends. So only the page counts. It asks something every 10
    seconds (a hidden one, at least every minute) and says goodbye when it closes. The seconds are counted here, not
    taken from the clock, so a computer that slept doesn't look like a page that went away.
    """
    seen, silent = -1, 0
    while not app.quit.wait(tick):
        if app.asked != seen:
            seen, silent = app.asked, 0
        else:
            silent += 1
        if (app.job is not None and not app.job.done) or not window:
            continue
        if app.bye and silent >= 5:
            return "its window was closed"
        if silent >= (600 if seen == 0 else 200):  # a first start of the browser can take long
            return "no window has asked anything for a while"
    return "it was told to"


def forget_the_old_name(root: str) -> None:
    """Up to 0.19 the app was called VRC2GTAVI. What that name left in the Windows folder goes: the two files that its updater looks for in a
    zip, and its own .bat. Only files that say themselves that they are ours."""
    def says(name: str, words: str) -> bool:
        try:
            with open(os.path.join(root, name), encoding="utf-8", errors="replace") as f:
                return words in f.read(4000)
        except OSError:
            return False

    stub, bat, cmd = os.path.join("app", "vrc2gtavi"), "Update VRC2GTAVI.bat", "Start VRC2GTAVI.cmd"
    try:
        if not os.path.isfile(os.path.join(root, "JUNKYARD.exe")) or time.time() - os.path.getmtime(os.path.join(root, "app", "junkyard", "__init__.py")) < 600:
            return  # just updated: that .bat may still be waiting for a key
        gone = []
        if says(os.path.join(stub, "__init__.py"), "renamed to JUNKYARD"):
            shutil.rmtree(os.path.join(root, stub))
            gone.append("VRC2GTAVI.exe")
        gone += [n for n, words in ((bat, "VRC2GTAVI - updater"), (cmd, "app\\start.pyw")) if says(n, words)]
        for n in gone:
            if os.path.isfile(os.path.join(root, n)):
                os.remove(os.path.join(root, n))
    except OSError:
        pass  # in use: the next start does it


def run(port: int = 0, window: bool = True) -> int:
    forget_the_old_name(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    data = project.data_folder()
    os.makedirs(data, exist_ok=True)
    url = already_running(data)
    if url:
        if window:
            show(url, data)
        return 0
    app = server.App(data)
    srv = server.serve(app, port)
    url = server.address(app, srv)
    mark = os.path.join(data, "running.json")
    with open(os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump({"port": srv.server_address[1], "token": app.token}, f)
    if sys.stdout:
        print(f"JUNKYARD is open at {url}\nClose its window (or press Ctrl+C here) to stop.", flush=True)
    try:
        app.log(f"JUNKYARD {server.__version__} started")
        try:
            app.inbox()
        except server.PLAIN as e:
            app.log(f"from ViceTools: {e}")
        if window:
            show(url, data)
        why = wait_for_the_page(app, window)
        app.log(f"closed: {why}")
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        if app.six is not None:
            app.six.stop()  # a garment for the next picture
        try:
            os.remove(mark)
        except OSError:
            pass
    return 0


def main() -> int:
    """For the icon: there is no console, so what goes wrong is shown in a message."""
    try:
        return run()
    except Exception as e:  # noqa: BLE001
        text = f"JUNKYARD couldn't start: {e}"
        try:
            with open(os.path.join(project.data_folder(), "log.txt"), "a", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except OSError:
            pass
        system.say("JUNKYARD", text)
        return 1
