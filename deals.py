"""The wishlist, and its prices from CheapShark (https://apidocs.cheapshark.com).

CheapShark's rules: look things up when someone asks rather than in bulk, say which app is asking, wait when told to,
and send people to deals through CheapShark's own links. So nothing here runs by itself, apart from the once-a-day
check that the user can turn on, and that covers only the games on the wishlist.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import datafiles
import web

FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "wishlist.json")
API = "https://www.cheapshark.com/api/1.0/"
DEAL_PAGE = "https://www.cheapshark.com/redirect?dealID="
AT_ONCE = 25  # the most games CheapShark takes in one request
MOST = 200  # games on the wishlist

lock = threading.RLock()  # for the data below
asking = threading.Lock()  # one conversation with CheapShark at a time
wishes = []  # [{"id", "ids", "title", "steam", "thumb", "want", "told", "added", "checked", "usual", "low", "deals"}]
# "ids": CheapShark sometimes lists a game twice, once as "(GOG)". "told": the user has seen that the price was reached.
settings = {"daily": False, "lastDay": "", "stores": {}, "storesAt": 0, "waitUntil": 0}
offered = {}  # {id: search result}, so that only games CheapShark itself listed can be added
last_request = 0.0


class DealsError(Exception):
    pass


def load():
    try:
        data = datafiles.load(FILE)
        wishes[:] = [datafiles.fitted(w, blank(), deals=are_deals) for w in data["games"] if isinstance(w["id"], str) and isinstance(w["title"], str)]
        settings.update(datafiles.fitted(data["settings"], settings, stores=lambda s: isinstance(s, dict) and datafiles.are_texts(list(s.values()))))
    except FileNotFoundError:
        pass
    except (ValueError, LookupError, TypeError, AttributeError):
        wishes.clear()
        os.replace(FILE, FILE + ".damaged")  # set aside for repair


def are_deals(value):
    return isinstance(value, list) and all(isinstance(d, dict) and isinstance(d.get("store"), str) and isinstance(d.get("link"), str)
                                           and datafiles.is_number(d.get("price")) for d in value)


def save():
    datafiles.save(FILE, {"games": wishes, "settings": settings})


def blank():
    return {"id": "", "ids": [], "title": "", "steam": "", "thumb": "", "want": None, "told": False, "added": 0,
            "checked": 0, "usual": None, "low": None, "deals": []}


def public():
    with lock:
        return {"games": [dict(w) for w in wishes], "daily": settings["daily"], "due": due()}


def today():
    return time.strftime("%Y-%m-%d")


def due():
    return settings["daily"] and bool(wishes) and settings["lastDay"] != today()


# ---------------------------------------------------------------- asking CheapShark

def fetch(path, **query):
    """One request, never less than a second after the one before."""
    global last_request
    wait = settings["waitUntil"] - time.time()
    if wait > 0:
        raise DealsError(f"CheapShark asked Game-Shelf to wait. Try again in {spell(wait)}.")
    time.sleep(max(0, last_request + 1 - time.monotonic()))
    request = urllib.request.Request(API + path + "?" + urllib.parse.urlencode(query), headers={"User-Agent": "Game-Shelf/1.0"})
    try:
        with web.urlopen(request, timeout=20) as r:
            return json.loads(r.read(5_000_000))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            after = e.headers.get("Retry-After") or ""
            wait = min(int(after), 7 * 86400) if after.isdigit() else 3600
            with lock:
                settings["waitUntil"] = time.time() + wait
                save()
            raise DealsError(f"CheapShark asked Game-Shelf to wait. Try again in {spell(wait)}.") from e
        raise DealsError(f"CheapShark couldn't answer (error {e.code}). Try again later.") from e
    except (OSError, ValueError) as e:
        raise DealsError("Couldn't reach CheapShark. Check your internet connection and try again.") from e
    finally:
        last_request = time.monotonic()


def spell(seconds):
    minutes = max(1, int((seconds + 59) // 60))
    return f"{minutes} minute{'s' * (minutes != 1)}" if minutes < 90 else f"{round(minutes / 60)} hours"


def price(value):
    try:
        number = float(value)
        return round(number, 2) if 0 <= number < 10000 else None
    except (TypeError, ValueError):
        return None


def plain(title):
    """The title without the "(GOG)" that marks CheapShark's second listing of a game."""
    return re.sub(r"\s*\(GOG\)\s*$", "", title, flags=re.I).strip()


def key(title):
    return "".join(c for c in plain(title).casefold() if c.isalnum())


def picture(address):
    return address if isinstance(address, str) and re.fullmatch(r"https://[^\s\"'<>]+", address) else ""


