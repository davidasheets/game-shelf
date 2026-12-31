"""Age ratings, and other details that a launcher doesn't keep on this PC. Contacts the stores only when the user asks.

GOG has a public page for each game with its features, tags and age rating. Steam gives age ratings for many games at once, by Steam's own number.
For games from other stores, the Steam number is the one found when Steam's reviews were looked up, see reviews.py.
Steam only gives the rating of the country asked for, so games without an American rating are asked about again for Germany,
where nearly every game has one.

The same answer has the publisher, release year and tags. They're used for stores whose file asks for them with "fromSteam".
"""
import json
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import datafiles
import logs
import pace
import reviews
import sizes
import steam_tags
import stores
from store_common import FEATURES, tidy, year_of

FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "game-info.json")
PAGE = "https://api.gog.com/v2/games/{}?locale=en-US"
BATCH = 100
KEPT = 180 * 86400  # look a game up again after half a year

BORROWED = {name: store.PAGE["fromSteam"] for name, store in stores.ALL.items() if "fromSteam" in store.PAGE}

ESRB = {"ec": ("Early Childhood", 3), "e": ("Everyone", 6), "e10": ("Everyone 10+", 10), "t": ("Teen", 13), "m": ("Mature 17+", 17), "ao": ("Adults Only 18+", 18)}
ESRB_AGES = {3: "ec", 6: "e", 10: "e10", 13: "t", 17: "m", 18: "ao"}  # as GOG writes them
GERMAN = {4: "USK", 17: "Steam"}  # Steam's numbers for who gave the rating. It rates games itself where the law needs one.
GOG_BOARDS = {"pegiRating": "PEGI", "uskRating": "USK", "brRating": "ClassInd", "gogRating": "GOG"}  # after ESRB, in the order they're used
GOG_FEATURES = {
    "single": ["Single-player"], "multi": ["Multiplayer"], "coop": ["Co-op", "Multiplayer"], "achievements": ["Achievements"],
    "cloud_saves": ["Cloud saves"], "controller_support": ["Controller support"], "vr": ["VR"],
    "galaxy_multiplayer": ["Online multiplayer", "Multiplayer"],
}
GOG_TAGS = {  # GOG's tags that Steam has under another name, so both stores use one
    "Role-playing": "RPG", "FPP": "First-Person", "TPP": "Third Person", "Point-and-click": "Point & Click", "Managerial": "Management",
    "Detective-mystery": "Detective", "Economic": "Economy", "Off-road": "Offroad", "Educational": "Education",
}

lock = threading.Lock()
table = {"gog": {}, "steam": {}}
# gog: {number: {"checked", "features": [GOG's ids], "tags": [names], "rating"}}, steam: {number: {"checked", "rating"}},
# and also "publisher", "year" and "tags" if a game from a store in BORROWED needs them.
# A rating is {"board", "name", "age"}, or None if there is none.
state = {"done": 0, "total": 0, "message": "", "error": ""}


def load():
    try:
        data = datafiles.load(FILE)
        for store in table:
            if isinstance(data.get(store), dict):
                table[store] = {n: datafiles.fitted(found, {"checked": 0}, features=datafiles.are_texts, tags=datafiles.are_texts, publisher=datafiles.is_text,
                                                    year=datafiles.or_none(datafiles.is_number), rating=datafiles.or_none(stores.is_rating))
                                for n, found in data[store].items() if isinstance(found, dict)}
    except (OSError, ValueError, AttributeError):
        pass  # never fetched, or damaged: the button fetches it again


def save():
    datafiles.save(FILE, table, indent=0)


def steam_number(game_id):
    """Steam's number for a game from any store, or None."""
    store, _, number = game_id.partition(":")
    if store == "steam":
        return number
    app = (reviews.table["games"].get(game_id) or {}).get("app")
    return str(app) if app else None


