"""Game-Shelf: one local page for your Steam, GOG, Epic and Battle.net games.

Run it with "Start Game-Shelf.bat", or: py app.py [--no-browser]
It listens on this PC only and stops by itself a few minutes after the page is closed.
"""
import contextlib
import json
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import addons
import custom
import datafiles
import deals
import details
import export
import findgames
import gameinfo
import giveaways
import loaders
import logs
import online
import pace
import region
import reviews
import saves
import settings
import sizes as install_sizes
import store_epic
import store_steam
import stores
import system
import updates
import wishlists

VERSION = "1.3.0"  # shown under About and by the exe's properties. A release's tag has to be the same, with a "v" before it
HERE = os.path.dirname(os.path.abspath(__file__))
# The standalone Game-Shelf.exe sets these two; otherwise the defaults apply.
DATA = os.environ.get("GAME_SHELF_DATA") or os.path.join(HERE, "data")
CATEGORIES = os.path.join(DATA, "categories.json")
CATEGORY_INFO = os.path.join(DATA, "category-info.json")
LIBRARY = os.path.join(DATA, "library.json")
VIEWS = os.path.join(DATA, "views.json")
LAST_VIEW = os.path.join(DATA, "last-view.json")
LOADERS = os.path.join(DATA, "loaders.json")
COVER_KEY_FILE = os.path.join(DATA, "cover-key.json")
FOLDER_SIZES = os.path.join(DATA, "folder-sizes.json")
STORE_SETTINGS = os.path.join(DATA, "store-settings.json")
FAVORITES = os.path.join(DATA, "favorites.json")
MY_DETAILS = os.path.join(DATA, "my-details.json")
TURNED_OFF = os.path.join(DATA, "turned-off.json")
CHOSEN = os.path.join(DATA, "settings.json")
PORT = int(os.environ.get("GAME_SHELF_PORT") or 47821)
URL = f"http://127.0.0.1:{PORT}/"
IDLE_LIMIT = 5 * 60
MOST_BODY = 2_000_000
LABELS = stores.LABELS  # {store: its launcher's name}
STORES_FOR_PAGE = json.dumps({name: store.PAGE for name, store in stores.ALL.items()}).replace("<", "\\u003c")
PROGRESS_FOR_PAGE = json.dumps(details.PROGRESS)
SETTINGS_FOR_PAGE = json.dumps(settings.SETTINGS)
country_offer = {"country": ""}  # the country Windows is set to, while the user is still to be asked whether to show its prices
COVER_KEY = secrets.token_urlsafe(24)  # goes in cover addresses, so other sites can't test which games are here. See cover_key
TOKEN = secrets.token_urlsafe(24)  # only our own page knows it, so other sites can't send commands
KEY_FILE = os.path.join(system.private_folder() or DATA, "Game-Shelf", "key.txt")

CLOSED = """<!DOCTYPE html><meta charset="utf-8"><title>Game-Shelf</title>
<body style="font:16px/1.5 'Segoe UI',sans-serif;max-width:34em;margin:15vh auto;padding:0 20px"><h1>Game-Shelf</h1>
<p>This address is missing the key that shows it was opened by you. Start Game-Shelf the usual way, with
&ldquo;Start Game-Shelf.bat&rdquo; or its shortcut, and it opens with the right address. You can bookmark that one.</p>"""

lock = threading.RLock()
refreshing = threading.Lock()  # one at a time, so an older reading never replaces a newer one, such as after choosing a store's folder. Never wait for it while holding lock
games, errors = {}, {}
sizes = {}  # {folder: bytes}, for installed games whose store doesn't record it. Kept between starts, and measured again on each
categories, views = {}, {}  # {name: [game ids]} and {name: page settings}
last_view = {}  # {"name": the saved view that was open or "", "settings"}: what the page showed last, to open with next time
chosen = {}  # {setting: choice}, see settings.py
deals.cheapshark_wanted = lambda: chosen.get("cheapshark") == "on"
turned_off = set()  # what Manage filters leaves out of the menus, by the names the page uses, such as "genres"
favorites = set()  # game ids
my_details = {}  # {game id: {"hidden", "progress", "score"}}, see details.py
chosen_loaders = {}  # {game id: {"path", "args"}}: what Play starts in place of the game
accounts = stores.accounts  # {store: account id read last}
# Stores that changed since: {store: {"why", "id", "name"}}. Nothing is taken in from these until the user agrees, and then it's in agreed: {store: why}.
# why is "account": another one is signed in, "unknown": it's not clear who is, or "away": the store isn't on this PC anymore.
held, agreed = {}, {}
WHYS = ("account", "unknown", "away")
hidden, imported, imported_notes, epic_names = set(), {}, {}, {}  # see load_category_data
unsaved = False  # whether the list of games couldn't be saved last time
quick = {"due": False, "reading": False, "done": 0, "total": 0, "store": ""}  # whether the quick start is still to be gone through, and how far reading the stores is
sharing_checked = False  # whether the first setup is past the point where it warns about family-share games
sizing = False
sized = threading.Condition(lock)  # notified when "sizing" is over
sizes_version = 0  # goes up when a size has changed
measured = set()  # the folders measured since the start
removing = {}  # {game id: size of its folder when Uninstall was pressed, or None until that's measured}
arriving = {}  # {game id: {"total", "size", "next"}}: how much of a game GOG or Epic has put on the drive
moves = {}  # {game id: (how much of it had arrived, when that last changed or None)}, see all_installs
STANDSTILL = 120  # seconds without any change after which an install counts as paused
last_seen = time.monotonic()


def known_ids(name):
    """Ids of this store's games that were listed before, or that a category, heart, loader or the user's own details refer to."""
    used = set().union(*categories.values(), favorites, chosen_loaders, my_details)
    listed = {i for i, g in games.items() if g["_keep"]}
    return {i.partition(":")[2] for i in used | listed if i.startswith(name + ":")}


def add_missing(name, found, known):
    """Keep games the store no longer lists, marked as gone, with whatever was known about them."""
    have = {g["id"]: g for g in found}
    for number in known:
        game_id = f"{name}:{number}"
        now, before = have.get(game_id), games.get(game_id)
        if now and now["title"]:
            continue
        gone = now["gone"] if now else not stores.still_owned(name, number) or bool(before and before["gone"])
        if before and before["title"]:
            game = {**before, "gone": gone}
        else:  # never seen here, so its name is looked up in the PCGamingWiki list
            game = now or stores.make_game(name, number, "", gone=True)
        if not (now and now["installed"]):
            game.update(installed=False, installedAt=None, updatedAt=None, path=None, size=None)
        have[game_id] = game
    return list(have.values())


def title_of(game):
    return game["title"] or saves.page_for(game) or f"{LABELS.get(game['store'], 'Custom')} game {game['_link']}"


def load_library():
    for game_id, game in load_or_empty(LIBRARY).items():
        store, _, number = game_id.partition(":")
        if (isinstance(game, dict) and game.get("id") == game_id and store in LABELS and game.get("store") == store
                and isinstance(game.get("title"), str)):
            games[game_id] = stores.from_file(game, number)


