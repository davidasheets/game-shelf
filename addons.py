"""The names and prices of DLC the user doesn't own.

The launchers only keep the numbers of those. Steam and GOG tell anyone both, and are sent nothing but the numbers and the country whose prices are wanted.
Epic has no public address for it. It's only looked up when the user asks, or once a day if they turned that on.
"""
import json
import os
import re
import threading
import time
import urllib.parse

import datafiles
import gogshop
import pace
import region
import reviews
import sizes
from store_common import tidy

FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "dlc-names.json")
STEAM_PRICES = "https://store.steampowered.com/api/appdetails?appids=620,220,413150,105600&filters=price_overview&cc="  # games sold nearly everywhere
NAMES = "https://api.gog.com/products?ids="
BATCH = {"steam": 100, "gog": 50}
FRESH = 12 * 3600  # the daily check leaves out prices from the last half day
KEPT = 30 * 86400  # ask again after a month: things come on sale and go

lock = threading.Lock()
asking = threading.RLock()  # one look-up at a time: the daily check and the button do the same
table = {"steam": {}, "gog": {}}  # {number: {"checked", "name": "" if the store knows none, "sold", "page": the end of its address at GOG,
# "price": [now, usually] as region.py keeps it, or None, "priced": when that was, "new": when it turned out to be always free, or 0,
# "hidden": if the user hid it among the free ones, "unseen": it became free, always or for now, since the Giveaways page was last open}}
currencies = {}  # {country: the currency Steam takes there}, as far as it was asked since the start
whole = set()  # the stores of which all was looked up once. Before that, everything is new, so nothing is called new
daily = {"on": False, "checked": 0, "tried": 0}  # the check once a day: when it last worked, and when it last began
state = {"done": 0, "total": 0, "message": "", "error": ""}


def load():
    try:
        data = datafiles.load(FILE)
        for store in table:
            if isinstance(data.get(store), dict):
                table[store] = {n: datafiles.fitted(found, {"checked": 0, "name": "", "sold": False, "page": "", "price": None, "priced": 0, "new": 0, "hidden": False, "unseen": False}, price=datafiles.or_none(region.is_price))
                                for n, found in data[store].items() if isinstance(found, dict)}
        kept = data.get("whole")
        whole.clear()
        whole.update(s for s in table if isinstance(kept, list) and s in kept)
        daily.update(on=data.get("daily") is True, **{k: data[k] if datafiles.is_number(data.get(k)) else 0 for k in ("checked", "tried")})
    except (OSError, ValueError, AttributeError):
        pass  # never fetched, or damaged: the button fetches it again


def save():
    with lock:
        datafiles.save(FILE, {**table, "whole": sorted(whole), "daily": daily["on"], "checked": daily["checked"], "tried": daily["tried"]}, indent=0)


def always_free(price):
    return bool(price) and not price[0] and not price[1]


def new_since(before, price, now, first=False):
    """When it turned out to be always free, for the page to point out. 0 if it isn't, or if that's no news."""
    if not always_free(price) or (first if before is None else not before["priced"]):
        return 0
    return before["new"] if before and always_free(before["price"]) else now


def is_unseen(before, price, first=False):
    """Whether it became free, always or only for now, and the user hasn't seen that yet."""
    if not price or price[0] or (first if before is None else not before["priced"]):
        return False
    return before["unseen"] if before and before["price"] and not before["price"][0] else True


def news(before, found, now, first=False):
    """The "new", "hidden" and "unseen" of what was found. Hiding lasts until it costs money again."""
    hidden = bool(before and before["hidden"]) and not (found["price"] and found["price"][0])
    return {"new": 0 if hidden else new_since(before, found["price"], now, first), "hidden": hidden,
            "unseen": not hidden and is_unseen(before, found["price"], first)}


MARKS = {"opened": {"unseen": False}, "seen": {"new": 0, "unseen": False}, "hide": {"new": 0, "hidden": True, "unseen": False}, "show": {"hidden": False}}


def mark(ids, what):
    """What the user did with free DLC, such as "steam:12": opened the page it's on, put it with the others, hid it or shows it again."""
    if what not in MARKS:
        raise ValueError(f"There's no mark called {what}.")
    before = dict(table)
    for store, _, number in (i.partition(":") for i in ids if isinstance(i, str)):
        if number in table.get(store, {}):
            table[store] = {**table[store], number: {**table[store][number], **MARKS[what]}}
    try:
        save()
    except datafiles.NotSaved:
        table.update(before)
        raise
    return {}


def missing(game):
    """The store's numbers of the game's DLC that isn't owned."""
    return [i.removeprefix("gog_") for i in (game["dlc"] or {}).get("missing") or []]


