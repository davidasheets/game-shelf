"""How long the requests of the online look-ups usually take on this PC, for saying how long a look-up will take.

Only requests that a look-up makes anyway are timed. Most of that time is the delay of each one, so the speed of the connection
says little, and testing it would be a request nobody asked for. app.py saves these with the unfinished look-ups.
"""
import contextlib
import threading
import time

# Seconds for one request of each kind until this PC has its own: two to three times what it took on a fast connection in December 2026.
FIXED = {"list": 10, "search": .45, "items": 1, "files": .48, "names": 1.5}
ENOUGH = 5  # requests before the time measured here is used
RECENT = 50  # about how many the average goes back, so that it follows a new connection
MARGIN = 1.25  # better to be done early than late
LONGEST = 600

lock = threading.Lock()
usual = {}  # {kind: [seconds on average, how many that's from]}


def add(kind, seconds):
    with lock:
        average, count = usual.get(kind, (seconds, 0))
        if count >= ENOUGH:
            seconds = min(seconds, average * 4)  # one that hung says little about the next ones
        count = min(count + 1, RECENT)
        usual[kind] = [average + (min(seconds, LONGEST) - average) / count, count]


@contextlib.contextmanager
def timed(kind):
    """For "with", around one request. It isn't counted when it fails, such as when a site asks for fewer requests, nor without a kind."""
    began = time.perf_counter()
    yield
    if kind:
        add(kind, time.perf_counter() - began)


def seconds(kind):
    """How long to expect one to take."""
    average, count = usual.get(kind, (0, 0))
    return average * MARGIN if count >= (1 if kind == "list" else ENOUGH) else FIXED[kind]  # the list is one big download


def saved():
    with lock:
        return {kind: {"seconds": round(average, 4), "count": count} for kind, (average, count) in usual.items()}


def load(found):
    """What saved() gave, from a file. Anything that can't be right is left out."""
    usual.clear()
    for kind in FIXED:
        one = found.get(kind) if isinstance(found, dict) else None
        average, count = (one.get("seconds"), one.get("count")) if isinstance(one, dict) else (None, None)
        if type(average) in (int, float) and 0 < average <= LONGEST and type(count) is int and 0 < count <= RECENT:
            usual[kind] = [average, count]