def forget(body):
    """Drop games that are gone, or whose store is, along with their place in categories, favorites, loaders and the user's own details."""
    ids = body.get("ids")
    absent = {s for s in LABELS if not stores.find_root(s)}
    with lock:
        if not isinstance(ids, list) or not ids or any(i not in games or not (games[i]["gone"] or games[i]["store"] in absent) for i in ids):
            raise BadRequest("Only games that are no longer available can be removed.")
        drop = set(ids)
        with datafiles.change(categories, favorites, chosen_loaders, my_details):
            drop_marks(drop)
            save_json(LIBRARY, {i: g for i, g in games.items() if i not in drop})
        for i in drop:
            del games[i]


def drop_marks(ids):
    """Take games out of everything the user put them in. Call this within a change to those four."""
    categories.update({name: [i for i in have if i not in ids] for name, have in categories.items()})
    save_json(CATEGORIES, categories)
    if favorites & ids:
        favorites.difference_update(ids)
        save_json(FAVORITES, {"games": sorted(favorites)})
    if ids & set(chosen_loaders):
        for i in ids:
            chosen_loaders.pop(i, None)
        save_json(LOADERS, chosen_loaders)
    if ids & set(my_details):
        for i in ids:
            my_details.pop(i, None)
        save_json(MY_DETAILS, my_details)


def keep_last_list(name):
    """The launcher isn't on this PC now. The user still owns its games, so they stay as they were; the page says why."""
    with lock:
        errors.pop(name, None)
        for i, g in games.items():
            if g["store"] == name and g["installed"] and g["path"] and system.drive_ready(g["path"]) and not os.path.isdir(g["path"]):
                games[i] = {**g, "installed": False, "installedAt": None, "updatedAt": None, "path": None, "size": None}


def changed(name):
    """What the user has to agree to before anything is taken in from this store, as in held, or None."""
    with lock:
        if not any(g["store"] == name for g in games.values()):
            accounts.pop(name, None)
            return None  # there's nothing that could get mixed up
    who = ""
    if not stores.find_root(name):
        why, number = "away", ""
    else:
        try:
            number, who = datafiles.patiently(stores.signed_in, name)
        except PermissionError:
            return None  # reading it fails too, and says so
        before = accounts.get(name)
        if not before or number == before:
            agreed.pop(name, None)  # all is as it was, so if it changes again, that's asked about
            return None
        why = "account" if number else "unknown"
    return None if agreed.get(name) == why and why != "account" else {"why": why, "id": number, "name": who}


def read_stores():
    """Re-read every store. A store that fails keeps its last good list and reports why. One that changed keeps it until the user agrees."""
    before = dict(games)
    for done, (name, read) in enumerate(stores.READERS.items()):
        quick.update(done=done, total=len(stores.READERS), store=name)
        try:
            problem = changed(name)
            with lock:
                if problem:
                    held[name] = problem
                    errors.pop(name, None)
                    continue
                held.pop(name, None)
                known = known_ids(name)
            here = stores.find_root(name)
            found = [stores.from_file(g, g["id"].partition(":")[2]) for g in datafiles.patiently(read, known)]  # a file may be in use for a moment
            if here and not stores.find_root(name):  # it went while it was read, so what was found may be half of it
                raise stores.StoreMissing("It isn't on this PC anymore.")
            error = None
        except stores.StoreError as e:
            if isinstance(e, stores.StoreMissing) or not stores.find_root(name) and any(g["store"] == name for g in games.values()):
                keep_last_list(name)
                continue
            found, error = None, str(e)
        except PermissionError as e:
            logs.problem()
            what = os.path.basename(str(e.filename or "").rstrip("\\/"))
            found, error = None, (f"{system.NAME} didn't let Game-Shelf read {f'“{what}”' if what else 'its files'}, so this is the last known list. "
                                  "Another program may be using it. Press Refresh to try again.")
        except Exception as e:
            logs.problem()
            found, error = None, f"Couldn't read this library ({type(e).__name__}: {e})."
        with lock:
            if error:
                errors[name] = error
                continue
            errors.pop(name, None)
            found = add_missing(name, found, known)
            for g in found:  # keep what was known of games that are gone, or while Steam's license file can't be read
                if g["id"] in games and (g["gone"] or name == "steam" and store_steam.sharing["problem"]):
                    g["sharedBy"] = g["sharedBy"] or games[g["id"]].get("sharedBy")
            for key in [k for k, g in games.items() if g["store"] == name]:
                del games[key]
            games.update((g["id"], g) for g in found)
    if not store_steam.sharing["problem"] and any(g["store"] == "steam" for g in games.values()) and "steam" not in errors:
        finish_sharing_check()
    global unsaved
    with lock:
        unsaved = unsaved or games != before
        names = dict(epic_names)
        unsaved_names = store_epic.collection_names(epic_names) and epic_names != names
        try:
            if unsaved:
                save_json(LIBRARY, games)
                unsaved = False
            if unsaved_names:
                save_category_info()  # the list may be gone by the time the user imports
        except datafiles.NotSaved:  # the user did nothing that could be lost, and the games can be shown. The next refresh saves them
            logs.problem()


def finish_sharing_check():
    """The first look at Steam went fine, or the user has seen the warning. Either way it never comes up again."""
    global sharing_checked
    with lock:
        if not sharing_checked:
            sharing_checked = True
            try:
                save_store_settings()
            except datafiles.NotSaved:
                sharing_checked = False
                logs.problem()  # so it's done again next time


def load_store_settings():
    global noted
    saved = load_or_empty(STORE_SETTINGS)
    for store in LABELS:
        folder, number = ((saved.get(k) if isinstance(saved.get(k), dict) else {}).get(store) for k in ("folders", "accounts"))
        if isinstance(folder, str):
            stores.chosen_folders[store] = folder
        if isinstance(number, str):
            accounts[store] = number
    found = saved.get("agreed")
    agreed.update((s, found[s]) for s in LABELS if isinstance(found, dict) and found.get(s) in WHYS)
    noted = dict(accounts), dict(agreed)
    global sharing_checked
    sharing_checked = saved.get("sharingChecked") is True
    lookups = datafiles.fitted(saved["lookups"], {"version": "", "since": 0, "left": {}}) if isinstance(saved.get("lookups"), dict) else {"version": "", "since": 0, "left": {}}
    pace.load(saved.get("pace"))
    asked = lookups["left"]
    online.begun.update(version=lookups["version"], since=lookups["since"], over=False)
    online.unfinished.clear()
    online.unfinished.update((name, asked[name]) for name in online.ALL if type(asked.get(name)) is int)
    first = not os.path.exists(LIBRARY) and not os.path.exists(CATEGORIES)
    quick["due"] = first or saved.get("quickStart") is True
    if first:
        try:
            save_store_settings()  # so it comes back if this start ends before the user is through
        except datafiles.NotSaved:
            logs.problem()


def save_store_settings():
    save_json(STORE_SETTINGS, {"folders": stores.chosen_folders, "accounts": accounts, "agreed": agreed,
                               "sharingChecked": sharing_checked, "quickStart": quick["due"], "lookups": {"version": online.begun["version"], "since": online.begun["since"], "left": dict(online.unfinished)},
                               "pace": pace.saved()})


def keep_unfinished():
    with lock:
        try:
            save_store_settings()
        except datafiles.NotSaved:  # then it just can't be offered to go on after a restart
            logs.problem()


online.keep, online.version = keep_unfinished, VERSION


