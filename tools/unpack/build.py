"""Build the unpacker for every system: python tools/unpack/build.py [out]   (out: junkyard/native)

Needs Rust's cargo and rustc (CARGO, RUSTC) with the standard libraries of the targets below (`rustup target add ...`, or conda-forge's rust-std-*
packages), mingw-w64 for Windows, and zig (ZIG="python3 -m ziglang") to link for the others."""
import os
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS = {"x86_64-pc-windows-gnu": ("", "unpack_win64.dll"), "x86_64-unknown-linux-gnu": ("x86_64-linux-gnu.2.17", "libunpack_linux64.so"), "aarch64-unknown-linux-gnu": ("aarch64-linux-gnu.2.17", "libunpack_linux_arm64.so"),
           "aarch64-apple-darwin": ("aarch64-macos.11.0 -Wl,-headerpad,0x1000", ""), "x86_64-apple-darwin": ("x86_64-macos.11.0 -Wl,-headerpad,0x1000", "")}  # room for a signature

# zig knows neither of the two options that are left out here; without them the library only offers a few more names
LINK = """#!/bin/sh
skip=
for a do
  shift
  if [ -n "$skip" ]; then skip=; continue; fi
  case $a in *fix-cortex*) ;; -Wl,-exported_symbols_list) skip=1 ;; *) set -- "$@" "$a" ;; esac
done
exec {zig} cc -target {where} "$@"
"""


def fat(arm: bytes, intel: bytes) -> bytes:
    """One Mac library for both kinds of processor."""
    rows, at = [], 1 << 14
    for cpu, sub, d in ((0x01000007, 3, intel), (0x0100000C, 0, arm)):
        rows.append((cpu, sub, at, len(d), 14))
        at = (at + len(d) + (1 << 14) - 1) >> 14 << 14
    out = bytearray(struct.pack(">II", 0xCAFEBABE, 2) + b"".join(struct.pack(">5I", *r) for r in rows))
    for (_c, _s, spot, _n, _a), d in zip(rows, (intel, arm)):
        out += bytes(spot - len(out)) + d
    return bytes(out)


def main(out: str) -> None:
    cargo, zig = shlex.split(os.environ.get("CARGO") or "cargo"), os.environ.get("ZIG") or "python3 -m ziglang"
    made = {}
    with tempfile.TemporaryDirectory() as t:
        for target, (where, name) in TARGETS.items():
            env = {**os.environ, "CARGO_TARGET_DIR": os.path.join(t, "target"), "RUSTFLAGS": f"--remap-path-prefix={os.path.expanduser('~')}=/home --remap-path-prefix={HERE}=/unpack"}
            key = "CARGO_TARGET_" + target.upper().replace("-", "_") + "_LINKER"
            if where:
                link = os.path.join(t, "link-" + target)
                with open(link, "w", encoding="utf-8") as f:
                    f.write(LINK.format(zig=zig, where=where))
                os.chmod(link, os.stat(link).st_mode | stat.S_IXUSR)
                env[key] = link
            else:
                env[key] = "x86_64-w64-mingw32-gcc"
                env["RUSTFLAGS"] += " -C target-feature=+crt-static -C link-arg=-Wl,--no-insert-timestamp"  # the same source, the same file
            subprocess.run([*cargo, "build", "--release", "--locked", "--target", target], cwd=HERE, env=env, check=True)
            at = os.path.join(t, "target", target, "release")
            made[target] = next(os.path.join(at, f) for f in ("junkyard_unpack.dll", "libjunkyard_unpack.so", "libjunkyard_unpack.dylib") if os.path.isfile(os.path.join(at, f)))
            if name:
                shutil.copy(made[target], os.path.join(out, name))
        with open(made["aarch64-apple-darwin"], "rb") as a, open(made["x86_64-apple-darwin"], "rb") as b, open(os.path.join(out, "libunpack_mac.dylib"), "wb") as f:
            f.write(fat(a.read(), b.read()))
        os.chmod(os.path.join(out, "libunpack_mac.dylib"), 0o755)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "..", "junkyard", "native"))
