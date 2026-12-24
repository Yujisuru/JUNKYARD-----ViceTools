"""Get what the downloads are put together from: python tools/get_parts.py <folder> windows linux mac

Python itself, numpy, scipy, Pillow and mmh3 for each system, and the tool that gives the Mac apps their (ad-hoc) signature. Each comes from
its own project's page, and tools/parts.json says from where and with which SHA-256: a file that doesn't match stops the build. Needs the
module zstandard for the Windows parts.
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

LICENCES = ("https://github.com/astral-sh/python-build-standalone", "18e199f85c9f76a7071cea165cb54b842e8bfad5")


def get(url: str, sha: str) -> bytes:
    for last in (False, False, True):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "JUNKYARD-build"}), timeout=300) as r:
                b = r.read()
            break
        except OSError:
            if last:
                raise
    if hashlib.sha256(b).hexdigest() != sha:
        sys.exit(f"{url} isn't the file that tools/parts.json knows (its SHA-256 is {hashlib.sha256(b).hexdigest()})")
    return b


def main(to: str, *systems: str) -> None:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "parts.json"), encoding="utf-8") as f:
        rows = json.load(f)
    for system in systems:
        for name, (url, sha) in rows[system].items():
            b, at = get(url, sha), os.path.join(to, system, *name.split("/"))
            os.makedirs(os.path.dirname(at), exist_ok=True)
            print(f"{system}: {os.path.basename(at)}, {len(b) / 1e6:.1f} MB", flush=True)
            if name.endswith(".conda"):  # a zip with two packed folders in it: the files, and what is known about them
                import zstandard
                with zipfile.ZipFile(io.BytesIO(b)) as z:
                    for n in z.namelist():
                        if n.endswith(".tar.zst"):
                            with tarfile.open(fileobj=zstandard.ZstdDecompressor().stream_reader(io.BytesIO(z.read(n))), mode="r|") as t:
                                t.extractall(at[:-len(".conda")], filter="data")
            elif name == "rcodesign.tar.gz":
                with tarfile.open(fileobj=io.BytesIO(b)) as t:
                    i = next(i for i in t if i.name.endswith("/rcodesign"))
                    with open(at[:-len(".tar.gz")], "wb") as f:
                        f.write(t.extractfile(i).read())
                os.chmod(at[:-len(".tar.gz")], 0o755)
            else:
                with open(at, "wb") as f:
                    f.write(b)
    if set(systems) & {"linux", "mac"}:
        at = os.path.join(to, "licences")
        if not os.path.isdir(at):
            subprocess.run(["git", "init", "-q", at], check=True)
            subprocess.run(["git", "-C", at, "fetch", "-q", "--depth", "1", *LICENCES], check=True)
            subprocess.run(["git", "-C", at, "checkout", "-q", "FETCH_HEAD"], check=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
