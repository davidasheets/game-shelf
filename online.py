"""What the page's "Get online information" window offers: five look-ups that run only when the user asks, one after the other.

Each has its own file: saves.py (the PCGamingWiki list), reviews.py, sizes.py, gameinfo.py and addons.py, with about(games) for what the
window says. Here are their order and how far they are.
"""
import threading
import time

import addons
import datafiles
import gameinfo
import logs
import pace
import reviews
import saves
import sizes
import stores


def get_saves(games):
    with pace.timed("list"):
        found = saves.update_now()
    changed = f"{found['changed']:,} changed." if found["changed"] else "Nothing has changed since last time."
    return f"Save information downloaded for {found['games']:,} games. {changed}"


def get_reviews(games):
    try:
        return reviews.look_up(games)
    except Exception as e:  # said here, because this one can look up again what it had
        raise stores.StoreError(f"{said(e)} The scores you have are kept.") from e


# In the order "Get everything" takes: reviews need the list, and the details need the Steam numbers that reviews find.
ALL = {"saves": get_saves, "reviews": get_reviews, "sizes": lambda games: sizes.look_up(games), "details": lambda games: gameinfo.look_up(games),
       "dlc": lambda games: addons.look_up(games)}
PROGRESS = {"reviews": reviews, "sizes": sizes, "details": gameinfo, "dlc": addons}  # each has its own state

lock = threading.Lock()
waiting = []
results = {}  # {look-up: {"text", "ok"}} since something was asked for while none was busy
state = {"now": "", "finished": 0}  # finished: how many have ended, so the page notices each


unfinished = {}  # {look-up: how much it had to do when it began, 0 if it hasn't} for what was asked for and hasn't ended. app.py keeps it,
# so that the page can offer to go on when Game-Shelf was closed before the end
begun = {"version": "", "since": 0, "over": False}  # the Game-Shelf that began those, and when. over: they start from the beginning
version = ""  # app.py puts its own here


def keep():
    """app.py puts its own here, which saves unfinished."""


# How much each still has to do, in games or DLC.
LEFT = {"saves": lambda games: 1, "reviews": lambda games: reviews.left(games), "details": lambda games: gameinfo.left(games),
        "sizes": lambda games: sum(sizes.about(games)[k] for k in ("could", "newer")), "dlc": lambda games: sum(addons.about(games)[k] for k in ("could", "again"))}


def far(games):
    """For the offer to go on: {look-up: {"total", "left"}}"""
    return {name: {"total": total, "left": LEFT[name](games)} for name, total in list(unfinished.items())}


def forget():
    """The user doesn't want to go on."""
    with lock:
        if not state["now"]:
            unfinished.clear()


def check_version(converted):
    """After an update, or when a data file was converted, what a look-up does or saves may have changed. So the unfinished ones start over."""
    if not unfinished or begun["version"] == version and not converted:
        return
    for name, total in unfinished.items():
        if total and name in PROGRESS:  # it had begun
            PROGRESS[name].start_over(begun["since"])
        unfinished[name] = 0
    begun.update(version=version, since=int(time.time()), over=True)
    keep()


def said(e):
    if isinstance(e, (reviews.LookupFailed, sizes.LookupFailed, stores.StoreError, datafiles.NotSaved)):
        return str(e)
    logs.problem()
    return f"The lookup failed ({type(e).__name__})."


def start(names, listed):
    """Look these up in the background, after any that are still busy. listed() gives the games, asked for as each one starts."""
    with lock:
        if not state["now"]:
            results.clear()
        if not unfinished:
            begun.update(version=version, since=int(time.time()), over=False)
        for name in ALL:
            if name in names and name != state["now"] and name not in waiting:
                waiting.append(name)
                results.pop(name, None)
                unfinished.setdefault(name, 0)
        begin = waiting and not state["now"]
        if begin:
            state["now"] = waiting.pop(0)
    keep()
    if not begin:
        return
    threading.Thread(target=run, args=(listed,), daemon=True).start()


def run(listed):
    while state["now"]:
        name = state["now"]
        if name in PROGRESS:
            PROGRESS[name].state.update(done=0, total=0, message="Starting", error="")
        try:
            games = listed()
            unfinished[name] = max(unfinished.get(name, 0), LEFT[name](games))
            keep()
            answer = ALL[name](games)
            text, problem = answer if isinstance(answer, tuple) else (answer, "")
        except Exception as e:
            text, problem = "", said(e)
        unfinished.pop(name, None)  # also after a problem, which the user has been told
        keep()
        with lock:
            results[name] = {"text": problem or text, "ok": not problem}
            state.update(now=waiting.pop(0) if waiting else "", finished=state["finished"] + 1)


def status():
    with lock:
        now = state["now"]
        far = dict(PROGRESS[now].state) if now in PROGRESS else {"message": "Downloading" if now else "", "done": 0, "total": 0}
        return {**state, "waiting": list(waiting), "results": dict(results), "message": far["message"], "done": far["done"], "total": far["total"]}


def seconds(games):
    """{look-up: about how long it would take now}, or 0 when there's nothing for it to get. Only used to say what to expect.

    Counted in requests, at what each usually takes on this PC; see pace.py.
    """
    asked = about(games)
    here = {g["store"] for g in games if not g["gone"]}
    dlc = {store: len(addons.due(store, numbers)) for store, numbers in addons.wanted(games).items()}
    known = reviews.left(games) if asked["reviews"]["could"] or reviews.begun() else 0
    searches = reviews.to_search(games) if known else 0
    pages = asked["details"]["features"]
    # Reviews find many of the Steam numbers that the details need, so before those it could be any game.
    numbered = max(0, gameinfo.left(games) - pages) if reviews.table["checked"] else len(games)
    search, items, file = pace.seconds("search"), pace.seconds("items"), pace.seconds("files") / sizes.THREADS
    return {"saves": round(max(1, pace.seconds("list"))) if here - {"custom"} else 0,
            "reviews": round(5 + searches * search / reviews.THREADS + known / reviews.BATCH * items) if known else 0,
            "sizes": round(2 + (asked["sizes"]["could"] + asked["sizes"]["newer"]) * file) if asked["sizes"]["could"] + asked["sizes"]["newer"] else 0,
            "details": round(2 + pages * file + numbered / gameinfo.BATCH * items * 1.5) if here - {"custom"} and pages + numbered else 0,
            "dlc": round(2 + dlc["steam"] / addons.BATCH["steam"] * items * 1.5 + dlc["gog"] / addons.BATCH["gog"] * pace.seconds("names") * 2) if any(dlc.values()) else 0}


def about(games):
    """{look-up: what the window says about it}. "at" is when it was fetched last: 0 for never, None if that isn't known."""
    return {"saves": saves.about(games), "reviews": reviews.about(games), "sizes": sizes.about(games), "details": gameinfo.about(games),
            "dlc": addons.about(games)}
