"""Games that can be claimed for free right now.

Three public lists: Epic's own, Steam's own search, and GamerPower (https://www.gamerpower.com/api-read), which also
covers GOG and smaller shops and asks for a link back. GamerPower has another one of free DLC and in-game items. The page shows
only those for the user's own games, and works that out itself. Nothing about the user or the library is sent to any of them, only the country to Epic and Steam.
Amazon Luna has no list a program may use, so the page only links to it.
"""
import html
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import datafiles
import region
import web
from store_common import tidy

FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "giveaways.json")
NAMES = {"epic": "Epic", "steam": "Steam", "gamerpower": "GamerPower", "items": "GamerPower"}
SOURCES = ("epic", "steam", "gamerpower")  # those that list whole games
ADDRESS = {
    "epic": "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=en-US&country=US&allowCountries=US",
    "steam": "https://store.steampowered.com/search/results/?query&maxprice=free&specials=1&category1=998&cc=us&l=english&infinite=1",
    "gamerpower": "https://www.gamerpower.com/api/giveaways?platform=pc&type=game",
    "items": "https://www.gamerpower.com/api/giveaways?platform=pc&type=loot"}
LOCAL = {"epic": "country=US&allowCountries=US", "steam": "cc=us"}  # what differs by country: the prices, and sometimes what is free
EPIC_FREE = "https://store.epicgames.com/en-US/free-games"
RETRY = 3600  # seconds before a list that failed is tried again

lock = threading.RLock()  # for the data below
asking = threading.Lock()  # one check at a time
found = {}  # {source: {"games": [...], "checked": when it last worked, "tried": when it was last asked, "problem": ""}}
marks = {"hidden": [], "seen": [], "daily": True, "lunaAt": 0}  # lunaAt: when Luna's page was last opened from here


class GiveawayError(Exception):
    pass


def passed(moment):
    """When something was done, or 0 for a time that can't be right, so it's done again."""
    moment = float(moment)
    return moment if 0 <= moment <= time.time() else 0.0


def load():
    try:
        data = datafiles.load(FILE)
        for source in NAMES:
            s = data["found"].get(source)
            if s and all(isinstance(g["id"], str) and isinstance(g["title"], str) for g in s["games"]):
                texts = dict.fromkeys(("id", "store", "title", "link", "image", "worth", "steam", "endDay", *(("works", "added") if source == "items" else ())), "")
                found[source] = {"games": [*filter(None, (usable(datafiles.fitted(g, {**texts, "starts": None, "ends": None})) for g in s["games"]))], "checked": passed(s["checked"]), "tried": passed(s["tried"]), "problem": str(s["problem"])}
        for name in ("hidden", "seen"):
            marks[name] = [i for i in data[name] if isinstance(i, str)]
        marks["daily"] = data["daily"] is not False
        marks["lunaAt"] = datafiles.fitted(data, {"lunaAt": 0})["lunaAt"]
        early = upcoming()
        marks["seen"] = [i for i in marks["seen"] if i not in early]  # versions up to 1.2.0 counted those as seen
    except FileNotFoundError:
        pass
    except (ValueError, LookupError, TypeError, AttributeError):
        found.clear()
        os.replace(FILE, FILE + ".damaged")  # set aside for repair


def save():
    datafiles.save(FILE, {"found": found, **marks})


# ---------------------------------------------------------------- reading the three lists

def address(source):
    where = LOCAL.get(source, "")
    return ADDRESS[source].replace(where, where.replace("US", region.country()).replace("us", region.country().lower())) if where else ADDRESS[source]


def fetch(source):
    request = urllib.request.Request(address(source), headers={"User-Agent": "Game-Shelf/1.0"})
    with web.urlopen(request, timeout=20) as r:
        return datafiles.parsed(r.read(10_000_000))


def key(title):
    return "".join(c for c in title.casefold() if c.isalnum())


def picture(address):
    return address if isinstance(address, str) and re.fullmatch(r"https://[^\s\"'<>\\]+", address) else ""


def game(store, title, link, **more):
    """"ends" is an exact time; "endDay" is only a date, for lists that don't say in which time zone."""
    return {"id": f"{store}:{key(title)}", "store": store, "title": title, "link": link, "image": "", "worth": "", "steam": "",
            "starts": None, "ends": None, "endDay": "", **more}


def usable(g):
    """This giveaway, or None without a title that can be seen. A last day that isn't in any calendar counts as not given."""
    if not tidy(g["title"]):
        return None
    try:
        datetime.fromisoformat(g["endDay"] or "2000-01-01")
    except ValueError:
        g = {**g, "endDay": ""}
    return g


def moment(text):
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())


