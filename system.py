"""The part of Game-Shelf that depends on the operating system. For now that's only Windows, in windows.py."""
import sys

if sys.platform == "win32":
    from windows import *
else:
    sys.exit("Game-Shelf only works on Windows for now.")
