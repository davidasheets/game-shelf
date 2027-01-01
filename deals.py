"""The wishlist, and its prices from CheapShark (https://apidocs.cheapshark.com) or, outside the US, from Steam and GOG.

CheapShark only has US prices. So each game keeps two sets that are never compared: CheapShark's in US dollars, and the local ones of Steam and
GOG, each with its own price to wait for. In the US there's only the first. Elsewhere there's the second, and the first too if the user turned
it on in Settings. The page shows one of them at a time, its "view": "us" or "local".

CheapShark's rules: look things up when someone asks rather than in bulk, say which app is asking, wait when told to,
and send people to deals through CheapShark's own links. So nothing here runs by itself, apart from the once-a-day
check that the user can turn on, and that covers only the games on the wishlist.
"""
import contextlib
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import addons
import datafiles
import gogshop
import logs
import region
import reviews
import web

FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "wishlist.json")
API = "https://www.cheapshark.com/api/1.0/"
DEAL_PAGE = "https://www.cheapshark.com/redirect?dealID="
AT_ONCE = 25  # the most games CheapShark takes in one request
MOST = 200  # games on the wishlist that CheapShark is asked about
MOST_BROUGHT = 2000  # games on the wishlist in all, with those from the stores
LIST = 60  # Steam games CheapShark's list of deals can be asked about in one request
NEW_AT_ONCE = 5 * LIST  # games from the stores that "Check all" looks up at CheapShark for the first time
STEAM_SEARCH = "https://store.steampowered.com/api/storesearch/?"
STEAM_PAGE = "https://store.steampowered.com/app/"
STEAM = 1  # CheapShark's number for Steam's own shop

lock = threading.RLock()  # for the data below
asking = threading.Lock()  # one conversation with CheapShark at a time
asked_now = []  # ids of the games CheapShark is being asked about at this moment, for the page to show
wishes = []  # [{"id", "ids", "title", "steam", "thumb", "want", "told", "added", "checked", "usual", "low", "deals"}]
# "from": the stores whose wishlist has it, "gog": GOG's number for it. A game brought in from a store has an id such as "steam:620", and
# no "ids" until its prices are checked, so that bringing in a long wishlist asks CheapShark nothing.
# "gogAt": when GOG itself was asked for its price, "page": the game's page at GOG. See gog_prices.
# "ownSeen": the user closed the warning that they own it already. It goes with the entry, so adding the game again warns again.
# "localDeals": the same as deals with a "currency" each, "localIn": the country they're for, "localAt": when they were asked for, "localWant": the
# price to wait for, "localCurrency": what that's in, "localTold": like told. A game added outside the US has an id such as "own:steam:620".
# "ids": CheapShark sometimes lists a game twice, once as "(GOG)". "told": the user has seen that the price was reached.
settings = {"daily": False, "lastDay": "", "stores": {}, "storesAt": 0, "waitUntil": 0, "dropped": [], "off": 0}
# "off": the user also wants to be told about games without a price of their own that are at least this many percent off. 0 for no.
# "dropped": games of the stores' wishlists the user took off here, such as "steam:620", so they aren't brought in again.
offered = {}  # {id: search result}, so that only games CheapShark itself listed can be added
last_request = 0.0


class DealsError(Exception):
    pass


def cheapshark_wanted():
    """Whether the user turned CheapShark on outside the US. app.py puts the setting here."""
    return False


def abroad():
    return region.country() != region.USUAL


def asks_cheapshark():
    return not abroad() or cheapshark_wanted()


def view_of(body):
    return "us" if not abroad() or body.get("view") == "us" and cheapshark_wanted() else "local"


def load():
    try:
        data = datafiles.load(FILE)
        wishes[:] = [datafiles.fitted(w, blank(), deals=are_deals, low=datafiles.or_none(is_low), localDeals=are_deals, localCurrency=lambda c: c == "" or region.is_currency(c)) for w in data["games"] if isinstance(w["id"], str) and isinstance(w["title"], str)]
        settings.update(datafiles.fitted(data["settings"], settings, stores=lambda s: isinstance(s, dict) and datafiles.are_texts(list(s.values()))))
    except FileNotFoundError:
        pass
    except (ValueError, LookupError, TypeError, AttributeError):
        wishes.clear()
        os.replace(FILE, FILE + ".damaged")  # set aside for repair


