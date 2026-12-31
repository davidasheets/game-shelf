"""Steam's player reviews for games owned only on GOG or Epic. Contacts Steam only when the user asks.

Most games are matched by Steam's own number for them, which the PCGamingWiki list has.
The rest are searched for by title, and there a result counts only if its name is the same.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import datafiles
import logs
import pace
import saves
import web

FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "steam-reviews.json")
SEARCH = "https://store.steampowered.com/api/storesearch/?"
ITEMS = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?"
BATCH = 50
THREADS = 3
AT_ONCE = 100  # games, before what was found is saved
PART_KEPT = 7 * 86400

lock = threading.Lock()
table = {"checked": 0, "games": {}, "none": []}  # games: {game id: {"app", "name", "percent", "level", "count"}}, none: ids nothing was found for
# "part": {"since": when it began, "ids": the games done so far}, only while a look-up hasn't got to its end
state = {"done": 0, "total": 0, "message": "", "error": ""}


class LookupFailed(Exception):
    pass


def load():
    global table
    try:
        data = datafiles.load(FILE)
        if isinstance(data.get("games"), dict):
            table = datafiles.fitted(data, {"checked": 0, "games": {}, "none": []})
            table["games"] = {i: g for i, g in data["games"].items()
                              if isinstance(g, dict) and all(datafiles.is_number(g.get(k)) for k in ("app", "percent", "level"))}
            part = table.pop("part", None)
            if isinstance(part, dict) and datafiles.is_number(part.get("since")) and datafiles.are_texts(part.get("ids")):
                table["part"] = part
    except (OSError, ValueError, AttributeError):
        pass  # never fetched, or damaged: the button fetches it again


def add_to(public):
    """Fill in a game's reviews if its own store has none."""
    found = table["games"].get(public["id"])
    if found and not public["reviews"]:
        public["reviews"], public["reviewLevel"] = found["percent"], found["level"]


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "game-shelf"})
    for wait in (2, 6, None):
        try:
            with web.urlopen(request, timeout=20) as reply:
                return datafiles.parsed(reply.read(20_000_000))
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code == 403:
                raise LookupFailed("Steam asked for fewer requests. Try again in a few minutes.")
            problem = f"Steam answered with error {e.code}."
        except (OSError, ValueError):
            problem = "Steam couldn't be reached."
        if wait:
            time.sleep(wait)
    raise LookupFailed(problem)


def wanted(games):
    """{title key: [games]} for games without Steam reviews of their own."""
    groups = {}
    for game in games:
        if not game["gone"] and game["title"]:
            groups.setdefault(saves.title_key(game["title"]), []).append(game)
    return {key: group for key, group in groups.items() if key and not any(g["reviews"] or g["store"] == "steam" for g in group)}


def about(games):
    """For the window that offers this look-up."""
    ids, none = {g["id"] for group in wanted(games).values() for g in group}, set(table.get("none") or [])
    left = ids - set(table["games"])
    return {"at": table["checked"], "games": len(ids), "could": len(left - none), "nothing": len(left & none)}


def numbers():
    """The PCGamingWiki list turned around: {wiki title: [Steam numbers]}."""
    out = {}
    for game_id, title in saves.by_id.items():
        store, _, number = game_id.partition(":")
        if store == "steam" and number.isdigit():
            out.setdefault(title, []).append(int(number))
    return out


def fits(one, other):
    """Whether one title key is the other plus more words, but not plus a year, which means another version."""
    if one not in other and other not in one:
        return False
    return set(re.findall(r"(?:19|20)\d\d", other)) <= set(re.findall(r"(?:19|20)\d\d", one))


def search(title):
    query = urllib.parse.urlencode({"term": re.sub("[™®©]", "", title), "l": "english", "cc": "US"})
    key = saves.title_key(title)
    with pace.timed("search"):
        found = fetch(SEARCH + query)
    return [int(i["id"]) for i in found.get("items") or [] if saves.title_key(i.get("name", "")) == key]


def details(apps):
    query = {"ids": [{"appid": a} for a in apps], "context": {"language": "english", "country_code": "US"},
             "data_request": {"include_reviews": True}}
    with pace.timed("items" if len(apps) == BATCH else ""):  # a few games take less, and would make the usual time too short
        reply = fetch(ITEMS + urllib.parse.urlencode({"input_json": json.dumps(query, separators=(",", ":"))}))
    return {i["appid"]: i for i in reply.get("response", {}).get("store_items") or [] if i.get("appid")}


