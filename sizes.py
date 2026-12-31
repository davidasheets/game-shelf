"""How much room a game needs before it's installed.

Steam keeps this for every game (see store_steam.py). Epic's launcher writes it in its log once you've looked at a game
there. GOG publishes a small file per game, which is fetched only when the user asks.
"""
import gzip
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
import pace
import store_epic
import store_gog
import stores
import web

FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "install-sizes.json")

lock = threading.Lock()
table = {"gog": {}, "epic": {}, "checked": 0}  # epic: {name: bytes}, checked: when GOG was asked last
# gog: {number: [address of the file, bytes, add-ons counted, add-ons not owned then]}
THREADS = 4
AT_ONCE = 100  # games, before what was found is saved
state = {"done": 0, "total": 0, "message": "", "error": ""}


class LookupFailed(Exception):
    pass


def load():
    try:
        data = datafiles.load(FILE)
        number = datafiles.or_none(datafiles.is_number)
        for store, fits in (("gog", lambda v: isinstance(v, list) and len(v) > 1 and number(v[1])), ("epic", number)):
            if isinstance(data.get(store), dict):
                table[store] = {n: v for n, v in data[store].items() if fits(v)}
        if type(data.get("checked")) is int:
            table["checked"] = data["checked"]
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
    """Fill in "installSize" for the games sent to the page."""
    for g in listed:
        store, _, number = g["id"].partition(":")
        size = g.get("installSize")
        if store == "gog":
            size = (table["gog"].get(number) or [None, None])[1]
        elif store == "epic":
            size = table["epic"].get(number)
        g["installSize"] = size or None


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "game-shelf"})
    for wait in (1, 4, None):
        try:
            with web.urlopen(request, timeout=20) as reply:
                data = reply.read(20_000_000)
            for unpack in (zlib.decompress, gzip.decompress, bytes):
                try:
                    return datafiles.parsed(unpack(data))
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


def start_over(since):
    """Have all sizes looked up again. They stay until then."""
    if table["gog"]:
        table["gog"] = {n: ["", *found[1:]] for n, found in table["gog"].items()}  # another address counts as a new version
        save()


def about(games):
    """For the window that offers this look-up."""
    numbers = gog_numbers(games)
    try:
        links, owned = store_gog.builds_and_owned() if numbers else ({}, set())
    except (sqlite3.Error, ValueError, stores.StoreError):
        links, owned = {}, set()  # pressing the button says what's wrong
    known = {n for n in numbers if (table["gog"].get(n) or [0, 0])[1]}
    due = {n for n in numbers if links.get(n) and not current(n, links[n], owned)}
    return {"at": table.get("checked") or (None if table["gog"] else 0), "games": len(numbers), "known": len(known), "could": len(due - known),
            "newer": len(due & known), "nothing": len(set(numbers) - known - due)}


def gog_numbers(games):
    return [g["id"][4:] for g in games if g["store"] == "gog" and not g["gone"]]


def look_up(games):
    numbers = gog_numbers(games)
    if not numbers:
        return "You have no GOG games."
    try:
        links, owned = store_gog.builds_and_owned()
    except (sqlite3.Error, ValueError, stores.StoreError) as e:
        raise LookupFailed(f"GOG Galaxy's files couldn't be read ({e}).")
    ask = [n for n in numbers if links.get(n) and not current(n, links[n], owned)]
    with lock:
        state.update(done=0, total=len(ask), message="Getting GOG sizes")
    found, failed = {}, []

    def one(number):
        if not failed:  # stop asking once a request has failed for good
            try:
                with pace.timed("files"):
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

    with ThreadPoolExecutor(THREADS) as pool:
        for at in range(0, len(ask), AT_ONCE):
            list(pool.map(one, ask[at:at + AT_ONCE]))
            if found:  # what did arrive is kept, so trying again goes on from there
                table["gog"] = {**table["gog"], **found}
                save()
                found.clear()
    if not failed:
        table["checked"] = int(time.time())
        save()
    if failed:
        raise LookupFailed(failed[0])
    have = sum(1 for n in numbers if (table["gog"].get(n) or [0, 0])[1])
    return f"Install sizes are known for {have:,} of {len(numbers):,} GOG games."