def is_low(value):
    return isinstance(value, list) and len(value) == 2 and all(map(datafiles.is_number, value))


def are_deals(value):
    return isinstance(value, list) and all(isinstance(d, dict) and isinstance(d.get("store"), str) and isinstance(d.get("link"), str)
                                           and datafiles.is_number(d.get("price")) and region.is_currency(d.get("currency", "USD")) for d in value)


def save():
    datafiles.save(FILE, {"games": wishes, "settings": settings})


def blank():
    return {"id": "", "ids": [], "title": "", "steam": "", "thumb": "", "want": None, "told": False, "added": 0,
            "checked": 0, "usual": None, "low": None, "deals": [], "from": [], "gog": "", "gogAt": 0, "page": "", "ownSeen": False,
            "localDeals": [], "localIn": "", "localAt": 0, "localWant": None, "localCurrency": "", "localTold": False}


def public(view=None):
    """For the page, which finds the prices of either view under the same names."""
    view = view or view_of({})
    with lock:
        games = [{k: v for k, v in w.items() if k != "gog" and not k.startswith("local")} for w in wishes]
        if view == "local":
            for g, w in zip(games, wishes):
                g.update(deals=local_deals(w), want=w["localWant"], wantIn=w["localCurrency"], told=w["localTold"], checked=w["localAt"] if w["localIn"] == region.country() else 0,
                         usual=None, low=None, gogAt=0)
        elif abroad():
            for g, w in zip(games, wishes):
                g.update(gogAt=0, **({} if from_cheapshark(w) else {"deals": []}))
        out = {"games": games, "daily": settings["daily"], "off": settings["off"], "due": due(), "newAtOnce": NEW_AT_ONCE, "view": view}
        if abroad():
            out["both"] = cheapshark_wanted()
            out["otherNews"] = news("us" if view == "local" else "local") if out["both"] else []
        return out


def news(view):
    """The prices that were reached in the view that isn't shown, and that the user doesn't know of."""
    out = []
    for w in wishes:
        d = reached(w) and not w["told"] and w["deals"][0] if view == "us" else not w["localTold"] and local_reached(w)
        if d:
            out.append({"id": w["id"], "title": w["title"], "store": d["store"], "price": d["price"], "currency": d.get("currency", "USD"), "off": discount(d),
                        "want": w["want"] if view == "us" else w["localWant"]})
    return out


def today():
    return time.strftime("%Y-%m-%d")


def due():
    return settings["daily"] and bool(wishes) and settings["lastDay"] != today()


# ---------------------------------------------------------------- asking CheapShark

@contextlib.contextmanager
def understood():
    """Say so when CheapShark's answer isn't in the form it always was."""
    try:
        yield
    except (ValueError, LookupError, TypeError, AttributeError, OverflowError) as e:
        logs.problem()
        raise DealsError("CheapShark's answer wasn't understood. Try again later.") from e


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
            return datafiles.parsed(r.read(5_000_000))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            after = e.headers.get("Retry-After") or ""
            wait = min(int(after), 7 * 86400) if re.fullmatch(r"\d+", after, re.A) else 3600
            with lock:
                settings["waitUntil"] = time.time() + wait
                save()
            raise DealsError(f"CheapShark asked Game-Shelf to wait. Try again in {spell(wait)}.") from e
        if e.code == 404 and e.read(100).strip() == b"[]":  # how it says that it doesn't have the game
            return []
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


def full_text():
    return f"{'CheapShark can be asked about' if abroad() else 'Prices can be checked for'} {MOST} games. Take some off your wishlist to check others."


def room():
    return MOST - sum(bool(w["ids"]) for w in wishes)


def settle_ids(number, ids):
    """Note under which numbers CheapShark has a game, or with no ids that it wasn't found."""
    now = next((x for x in wishes if x["id"] == number), None)
    twin = next((x for x in wishes if x["id"] != number and set(x["ids"]) & set(ids)), None)
    if now and twin:  # the same game was there already under another title
        join(twin, now)
        wishes.remove(now)
    elif now and ids:
        now["ids"] = ids[:5]
    elif now:
        now["checked"] = int(time.time())


