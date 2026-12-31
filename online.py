"""What the page's "Get online information" window offers: five look-ups that run only when the user asks, one after the other.

Each has its own file: saves.py (the PCGamingWiki list), reviews.py, sizes.py, gameinfo.py and addons.py, with about(games) for what the
window says. Here are their order and how far they are.
"""
import threading

import addons
import datafiles
import gameinfo
import logs
import reviews
import saves
import sizes
import stores


def get_saves(games):
    found = saves.update_now()
    changed = f"{found['changed']:,} changed." if found["changed"] else "Nothing has changed since last time."
    return f"Save information downloaded for {found['games']:,} games. {changed}"


def get_reviews(games):
    try:
        return reviews.look_up(games)
    except Exception as e:  # said here, because only this one replaces all it had
        raise stores.StoreError(f"{said(e)} Your earlier scores are unchanged.") from e


# In the order "Get everything" takes: reviews need the list, and the details need the Steam numbers that reviews find.
ALL = {"saves": get_saves, "reviews": get_reviews, "sizes": lambda games: sizes.look_up(games), "details": lambda games: gameinfo.look_up(games),
       "dlc": lambda games: addons.look_up(games)}
PROGRESS = {"reviews": reviews, "sizes": sizes, "details": gameinfo, "dlc": addons}  # each has its own state

lock = threading.Lock()
waiting = []
results = {}  # {look-up: {"text", "ok"}} since something was asked for while none was busy
state = {"now": "", "finished": 0}  # finished: how many have ended, so the page notices each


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
        for name in ALL:
            if name in names and name != state["now"] and name not in waiting:
                waiting.append(name)
                results.pop(name, None)
        if state["now"] or not waiting:
            return
        state["now"] = waiting.pop(0)
    threading.Thread(target=run, args=(listed,), daemon=True).start()


def run(listed):
    while state["now"]:
        name = state["now"]
        if name in PROGRESS:
            PROGRESS[name].state.update(done=0, total=0, message="Starting", error="")
        try:
            answer = ALL[name](listed())
            text, problem = answer if isinstance(answer, tuple) else (answer, "")
        except Exception as e:
            text, problem = "", said(e)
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

    Counted in requests, at two to three times what each took on a fast connection in December 2026.
    """
    asked = about(games)
    here = {g["store"] for g in games if not g["gone"]}
    dlc = {store: len(addons.due(store, numbers)) for store, numbers in addons.wanted(games).items()}
    searches, known = reviews.to_search(games), asked["reviews"]["could"]
    return {"saves": 10 if here - {"custom"} else 0,
            "reviews": round(5 + searches * .15 + known / reviews.BATCH) if known else 0,
            "sizes": round(2 + (asked["sizes"]["could"] + asked["sizes"]["newer"]) * .12) if asked["sizes"]["could"] + asked["sizes"]["newer"] else 0,
            "details": round(2 + asked["details"]["features"] * .12 + len(games) / gameinfo.BATCH * 1.5) if here - {"custom"} else 0,
            "dlc": round(2 + dlc["steam"] / addons.BATCH["steam"] * 1.5 + dlc["gog"] / addons.BATCH["gog"] * 3) if any(dlc.values()) else 0}


def about(games):
    """{look-up: what the window says about it}. "at" is when it was fetched last: 0 for never, None if that isn't known."""
    return {"saves": saves.about(games), "reviews": reviews.about(games), "sizes": sizes.about(games), "details": gameinfo.about(games),
            "dlc": addons.about(games)}