def handle_quick_start(body):
    """For the window that shows the first time: how far reading the stores is, what the online questions are about, and that it's been gone through."""
    action = body.get("action")
    if action == "offer":
        return {"wishlists": wishlists.handle({"action": "stores"})["accounts"], "seconds": online.seconds(listed_games())}
    if action == "done":
        with lock, datafiles.change(quick):
            first, quick["due"] = quick["due"], False
            save_store_settings()
        if first and body.get("getting") is not True:  # getting: the user asked for the list too, so it's on its way
            threading.Thread(target=saves.load, daemon=True).start()
    elif action != "progress":
        raise BadRequest("That isn't something Game-Shelf can do.")
    return dict(quick)


def nothing_yet():
    """Whether Game-Shelf has to wait with what it does online by itself, because the user hasn't been asked about that yet."""
    return bool(quick["due"])


saves.allowed = lambda: not nothing_yet() and chosen.get("saveList") != "asked"


def by_itself(handle, body, check, *more):
    """A command for one of the daily checks. check: the action that makes it look now, without a button."""
    if not nothing_yet():
        return handle(body, *more)
    answer = handle({"action": "list"} if body.get("action") == check else body, *more)
    return {**answer, "due": False} if "due" in answer else answer


def first_refresh():
    """Read the stores while the page already shows the list from last time, or in the quick start how far that is."""
    try:
        refresh()
    except Exception:
        logs.problem()
    finally:
        quick["reading"] = False


noted = {}, {}  # what was saved last of accounts and agreed


def note_accounts():
    """Remember which account each library came from, so the user can be asked when it's another one."""
    global noted
    now = {store: stores.account(store)[0] for store in LABELS}
    with lock:
        before = dict(accounts)
        for store, number in now.items():
            if number and store not in errors and store not in held:
                accounts.setdefault(store, number)  # another one than before has to be agreed to
        if (accounts, agreed) != noted:
            try:
                save_store_settings()
            except datafiles.NotSaved:
                logs.problem()
                accounts.clear()  # so it's noted and saved next time
                accounts.update(before)
            else:
                noted = dict(accounts), dict(agreed)


def license_texts():
    """The license of Game-Shelf and of everything that comes with it, as [{"name", "text"}]."""
    parts = [("Game-Shelf", os.path.join(HERE, "LICENSE.txt")),
             ("Python and the parts that come with it", os.path.join(sys.base_prefix, "LICENSE.txt")),
             ("Microsoft WebView2", os.path.join(HERE, "webview2", "LICENSE.txt")),
             ("Microsoft WebView2: third-party notices", os.path.join(HERE, "webview2", "NOTICE.txt"))]
    found = []
    for name, path in parts:
        if os.path.exists(path):  # the WebView2 files are only in the standalone version
            with open(path, encoding="utf-8-sig", errors="replace") as f:
                found.append({"name": name, "text": f.read()})
    return found


def build_info():
    """What About says about this copy besides its version: None for a release, {"code": True} when it isn't the exe, or what build.txt says of a test build."""
    try:
        with open(os.path.join(HERE, "build.txt"), "rb") as f:  # only in the exe: see about_build in standalone/build.py
            said = datafiles.parsed(f.read(10_000).decode("utf-8"))
    except FileNotFoundError:
        return {"code": True}
    except (OSError, ValueError):
        said = None
    if said == {}:
        return None
    return datafiles.fitted(said if isinstance(said, dict) else {}, {"commit": "", "changed": False, "built": 0})


def store_details():
    """What the Stores and accounts window shows."""
    out = {}
    for store in LABELS:
        number, name = stores.account(store)
        out[store] = {"folder": stores.find_root(store), "chosen": stores.chosen_folders.get(store),
                      "account": name or (f"Account ending in {number[-4:]}" if number else "")}
    return out


def change_store(body):
    store, action = body.get("store"), body.get("action")
    if store not in LABELS:
        raise BadRequest("That store isn't one Game-Shelf knows.")
    if action == "sharing":
        finish_sharing_check()
    elif action == "agree":  # why and name: what the user was shown, since it may have changed again
        with lock, datafiles.change(held, agreed, accounts):
            now = held.get(store)
            if now and (now["why"], now["name"]) == (body.get("why"), body.get("name")):
                del held[store]
                agreed[store] = now["why"]
                if now["why"] == "account":
                    accounts[store] = now["id"]
                    del agreed[store]
                save_store_settings()
        refresh()
    elif action == "folder":
        folder = body.get("folder")
        folder = folder.strip().strip('"') if isinstance(folder, str) else ""
        if folder:
            if not system.is_on_drive(folder) or not os.path.exists(os.path.join(folder, stores.MARKS[store])):
                raise BadRequest(f"That doesn't look like {LABELS[store]}'s folder. It should contain {stores.MARKS[store]}.")
            folder = os.path.normpath(folder)
        with lock, datafiles.change(stores.chosen_folders):
            stores.chosen_folders.pop(store, None)
            if folder:
                stores.chosen_folders[store] = folder
            save_store_settings()
        refresh()
    else:
        raise BadRequest("That isn't something Game-Shelf can do.")


def refresh_custom():
    """Put the games the user added into the list, as they are on the drive now."""
    now = custom.listed()
    with lock:
        for i in [i for i, g in games.items() if g["store"] == "custom" and i not in now]:
            del games[i]
        games.update(now)


def change_custom(body):
    """Add, change or remove a game the user added. Returns its id."""
    if body.get("action") == "remove":
        game_id = body.get("id")
        with lock, custom.lock, datafiles.change(custom.mine, categories, favorites, chosen_loaders, my_details):
            cover = custom.remove(game_id)
            drop_marks({game_id})
        custom.drop_cover(cover)
    else:
        game_id = "custom:" + custom.change(body)
        refresh_custom()
        path = games[game_id]["path"]
        if path and body.get("autoSize") is not False:
            size = size_to_keep(path)  # now, so the game's window can show it
            with lock:
                if size is not None:
                    sizes[path] = size
                measured.add(path)
                save_sizes()
    refresh_custom()
    return game_id


def refresh():
    with refreshing:
        read_stores()
        refresh_custom()
        note_accounts()
        install_sizes.note_epic()
        start_sizing()
    threading.Thread(target=saves.load, daemon=True).start()


def folder_size(path, arrived=None, refused=None):
    """The files in a folder added up. arrived(path, size): how much of a file counts, for a game that's still being installed.
    refused: a list that gets what we weren't allowed to look into."""
    total, todo = 0, [path]
    while todo:
        try:
            with os.scandir(todo.pop()) as entries:
                for e in entries:
                    if e.is_junction():  # a folder link: it may lead back here, and its files belong elsewhere
                        continue
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        size = e.stat(follow_symlinks=False).st_size
                        total += arrived(e.path, size) if arrived else size
        except PermissionError as e:
            if refused is not None:
                refused.append(e.filename)
        except (OSError, ValueError):
            pass
    return total


def size_to_keep(path):
    """How big a game's folder is, or None if that can't be told now."""
    refused = []
    size = folder_size(path, refused=refused)
    if not os.path.isdir(path):  # it went meanwhile, and that's only a part of it
        return None
    return max(size, sizes.get(path) or 0) or None if refused else size  # it's at least what was counted


def start_removing(game):
    """Note how big the game is now, so the page can show how much of it the store has removed."""
    removing[game["id"]] = None

    def measure():
        size = folder_size(game["path"])
        with lock:
            if game["id"] in removing:
                removing[game["id"]] = size

    if game["path"]:
        threading.Thread(target=measure, daemon=True).start()


