"""Starts JUNKYARD from the unpacked download."""
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
try:
    if len(sys.argv) > 1:  # Start JUNKYARD.cmd passes commands on
        from junkyard.cli import main
        sys.exit(main(sys.argv[1:]))
    from junkyard.app import main
    os._exit(main())  # at once: a library's leftover thread must not keep a closed app running
except ImportError as e:
    text = f"A file of JUNKYARD is missing here ({e}).\n\nRun \"Update JUNKYARD" + (".bat" if os.name == "nt" else "") + "\" in the same folder: it gets the missing files again. Your mods and settings stay."
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "JUNKYARD", 0x10)
    else:
        print(text, file=sys.stderr)
    sys.exit(1)
