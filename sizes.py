"""How much room a game needs before it's installed.

Steam keeps this for every game (see store_steam.py). Epic's launcher writes it in its log once you've looked at a game
there. GOG publishes a small file per game, which is fetched only when the user asks.
"""
import gzip
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor

import datafiles
import logs
import saves
import store_epic
import store_gog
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
        found = store_epic.logged_sizes()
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


def current(number, link, owned):
    """Whether the saved size still holds: the same version of the game, and the same add-ons owned."""
    saved = table["gog"].get(number) or []
    return len(saved) == 4 and saved[0] == link and owned.issuperset(saved[2]) and owned.isdisjoint(saved[3])


def look_up(numbers):
    try:
        links, owned = store_gog.builds_and_owned()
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
                extra = store_gog.add_ons(details, number)
                found[number] = [links[number], store_gog.total(details, number, owned), sorted(extra & owned), sorted(extra - owned)]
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