def removal(asked):
    """Which of these games are uninstalled by now, and how far along the others are (0 to 1)."""
    done = [g["id"] for g in asked if not g["installed"] or stores.uninstalled(g)]
    for i in done:
        removing.pop(i, None)
    before = dict(removing)  # another window's question may end one of these while we add up
    return {"ids": done, "progress": {g["id"]: max(0, 1 - folder_size(g["path"]) / before[g["id"]])
                                      for g in asked if before.get(g["id"])}}


def installs(asked):
    """Which of these games are installed by now, and how far along the others are ([bytes so far, of], [part so far, 1] or None)."""
    done, progress = [], {}
    for g in asked:
        state = {"done": True} if g["installed"] else stores.install_state(g)
        if state is None or state.get("done"):
            arriving.pop(g["id"], None)
            if state:
                done.append(g["id"])
            continue
        amount = [state["got"], state["total"]] if state.get("total") else [state["part"], 1] if "part" in state else None
        if state.get("path"):
            seen = arriving.setdefault(g["id"], {"total": None, "size": 0, "next": 0})
            if time.monotonic() >= seen["next"]:  # a big folder takes a while to add up, so don't do it constantly
                begun = time.monotonic()
                seen["total"] = seen["total"] or stores.install_size(g)
                seen["size"] = folder_size(state["path"], stores.file_counter(g))
                seen["next"] = time.monotonic() + max(3, 10 * (time.monotonic() - begun))
            amount = [min(seen["size"], seen["total"]), seen["total"]] if seen["total"] else None
        progress[g["id"]] = amount
    return {"ids": done, "progress": progress}


def all_installs(ids):
    """What installs says of these games and of any other game a store is installing, also when that was started in the store.

    Stores keep paused and abandoned installs on record too. So another game only counts once more of it arrives while we look,
    and "still" has those of the asked games that nothing has arrived of lately. "unsure" means that another one is on record
    that hasn't moved yet, so it's worth looking again soon.
    """
    with lock:
        asked = [games[i] for i in ids if i in games and games[i]["store"] != "custom"]
        others = [g for g in games.values() if not g["installed"] and not g["gone"] and g["store"] != "custom" and g["id"] not in ids]
    found = installs(asked + stores.installing(others))
    progress, still, unsure, now = found["progress"], [], False, time.monotonic()
    for ended in (moves, arriving):
        for i in ended.keys() - progress.keys():
            ended.pop(i, None)
    for i, amount in list(progress.items()):
        size = arriving[i]["size"] if i in arriving else amount and amount[0]
        before, changed = moves.get(i, (size, None))
        moves[i] = size, now if size != before else changed
        if moves[i][1] is None or now - moves[i][1] > STANDSTILL:
            if i in ids:
                still.append(i)
            else:
                unsure = unsure or moves[i][1] is None
                del progress[i]
    return {"ids": [i for i in found["ids"] if i in ids], "progress": progress, "still": still, "unsure": unsure}


def save_sizes():
    try:
        save_json(FOLDER_SIZES, sizes)
    except datafiles.NotSaved:  # nothing is lost: they're measured again at the next start
        logs.problem()


def load_folder_sizes():
    return {k: v for k, v in load_or_empty(FOLDER_SIZES).items() if type(v) is int and v >= 0}


def start_sizing():
    """Steam records how big its games are. For the others, measure the folders in the background, once after each start."""
    global sizing
    with lock:
        paths = {g["path"] for g in games.values() if g["path"] and g["size"] is None}
        for gone in set(sizes) - paths:  # if it's installed again, it may be another size
            del sizes[gone]
        measured.intersection_update(paths)
        todo = paths - measured
        if sizing or not todo:
            return
        sizing = True

    def work():
        global sizing, sizes_version
        found = {}
        try:
            for path in todo:
                if os.path.isdir(path):  # on a drive that's away now, the size known last still holds
                    size = size_to_keep(path)
                    if size is not None:
                        found[path] = size
        finally:
            with lock:
                changed = any(sizes.get(path) != size for path, size in found.items())
                sizes.update(found)
                measured.update(todo)
                sizes_version += changed
                sizing = False
                sized.notify_all()
                if changed:
                    save_sizes()
        start_sizing()  # for games that were installed meanwhile

    threading.Thread(target=work, daemon=True).start()


def wait_for_sizes():
    """Answer as soon as the folders are measured. The page asks again if that takes longer than this waits."""
    with sized:
        done = sized.wait_for(lambda: not sizing, 20)
        return {"done": done, "version": sizes_version}


# ---------------------------------------------------------------- your categories

# Where categories can be imported from.
# Each returns ({category: [game ids]}, [messages for the user]).
SOURCES = {store.CATEGORIES: lambda store=store: store.collections(epic_names) for store in stores.ALL.values() if hasattr(store, "CATEGORIES")}
NOTED = {store.CATEGORIES: store.own_notes for store in stores.ALL.values() if hasattr(store, "own_notes")}  # hidden games and scores


def load_or_empty(path):
    """Read a saved file. A damaged one is set aside for repair instead of stopping the app."""
    if not os.path.exists(path):
        return {}
    try:
        found = datafiles.load(path)
        if isinstance(found, dict):
            return found
    except ValueError:
        pass
    os.replace(path, path + ".damaged")
    return {}


def waiting():
    """The names, as in SOURCES and NOTED, of the stores that nothing may be taken in from yet."""
    return {getattr(stores.ALL[name], "CATEGORIES", "") for name in list(held)}


def read_sources():
    found, failed, notes = {}, [], []
    for source, read in SOURCES.items():
        if source in waiting():
            notes.append(f"{source} was left out, because you haven't agreed yet to read it as it is now. See the notice above your games.")
            continue
        try:
            groups, said = read()
            found[source] = {name: ids for name, ids in groups.items() if isinstance(name, str) and datafiles.are_texts(ids)}
            notes += said
        except Exception:
            logs.problem()
            failed.append(source)
    return found, failed, notes


def load_category_data():
    """Fill in categories, hidden, imported, imported_notes and epic_names from disk. my_details must be there already.

    imported is {source: {store's name: {"to": name here, "ids": [ids already brought in]}}}.
    It lets a later import add only what is new, and follow categories renamed here.
    imported_notes is {source: {"hidden": [ids], "scores": [ids]}}, for the same reason.
    """
    saved = load_or_empty(CATEGORY_INFO)
    def part(name):
        return saved[name] if isinstance(saved.get(name), dict) else {}

    if isinstance(saved.get("hidden"), list):
        hidden.update(n for n in saved["hidden"] if isinstance(n, str))
    epic_names.update((i, name) for i, name in part("epicNames").items() if isinstance(name, str))
    imported_notes.update((source, {kind: ids for kind, ids in record.items() if datafiles.are_texts(ids)})
                          for source, record in part("importedNotes").items() if isinstance(record, dict))
    if not os.path.exists(CATEGORIES):  # first run, or the user deleted it to start over
        import_categories()
        return
    try:
        found = datafiles.load(CATEGORIES)
        if not isinstance(found, dict) or not all(map(datafiles.are_texts, found.values())):
            raise ValueError("It isn't a list of games for each category.")
        categories.update(found)
    except ValueError as e:
        raise datafiles.CantStart(f"Your categories can't be read, because this file is damaged: {CATEGORIES}. "
                                  "Repair it, or remove it to import the categories from your stores again.") from e
    if isinstance(saved.get("imported"), dict):
        imported.update((source, {name: record for name, record in found.items() if isinstance(record, dict)
                                  and isinstance(record.get("to"), str) and datafiles.are_texts(record.get("ids"))})
                        for source, found in saved["imported"].items() if isinstance(found, dict))
        return
    # Saved before imports were tracked: whatever matches a store now came from there.
    for source, found in read_sources()[0].items():
        for name, ids in found.items():
            if name in categories:
                imported.setdefault(source, {})[name] = {"to": name, "ids": sorted(set(ids) & set(categories[name]))}
    save_category_info()


