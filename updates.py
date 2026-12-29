"""Newer versions of Game-Shelf, from its releases on GitHub.

The page asks once when it opens, unless that's turned off. Nothing is downloaded until the user agrees. A download has to have the
size and SHA-256 fingerprint GitHub gives for it. Then the server ends with the code RESTART, which tells the window (standalone\\Main.cs)
to put the new exe in place of the old one and open it. Without that window, the page only links to the release.
"""
import hashlib
import json
import os
import re
import shutil
import threading
import urllib.request

import logs
import web

REPO = "davidasheets/game-shelf"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases"
NAME = "Game-Shelf.exe"
FOLDER = os.path.join(os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "update")
READY = os.path.join(FOLDER, NAME)  # Main.cs looks for it here
RESTART = 5  # Main.cs knows this number too
MOST = 200_000_000
MOST_NOTES = 20_000  # characters

lock = threading.Lock()  # held while downloading
state = {"done": 0, "total": 0, "stop": False}
restart = False


class UpdateError(Exception):
    """What went wrong, in words for the user."""


def numbers(version):
    """(1, 2, 0) for 1.2.0, or None for anything else."""
    return tuple(map(int, version.split("."))) if isinstance(version, str) and re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version, re.A) else None


def request(url, **headers):
    return urllib.request.Request(url, headers={"User-Agent": "game-shelf", **headers})


def latest():
    """The newest release: {"version", "notes", "url", "size", "sha256"}. The last three are None if it has no exe that can be checked."""
    try:
        with web.urlopen(request(LATEST, Accept="application/vnd.github+json"), timeout=15) as reply:
            release = json.loads(reply.read(5_000_000))
        version = release["tag_name"].removeprefix("v")
        if not numbers(version):
            raise ValueError("an unknown kind of version")
        notes = release.get("body")
        found = {"version": version, "notes": notes[:MOST_NOTES] if isinstance(notes, str) else "", "url": None, "size": None, "sha256": None}
        for a in release["assets"]:
            size, digest = a["size"], str(a.get("digest"))
            if (a["name"] == NAME and a["browser_download_url"] == f"{RELEASES}/download/v{version}/{NAME}" and type(size) is int and 0 < size <= MOST
                    and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
                found.update(url=a["browser_download_url"], size=size, sha256=digest.partition(":")[2])
        return found
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as e:
        logs.note(f"Looking for a new version failed: {type(e).__name__}: {e}")
        raise UpdateError("GitHub couldn't be asked for the latest version. Check your internet connection and try again.") from e


def check(current, in_window):
    found = latest()
    return {"current": current, "version": found["version"], "notes": found["notes"], "newer": numbers(found["version"]) > numbers(current),
            "canInstall": bool(in_window and found["url"]), "page": f"{RELEASES}/tag/v{found['version']}"}


def download(current, version):
    """Get the new exe ready. version is the one the user agreed to."""
    if not lock.acquire(blocking=False):
        raise UpdateError("The new version is already being downloaded.")
    try:
        state.update(done=0, total=0, stop=False)
        found = latest()
        if found["version"] != version or not found["url"] or not numbers(version) > numbers(current):
            raise UpdateError("The latest version has changed. Check for updates again.")
        state["total"] = found["size"]
        shutil.rmtree(FOLDER, ignore_errors=True)
        os.makedirs(FOLDER, exist_ok=True)
        part, seen = READY + ".part", hashlib.sha256()
        try:
            with web.urlopen(request(found["url"]), timeout=30) as reply, open(part, "wb") as f:
                while piece := reply.read(256 * 1024):
                    if state["stop"]:
                        raise UpdateError("The update was canceled.")
                    state["done"] += len(piece)
                    if state["done"] > found["size"]:
                        break
                    seen.update(piece)
                    f.write(piece)
            if state["done"] != found["size"] or seen.hexdigest() != found["sha256"]:
                raise UpdateError("The download is damaged or incomplete, so it wasn't used. Try again.")
            os.replace(part, READY)
        except OSError as e:
            logs.note(f"Downloading the new version failed: {type(e).__name__}: {e}")
            raise UpdateError(f"The new version couldn't be downloaded ({e}). Your version is unchanged.") from e
    except UpdateError:
        shutil.rmtree(FOLDER, ignore_errors=True)
        raise
    finally:
        lock.release()