def look_up(chosen):
    """Find games with a Steam number at CheapShark, many in one request: [(id, Steam's number)]. Returns what went wrong, if anything.

    The list has one deal for each game in Steam's own shop. A game that isn't there now may still be found by match.
    """
    for at in range(0, len(chosen), LIST):
        group = chosen[at:at + LIST]
        with lock:
            if room() <= 0:
                return full_text()
        asked_now[:] = [number for number, _ in group]
        rows = fetch("deals", storeID=STEAM, pageSize=LIST, steamAppID=",".join(steam for _, steam in group))
        if not isinstance(rows, list):
            raise DealsError("CheapShark's answer wasn't understood. Try again later.")
        found = {}
        for r in rows:
            if isinstance(r, dict) and str(r.get("gameID") or "").isdigit():
                ids = found.setdefault(str(r.get("steamAppID")), [])
                if str(r["gameID"]) not in ids:
                    ids.append(str(r["gameID"]))
        with lock:
            full = False
            for number, steam in group:
                if steam in found and room() <= 0:
                    full = True  # stays as it was, to be looked up when there's room
                else:
                    settle_ids(number, found.get(steam, []))
            save()
        if full:
            return full_text()
    return ""


def match(number):
    """Find a game from a store's wishlist at CheapShark: by Steam's number, or by its exact title."""
    with lock:
        w = next((dict(w) for w in wishes if w["id"] == number and not w["ids"]), None)
        if w and room() <= 0:
            raise DealsError(full_text())
    if not w:
        return
    asked_now[:] = [number]
    rows = fetch("games", steamAppID=w["steam"], limit=60) if w["steam"] else fetch("games", title=w["title"][:80], limit=60)
    ids = [str(r.get("gameID")) for r in rows if isinstance(r, dict) and str(r.get("gameID") or "").isdigit()
           and (str(r.get("steamAppID") or "") == w["steam"] if w["steam"] else key(str(r.get("external") or "")) == key(w["title"]))] if isinstance(rows, list) else []
    with lock:
        settle_ids(number, ids)
        save()


def check(ids=None, new=0):
    """Get today's prices for these games, or for all of them. new: how many may be looked up for the first time. Returns how many of those are left."""
    if ids is None:
        fill_steam()
    problem = local_prices(ids) if abroad() else ""
    if not asks_cheapshark():
        if not wishes:
            raise DealsError("There are no games to check.")
        if problem:
            raise DealsError(problem)
        if ids is None:
            with lock:
                settings["lastDay"] = today()
                save()
        return 0
    gog_pages(ids)
    if not abroad():  # where the dollars are only for CheapShark's deals
        problem = gog_prices(ids)  # first, because it works while CheapShark wants a rest
    full, left = "", 0
    if ids is None:
        # Without Steam's number it takes a search by title, which only a press on the game itself is worth: GOG's price is there already.
        first = not_looked_up() if new else []
        full, left = look_up(first[:new]), len(first[new:])
    else:
        for number in ids:
            match(number)
    ask_prices(ids)
    if problem or full:
        raise DealsError(problem or full)
    return left


def not_looked_up(waited_for=False):
    """[(id, Steam's number)] of games CheapShark hasn't been asked about yet."""
    with lock:
        return [(w["id"], w["steam"]) for w in wishes if w["steam"].isdigit() and not w["ids"] and not w["checked"] and (w["want"] is not None or settings["off"] or not waited_for)]


def ask_prices(ids):
    with lock:
        chosen = [dict(w) for w in wishes if w["ids"] and (ids is None or w["id"] in ids)]
        if not wishes:
            raise DealsError("There are no games to check.")
    groups = [[]]
    for w in chosen:
        if sum(len(x["ids"]) for x in groups[-1]) + len(w["ids"]) > AT_ONCE:
            groups.append([])
        groups[-1].append(w)
    for group in groups if chosen else []:
        asked_now[:] = [w["id"] for w in group]
        answer = fetch("games", ids=",".join(i for w in group for i in w["ids"]))
        answer = answer if isinstance(answer, dict) else {}
        names = store_names({str(d["storeID"]) for g in answer.values() for d in g["deals"]})
        with lock:
            for w in group:
                now = next((x for x in wishes if x["id"] == w["id"]), None)
                if now:  # it may have been removed meanwhile
                    fresh = prices([answer[i] for i in w["ids"] if i in answer], names)
                    if not fresh["deals"] and now["deals"] and not from_cheapshark(now):
                        fresh = {"low": fresh["low"]}  # GOG's own price stays
                    now.update(fresh, checked=int(time.time()))
                    settle(now)
            save()
    if ids is None:
        with lock:
            settings["lastDay"] = today()
            save()


