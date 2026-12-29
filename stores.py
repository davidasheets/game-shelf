"""The stores Game-Shelf reads. Each has its own file, and everything here works the same for all of them.

To add a store, write a file like store_steam.py, add it to ALL below and to FILES in standalone/build.py. If it needs something from
Windows, that goes in windows.py. A store's file has:

  LABEL, LAUNCHER   the launcher's name, on its own and inside a sentence
  MARK              what the launcher's folder has in it, to recognize it by
  PAGE              what page.html needs to know: "name", "folderHelp" (where that folder is), "gives" (which of the filters
                    it has information for, by their names in SECTIONS in page.html, for Manage filters), and optionally "fromSteam" (which
                    of them gameinfo.py fills in from Steam: "year", "tags" or "publisher"), "time" (whether it records
                    time played), "sells" (whether the wishlist can open it), "confirmUninstall" (what to ask first), "opening" ({action: what
                    to say}, with {title} for the game) and "slowStart" (whether to say so before the launcher has answered)
  home()            the launcher's folder
  account()         (id, name) of the account signed in last. Either can be ""
  read(known)       the games, each from make_game. known: ids listed before or used in a category
  uninstalled(game, number), install_state(game, number)   see the functions with these names below

and what applies of these:

  OPEN, link(game, action)          links that open the launcher, and a game in it. action: install, uninstall, view or play
  open_launcher(), open_game(game, action), play(game)     for a launcher that needs more than a link
  CATEGORIES, collections(kept_names)   the name to import categories under, and ({category: [game ids]}, [messages for the user])
  install_size(game, number)        the full size of a game that's being installed
  save_places()                     (launcher's folder, user's folder) for save locations that mention them
  still_owned(number)               True for a game that read couldn't judge this time, so it isn't marked as gone

Reading never changes the stores' files and never goes online.
"""
import os
import sqlite3
import struct

import store_battlenet
import store_epic
import store_gog
import store_steam
import system
from store_common import StoreError, StoreMissing, chosen_folders, folder_made, make_game, tidy

__all__ = ["StoreError", "StoreMissing", "chosen_folders", "folder_made", "make_game", "tidy"]  # what others use from here

ALL = {"steam": store_steam, "gog": store_gog, "epic": store_epic, "battlenet": store_battlenet}  # in the order they're shown
LABELS = {name: store.LABEL for name, store in ALL.items()}
MARKS = {name: store.MARK for name, store in ALL.items()}
READERS = {name: store.read for name, store in ALL.items()}
UNREADABLE = (OSError, ValueError, TypeError, AttributeError, LookupError, struct.error, sqlite3.Error, StoreError)


def find_root(store):
    """The store's folder on this PC, or None."""
    root = ALL[store].home()
    return os.path.normpath(root) if root and os.path.exists(os.path.join(root, MARKS[store])) else None


def account(store):
    """(id, name) of the account whose library is being read, as far as the store's files say. Either can be ""."""
    try:
        return ALL[store].account() if find_root(store) else ("", "")
    except UNREADABLE:
        return "", ""


def still_owned(store, number):
    judge = getattr(ALL[store], "still_owned", None)
    return bool(judge and judge(number))


def save_places(store):
    find = getattr(ALL.get(store), "save_places", None)
    return find() if find else (None, None)


def one_spelling(listed):
    """Write names that differ only in capitals or spaces, such as SEGA and Sega, the same way: the one most games use.

    Developers and publishers are counted together. This is only for what's shown, so the stored names stay as the stores wrote them.
    """
    def key(name):
        return "".join(name.split()).casefold()

    def names(g, field):
        return g.get(field) or [] if field in ("genres", "tags") else [g[field]]

    for fields in (("developer", "publisher"), ("genres",), ("tags",)):
        spellings = {}  # {key: {spelling: number of games}}
        for g in listed:
            for name in {tidy(n) for f in fields for n in names(g, f)}:
                counts = spellings.setdefault(key(name), {})
                counts[name] = counts.get(name, 0) + 1
        best = {k: min(counts, key=lambda n: (-counts[n], not n[:1].isupper(), sum(c.isupper() for c in n), len(n), n))
                for k, counts in spellings.items()}  # when it's a tie, "Atlus" rather than "ATLUS" or "atlus"
        for g in listed:
            for f in fields:
                g[f] = list(dict.fromkeys(best[key(n)] for n in names(g, f))) if f in ("genres", "tags") else best[key(g[f])]


# ---------------------------------------------------------------- having a launcher do something

def check_launcher(store, address):
    """Say so if the launcher this link is for isn't here."""
    if not system.can_open(address):
        raise StoreError(f"{ALL[store].LAUNCHER} couldn't be found on this PC. Install it, or open it once if it moved, then try again.")


def open_link(store, address):
    check_launcher(store, address)
    system.open_address(address)


def open_launcher(store):
    if hasattr(ALL[store], "open_launcher"):
        ALL[store].open_launcher()
    else:
        open_link(store, ALL[store].OPEN)


def open_game(game, action):
    """Have the game's own launcher show, install or uninstall it. action: install, uninstall or view."""
    store = ALL[game["store"]]
    if hasattr(store, "open_game"):
        store.open_game(game, action)
    else:
        open_link(game["store"], store.link(game, action))


def play(game):
    """Start an installed game the way the launcher's own desktop shortcut does.

    The launcher stays involved, so playtime, cloud saves and copy protection keep working.
    """
    store = ALL[game["store"]]
    if hasattr(store, "play"):
        store.play(game)
    else:
        open_link(game["store"], store.link(game, "play"))


def uninstalled(game):
    """True once an installed game has really been removed. Quick enough to ask every few seconds.

    False when unsure: while it's being updated, when its drive is unplugged or a file can't be read.
    """
    if not game["path"] or not system.drive_ready(game["path"]):
        return False
    try:
        return ALL[game["store"]].uninstalled(game, game["id"].partition(":")[2])
    except UNREADABLE:
        return False


def install_state(game):
    """How far a game that wasn't installed has come. None if its store isn't installing it.

    Otherwise {"done": True}, or what is known of {"got", "total"} in bytes, {"part"} from 0 to 1, or {"path": folder so far}.
    """
    try:
        return ALL[game["store"]].install_state(game, game["id"].partition(":")[2])
    except UNREADABLE:
        return None


def install_size(game):
    """The full size of a game that's being installed, from the store's own log. None if it isn't there."""
    try:
        return ALL[game["store"]].install_size(game, game["id"].partition(":")[2])
    except UNREADABLE:
        return None