def add_to(public, ignore_unsold=False):
    """What the page gets: "unowned" are the ones for sale, "unsold" counts the others, and "unasked" those not looked up yet.

    With ignore_unsold it's as if the store didn't list what isn't for sale, unless the user owns it.
    """
    if not public["dlc"]:
        return
    owned, total = public["dlc"]["owned"], public["dlc"]["total"]
    known = table.get(public["store"], {})
    found = [(i, known[i]) for i in missing(public) if i in known]
    listed = [{"name": f["name"], "id": i, "page": f["page"], "price": f["price"], "priced": f["priced"], **{k: f[k] for k in ("new", "hidden", "unseen") if f[k]}} for i, f in found if f["name"] and f["sold"]]
    if ignore_unsold:
        total -= len(found) - len(listed)
        found = [(i, f) for i, f in found if f["name"] and f["sold"]]
        if not total:
            public["dlc"] = None
            return
    public["dlc"] = {"owned": owned, "total": total, "unowned": sorted(listed, key=lambda d: d["name"].casefold()),
                     "unsold": len(found) - len(listed), "unasked": max(total - len(owned) - len(found), 0)}


def steam_items(numbers):
    """What Steam says about these, without the ones it doesn't show."""
    query = {"ids": [{"appid": int(n)} for n in numbers], "context": {"language": "english", "country_code": region.country()}, "data_request": {}}
    with pace.timed("items" if len(numbers) == BATCH["steam"] else ""):
        reply = reviews.fetch(reviews.ITEMS + urllib.parse.urlencode({"input_json": json.dumps(query, separators=(",", ":"))}))
    items = (reply.get("response") or {}).get("store_items")
    if not isinstance(items, list):
        raise reviews.LookupFailed("Steam's answer wasn't understood.")
    return [i for i in items if i.get("appid") and i.get("visible")]


def steam_currency(country):
    """What Steam takes there. The answer with the prices only has a sign, and "¥" could be yen or yuan. So it's asked for once, with a few well-known games."""
    if country != region.USUAL and country not in currencies:
        reply = reviews.fetch(STEAM_PRICES + country)
        found = [((game.get("data") or {}).get("price_overview") or {}).get("currency") for game in reply.values() if isinstance(game, dict) and isinstance(game.get("data"), dict)]
        code = next(filter(region.is_currency, found), None)
        if not code:
            return ""  # only matters if there is a price, see steam_price
        currencies[country] = code
    return currencies.get(country, "USD")


def steam_price(item, currency="USD"):
    offer = item.get("best_purchase_option") or {}
    now = int(offer.get("final_price_in_cents") or 0)
    usual = int(offer.get("original_price_in_cents") or now)
    if usual:  # also when it's free for now
        if not currency:
            raise reviews.LookupFailed("Steam didn't say which currency it takes in your country.")
        return region.tagged(now / 100, usual / 100, currency)
    return [0, 0] if item.get("is_free") else None


def ask_steam(numbers):
    currency = steam_currency(region.country())
    return {str(i["appid"]): {"name": tidy(i.get("name")), "sold": bool(i.get("best_purchase_option") or i.get("is_free") or i.get("is_coming_soon")), "page": "",
                              "price": steam_price(i, currency)} for i in steam_items(numbers)}


def steam_prices(numbers):
    currency = steam_currency(region.country())
    return {str(i["appid"]): steam_price(i, currency) for at in range(0, len(numbers), BATCH["steam"]) for i in steam_items(numbers[at:at + BATCH["steam"]])}


def gog_prices(numbers):
    if region.country() != region.USUAL:
        return gogshop.local_prices(numbers, region.country())
    return {n: [now, now if usual is None else usual] for n, (now, usual) in gogshop.prices(numbers).items()}


def update_prices(ids):
    """Get today's prices for "steam:12" and the like, and keep them. Only for DLC whose name was looked up."""
    out, problems, now, country = {}, [], int(time.time()), region.country()
    for store, ask in (("steam", steam_prices), ("gog", gog_prices)):
        numbers = sorted({i.partition(":")[2] for i in ids if isinstance(i, str) and re.fullmatch(store + r":\d{1,12}", i, re.A)
                          and i.partition(":")[2] in table[store]}, key=int)
        if not numbers:
            continue
        try:
            found = ask(numbers)
            if region.country() != country:  # it was changed meanwhile, and these are looked up again
                break
            new = {n: {"price": found.get(n), "priced": now} for n in numbers}
            for n, p in new.items():
                p.update(news(table[store][n], p, now))
            table[store] = {**table[store], **{n: {**table[store][n], **p} for n, p in new.items()}}
            out.update({f"{store}:{n}": p for n, p in new.items()})
        except (reviews.LookupFailed, gogshop.GogError) as e:
            problems.append(str(e))
        except (ValueError, TypeError, AttributeError, LookupError):
            problems.append(f"{STORE_NAMES[store]}'s answer wasn't understood.")
    if out:
        save()
    return {"prices": out, "problem": " ".join(problems)}


def ask_gog(numbers):
    with pace.timed("names" if len(numbers) == BATCH["gog"] else ""):
        items = sizes.fetch(NAMES + urllib.parse.quote(",".join(numbers)))
    if not isinstance(items, list):
        raise sizes.LookupFailed("GOG's answer wasn't understood.")
    try:
        prices = gog_prices(numbers)  # what isn't for sale has none
    except gogshop.GogError as e:
        raise sizes.LookupFailed(str(e)) from e
    found = {}
    for i in items:
        number, page = str(i["id"]), str(i.get("slug") or "")
        found[number] = {"name": tidy(i.get("title")), "sold": number in prices, "page": page if re.fullmatch(r"\w+", page, re.A) else "",
                         "price": prices.get(number)}
    return found