def from_cheapshark(w):
    return any(d["link"].startswith(DEAL_PAGE) for d in w["deals"])


def gog_pages(ids=None):
    """Get the page of GOG's games that have none yet: its wishlist doesn't always give them."""
    with lock:
        chosen = {w["gog"] for w in wishes if w["gog"].isdigit() and not w["page"] and (ids is None or w["id"] in ids)}
    found = gogshop.pages(sorted(chosen)) if chosen else {}
    with lock:
        for w in wishes:
            w["page"] = w["page"] or found.get(w["gog"], "")
        if found:
            save()


def gog_prices(ids=None):
    """Get GOG's own price for its games that have none from CheapShark. Returns what went wrong, if anything."""
    with lock:
        chosen = [(w["id"], w["gog"]) for w in wishes if w["gog"].isdigit() and not from_cheapshark(w) and (ids is None or w["id"] in ids)]
    if not chosen:
        return ""
    asked_now[:] = [number for number, _ in chosen]
    try:
        found = gogshop.prices([gog for _, gog in chosen])
    except gogshop.GogError as e:
        logs.note(str(e))
        return str(e)
    finally:
        asked_now.clear()
    with lock:
        for w in wishes:
            if (w["id"], w["gog"]) in chosen:
                now, usual = found.get(w["gog"], (None, None))
                page = w["page"] or "https://www.gog.com/en/games?" + urllib.parse.urlencode({"query": w["title"]})
                w["deals"] = [] if now is None else [{"store": "GOG", "price": now, "usual": usual, "link": page}]
                w.update(usual=usual, gogAt=int(time.time()))
                settle(w)
        save()
    return ""


# ---------------------------------------------------------------- the prices of Steam and GOG outside the US

def local_deals(w):
    """Those of the country that's chosen now, the cheapest first in each currency."""
    return w["localDeals"] if w["localIn"] == region.country() else []


def local_reached(w):
    """The deal that the user waits for, or None. Only prices in the same currency are compared."""
    best = {}
    for d in local_deals(w):
        best.setdefault(d.get("currency", "USD"), d)
    if w["localWant"] is not None:
        d = best.get(w["localCurrency"] or "USD")
        return d if d and d["price"] <= w["localWant"] else None
    return next((d for d in best.values() if 0 < settings["off"] <= discount(d)), None)