def save_category_info():
    save_json(CATEGORY_INFO, {"hidden": sorted(hidden), "imported": imported, "importedNotes": imported_notes, "epicNames": epic_names})


def read_noted():
    found, failed = {}, []
    for source, read in NOTED.items():
        if source in waiting():
            continue
        try:
            found[source] = read()
        except Exception:
            logs.problem()
            failed.append(source)
    return found, failed


def add_notes(found):
    """Hide what is hidden in the stores and take over ratings given there. Call this with the lock.

    What was set here wins, and each game is brought in only once, so showing it again or taking its score away here lasts.
    """
    now, new = dict(my_details), {"hidden": set(), "scores": set()}
    for source, marks in found.items():
        record = imported_notes.setdefault(source, {})
        for kind, field in (("hidden", "hidden"), ("scores", "score")):
            before = set(record.get(kind) or [])
            for i in set(marks[kind]) - before:
                if field not in now.get(i, {}):
                    now = details.changed(now, [i], {field: marks[kind][i] if kind == "scores" else True})
                    new[kind].add(i)
            record[kind] = sorted(before | set(marks[kind]))
    if now != my_details:
        save_json(MY_DETAILS, now)
        my_details.clear()
        my_details.update(now)
    return {kind: len(ids & set(games)) for kind, ids in new.items()}


def import_categories():
    """Add what is new in the stores since the last import: categories, hidden games and scores. Never removes or renames anything."""
    found, failed, notes = read_sources()
    noted, unread = read_noted()
    failed += [source for source in unread if source not in failed]
    with lock, datafiles.change(categories, imported, imported_notes, my_details):
        now = {k: list(v) for k, v in categories.items()}
        created, added = [], {}
        for source, groups in found.items():
            for name, ids in groups.items():
                record = imported.setdefault(source, {}).setdefault(name, {"to": stores.tidy(name)[:60].strip() or "Unnamed", "ids": []})
                target = record["to"]
                if target not in now:
                    now[target] = []
                    created.append(target)
                new = set(ids) - set(record["ids"]) - set(now[target])
                now[target] = sorted(set(now[target]) | new)
                added.setdefault(target, set()).update(new)
                # Remember everything ever brought in, so games removed here stay removed.
                record["ids"] = sorted(set(record["ids"]) | set(ids))
        brought = add_notes(noted)
        save_json(CATEGORIES, now)
        save_category_info()
        categories.clear()
        categories.update(now)
        return {"created": created, "failed": failed, "notes": notes, **brought,
                "added": {k: len(v & set(games)) for k, v in added.items() if v & set(games)}}


save_json = datafiles.save


class BadRequest(Exception):
    pass


def clean_name(value, what):
    name = stores.tidy(value)
    if not name or len(name) > 60:
        raise BadRequest(f"Give the {what} a name of up to 60 characters.")
    return name


def rename_in_view(view, name, new):
    """Have a saved view follow a category to its new name. True if it used that category."""
    used = view.get("cat") == name  # the form from before the filter boxes
    if used:
        view["cat"] = new
    filters = view.get("filters")
    for box in filters if isinstance(filters, list) else []:
        if isinstance(box, dict) and box.get("k") == "cats" and isinstance(box.get("on"), list) and name in box["on"]:
            box["on"] = [new if n == name else n for n in box["on"]]
            used = True
    return used


def change_category(body):
    op, name = body.get("op"), clean_name(body.get("name"), "category")
    with lock, datafiles.change(categories, hidden, imported, views):
        if op in ("hide", "show"):
            if name not in categories:
                raise BadRequest("That category no longer exists.")
            (hidden.add if op == "hide" else hidden.discard)(name)
            return save_category_info()
        now = {k: list(v) for k, v in categories.items()}
        if op == "add":
            now[name] = sorted(set(now.get(name, [])) | {i for i in body.get("ids") or [] if i in games})
        elif op == "remove" and name in now:
            now[name] = sorted(set(now[name]) - set(body.get("ids") or []))
        elif op == "delete" and name in now:
            del now[name]
        elif op == "rename" and name in now:
            new = clean_name(body.get("to"), "category")
            if new != name and new in now:
                raise BadRequest(f"You already have a category called “{new}”.")
            now = {new if k == name else k: v for k, v in now.items()}
        else:
            raise BadRequest("That category no longer exists.")
        save_json(CATEGORIES, now)
        categories.clear()
        categories.update(now)
        if op in ("delete", "rename"):
            if name in hidden:
                hidden.remove(name)
                if op == "rename":
                    hidden.add(new)
            for groups in imported.values():
                for key in [k for k, r in groups.items() if r["to"] == name]:
                    if op == "rename":
                        groups[key]["to"] = new
                    else:
                        del groups[key]  # so a later import can bring the whole category back
            save_category_info()
        if op == "rename" and any([rename_in_view(v, name, new) for v in views.values()]):
            save_json(VIEWS, views)


# ---------------------------------------------------------------- saved views

def load_views():
    """{name: page settings}. The page decides what the settings mean."""
    return {k: v for k, v in load_or_empty(VIEWS).items() if isinstance(v, dict)}


def load_favorites():
    ids = load_or_empty(FAVORITES).get("games")
    return {i for i in ids if isinstance(i, str)} if isinstance(ids, list) else set()


def change_favorite(body):
    ids = body.get("ids")
    with lock:
        if not isinstance(ids, list) or not ids or any(i not in games for i in ids):
            raise BadRequest("That game is no longer in your library.")
        now = favorites | set(ids) if body.get("on") else favorites - set(ids)
        save_json(FAVORITES, {"games": sorted(now)})
        favorites.clear()
        favorites.update(now)


def change_details(body):
    ids = body.get("ids")
    with lock:
        if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in games for i in ids):
            raise BadRequest("That game is no longer in your library.")
        now = details.changed(my_details, ids, body)
        save_json(MY_DETAILS, now)
        my_details.clear()
        my_details.update(now)


def load_loaders():
    return {i: {"path": v["path"], "args": str(v.get("args") or "")} for i, v in load_or_empty(LOADERS).items()
            if isinstance(v, dict) and isinstance(v.get("path"), str)}


def change_loader(body):
    """Set or remove a game's loader. It's kept if the game is uninstalled, ready for next time."""
    game_id = body.get("id")
    with lock:
        if game_id not in games:
            raise BadRequest("That game is no longer in your library.")
        now = dict(chosen_loaders)
        if body.get("op") == "set":
            now[game_id] = loaders.check(body.get("path"), body.get("args"))
        else:
            now.pop(game_id, None)
        save_json(LOADERS, now)
        chosen_loaders.clear()
        chosen_loaders.update(now)


def settings_in(body):
    settings = body.get("settings")
    if not isinstance(settings, dict) or len(json.dumps(settings)) > 20000:
        raise BadRequest("Those settings can't be saved as a view.")
    return settings


def keep_last_view(body):
    now = {"name": str(body.get("name") or "")[:60], "settings": settings_in(body)}
    with lock:
        if now != last_view:
            save_json(LAST_VIEW, now)
            last_view.update(now)