ASK = {"steam": ask_steam, "gog": ask_gog}
STORE_NAMES = {"steam": "Steam", "gog": "GOG"}


def wanted(games):
    """{store: numbers of all the DLC the user's games there have and the user doesn't}"""
    return {store: {n for g in games if g["store"] == store and not g["gone"] for n in missing(g) if n.isdigit()} for store in ASK}


def finished(every):
    return {store for store, numbers in every.items() if numbers and all(n in table[store] for n in numbers)}


def due(store, numbers):
    now = time.time()
    return sorted((n for n in numbers if not 0 <= now - table[store].get(n, {}).get("checked", 0) < KEPT), key=int)


def start_over(since):
    """Have what was fetched since then looked up again. It stays until that's done."""
    for store in table:
        table[store] = {n: {**found, "checked": 0} if found.get("checked", 0) >= since else found for n, found in table[store].items()}
    save()


def forget_prices():
    """For another country: the prices of this one go, and all is asked about again, also whether it's for sale. What is always free stays."""
    for store in table:
        table[store] = {n: {**found, "checked": 0, **({} if always_free(found["price"]) else {"price": None, "priced": 0})} for n, found in table[store].items()}
    save()


def about(games):
    """For the window that offers this look-up. Counts DLC, not games."""
    out = {"at": max((f["checked"] for found in table.values() for f in found.values()), default=0), "could": 0, "again": 0, "nothing": 0}
    for store, numbers in wanted(games).items():
        new = sum(n not in table[store] for n in numbers)
        out["could"] += new
        out["again"] += len(due(store, numbers)) - new
        out["nothing"] += sum(n in table[store] and not (table[store][n]["name"] and table[store][n]["sold"]) for n in numbers)
    return out


def is_due():
    """Whether today's check is still to be done. After a problem it's tried again an hour later."""
    now = time.time()
    today = 0 <= now - daily["checked"] < 86400 and time.localtime(now)[:3] == time.localtime(daily["checked"])[:3]
    return daily["on"] and not today and not 0 <= now - daily["tried"] < 3600


def check_today(games):
    """Look up the DLC that isn't known yet, or not for a month, and get new prices for the rest of what's for sale."""
    if not asking.acquire(blocking=False):
        return
    try:
        if not is_due():
            return
        daily["tried"] = time.time()
        problem = look_up(games)[1]
        old = [f"{store}:{n}" for store, numbers in wanted(games).items() for n in numbers
               if (f := table[store].get(n)) and f["name"] and f["sold"] and not 0 <= time.time() - f["priced"] < FRESH]
        problem = update_prices(old)["problem"] or problem
        if not problem:
            daily["checked"] = time.time()
        save()
    finally:
        asking.release()


def handle_daily(body, listed):
    """The daily check, for the page. listed() gives the games."""
    if body.get("action") == "turn":
        with datafiles.change(daily):
            daily["on"] = body.get("on") is True
            save()
    elif body.get("action") == "check":
        check_today(listed())
    return {"on": daily["on"], "due": is_due()}


def look_up(games):
    with asking:
        return look_up_now(games)


def look_up_now(games):
    """Returns (what was found, what went wrong). What did arrive is kept, so trying again goes on from there."""
    every = wanted(games)
    batches = {store: [ask[i:i + BATCH[store]] for i in range(0, len(ask), BATCH[store])] for store, ask in ((s, due(s, every[s])) for s in ASK)}
    problems = []
    whole.update(finished(every))
    first = set(ASK) - whole
    with lock:
        state.update(done=0, total=sum(map(len, batches.values())))
    for store, ask in batches.items():
        state["message"] = f"Getting {STORE_NAMES[store]} DLC names"
        try:
            for batch in ask:
                answers, now = ASK[store](batch), int(time.time())
                found = {n: {"checked": now, "priced": now, **answers.get(n, {"name": "", "sold": False, "page": "", "price": None})} for n in batch}
                for n, f in found.items():
                    f.update(news(table[store].get(n), f, now, store in first))
                table[store] = {**table[store], **found}
                save()  # so closing Game-Shelf loses no more than one of these
                state["done"] += 1
        except (reviews.LookupFailed, sizes.LookupFailed) as e:
            problems.append(str(e))
        except (ValueError, TypeError, AttributeError, LookupError):
            problems.append(f"{STORE_NAMES[store]}'s answer wasn't understood.")
    whole.update(finished(every))
    if any(batches.values()) or first & whole:
        save()
    known = [table[store][n] for store in ASK for n in every[store] if n in table[store]]
    sold = sum(bool(f["name"] and f["sold"]) for f in known)
    if not any(every.values()):
        return "Your Steam and GOG games have no DLC that you don't own.", ""
    return f"Names are known for {sold:,} DLC you don't own. Another {len(known) - sold:,} aren't for sale.", " ".join(problems)