def local_prices(ids=None, missing=False):
    """Ask Steam and GOG what the games cost in the user's country. missing: only for games without an answer yet. Returns what went wrong, if anything."""
    country, problems = region.country(), []
    with lock:
        chosen = [dict(w) for w in wishes if (ids is None or w["id"] in ids) and not (missing and w["localIn"] == country and w["localAt"])]
    if not chosen:
        return ""
    known = gogshop.gog_numbers([(w["steam"], w["title"]) for w in chosen if w["steam"].isdigit() and not w["gog"]])
    steam = {w["id"]: w["steam"] for w in chosen if w["steam"].isdigit()}
    gog = {w["id"]: w["gog"] or known.get(w["steam"], "") for w in chosen if (w["gog"] or known.get(w["steam"], "")).isdigit()}
    at_steam = at_gog = None
    asked_now[:] = [w["id"] for w in chosen]
    try:
        try:
            if steam:
                currency = addons.steam_currency(country) or "USD"  # without one, only games that are free have a price
                at_steam = {n: [*p[:2], currency] for n, p in addons.steam_prices(sorted(set(steam.values()))).items() if p}
        except reviews.LookupFailed as e:
            problems.append(str(e))
        except (ValueError, LookupError, TypeError, AttributeError):
            logs.problem()
            problems.append("Steam's prices weren't understood. The way it gives them may have changed.")
        try:
            if gog:
                at_gog = gogshop.local_prices(sorted(set(gog.values())), country)
        except gogshop.GogError as e:
            problems.append(str(e))
        pages = gogshop.pages(sorted({gog[w["id"]] for w in chosen if not w["page"] and gog.get(w["id"]) in (at_gog or {})})) if at_gog else {}
    finally:
        asked_now.clear()
    for problem in problems:
        logs.note(problem)
    asked = {w["id"] for w in chosen}
    with lock:
        if region.country() != country:
            return "The country was changed while prices were checked. Check them again."
        for w in wishes:
            if w["id"] not in asked:
                continue
            number, page_of = gog.get(w["id"], ""), w["page"]
            found = [d for d in local_deals(w) if steam and at_steam is None and d["store"] == "Steam" or gog and at_gog is None and d["store"] == "GOG"]  # no answer isn't no price
            if at_steam and at_steam.get(w["steam"]):
                now, usual, currency = at_steam[w["steam"]]
                found.append({"store": "Steam", "price": now, "usual": usual, "link": STEAM_PAGE + w["steam"], "currency": currency})
            if at_gog and number in at_gog:
                now, usual, currency = [*at_gog[number], "USD"][:3]
                w["page"] = page_of = page_of or pages.get(number, "")
                found.append({"store": "GOG", "price": now, "usual": usual, "currency": currency,
                              "link": page_of or "https://www.gog.com/en/games?" + urllib.parse.urlencode({"query": w["title"]})})
            w["localDeals"] = sorted(found, key=lambda d: (d["currency"], d["price"], d["store"] != "Steam"))
            if w["id"] in steam and at_steam is not None or w["id"] in gog and at_gog is not None or w["id"] not in steam and w["id"] not in gog:
                w["localAt"] = int(time.time())
            elif w["localIn"] != country:
                w["localAt"] = 0
            w["localIn"] = country
            settle(w)
        save()
    return " ".join(problems)


def local_search(text):
    """Find games by title at Steam and GOG. Returns (games, what went wrong, if anything)."""
    text, country, problems, found = str(text or "").strip()[:80], region.country(), [], []
    if len(text) < 2:
        raise DealsError("Type at least two letters of the title.")
    try:
        for item in reviews.fetch(STEAM_SEARCH + urllib.parse.urlencode({"term": text, "l": "english", "cc": country}))["items"]:
            title, cost = item["name"].strip(), item.get("price") or {}
            if item.get("type") == "app" and type(item.get("id")) is int and item["id"] > 0 and title:
                cents, currency = cost.get("final"), cost.get("currency")
                known = datafiles.is_number(cents) and region.is_currency(currency)
                found.append({"id": f"own:steam:{item['id']}", "ids": [], "title": title[:200], "steam": str(item["id"]), "gog": "", "page": "", "thumb": picture(item.get("tiny_image")),
                              "cheapest": cents / 100 if known else None, "currency": currency if known else ""})
    except reviews.LookupFailed as e:
        problems.append(str(e))
    except (ValueError, LookupError, TypeError, AttributeError):
        logs.problem()
        problems.append("Steam's answer wasn't understood. It may have changed.")
    try:
        at_gog = gogshop.search(text, country)
        costs = gogshop.local_prices([g["number"] for g in at_gog], country) if at_gog else {}
        for g in at_gog:
            now, _, currency = [*costs.get(g["number"], [None, None]), "USD"][:3]
            same = next((f for f in found if not f["gog"] and key(f["title"]) == key(g["title"]) != ""), None)
            if not same:
                found.append({"id": "own:gog:" + g["number"], "ids": [], "title": g["title"], "steam": "", "gog": g["number"], "page": g["page"], "thumb": g["thumb"],
                              "cheapest": now, "currency": "" if now is None else currency})
                continue
            same.update(gog=g["number"], page=g["page"])
            if now is not None and (same["cheapest"] is None or same["currency"] == currency and now < same["cheapest"]):
                same.update(cheapest=now, currency=currency)
    except gogshop.GogError as e:
        problems.append(str(e))
    if len(problems) == 2:
        raise DealsError(" ".join(problems))
    want = key(text)
    found.sort(key=lambda g: (key(g["title"]) != want, not key(g["title"]).startswith(want)))
    with lock:
        offered.update((g["id"], g) for g in found[:15])
    return [{k: v for k, v in g.items() if k != "gog"} for g in found[:15]], " ".join(problems)


