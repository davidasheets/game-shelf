"""The log of a copy without a console: log.txt, and log-previous.txt from the start before."""
import os
import sys
import threading
import traceback

MOST = 1_000_000  # bytes
FULL = "\nThe log is full, so nothing more is added until Game-Shelf starts again.\n"
lock = threading.Lock()
said = set()  # what was logged already


class Log:
    """A text file that stops growing at MOST bytes."""

    def __init__(self, path):
        try:
            os.replace(path, os.path.join(os.path.dirname(path), "log-previous.txt"))
        except OSError:
            pass  # there's none yet, or another copy is writing to it; then this adds to it
        self.file = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
        self.left = MOST - os.path.getsize(path)

    def write(self, text):
        with lock:
            if self.left > 0:
                self.left -= len(text.encode("utf-8", "replace"))
                self.file.write(text if self.left > 0 else FULL)
        return len(text)

    def flush(self):
        self.file.flush()


def note(text, about=None):
    """Print something once, however often it happens again. about: what makes it the same thing, if that's not the whole text."""
    with lock:
        if (about or text) in said or len(said) >= 500:
            return
        said.add(about or text)
    print(text, file=sys.stderr, flush=True)


def problem():
    """Print the error being handled, with where it happened."""
    note(traceback.format_exc())
