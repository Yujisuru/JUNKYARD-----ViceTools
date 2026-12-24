"""Starts ViceTools: the local service, and Edge or Chrome showing it as a window of its own, as JUNKYARD does."""
from __future__ import annotations

import json
import os
import sys
import traceback

from junkyard import app as shared, project, system

from . import server, store


def run(port: int = 0, window: bool = True) -> int:
    data = project.data_folder()
    mine = store.home(data)
    os.makedirs(mine, exist_ok=True)
    url = shared.already_running(mine)
    if url:
        if window:
            shared.show(url, mine)
        return 0
    app = server.App(data)
    srv = server.serve(app, port)
    url = server.address(app, srv)
    mark = os.path.join(mine, "running.json")
    with open(os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump({"port": srv.server_address[1], "token": app.token}, f)
    if sys.stdout:
        print(f"ViceTools is open at {url}\nClose its window (or press Ctrl+C here) to stop.", flush=True)
    try:
        app.log(f"ViceTools {server.__version__} started")
        if window:
            shared.show(url, mine)
        app.log(f"closed: {shared.wait_for_the_page(app, window)}")
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        app.close()
        try:
            os.remove(mark)
        except OSError:
            pass
    return 0


def main(args: list[str] | None = None) -> int:
    try:
        return run(window="--no-window" not in (args or []))
    except Exception as e:  # noqa: BLE001  (there is no console: what goes wrong is shown in a message)
        text = f"ViceTools couldn't start: {e}"
        try:
            with open(os.path.join(store.home(project.data_folder()), "log.txt"), "a", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except OSError:
            pass
        system.say("ViceTools", text)
        return 1