def change_view(body):
    op, name = body.get("op"), clean_name(body.get("name"), "view")
    with lock:
        now = dict(views)
        if op == "save":
            now[name] = settings_in(body)
        elif op == "delete" and name in now:
            del now[name]
        else:
            raise BadRequest("That view no longer exists.")
        save_json(VIEWS, now)
        views.clear()
        views.update(now)


def load_turned_off():
    found = load_or_empty(TURNED_OFF).get("options")
    return {n for n in found if isinstance(n, str)} if isinstance(found, list) else set()


def turn_options(body):
    """Turn filters, along with the sort, group and column of the same name, off or on again. The page knows what each name means."""
    names = body.get("names")
    if not isinstance(names, list) or not names or len(names) > 200 or any(not isinstance(n, str) or not re.fullmatch(r"[A-Za-z]{1,40}", n) for n in names) or type(body.get("on")) is not bool:
        raise BadRequest("That filter can't be changed.")
    with lock:
        now = turned_off - set(names) if body["on"] else turned_off | set(names)
        save_json(TURNED_OFF, {"options": sorted(now)})
        turned_off.clear()
        turned_off.update(now)


def load_settings():
    return settings.from_file(load_or_empty(CHOSEN))


def settle_country():
    """At a start: use the chosen country. Without one, the first start takes Windows's. Later the user is asked, since prices they know would change."""
    country_offer["country"] = ""
    if settings.COUNTRY not in chosen:
        home = system.home_country()
        if home in region.COUNTRIES and home != region.USUAL:
            if quick["due"]:
                chosen[settings.COUNTRY] = home
                try:
                    save_json(CHOSEN, chosen)
                except datafiles.NotSaved:
                    logs.problem()
            else:
                country_offer["country"] = home
    region.now["country"] = chosen.get(settings.COUNTRY, region.USUAL)


def change_country(body):
    now = settings.changed(chosen, settings.COUNTRY, body.get("value"))
    if not addons.asking.acquire(blocking=False):
        raise BadRequest("DLC prices are being looked up right now. Change the country once that's done.")
    try:
        other = now[settings.COUNTRY] != region.country()
        with lock, datafiles.change(addons.table, chosen, region.now, country_offer):
            if other:
                addons.forget_prices()
            save_json(CHOSEN, now)
            chosen.update(now)
            region.now["country"] = now[settings.COUNTRY]
            country_offer["country"] = ""
        if other:
            giveaways.ask_again()
    finally:
        addons.asking.release()
    return {"settings": dict(chosen)}


def change_setting(body):
    if body.get("name") == settings.COUNTRY:
        return change_country(body)
    with lock:
        now = settings.changed(chosen, body.get("name"), body.get("value"))
        save_json(CHOSEN, now)
        chosen.update(now)
    if body["name"] == "saveList" and saves.allowed():
        threading.Thread(target=saves.load, daemon=True).start()
    return {"settings": dict(chosen)}


# ---------------------------------------------------------------- web server

def category_sources():
    """{category: [stores it was imported from]}, following categories renamed here."""
    out = {}
    for source, found in imported.items():
        for record in found.values():
            if record["to"] in categories and source not in out.setdefault(record["to"], []):
                out[record["to"]].append(source)
    return out


def listed_games():
    with lock:
        return [{**g, "title": title_of(g)} for g in games.values()]


def snapshot():
    with lock:
        listed = []
        for g in games.values():
            public = {k: v for k, v in g.items() if not k.startswith("_")}
            if public["size"] is None and g["path"]:
                public["size"] = sizes.get(g["path"])
            public["title"] = title_of(g)
            reviews.add_to(public)
            gameinfo.add_to(public)
            addons.add_to(public, chosen.get("unsoldDlc") == "ignore")
            public["loader"] = chosen_loaders.get(g["id"])
            listed.append(public)
        install_sizes.add_to(listed)
        stores.one_spelling(listed)
        return {"games": listed, "errors": dict(errors), "categories": dict(categories), "hidden": sorted(hidden),
                "categorySources": category_sources(),
                "views": dict(views), "lastView": dict(last_view), "turnedOff": sorted(turned_off), "settings": dict(chosen), "askCountry": country_offer["country"], "sizing": sizing, "sizesVersion": sizes_version, "favorites": sorted(favorites), "details": dict(my_details),
                "online": bool(online.state["now"]), "quickStart": quick["due"], "reading": quick["reading"], "unfinished": bool(online.unfinished) and not online.state["now"], "held": {s: {k: h[k] for k in ("why", "name")} for s, h in held.items()},
                "sharingProblem": store_steam.sharing["problem"], "warnSharing": bool(store_steam.sharing["problem"]) and not sharing_checked,
                "missing": sorted(s for s in LABELS if not stores.find_root(s))}


def same(given, secret):
    return secrets.compare_digest(given.encode("utf-8", "replace"), secret.encode())


def page_key():
    """The key our page's address must have, so other people and programs on this PC can't just ask for the page and its token.

    The window makes a new one each time. For the browser it's kept in a folder only this account can open,
    so that starting Game-Shelf again, and bookmarks, lead to the same address.
    """
    if os.environ.get("GAME_SHELF_KEY"):
        return os.environ["GAME_SHELF_KEY"]
    try:
        with open(KEY_FILE, encoding="ascii") as f:
            key = f.read().strip()
        if re.fullmatch(r"[\w-]{32,}", key, re.A):
            return key
    except (OSError, ValueError):
        pass
    key = secrets.token_urlsafe(24)
    os.makedirs(os.path.dirname(KEY_FILE), exist_ok=True)
    with open(KEY_FILE, "w", encoding="ascii") as f:
        f.write(key)
    return key


def cover_key():
    """The same key at every start. With a new one each time, the window would store all covers again under new addresses."""
    key = load_or_empty(COVER_KEY_FILE).get("key")
    if not isinstance(key, str) or not re.fullmatch(r"[\w-]{32,100}", key, re.A):
        key = secrets.token_urlsafe(24)
        try:
            save_json(COVER_KEY_FILE, {"key": key})
        except datafiles.NotSaved:
            logs.problem()
    return key