def add_to(public):
    """Fill in what was looked up for a game that's sent to the page."""
    store, _, number = public["id"].partition(":")
    if store == "gog":
        found = table["gog"].get(number) or {}
        names = {name for f in found.get("features") or [] for name in GOG_FEATURES.get(f, [])}
        public["features"], public["tags"] = sorted(names, key=FEATURES.index), list(dict.fromkeys(GOG_TAGS.get(t, t) for t in found.get("tags") or []))
        public["ageRating"] = found.get("rating")
    said = table["steam"].get(steam_number(public["id"])) or {}
    if not public["ageRating"]:
        public["ageRating"] = said.get("rating")
    for field in BORROWED.get(store, ()):
        public[field] = public[field] or said.get(field) or public[field]


def aged(board, age):
    return {"board": board, "name": "All ages" if not age else f"{age}+", "age": age}


def american(code):
    return {"board": "ESRB", "name": ESRB[code][0], "age": ESRB[code][1]} if code in ESRB else None


def from_steam(item):
    """The rating in Steam's answer about a game, or None."""
    given = item.get("game_rating") or {}
    board, text = given.get("agency"), str(given.get("rating") or "").lower()
    if board == 1:
        return american(text)
    return aged(GERMAN[board], int(text)) if board in GERMAN and re.fullmatch(r"\d{1,2}", text) else None


def details(item):
    """The rest of what Steam's answer says about a game."""
    release, makers = item.get("release") or {}, (item.get("basic_info") or {}).get("publishers") or []
    when = release.get("original_release_date") or release.get("steam_release_date")
    listed = sorted(item.get("tags") or [], key=lambda t: -(t.get("weight") or 0))  # the most used first
    return {"publisher": ", ".join(name for name in (tidy(m.get("name")) for m in makers) if name), "year": year_of(when),
            "tags": [steam_tags.NAMES[t["tagid"]] for t in listed if t.get("tagid") in steam_tags.NAMES]}


def from_gog(page):
    """What GOG's page of a game says."""
    inside = page.get("_embedded") or {}
    rating = american(ESRB_AGES.get((inside.get("esrbRating") or {}).get("ageRating")))
    for key, board in GOG_BOARDS.items():
        age = (inside.get(key) or {}).get("ageRating")
        if not rating and type(age) is int and 0 <= age <= 21:
            rating = aged(board, age)
    return {"features": [str(f["id"]) for f in inside.get("features") or [] if f.get("id")],
            "tags": [t for t in (tidy(t.get("name")) for t in inside.get("tags") or []) if t], "rating": rating}


def step(message, total=None):
    with lock:
        if total is None:
            state["done"] += 1
        else:
            state.update(done=0, total=total)
        state["message"] = message


def missing(store, numbers, described=()):
    now = time.time()

    def due(number):
        found = table[store].get(number) or {}
        return not 0 <= now - found.get("checked", 0) < KEPT or number in described and "tags" not in found

    return sorted({n for n in numbers if n.isdigit() and due(n)}, key=int)


def ask_gog(numbers):
    """Returns what went wrong, or "". What did arrive is kept, so trying again goes on from there."""
    ask, found, failed = missing("gog", numbers), {}, []
    step("Getting GOG details", len(ask))

    def one(number):
        if not failed:  # stop asking once a request has failed for good
            try:
                with pace.timed("files"):
                    page = sizes.fetch(PAGE.format(number))  # None if GOG has no page for it any more
                found[number] = {"checked": int(time.time()), **from_gog(page if isinstance(page, dict) else {})}
            except sizes.LookupFailed as e:
                failed.append(str(e))
            except (ValueError, TypeError, AttributeError, LookupError):
                found[number] = {"checked": int(time.time()), "features": [], "tags": [], "rating": None}
        step("Getting GOG details")

    with ThreadPoolExecutor(sizes.THREADS) as pool:
        for at in range(0, len(ask), BATCH):
            list(pool.map(one, ask[at:at + BATCH]))
            if found:
                table["gog"] = {**table["gog"], **found}
                save()
                found.clear()
    return failed[0] if failed else ""


def ask_about(apps, country):
    """{number: Steam's answer about it}"""
    query = {"ids": [{"appid": int(a)} for a in apps], "context": {"language": "english", "country_code": country},
             "data_request": {"include_ratings": True, "include_release": True, "include_basic_info": True, "include_tag_count": 20}}
    with pace.timed("items" if len(apps) == BATCH else ""):
        reply = reviews.fetch(reviews.ITEMS + urllib.parse.urlencode({"input_json": json.dumps(query, separators=(",", ":"))}))
    return {str(i["appid"]): i for i in (reply.get("response") or {}).get("store_items") or [] if i.get("appid")}


