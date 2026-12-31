"""What the files for each store share. See stores.py for how a store is added."""
import fnmatch
import os
import re
import time
from datetime import datetime, timezone

from datafiles import parsed


class StoreError(Exception):
    pass


class StoreMissing(StoreError):
    """The launcher isn't on this PC, which is fine: hardly anyone uses them all."""


GENRE_NAMES = {  # so the same genre has one name in every store
    "Role-playing (RPG)": "RPG", "Simulator": "Simulation", "Platform": "Platformer",
    "Turn-based strategy (TBS)": "Turn-Based Strategy", "Real Time Strategy (RTS)": "RTS",
    "Sport": "Sports", "Card & Board Game": "Card Game", "Quiz/Trivia": "Trivia",
    "Hack and slash/Beat 'em up": "Hack and Slash", "MMO": "Massively Multiplayer",
}
# Every store has its own words for what a game can do, so each store's file turns them into these.
FEATURES = ["Single-player", "Multiplayer", "Online multiplayer", "Local multiplayer", "Co-op", "Online co-op", "Local co-op", "PvP", "MMO",
            "Cross-platform play", "Controller support", "Partial controller support", "Achievements", "Cloud saves", "VR"]
chosen_folders = {}  # {store: folder the user picked}, for a launcher that isn't where the system says it is


accounts = {}  # {store: number of the account read last}


def files_in(folder, pattern="*"):
    """What's in a folder and has a name like that. Like glob, but PermissionError if we may not look, since that isn't the same as nothing there."""
    try:
        names = os.listdir(folder)
    except PermissionError:
        raise
    except OSError:
        return []
    return [os.path.join(folder, name) for name in fnmatch.filter(names, pattern)]


def tidy(text):
    """Text from a store without the stray spaces, tabs and invisible characters that would make it look like another one."""
    return re.sub(r"[\0-\x1f\x7f-\x9f\u200b\ufeff]+", " ", str(text or "")).strip()


def make_game(store, app_id, title, **extra):
    game = {
        "id": f"{store}:{app_id}", "store": store, "title": tidy(title), "genres": [],
        "features": [], "tags": [],  # what the game can do, in the words of FEATURES, and the store's own tags
        "series": [],  # such as "Fallout". Only Steam says
        "ageRating": None,  # {"board", "name", "age"}, see gameinfo.py
        "developer": "", "publisher": "", "year": None, "minutes": 0, "lastPlayed": None,
        "added": None, "installed": False, "installedAt": None, "updatedAt": None,
        "reviews": None, "reviewLevel": None, "critics": None, "path": None, "size": None, "installSize": None, "summary": "",
        "dlc": None,  # {"owned": [{"name", "id"}], "total": how many the store lists, "missing": [ids of those not owned]}, or None if it lists none
        "sharedBy": None,  # who shares it, for games that are only there through Steam Families
        "gone": False,  # known from before, but its store no longer lists it
        # Used only by the server, never sent to the page:
        "_cover": None, "_coverUrl": None, "_link": app_id,
        "_uids": [],  # what Battle.net calls the versions of it that can be installed
        "_keep": True,  # False for demos and betas, which are forgotten once uninstalled
    }
    game.update(extra)
    game["developer"], game["publisher"] = tidy(game["developer"]), tidy(game["publisher"])
    game["genres"] = sorted({GENRE_NAMES.get(g, g) for g in map(tidy, game["genres"]) if g})
    game["features"] = sorted(set(game["features"]), key=FEATURES.index)
    return game


def dlc_list(owned, listed):
    """owned: {id: name} of the add-ons the user has. listed: ids of all the store knows of."""
    total = len(set(listed) | set(owned))
    return {"owned": sorted(({"name": n.strip(), "id": str(i)} for i, n in owned.items()), key=lambda d: d["name"].casefold()),
            "total": total, "missing": sorted({str(i) for i in listed} - {str(i) for i in owned})} if total else None


def iso_to_unix(text):
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def folder_made(path):
    """When a folder was created, or None. On Windows st_birthtime is the creation time."""
    try:
        return int(os.stat(path).st_birthtime)
    except (OSError, TypeError, AttributeError):
        return None


def score(value):
    """A score from 1 to 100 as a whole number, or None. Stores write 0 or nothing when there isn't one."""
    try:
        value = round(float(value))
    except (TypeError, ValueError, OverflowError):
        return None
    return value if 0 < value <= 100 else None


def year_of(unix):
    return time.gmtime(unix).tm_year if unix and unix > 0 else None


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return parsed(f.read())


def newest_in_logs(files, pattern):
    """The last match in the newest of these log files that has one. Stores write these; we only read them."""
    for path in sorted(files, key=os.path.getmtime, reverse=True):
        with open(path, "rb") as f:
            found = re.findall(pattern, f.read())
        if found:
            return int(found[-1])
    return None


def proto_fields(data, pos, end):
    """The (number, value) pairs of a protobuf message. A nested message or text comes as its (start, end)."""
    def varint(pos):
        value = shift = 0
        while True:
            byte = data[pos]
            pos += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value, pos

    while pos < end:
        key, pos = varint(pos)
        kind, value = key & 7, None
        if kind == 0:
            value, pos = varint(pos)
        elif kind == 2:
            size, pos = varint(pos)
            value = (pos, pos + size)
            pos += size
        elif kind in (1, 5):
            size = 8 if kind == 1 else 4
            value = int.from_bytes(data[pos:pos + size], "little")
            pos += size
        else:
            raise ValueError("Not a protobuf message.")
        yield key >> 3, value