def wanted(value, most=10000):
    """A price the user typed. Yen and the like need higher ones than dollars."""
    try:
        number = float(value)
        return round(number, 2) if 0 <= number < most else None
    except (TypeError, ValueError):
        return None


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


def discount(deal):
    """In whole percent, rounded like woff on the page."""
    usual = deal.get("usual")
    return int((1 - deal["price"] / usual) * 100 + .5) if datafiles.is_number(usual) and usual > deal["price"] else 0


def reached(w):
    if not w["deals"]:
        return False
    if w["want"] is None:
        return not abroad() and 0 < settings["off"] <= discount(w["deals"][0])  # elsewhere the local prices count for that
    return w["deals"][0]["price"] <= w["want"]


def settle(w):
    if not reached(w):
        w["told"] = False  # so the next drop is news again
    if not local_reached(w):
        w["localTold"] = False


# ---------------------------------------------------------------- the stores' own wishlists

def join(w, other):
    """Note on w what is known from the same game elsewhere."""
    w["from"] = sorted({*w["from"], *other["from"]})
    for k in ("steam", "gog", "thumb", "page"):
        w[k] = w[k] or other[k]
    w["ownSeen"] = w["ownSeen"] or other["ownSeen"]
    if w["want"] is None:
        w["want"] = other["want"]
    for first, rest in (("localWant", ("localCurrency", "localTold")), ("localAt", ("localDeals", "localIn"))):
        if w[first] == blank()[first]:
            w.update({k: other[k] for k in (first, *rest)})


def by_hand(w):
    """Whether the user added it here, so it stays when it goes from a store's wishlist."""
    return w["id"].isdigit() or w["id"].startswith("own:")


def store_ids(w):
    """What a game is called on the stores' wishlists."""
    return {f"{store}:{w[store]}" for store in ("steam", "gog") if w[store]}


def fill_steam():
    """Give GOG's games Steam's number, where the list on this PC has it."""
    with lock:
        numbers = gogshop.steam_numbers([(w["gog"], w["title"]) for w in wishes if w["gog"] and not w["steam"]])
        for w in [w for w in wishes if not w["steam"] and w["gog"] in numbers]:
            twin = next((x for x in wishes if x["steam"] == numbers[w["gog"]]), None)
            if not twin:
                w["steam"] = numbers[w["gog"]]
            elif not twin["gog"] and not (w["ids"] and twin["ids"]):  # the same game, on Steam's list under another title
                keep, other = (w, twin) if w["ids"] else (twin, w)
                join(keep, other)
                wishes.remove(other)
        if numbers:
            save()


def bring_in(store, found, listed, again=False):
    """Add what's on a store's wishlist. listed: every number on it, also of games that couldn't be named. again: also what was taken off here.

    Games that were taken off it there go here too, unless they were added here or have a price to wait for.
    """
    new, already, left_out, full = [], 0, 0, 0
    with lock, datafiles.change(wishes, settings):
        dropped = {d for d in settings["dropped"] if d.partition(":")[0] != store or d.partition(":")[2] in listed}
        for g in found:
            name = f"{store}:{g['number']}"
            if name in dropped and not again:
                left_out += 1
                continue
            other = {**blank(), "id": name, "title": g["title"], "thumb": g["thumb"], "added": g["added"] or int(time.time()), "from": [store],
                     "steam": g.get("steam", ""), "page": g.get("page", ""), store: g["number"]}
            w = next((w for w in wishes if w[store] == g["number"]), None) or next(
                (w for w in wishes if not w[store] and (key(w["title"]) == key(g["title"]) != "" or w["steam"] == other["steam"] != "")), None)
            if w:
                already += 1
                join(w, other)
                dropped.discard(name)
            elif len(wishes) >= MOST_BROUGHT:
                full += 1
            else:
                wishes.append(other)
                new.append(name)
                dropped.discard(name)
        gone = []
        for w in wishes:
            if store in w["from"] and w[store] not in listed:
                w["from"] = [s for s in w["from"] if s != store]
                if not w["from"] and not by_hand(w) and w["want"] is None and w["localWant"] is None:
                    gone.append(w["id"])
        wishes[:] = [w for w in wishes if w["id"] not in gone]
        settings["dropped"] = sorted(dropped)
        save()
    return {"new": new, "already": already, "leftOut": left_out, "gone": len(gone), "full": full}


