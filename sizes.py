"""How much room a game needs before it's installed.

Steam keeps this for every game (see stores.py). Epic's launcher writes it in its log once you've looked at a game
there. GOG publishes a small file per game, which is fetched only when the user asks.
"""
import glob
import gzip
import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor

import datafiles
import logs
import saves
import stores
import web

FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "install-sizes.json")

lock = threading.Lock()
table = {"gog": {}, "epic": {}}  # epic: {name: bytes}
# gog: {number: [address of the file, bytes, add-ons counted, add-ons not owned then]}
state = {"running": False, "done": 0, "total": 0, "message": "", "error": ""}


class LookupFailed(Exception):
    pass


def load():
    try:
        data = datafiles.load(FILE)
        for store in table:
            if isinstance(data.get(store), dict):
                table[store] = data[store]
    except (OSError, ValueError, AttributeError):
        pass  # nothing saved yet, or damaged: it can all be fetched again


def save():
    with lock:
        datafiles.save(FILE, table, indent=0)


def note_epic():
    """Keep the sizes in Epic's logs, which it deletes after a while."""
    try:
        found = {}
        logs = glob.glob(os.path.join(stores.epic_root() or "", "logs", "EpicGamesLauncher_*.log"))
        for path in sorted(logs, key=os.path.getmtime):
            with open(path, "rb") as f:
                for name, size in re.findall(rb"ManifestSizesComputed app_id=\S*:(\S+) bytes=\d+ total_bytes=(\d+)", f.read()):
                    if int(size):
                        found[name.decode("ascii", "replace")] = int(size)
        if any(table["epic"].get(k) != v for k, v in found.items()):
            table["epic"] = {**table["epic"], **found}
            save()
    except (OSError, ValueError):
        pass


def add_to(listed):
    """Fill in "installSize" for the games sent to the page. "sizeFrom" names the store of another copy it was taken from."""
    known = {}
    for g in listed:
        store, _, number = g["id"].partition(":")
        size = g.get("installSize")
        if store == "gog":
            size = (table["gog"].get(number) or [None, None])[1]
        elif store == "epic":
            size = table["epic"].get(number)
        g["installSize"], g["sizeFrom"] = size or None, None
        if size:
            known.setdefault(saves.title_key(g["title"]), (size, store))
    for g in listed:
        if not g["installSize"]:
            g["installSize"], g["sizeFrom"] = known.get(saves.title_key(g["title"]), (None, None))


def newest_build(record):
    """The address of the details of GOG's current Windows version of a game."""
    builds = [b for b in record.get("items") or [] if b.get("os") == "windows" and not b.get("branch")]
    if not builds:
        return None
    build = max(builds, key=lambda b: b.get("date_published") or "")
    url = (build.get("urls") or [{}])[0].get("url") or build.get("link") or ""
    parts = urllib.parse.urlsplit(url)
    safe = parts.scheme == "https" and (parts.hostname or "").endswith((".gog.com", ".gcdn.co"))
    return url if safe else None


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "game-shelf"})
    for wait in (1, 4, None):
        try:
            with web.urlopen(request, timeout=20) as reply:
                data = reply.read(20_000_000)
            for unpack in (zlib.decompress, gzip.decompress, bytes):
                try:
                    return json.loads(unpack(data))
                except (OSError, ValueError, zlib.error):
                    pass
            return None
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise LookupFailed("GOG asked for fewer requests. Try again in a few minutes.")
            if e.code == 404:
                return None
        except OSError:
            pass
        if wait:
            time.sleep(wait)
    raise LookupFailed("GOG couldn't be reached.")


def products_of(part, number):
    return [str(part["productId"])] if part.get("productId") else [str(i) for i in part.get("gameIDs") or [number]]


def add_ons(details, number):
    parts = (details.get("product") or details).get("depots") or []
    return {p for part in parts for p in products_of(part, number)} - {number}


def current(number, link, owned):
    """Whether the saved size still holds: the same version of the game, and the same add-ons owned."""
    saved = table["gog"].get(number) or []
    return len(saved) == 4 and saved[0] == link and owned.issuperset(saved[2]) and owned.isdisjoint(saved[3])


def total(details, number, owned):
    """Add up the parts that a 64-bit English install gets, with the add-ons the user owns."""
    size = 0
    for part in (details.get("product") or details).get("depots") or []:
        products = products_of(part, number)
        languages = {str(x).lower() for x in part.get("languages") or ["*"]}
        if (part.get("size") and (number in products or owned.intersection(products))
                and languages & {"*", "en", "en-us", "english", "neutral"}
                and "64" in (part.get("osBitness") or ["64"])
                and "Windows" in (part.get("systems") or ["Windows"])):
            size += int(part["size"])
    return size


def look_up(numbers):
    try:
        db = stores.open_galaxy()
        try:
            links = {str(n): newest_build(json.loads(m)) for n, m in db.execute("SELECT productId, manifest FROM Builds")}
            owned = {k[4:] for k, in db.execute("SELECT DISTINCT releaseKey FROM LibraryReleases WHERE releaseKey LIKE 'gog\\_%' ESCAPE '\\'")}
        finally:
            db.close()
    except (sqlite3.Error, ValueError, stores.StoreError) as e:
        raise LookupFailed(f"GOG Galaxy's files couldn't be read ({e}).")
    ask = [n for n in numbers if links.get(n) and not current(n, links[n], owned)]
    with lock:
        state.update(total=len(ask), message="Getting GOG sizes")
    found, failed = {}, []

    def one(number):
        if not failed:  # stop asking once a request has failed for good
            try:
                details = fetch(links[number])
                details = details if isinstance(details, dict) else {}
                extra = add_ons(details, number)
                found[number] = [links[number], total(details, number, owned), sorted(extra & owned), sorted(extra - owned)]
            except LookupFailed as e:
                failed.append(str(e))
            except (ValueError, TypeError, AttributeError):
                found[number] = [links[number], 0, [], []]
        with lock:
            state["done"] += 1

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, ask))
    if found:  # what did arrive is kept, so trying again goes on from there
        table["gog"] = {**table["gog"], **found}
        save()
    if failed:
        raise LookupFailed(failed[0])
    have = sum(1 for n in numbers if (table["gog"].get(n) or [0, 0])[1])
    return f"Install sizes are known for {have:,} of {len(numbers):,} GOG games."


def start(games):
    """Look everything up in the background. The page asks for status() meanwhile."""
    with lock:
        if state["running"]:
            return
        state.update(running=True, done=0, total=0, message="Starting", error="")
    numbers = [g["id"][4:] for g in games if g["store"] == "gog" and not g["gone"]]

    def run():
        try:
            message, error = look_up(numbers), ""
        except LookupFailed as e:
            message, error = "", str(e)
        except Exception as e:
            logs.problem()
            message, error = "", f"The lookup failed ({type(e).__name__})."
        with lock:
            state.update(running=False, message=message, error=error)

    threading.Thread(target=run, daemon=True).start()


def status():
    with lock:
        return dict(state)