def read_epic(data):
    games = []
    for e in data["data"]["Catalog"]["searchStore"]["elements"]:
        offers = e.get("promotions") or {}
        times = [(moment(o["startDate"]), moment(o["endDate"]))
                 for part in ("promotionalOffers", "upcomingPromotionalOffers") for group in offers.get(part) or []
                 for o in group["promotionalOffers"] if o["discountSetting"]["discountPercentage"] == 0]  # what's left to pay
        times = sorted(t for t in times if t[1] > time.time())
        if not times:
            continue
        slugs = [m.get("pageSlug") for part in (e.get("offerMappings"), (e.get("catalogNs") or {}).get("mappings")) for m in part or []]
        slug = next((s for s in [*slugs, e.get("productSlug")] if isinstance(s, str) and re.fullmatch(r"[\w-]+(/home)?", s, re.A)), "")
        bundle = any(c.get("path") == "bundles" for c in e.get("categories") or [])
        link = f"https://store.epicgames.com/en-US/{'bundles' if bundle else 'p'}/{slug.removesuffix('/home')}" if slug else EPIC_FREE
        images = {i["type"]: picture(i["url"]) for i in e.get("keyImages") or []}
        price = e["price"]["totalPrice"]
        worth = price["fmtPrice"]["originalPrice"] if price["originalPrice"] else ""
        games.append(game("epic", e["title"], link, worth=str(worth), starts=times[0][0], ends=times[0][1],
                          image=images.get("OfferImageWide") or images.get("DieselStoreFrontWide") or images.get("VaultClosed") or ""))
    return games


def read_steam(data):
    games = []
    for row in re.split(r"(?=<a href=\"https://store\.steampowered\.com/app/)", data["results_html"])[1:]:
        number, title = re.search(r"/app/(\d+)", row), re.search(r'class="title">([^<]+)<', row)
        # The search also returns games that only have something free about them, so the discount itself has to be 100%.
        if not (number and title and re.search(r'data-price-final="0"[^>]*data-discount="100"', row)):
            continue
        image, usual = re.search(r'<img src="([^"]+)"', row), re.search(r'discount_original_price">([^<]+)<', row)
        games.append(game("steam", html.unescape(title[1]).strip(), f"https://store.steampowered.com/app/{number[1]}/", steam=number[1],
                          image=picture(html.unescape(image[1])) if image else "", worth=usual[1].strip() if usual else ""))
    return games


SHOPS = (("epic", "epic"), ("steam", "steam"), ("gog", "gog"), ("itch", "itch.io"), ("indiegala", "IndieGala"), ("stove", "Stove"))


def read_gamerpower(data):
    games = []
    for g in data if isinstance(data, list) else []:  # it answers with a message instead of a list when there are none
        link = str(g.get("open_giveaway_url") or "")
        if not re.fullmatch(r"https://www\.gamerpower\.com/[\w/-]+", link, re.A):
            continue
        name = str(g["title"])
        title = re.sub(r"\s*(\([^()]*\))?\s*((steam|epic games|epic|gog|pc)\s+)?(key\s+)?giveaway\s*$", "", name, flags=re.I).strip() or name
        where = name[len(title):] + " " + str(g.get("platforms") or "")
        if re.search(r"amazon|prime gaming|\bluna\b", where, re.I):
            store = "luna"
        else:
            store = next((shop for word, shop in SHOPS if word in where.lower()), "Another shop")
        end = str(g.get("end_date") or "")[:10]
        worth = str(g.get("worth") or "")
        games.append(game(store, title, link, image=picture(g.get("thumbnail")), worth=worth if worth.startswith("$") else "",
                          endDay=end if re.fullmatch(r"\d{4}-\d\d-\d\d", end) else ""))
    return games


WORKS = (("steam", "steam"), ("epic games", "epic"), ("gog", "gog"), ("battle.net", "battlenet"), ("itch.io", "itch"), ("ubisoft", "ubisoft"), ("origin", "ea"), ("ea app", "ea"))


def read_items(data):
    """"works": the stores whose copy of the game an item is for, such as "steam epic", or "" for any, which is usual for codes."""
    items = []
    for g in data if isinstance(data, list) else []:
        link = next((a for a in (g.get("gamerpower_url"), g.get("open_giveaway_url")) if re.fullmatch(r"https://www\.gamerpower\.com/[\w/-]+", str(a or ""), re.A)), "")
        if not link:
            continue
        name = str(g["title"])
        title = re.sub(r"\s*(\([^()]*\))?\s*((steam|epic games|epic|gog|pc)\s+)?((dlc|keys?|codes?)\s+)?giveaway\s*$", "", name, flags=re.I).strip() or name
        where = (name[len(title):] + " " + str(g.get("platforms") or "")).lower()
        end, added, worth = str(g.get("end_date") or "")[:10], str(g.get("published_date") or "")[:10], str(g.get("worth") or "")
        items.append({**game("items", title, link, image=picture(g.get("thumbnail")), worth=worth if worth.startswith("$") else "",
                             endDay=end if re.fullmatch(r"\d{4}-\d\d-\d\d", end) else ""),
                      "works": " ".join(sorted({store for word, store in WORKS if word in where})), "added": added if re.fullmatch(r"\d{4}-\d\d-\d\d", added) else ""})
    return items