def search(text):
    text = str(text or "").strip()[:80]
    if len(text) < 2:
        raise DealsError("Type at least two letters of the title.")
    with asking:
        rows = fetch("games", title=text, limit=60)
    found = []
    for row in rows if isinstance(rows, list) else []:
        number, title, steam = str(row.get("gameID") or ""), str(row.get("external") or ""), str(row.get("steamAppID") or "")
        if not number.isdigit() or not title:
            continue
        cheapest = price(row.get("cheapest"))
        # Listings of the same name are one game, unless Steam has them as two.
        same = next((g for g in found if key(g["title"]) == key(title) and not (steam and g["steam"] and steam != g["steam"])), None)
        if not same:
            same = {"id": number, "ids": [], "title": plain(title), "steam": "", "thumb": "", "cheapest": None}
            found.append(same)
        same["ids"].append(number)
        same["steam"] = same["steam"] or (steam if steam.isdigit() else "")
        same["thumb"] = same["thumb"] or picture(row.get("thumb"))
        if cheapest is not None:
            same["cheapest"] = cheapest if same["cheapest"] is None else min(cheapest, same["cheapest"])
    want = key(text)
    found.sort(key=lambda g: (key(g["title"]) != want, not key(g["title"]).startswith(want)))  # otherwise CheapShark's order
    found = found[:15]
    with lock:
        offered.update((g["id"], g) for g in found)
    return found


def store_names(needed):
    """{number: name} of the shops. The list hardly changes, so it's kept for a month."""
    if time.time() - settings["storesAt"] > 30 * 86400 or not needed <= settings["stores"].keys():
        rows = fetch("stores")
        with lock:
            settings["stores"] = {str(s["storeID"]): str(s["storeName"]) for s in rows}
            settings["storesAt"] = time.time()
    return settings["stores"]


def check(ids=None):
    """Get today's prices for these games, or for all of them."""
    with lock:
        chosen = [dict(w) for w in wishes if ids is None or w["id"] in ids]
    if not chosen:
        raise DealsError("There are no games to check.")
    groups = [[]]
    for w in chosen:
        if sum(len(x["ids"]) for x in groups[-1]) + len(w["ids"]) > AT_ONCE:
            groups.append([])
        groups[-1].append(w)
    for group in groups:
        answer = fetch("games", ids=",".join(i for w in group for i in w["ids"]))
        answer = answer if isinstance(answer, dict) else {}
        names = store_names({str(d["storeID"]) for g in answer.values() for d in g["deals"]})
        with lock:
            for w in group:
                now = next((x for x in wishes if x["id"] == w["id"]), None)
                if now:  # it may have been removed meanwhile
                    now.update(prices([answer[i] for i in w["ids"] if i in answer], names), checked=int(time.time()))
                    settle(now)
            save()
    if ids is None:
        with lock:
            settings["lastDay"] = today()
            save()


def prices(listings, names):
    best, low = {}, None
    for listing in listings:
        ever = listing.get("cheapestPriceEver") or {}
        amount = price(ever.get("price"))
        if amount is not None and (low is None or amount < low[0]):
            low = [amount, int(ever.get("date") or 0)]
        for d in listing["deals"]:
            amount, store, link = price(d.get("price")), str(d["storeID"]), str(d.get("dealID") or "")
            if amount is None or not re.fullmatch(r"[\w%.~+/=-]+", link, re.A):
                continue
            if store not in best or amount < best[store]["price"]:
                best[store] = {"store": names.get(store, "Another store"), "price": amount, "usual": price(d.get("retailPrice")),
                               "link": DEAL_PAGE + link}
    deals = sorted(best.values(), key=lambda d: (d["price"], d["store"].lower()))
    return {"deals": deals, "low": low, "usual": deals[0]["usual"] if deals else None}


def reached(w):
    return w["want"] is not None and bool(w["deals"]) and w["deals"][0]["price"] <= w["want"]


def settle(w):
    if not reached(w):
        w["told"] = False  # so the next drop is news again


# ---------------------------------------------------------------- what the page can ask for

def handle(body):
    action, number = body.get("action"), body.get("id")
    if action == "search":
        return {"found": search(body.get("text"))}
    if action in ("check", "daily-check"):
        if not asking.acquire(blocking=action == "check"):
            return public()  # another check is running already
        try:
            if action == "check":
                check(None if body.get("all") else [number])
            elif due():
                check()
        finally:
            asking.release()
        return public()
    with lock:
        w = next((w for w in wishes if w["id"] == number), None)
        if action == "add":
            game = offered.get(number)
            if not game:
                raise DealsError("Search for that game again, then add it.")
            if any(set(game["ids"]) & set(w["ids"]) for w in wishes):
                raise DealsError("That game is already on your wishlist.")
            if len(wishes) >= MOST:
                raise DealsError(f"A wishlist can hold {MOST} games.")
            wishes.append({**blank(), **{k: game[k] for k in ("id", "ids", "title", "steam", "thumb")}, "added": int(time.time())})
        elif action == "remove":
            wishes[:] = [w for w in wishes if w["id"] != number]
        elif action == "want" and w:
            w["want"] = None if body.get("want") in (None, "") else price(body["want"])
            w["told"] = reached(w)  # already visible while typing, so not news
        elif action == "told":
            for w in wishes:
                w["told"] = w["told"] or (reached(w) and w["id"] in (body.get("ids") or []))
        elif action == "daily":
            settings["daily"] = body.get("on") is True
        elif action != "list":
            raise DealsError("That game is no longer on your wishlist.")
        if action != "list":
            save()
    return public()
