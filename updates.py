"""Newer versions of Game-Shelf, from its releases on GitHub.

The page asks once when it opens, unless that's turned off. Nothing is downloaded until the user agrees. A download has to have the
size and SHA-256 fingerprint GitHub gives for it, and comes with a signature file. Whether that signature is real is for the exe to say,
right before it's replaced (standalone\\Signed.cs); here it only has to be about this version and this file. Then the server ends with the code RESTART, which tells the window (standalone\\Main.cs)
to put the new exe in place of the old one and open it. Without that window, the page only links to the release.
"""
import hashlib
import os
import re
import shutil
import threading
import urllib.error
import urllib.request

import datafiles
import logs
import web

REPO = "davidasheets/game-shelf"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
FORMAT = "2026-03-10"  # the version of GitHub's answers that this was written for
RELEASES = f"https://github.com/{REPO}/releases"
NAME = "Game-Shelf.exe"
FOLDER = os.path.join(os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "update")
READY = os.path.join(FOLDER, NAME)  # Main.cs looks for it here
RESTART = 5  # Main.cs knows this number too
MOST = 200_000_000
MOST_SIGNATURE = 4096
SIGNED = re.compile(rb"Game-Shelf update\nversion: ([0-9.]+)\nsha256: ([0-9a-f]{64})\nalgorithm: rsa-3072-pss-sha256\nsignature: [A-Za-z0-9+/]{512}\n")
MOST_NOTES = 20_000  # characters

lock = threading.Lock()  # held while downloading
state = {"done": 0, "total": 0, "stop": False}
restart = False


class UpdateError(Exception):
    """What went wrong, in words for the user."""


class NotUnderstood(UpdateError):
    """GitHub answered, but not in a form that's known here."""


def numbers(version):
    """(1, 2, 0) for 1.2.0, or None for anything else."""
    return tuple(map(int, version.split("."))) if isinstance(version, str) and re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version, re.A) else None


def request(url, **headers):
    return urllib.request.Request(url, headers={"User-Agent": "game-shelf", **headers})


def latest():
    """The newest release, as ask_latest gives it. Once GitHub drops the format named here, it's asked for whichever
    it gives by default, which may still have what's needed."""
    try:
        return ask_latest(**{"X-GitHub-Api-Version": FORMAT})
    except NotUnderstood as e:
        logs.note(f"{e} Asking for its default format instead of {FORMAT}.")
        return ask_latest()


def ask_latest(**headers):
    """{"version", "notes", "exe", "signature"}. The last two are {"url", "size", "sha256"}, or None if there's no such file that can be checked."""
    try:
        with web.urlopen(request(LATEST, Accept="application/vnd.github+json", **headers), timeout=15) as reply:
            release = datafiles.parsed(reply.read(5_000_000))
        version = release["tag_name"].removeprefix("v")
        if not numbers(version):
            raise ValueError("an unknown kind of version")
        notes = release.get("body")
        found = {"version": version, "notes": notes[:MOST_NOTES] if isinstance(notes, str) else "", "exe": None, "signature": None}
        for a in release["assets"]:
            size, digest = a["size"], str(a.get("digest"))
            for kind, name, most in (("exe", NAME, MOST), ("signature", NAME + ".sig", MOST_SIGNATURE)):
                if (a["name"] == name and a["browser_download_url"] == f"{RELEASES}/download/v{version}/{name}" and type(size) is int and 0 < size <= most
                        and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
                    found[kind] = {"url": a["browser_download_url"], "size": size, "sha256": digest.partition(":")[2]}
        return found
    except (ValueError, LookupError, TypeError, AttributeError) as e:
        logs.note(f"Looking for a new version failed: {type(e).__name__}: {e}")
        raise NotUnderstood("GitHub's answer about the latest version wasn't understood.") from e
    except OSError as e:
        logs.note(f"Looking for a new version failed: {type(e).__name__}: {e}")
        if isinstance(e, urllib.error.HTTPError) and e.code in (400, 406, 410, 415, 422):  # it no longer takes this kind of request
            raise NotUnderstood("GitHub's answer about the latest version wasn't understood.") from e
        raise UpdateError("GitHub couldn't be asked for the latest version. Check your internet connection and try again.") from e


def check(current, in_window):
    found = latest()
    return {"current": current, "version": found["version"], "notes": found["notes"], "newer": numbers(found["version"]) > numbers(current),
            "canInstall": bool(in_window and found["exe"] and found["signature"]), "signed": bool(found["signature"]), "page": f"{RELEASES}/tag/v{found['version']}"}


def fetch(part, path):
    """Save one file of the release, if it's exactly the one GitHub describes. state["done"] counts along."""
    seen, size = hashlib.sha256(), 0
    with web.urlopen(request(part["url"]), timeout=30) as reply, open(path + ".part", "wb") as f:
        while piece := reply.read(256 * 1024):
            if state["stop"]:
                raise UpdateError("The update was canceled.")
            size += len(piece)
            state["done"] += len(piece)
            if size > part["size"]:
                break
            seen.update(piece)
            f.write(piece)
    if size != part["size"] or seen.hexdigest() != part["sha256"]:
        raise UpdateError("The download is damaged or incomplete, so it wasn't used. Try again.")
    os.replace(path + ".part", path)


def download(current, version):
    """Get the new exe ready. version is the one the user agreed to."""
    if not lock.acquire(blocking=False):
        raise UpdateError("The new version is already being downloaded.")
    try:
        state.update(done=0, total=0, stop=False)
        found = latest()
        if found["version"] != version or not found["exe"] or not found["signature"] or not numbers(version) > numbers(current):
            raise UpdateError("The latest version has changed. Check for updates again.")
        state["total"] = found["exe"]["size"] + found["signature"]["size"]
        shutil.rmtree(FOLDER, ignore_errors=True)
        os.makedirs(FOLDER, exist_ok=True)
        try:
            fetch(found["signature"], READY + ".sig")
            with open(READY + ".sig", "rb") as f:
                signed = SIGNED.fullmatch(f.read())
            if not signed or (signed[1].decode(), signed[2].decode()) != (version, found["exe"]["sha256"]):
                raise UpdateError("The new version isn't signed the way it should be, so it wasn't downloaded. Your version is unchanged.")
            fetch(found["exe"], READY)
        except OSError as e:
            logs.note(f"Downloading the new version failed: {type(e).__name__}: {e}")
            raise UpdateError(f"The new version couldn't be downloaded ({e}). Your version is unchanged.") from e
    except UpdateError:
        shutil.rmtree(FOLDER, ignore_errors=True)
        raise
    finally:
        lock.release()