def ask_steam(numbers, described=()):
    """The same for Steam's age ratings, and for its other details of the games in described."""
    ask = missing("steam", numbers, described)
    batches = [ask[i:i + BATCH] for i in range(0, len(ask), BATCH)]
    step("Getting Steam details", len(batches))
    try:
        for batch in batches:
            answers = ask_about(batch, "US")
            found = {n: {"checked": int(time.time()), "rating": from_steam(answers.get(n, {})), **(details(answers.get(n, {})) if n in described else {})} for n in batch}
            rest = [n for n in batch if not found[n]["rating"]]
            for n, answer in (ask_about(rest, "DE") if rest else {}).items():
                if n in found:
                    found[n]["rating"] = from_steam(answer)
            table["steam"] = {**table["steam"], **found}
            save()
            step("Getting Steam details")
    except reviews.LookupFailed as e:
        return str(e)
    return ""


def start_over(since):
    """Have what was fetched since then looked up again. It stays until that's done."""
    for store in table:
        table[store] = {n: {**found, "checked": 0} if found.get("checked", 0) >= since else found for n, found in table[store].items()}
    save()


def about(games):
    """For the window that offers this look-up. Counts the games that lack something and haven't been asked about."""
    out = {"at": max((f.get("checked", 0) for store in table.values() for f in store.values()), default=0),
           "rating": 0, "features": 0, "borrowed": 0, "nothing": 0, "waiting": 0}
    for g in games:
        store, _, number = g["id"].partition(":")
        if g["gone"] or store == "custom":
            continue
        public, app = dict(g), steam_number(g["id"])
        add_to(public)
        said = table["steam"].get(app) if app else None
        new_at_gog = store == "gog" and number not in table["gog"]
        out["features"] += new_at_gog
        out["borrowed"] += store in BORROWED and bool(app) and "tags" not in (said or {})
        if not public["ageRating"]:
            unasked = new_at_gog or bool(app) and said is None
            out["rating" if unasked else "nothing" if app or store == "gog" else "waiting"] += 1
    return out


def left(games):
    """About how many numbers GOG and Steam are still to be asked about."""
    games = [g for g in games if not g["gone"] and g["store"] != "custom"]
    rated = {n for n, f in table["gog"].items() if f.get("rating")}
    steam = {steam_number(g["id"]) for g in games if g["store"] in BORROWED or not (g["store"] == "gog" and g["id"][4:] in rated)} - {None}
    return len(missing("gog", [g["id"][4:] for g in games if g["store"] == "gog"])) + len(missing("steam", steam))


def look_up(games):
    """Returns (what was found, what went wrong)."""
    games = [g for g in games if not g["gone"] and g["store"] != "custom"]
    gog = [g["id"][4:] for g in games if g["store"] == "gog"]
    problems = [ask_gog(gog)]
    unrated = [g["id"] for g in games if not (g["store"] == "gog" and (table["gog"].get(g["id"][4:]) or {}).get("rating"))]
    lent = {steam_number(g["id"]) for g in games if g["store"] in BORROWED} - {None}
    problems.append(ask_steam({n for n in map(steam_number, unrated) if n}, lent))
    shown = [dict(g) for g in games]
    for public in shown:
        add_to(public)

    def known(store, fields):
        there = [g for g in shown if g["store"] == store]
        return f"for {sum(any(g[f] for f in fields) for g in there):,} of {len(there):,} {stores.ALL[store].PAGE['name']} games" if there else ""

    parts = [f"Age ratings are known for {sum(bool(g['ageRating']) for g in shown):,} of {len(games):,} games"]
    parts += [f"{what} {count}" for what, count in (("features or tags", known("gog", ["features", "tags"])),
                                                    *(("Steam's details", known(s, fields)) for s, fields in BORROWED.items())) if count]
    message = ", and ".join(parts) if len(parts) < 3 else ", ".join(parts[:-1]) + ", and " + parts[-1]
    return message + ".", " ".join(p for p in problems if p)