# ---------------------------------------------------------------- what the page can ask for

def handle(body):
    action, number, view = body.get("action"), body.get("id"), view_of(body)
    if action == "search" and view == "local":
        found, problem = local_search(body.get("text"))
        return {"found": found, "problem": problem}
    if action == "search":
        with understood():
            return {"found": search(body.get("text"))}
    if action == "checking":
        return {"ids": list(asked_now)}
    if action in ("check", "daily-check"):
        if not asking.acquire(blocking=action == "check"):
            return public(view)  # another check is running already
        left = 0
        try:
            with understood():
                if action == "check":
                    left = check(None, NEW_AT_ONCE) if body.get("all") else check([number], 1)
                elif due():
                    if asks_cheapshark():
                        look_up(not_looked_up(waited_for=True)[:LIST])  # the user waits for their prices, so they have to be known at CheapShark
                    check()
        finally:
            asked_now.clear()
            asking.release()
        return {**public(view), "left": left}
    if action == "list":
        return public(view)
    with lock, datafiles.change(wishes, settings):
        w = next((w for w in wishes if w["id"] == number), None)
        if action == "add":
            game = offered.get(number)
            if not game:
                raise DealsError("Search for that game again, then add it.")
            if any(set(game["ids"]) & set(w["ids"]) for w in wishes):
                raise DealsError("That game is already on your wishlist.")
            if game["ids"] and sum(bool(w["ids"]) for w in wishes) >= MOST or len(wishes) >= MOST_BROUGHT:
                raise DealsError(f"A wishlist can hold {MOST if game['ids'] else MOST_BROUGHT} games.")
            twin = next((w for w in wishes if not w["ids"] and (w["steam"] == game["steam"] != "" or key(w["title"]) == key(game["title"]))), None)
            if not game["ids"] and any(w["id"] == number or game["steam"] and w["steam"] == game["steam"] or game["gog"] and w["gog"] == game["gog"] or key(w["title"]) == key(game["title"]) != ""
                                       for w in wishes):
                raise DealsError("That game is already on your wishlist.")
            wish = {**blank(), **{k: game[k] for k in ("id", "ids", "title", "steam", "thumb", "gog", "page") if k in game}, "added": int(time.time())}
            if twin:  # it came from a store's wishlist, and is now known at CheapShark too
                join(wish, twin)
                wishes.remove(twin)
            wishes.append(wish)
            settings["dropped"] = [d for d in settings["dropped"] if d not in store_ids(wish)]
        elif action == "remove":
            if w and w["from"]:
                settings["dropped"] = sorted({*settings["dropped"], *store_ids(w)})
            wishes[:] = [w for w in wishes if w["id"] != number]
        elif action == "want" and w and view == "local":
            w["localWant"] = None if body.get("want") in (None, "") else wanted(body["want"], 10 ** 9)
            currency = body.get("currency")
            w["localCurrency"] = currency if w["localWant"] is not None and region.is_currency(currency) and currency != "USD" else ""
            w["localTold"] = bool(local_reached(w))
        elif action == "want" and w:
            w["want"] = None if body.get("want") in (None, "") else wanted(body["want"])
            w["told"] = reached(w)  # already visible while typing, so not news
        elif action == "told":
            for w in wishes:
                if w["id"] in (body.get("ids") or []):  # the popup names those of both views
                    w["told"], w["localTold"] = w["told"] or reached(w), w["localTold"] or bool(local_reached(w))
        elif action == "own-seen":
            for w in wishes:
                w["ownSeen"] = w["ownSeen"] or w["id"] in (body.get("ids") or [])
        elif action == "off":
            percent = body.get("percent")
            if percent is not None and not (type(percent) is int and 0 < percent <= 100):
                raise DealsError("Type a number from 1 to 100, or leave it empty.")
            settings["off"] = percent or 0
            for w in wishes:
                if w["want"] is None:
                    w["told"] = reached(w)  # the list shows them already, so they aren't news
                if w["localWant"] is None:
                    w["localTold"] = bool(local_reached(w))
        elif action == "daily":
            settings["daily"] = body.get("on") is True
        else:
            raise DealsError("That game is no longer on your wishlist.")
        save()
    return public(view)