def best(apps, names, info, main=()):
    """The most reviewed app whose name matches, or None. The wiki page's main app may have a subtitle too."""
    found = None
    for app in apps:
        item = info.get(app) or {}
        review = (item.get("reviews") or {}).get("summary_filtered") or {}
        name = saves.title_key(item.get("name") or "")
        if not all(datafiles.is_number(review.get(k)) for k in ("review_score", "review_count", "percent_positive")):
            continue
        if not review["review_score"] or not (name in names or app in main and any(fits(n, name) for n in names)):
            continue
        if not found or review["review_count"] > found["count"]:
            found = {"app": app, "name": item["name"], "percent": review["percent_positive"],
                     "level": review["review_score"], "count": review["review_count"]}
    return found


def to_search(games):
    """For how many games Steam still has to be searched by title. A guess while the PCGamingWiki list isn't here."""
    done = begun()
    groups = {key: group for key, group in wanted(games).items() if not done.issuperset(g["id"] for g in group)}
    if not saves.by_id:
        return len(groups) // 3
    known = numbers()
    return sum(not any(known.get(saves.page_for(g)) for g in group) for group in groups.values())


def step(message, total=None):
    with lock:
        if total is not None:
            state.update(done=0, total=total)
        else:
            state["done"] += 1
        state["message"] = message


def begun(now=None):
    """Ids of the games a look-up that didn't get to its end has done already. After a week it starts over."""
    part = table.get("part") or {}
    return set(part["ids"]) if part and 0 <= (now or time.time()) - part["since"] < PART_KEPT else set()


def start_over(since):
    """Forget how far an unfinished look-up got. Its scores stay until they're looked up again."""
    if table.pop("part", None):
        datafiles.save(FILE, table, indent=0)


def left(games):
    """How many games are still to be looked up."""
    done = begun()
    return sum(not done.issuperset(g["id"] for g in group) for group in wanted(games).values())


def look_up(games):
    """Saves after every few games, so one that's cut short goes on from there the next time."""
    global table
    if not saves.by_id:  # without the list, every title would have to be sent
        raise LookupFailed("The PCGamingWiki list isn't here yet. Press Refresh PCGamingWiki save information first.")
    groups, known, done, now = wanted(games), numbers(), begun(), int(time.time())
    since = table["part"]["since"] if done else now
    todo = [key for key, group in groups.items() if not done.issuperset(g["id"] for g in group)]
    step("Getting Steam reviews", len(todo))
    for at in range(0, len(todo), AT_ONCE):
        some = {key: groups[key] for key in todo[at:at + AT_ONCE]}
        found, ids = find(some, known), {g["id"] for group in some.values() for g in group}
        done |= ids
        table = {"checked": table["checked"], "games": {**{i: f for i, f in table["games"].items() if i not in ids}, **found},
                 "none": sorted(set(table.get("none") or []) - ids | ids - set(found)), "part": {"since": since, "ids": sorted(done)}}
        datafiles.save(FILE, table, indent=0)
    every = {g["id"] for group in groups.values() for g in group}
    out = {i: f for i, f in table["games"].items() if i in every}
    table = {"checked": int(time.time()), "games": out, "none": sorted(every - set(out))}
    datafiles.save(FILE, table, indent=0)
    matched = sum(any(g["id"] in out for g in group) for group in groups.values())
    return f"Found Steam reviews for {matched:,} of {len(groups):,} games."


def find(groups, known):
    """{game id: its reviews} for those of these games that Steam has."""
    apps, names, main, failed = {}, {}, {}, []
    for key, group in groups.items():
        pages = filter(None, map(saves.page_for, group))
        # The list sometimes files a store number under a related game, so the page's name has to fit.
        page = next((p for p in pages if saves.title_key(p) in key or key in saves.title_key(p)), None)
        main[key] = [int(i[6:]) for i in saves.table["games"].get(page, {}).get("ids", []) if i.startswith("steam:")]
        apps[key] = known.get(page) or []
        names[key] = {key, saves.title_key(page)} if page else {key}

    def one(key):
        if not apps[key] and not failed:  # stop asking once a request has failed for good
            try:
                apps[key] = search(groups[key][0]["title"])
            except LookupFailed as e:
                failed.append(str(e))
        step("Getting Steam reviews")

    with ThreadPoolExecutor(THREADS) as pool:
        list(pool.map(one, groups))
    if failed:
        raise LookupFailed(failed[0])
    every, info = sorted({a for list_ in apps.values() for a in list_}), {}
    for at in range(0, len(every), BATCH):
        info.update(details(every[at:at + BATCH]))
    out = {}
    for key, group in groups.items():
        found = best(apps[key], names[key], info, main[key])
        if found:
            out.update((g["id"], found) for g in group)
    return out