READ = {"epic": read_epic, "steam": read_steam, "gamerpower": read_gamerpower, "items": read_items}


def ask(source):
    now, country = time.time(), region.country()
    try:
        games = [*filter(None, map(usable, READ[source](fetch(source))))]
    except OSError:
        problem = f"Couldn't reach {NAMES[source]}."
    except (ValueError, LookupError, TypeError, AttributeError):
        problem = f"{NAMES[source]} sent a list Game-Shelf couldn't read."
    else:
        with lock:
            found[source] = {"games": games, "checked": now, "tried": now, "problem": ""}
            if country != region.country():  # it was changed meanwhile
                ask_again()
        return
    with lock:
        found[source] = {"games": [], "checked": 0, **found.get(source, {}), "tried": now, "problem": problem}


# ---------------------------------------------------------------- what's on now

def over(g, now):
    if g["ends"]:
        return g["ends"] <= now
    # Only a date: it counts until that day is over in UTC.
    return bool(g["endDay"]) and datetime.fromisoformat(g["endDay"]).replace(tzinfo=timezone.utc).timestamp() + 24 * 3600 <= now


def current():
    """Every giveaway once, with a shop's own list first and GamerPower filling in what it leaves out."""
    now, games, ended = time.time(), {}, set()
    for source in SOURCES:
        for g in found.get(source, {}).get("games", []):
            if over(g, now) or g["id"] in ended:
                ended.add(g["id"])  # so a list with only a date can't keep it going
                continue
            first = games.setdefault(g["id"], dict(g))
            for field in ("worth", "image", "endDay"):
                first[field] = first[field] or g[field]
    return list(games.values())


def current_items():
    now = time.time()
    return list({g["id"]: g for g in found.get("items", {}).get("games", []) if not over(g, now)}.values())


def stale(source):
    """Whether to ask for this list: once a day, and again when a giveaway in it has started or ended since."""
    s, now = found.get(source), time.time()
    if not s:
        return True
    if now - s["tried"] < (RETRY if s["problem"] else 600):
        return False
    if s["problem"] or time.localtime(s["checked"])[:3] != time.localtime(now)[:3]:
        return True
    turns = [t for one in found.values() for g in one["games"] if g["store"] == "epic" for t in (g["starts"], g["ends"]) if t]
    return source not in ("steam", "items") and any(s["checked"] < t <= now for t in turns)


def ask_again():
    """For another country: Epic's and Steam's lists are asked for again. Until then the last ones show."""
    with lock:
        for source in LOCAL:
            if source in found:
                found[source] = {**found[source], "checked": 0, "tried": 0}


def upcoming():
    """Those that haven't started. They're listed, but only count as seen once they can be claimed."""
    return {g["id"] for g in current() if g["starts"] and g["starts"] > time.time()}


def public():
    with lock:
        return {"games": current(), "items": current_items(), "itemsChecked": found.get("items", {}).get("checked", 0), "hidden": marks["hidden"], "seen": marks["seen"], "daily": marks["daily"], "lunaAt": marks["lunaAt"],
                "due": marks["daily"] and any(map(stale, NAMES)),
                "checked": min((found[s]["checked"] if s in found else 0 for s in SOURCES), default=0),
                "problems": [*dict.fromkeys(found[s]["problem"] for s in NAMES if found.get(s, {}).get("problem"))]}


def handle(body):
    action = body.get("action")
    if action in ("check", "daily-check"):
        if not asking.acquire(blocking=False):
            return public()  # another check is running already
        try:
            with lock:
                sources = list(NAMES) if action == "check" else [s for s in NAMES if marks["daily"] and stale(s)]
            if sources:
                with ThreadPoolExecutor(len(sources)) as pool:
                    list(pool.map(ask, sources))
                with lock:
                    save()
        finally:
            asking.release()
        return public()
    if action == "list":
        return public()
    with lock, datafiles.change(marks):
        if action in ("hide", "show"):
            number = body.get("id")
            if number not in {g["id"] for g in (*current(), *current_items())}:
                raise GiveawayError("That giveaway is no longer on the list.")
            marks["hidden"] = [i for i in marks["hidden"] if i != number] + [number] * (action == "hide")
            marks["hidden"] = marks["hidden"][-2000:]
        elif action == "seen":
            early = upcoming()
            marks["seen"] = [g["id"] for g in current() if g["id"] not in early]
        elif action == "daily":
            marks["daily"] = body.get("on") is True
        elif action == "luna":
            marks["lunaAt"] = time.time()
        else:
            raise GiveawayError("Game-Shelf doesn't know that request.")
        save()
    return public()
