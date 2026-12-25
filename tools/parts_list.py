"""app/files.txt of a download: every file in it with its size and SHA-256. The updater and the start file see by it whether a file is missing, which
an antivirus or an unzip program can cause."""
import hashlib
import os

NAME = "app/files.txt"


def write(top: str) -> None:
    rows = []
    for r, _, fs in os.walk(top):
        for f in fs:
            at = os.path.join(r, f)
            n = os.path.relpath(at, top).replace(os.sep, "/")
            if n != NAME:
                with open(at, "rb") as x:
                    b = x.read()
                rows.append(f"{len(b)} {hashlib.sha256(b).hexdigest()} {n}")
    with open(os.path.join(top, *NAME.split("/")), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(sorted(rows, key=lambda x: x.split(" ", 2)[2])) + "\n")