def is_request(body):
    """Whether the parts that say what to do, and to which games, are of the right kind. The rest is checked where it's used."""
    return (isinstance(body, dict) and all(body.get(k) is None or isinstance(body[k], str) for k in ("action", "op", "what", "id", "store"))
            and (body.get("ids") is None or datafiles.are_texts(body["ids"])))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120  # a connection that says nothing for this long is dropped; the page checks in every 45 seconds

    def log_message(self, *args):
        pass

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except ConnectionError:  # the page was closed or reloaded before the answer arrived
            self.close_connection = True

    def reply(self, status, body=b"", kind="application/json", **headers):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        headers.setdefault("Cache_Control", "no-store")
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self, need_token):
        if self.headers.get("Host") != f"127.0.0.1:{PORT}":
            return False
        return not need_token or same(self.headers.get("X-Token", ""), TOKEN)

    def do_GET(self):
        global last_seen
        path = self.path.split("?")[0]
        if not self.allowed(path == "/api/library"):
            return self.reply(403, {"error": "Not allowed."})
        if path == "/":
            if not same(self.path.partition("?")[2], "key=" + KEY):
                return self.reply(403, CLOSED.encode(), "text/html; charset=utf-8", X_Frame_Options="DENY",
                                  Content_Security_Policy="default-src 'none'; style-src 'unsafe-inline'")
            last_seen = time.monotonic()
            nonce = secrets.token_urlsafe(16)  # marks our own script; the browser runs no other
            with open(os.path.join(HERE, "page.html"), encoding="utf-8") as f:
                page = f.read().replace("%TOKEN%", TOKEN).replace("%COVER_KEY%", COVER_KEY).replace("%NONCE%", nonce, 1).replace("%STORES%", STORES_FOR_PAGE, 1).replace("%PROGRESS%", PROGRESS_FOR_PAGE, 1).replace("%SETTINGS%", SETTINGS_FOR_PAGE, 1).replace("%COUNTRIES%", " ".join(region.COUNTRIES), 1).replace("%CURRENCIES%", json.dumps(region.CURRENCIES), 1).replace("%DECIMAL%", system.number_style()[1], 1)
            return self.reply(
                200, page.encode(), "text/html; charset=utf-8", X_Frame_Options="DENY",
                Content_Security_Policy=f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; "
                                        "connect-src 'self'; img-src 'self' https:; base-uri 'none'; form-action 'none'")
        if path == "/api/hello":
            return self.reply(200, {"app": "game-shelf"})
        if path == "/api/library":
            last_seen = time.monotonic()
            return self.reply(200, snapshot())
        if path.startswith("/cover/"):
            # The same answer whether or not the game is here.
            if not same(self.path.partition("?")[2], COVER_KEY):
                return self.reply(403, {"error": "Not allowed."})
            return self.cover(urllib.request.unquote(path[len("/cover/"):]))
        self.reply(404, {"error": "Not found."})

    def cover(self, game_id):
        if game_id.startswith("custom:"):
            game_id = game_id.partition(".v")[0]  # the rest only makes the address new when the cover changes
        with lock:
            game = games.get(game_id)
        if game and game["_cover"]:
            try:
                with open(game["_cover"], "rb") as f:
                    kind = mimetypes.guess_type(game["_cover"])[0] or "image/jpeg"
                    return self.reply(200, f.read(), kind, Cache_Control="max-age=86400")
            except OSError:
                pass
        if game and game["_coverUrl"]:
            return self.reply(302, Location=game["_coverUrl"])
        self.reply(404)

    def do_POST(self):
        global last_seen
        length = self.headers.get("Content-Length") or "0"
        if not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MOST_BODY or self.headers.get("Transfer-Encoding"):
            self.close_connection = True  # what follows can't be told apart from a next request
            return self.reply(400, {"error": "That request can't be read."})
        raw = self.rfile.read(int(length))
        if not self.allowed(True):
            return self.reply(403, {"error": "Game-Shelf was restarted. Reload this page."})
        last_seen = time.monotonic()
        try:
            try:
                body = datafiles.parsed(raw or b"{}")
            except ValueError as e:
                raise BadRequest("That request can't be read.") from e
            if not is_request(body):
                raise BadRequest("That request can't be read.")
            if self.path == "/api/ping":
                return self.reply(200, {})
            if self.path == "/api/refresh":
                refresh()
            elif self.path == "/api/category":
                change_category(body)
            elif self.path == "/api/import":
                result = import_categories()
                return self.reply(200, {**snapshot(), "imported": result})
            elif self.path == "/api/uninstalled":
                with lock:
                    asked = [games[i] for i in body.get("ids") or [] if i in games]
                return self.reply(200, removal(asked))
            elif self.path == "/api/installing":
                return self.reply(200, all_installs(body.get("ids") or []))
            elif self.path == "/api/quick-start":
                return self.reply(200, handle_quick_start(body))
            elif self.path == "/api/stores":
                return self.reply(200, store_details())
            elif self.path == "/api/store":
                if body.get("action") == "open" and body.get("store") in LABELS:
                    stores.open_launcher(body["store"])
                    return self.reply(200, {})
                change_store(body)
            elif self.path == "/api/licenses":
                return self.reply(200, {"version": VERSION, "build": build_info(), "licenses": license_texts()})
            elif self.path == "/api/data-folder":
                os.makedirs(DATA, exist_ok=True)
                system.open_folder(DATA)
                return self.reply(200, {})
            elif self.path == "/api/export":
                found = snapshot()
                return self.reply(200, {"path": export.save(found), "games": len(found["games"])})
            elif self.path == "/api/view":
                change_view(body)
            elif self.path == "/api/options":
                turn_options(body)
            elif self.path == "/api/last-view":
                keep_last_view(body)
                return self.reply(200, {})
            elif self.path == "/api/forget":
                forget(body)
            elif self.path == "/api/favorite":
                change_favorite(body)
                return self.reply(200, {})
            elif self.path == "/api/updates":
                return self.reply(200, self.update(body))
            elif self.path == "/api/settings":
                return self.reply(200, change_setting(body))
            elif self.path == "/api/details":
                change_details(body)
            elif self.path == "/api/loader":
                change_loader(body)
            elif self.path == "/api/loader-choices":
                with lock:
                    game = games.get(body.get("id"))
                if not game or not game["path"]:
                    raise BadRequest("That game isn't installed.")
                return self.reply(200, {"choices": loaders.choices(game["path"])})
            elif self.path == "/api/wiki":
                with lock:
                    copies = [games[i] for i in body.get("ids") or [] if i in games]
                if not copies:
                    raise BadRequest("That game is no longer in your library.")
                return self.reply(200, saves.wiki(copies))
            elif self.path == "/api/online":  # about: also say what each look-up could fill in, which takes a moment
                if body.get("start"):
                    if not datafiles.are_texts(body["start"]):
                        raise BadRequest("That request can't be read.")
                    online.start(body["start"], listed_games)
                if body.get("action") == "forget":
                    with lock, datafiles.change(online.unfinished):
                        online.forget()
                        save_store_settings()
                listed = listed_games() if body.get("about") else []
                about = {"about": online.about(listed), "seconds": online.seconds(listed), "unfinished": online.far(listed), "over": online.begun["over"]} if body.get("about") else {}
                return self.reply(200, {**online.status(), **about})
            elif self.path == "/api/dlc-prices":
                return self.reply(200, addons.update_prices((body.get("ids") or [])[:1000]))
            elif self.path == "/api/dlc-daily":
                return self.reply(200, by_itself(addons.handle_daily, body, "check", listed_games))
            elif self.path == "/api/dlc-mark":
                if body.get("what") not in addons.MARKS:
                    raise BadRequest("That isn't something Game-Shelf can do.")
                return self.reply(200, addons.mark((body.get("ids") or [])[:1000], body.get("what")))
            elif self.path == "/api/folder-sizes":
                return self.reply(200, wait_for_sizes())
            elif self.path == "/api/custom":
                action = body.get("action")
                if action == "inspect":
                    return self.reply(200, custom.inspect(body.get("path")))
                if action == "covers":
                    return self.reply(200, custom.find_covers(body.get("title"), str(body.get("folder") or ""), str(body.get("program") or "")))
                if action == "scan":
                    with lock:
                        here = list(games.values())
                    return self.reply(200, findgames.scan(body.get("folder"), here))
                if action == "browse" and body.get("what") in ("program", "folder", "games", "picture"):
                    return self.reply(200, {"path": custom.browse(body["what"], str(body.get("start") or ""))})
                if action not in ("save", "remove"):
                    raise BadRequest("That isn't something Game-Shelf can do.")
                game_id = change_custom(body)
                return self.reply(200, {**snapshot(), "id": game_id})
            elif self.path == "/api/wishlist":
                return self.reply(200, wishlists.handle(body) if body.get("action") in ("stores", "bring", "bringing") else by_itself(deals.handle, body, "daily-check"))
            elif self.path == "/api/giveaways":
                return self.reply(200, by_itself(giveaways.handle, body, "daily-check"))
            elif self.path == "/api/saves":
                with lock:
                    game = games.get(body.get("id"))
                if not game or not game["path"]:
                    raise BadRequest("That game isn't installed.")
                if not saves.ready:
                    return self.reply(200, {"loading": True})
                return self.reply(200, {**saves.find(game), "problem": saves.problem})
            elif self.path == "/api/launch":
                with lock:
                    game = games.get(body.get("id"))
                if not game or body.get("action") not in ("install", "uninstall", "view", "folder", "play", "saves"):
                    raise BadRequest("That game is no longer in your library.")
                if game["store"] == "custom" and body["action"] in ("install", "uninstall", "view"):
                    raise BadRequest("You added this game yourself, so no store can open it.")
                if game["gone"]:
                    raise BadRequest(f"{LABELS[game['store']]} doesn't list this game in your library, so it can't be opened there.")
                if body["action"] == "saves":
                    # Only a folder we found ourselves, never just any path the page sends.
                    path = body.get("path")
                    if path not in [f["path"] for f in saves.find(game)["folders"]] or not os.path.isdir(path):
                        raise BadRequest("That folder is no longer there.")
                    system.open_folder(path)
                elif body["action"] in ("folder", "play"):
                    # isdir matters: Windows would run the path if it were a program
                    if not game["path"] or not os.path.isdir(game["path"]):
                        raise BadRequest("That game's folder is no longer there. Press Refresh to update the list.")
                    with lock:
                        loader = chosen_loaders.get(game["id"])
                    if body["action"] == "folder":
                        system.open_folder(game["path"])
                    elif game["store"] == "custom":
                        custom.play(game)
                        refresh_custom()
                    elif loader:
                        loaders.start(loader)
                    else:
                        stores.play(game)
                else:
                    if body["action"] == "uninstall":
                        start_removing(game)
                    try:
                        stores.open_game(game, body["action"])
                    except Exception:
                        with lock:
                            removing.pop(game["id"], None)
                        raise
                return self.reply(200, {})
            else:
                return self.reply(404, {"error": "Not found."})
            self.reply(200, snapshot())
        except (BadRequest, stores.StoreError, loaders.LoaderError, custom.CustomError, details.DetailsError, settings.SettingsError, updates.UpdateError, wishlists.WishlistError, export.ExportError, deals.DealsError, giveaways.GiveawayError) as e:
            self.reply(400, {"error": str(e)})
        except datafiles.NotSaved as e:
            logs.problem()
            self.reply(500, {"error": str(e)})
        except ConnectionError:
            raise
        except Exception as e:
            logs.problem()
            self.reply(500, {"error": f"Something went wrong ({e})."})


    def update(self, body):
        action = body.get("action")
        if action == "check":
            return updates.check(VERSION, self.server.in_window)
        if action == "progress":
            return {k: updates.state[k] for k in ("done", "total")}
        if action == "cancel":
            updates.state["stop"] = True
            return {}
        if action != "install" or not self.server.in_window:
            raise BadRequest("Unknown action.")
        if online.state["now"]:
            raise BadRequest("Game-Shelf is still getting online information. Update when that has finished.")
        updates.download(VERSION, body.get("version"))
        updates.restart = True
        threading.Timer(.5, self.server.shutdown).start()  # after this answer has gone out
        return {}


