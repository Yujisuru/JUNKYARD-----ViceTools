"""Starts ViceTools from the unpacked download."""
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
try:
    from vicetools.app import main
    os._exit(main(sys.argv[1:]))  # at once: a library's leftover thread must not keep a closed app running
except ImportError as e:
    text = f"A part of ViceTools is missing ({e}). Unpack the download again, the whole folder."
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "ViceTools", 0x10)
    else:
        print(text, file=sys.stderr)
    sys.exit(1)