class Server(ThreadingHTTPServer):
    in_window = False
    daemon_threads = True
    allow_reuse_address = False  # on Windows, reuse would let two copies share the port

    def handle_error(self, request, client_address):
        logs.problem()


def stop_when_idle(server):
    global last_seen
    before = time.monotonic()
    while True:
        time.sleep(20)
        now = time.monotonic()
        if now - before > 60:  # the PC was asleep, so give the page time to check in again
            last_seen = now
        before = now
        if now - last_seen > IDLE_LIMIT:
            return server.shutdown()


def stop_with_window(server):
    """The program showing our window holds the other end of stdin, so this ends when it does, even if it crashed."""
    sys.stdin.buffer.read()
    server.shutdown()


def already_running():
    """Whether it's Game-Shelf that has the port. One that has just been started answers only once it has read the stores."""
    try:
        with urllib.request.urlopen(URL + "api/hello", timeout=20) as r:
            return json.load(r).get("app") == "game-shelf"
    except (OSError, ValueError):
        return False


def load_everything():
    global COVER_KEY
    converted = datafiles.upgrade(DATA)
    COVER_KEY = cover_key()
    load_store_settings()
    my_details.update(details.from_file(load_or_empty(MY_DETAILS)))
    load_category_data()  # adds to my_details when it's the first start
    views.update(load_views())
    last_view.update(load_or_empty(LAST_VIEW))
    turned_off.update(load_turned_off())
    chosen.update(load_settings())
    settle_country()
    sizes.update(load_folder_sizes())
    chosen_loaders.update(load_loaders())
    favorites.update(load_favorites())
    load_library()
    reviews.load()
    install_sizes.load()
    gameinfo.load()
    addons.load()
    deals.load()
    giveaways.load()
    custom.load()
    try:
        online.check_version(converted)
    except datafiles.NotSaved:  # it's tried again at the next start
        logs.problem()


if __name__ == "__main__":
    hidden_start = sys.stderr is None
    if hidden_start:  # started without a console, so keep errors in a file
        os.makedirs(DATA, exist_ok=True)
        sys.stdout = sys.stderr = logs.Log(os.path.join(DATA, "log.txt"))
    KEY = page_key()
    in_window = "--window" in sys.argv and sys.stdin is not None
    show = "--no-browser" not in sys.argv and not in_window
    try:
        server = Server(("127.0.0.1", PORT), Handler)
        server.in_window = in_window
    except OSError:
        if not already_running():
            sys.exit(f"Port {PORT} is used by another program. Change PORT in app.py.")
        if show:
            webbrowser.open(f"{URL}?key={KEY}")
        sys.exit()
    try:
        load_everything()
    except (datafiles.CantStart, datafiles.NotSaved) as e:
        print(e, file=sys.stderr, flush=True)
        if hidden_start and not in_window:  # our window shows it by itself
            system.show_problem("Game-Shelf couldn't start", str(e))
        sys.exit(3)
    refresh_custom()
    if quick["due"] or games:
        quick["reading"] = True
        threading.Thread(target=first_refresh, daemon=True).start()
    else:
        refresh()
    threading.Thread(target=stop_with_window if in_window else stop_when_idle, args=(server,), daemon=True).start()
    print("Game-Shelf is running at", URL)
    if show:
        webbrowser.open(f"{URL}?key={KEY}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    sys.stdout.flush()
    if lock.acquire(timeout=3) and online.state["now"]:  # so no change is cut off halfway
        with contextlib.suppress(Exception):
            save_store_settings()  # how long the requests took so far, for the offer to go on
    # Not sys.exit: the thread that waits for the window can make that crash, and the window needs this code. It would also wait for
    # downloads, and cut a look-up off with an error, as if it had ended. Like this it's still unfinished, and the page offers to go on.
    os._exit(updates.RESTART if updates.restart else 0)
