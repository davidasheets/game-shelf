"""Epic: its library, installs and links. See stores.py for what each store's file offers."""
import glob
import os
import re

import system
from datafiles import parsed
from store_common import StoreError, StoreMissing, chosen_folders, dlc_list, files_in, folder_made, iso_to_unix, load_json, make_game, newest_in_logs

LABEL = "Epic Games"
LAUNCHER = "The Epic Games Launcher"
MARK = os.path.join("cache", "prod", "account")
CATEGORIES = "Epic"
OPEN = "com.epicgames.launcher://"
PAGE = {"name": "Epic", "time": True, "sells": True,
        "gives": ["cats", "added", "installedAt", "updatedAt", "lastPlayed", "genres", "features", "developer", "installSize", "dlc", "dlcOwned", "dlcUnowned"],
        "fromSteam": ["year", "tags", "publisher"],
        "folderHelp": "Paste the path of the Epic launcher's data folder. It's normally com.epicgames.eglv2 inside your AppData\\Local folder, "
                      "even when the launcher is on another drive."}


FEATURES = {
    "Single Player": ["Single-player"], "Multiplayer": ["Multiplayer"], "Online Multiplayer": ["Online multiplayer", "Multiplayer"],
    "Local Multiplayer": ["Local multiplayer", "Multiplayer"], "Co-op": ["Co-op", "Multiplayer"], "Competitive": ["PvP", "Multiplayer"],
    "Cross Platform": ["Cross-platform play", "Multiplayer"], "MMO": ["MMO", "Multiplayer"], "Controller Support": ["Controller support"], "VR": ["VR"],
}


def home():
    return chosen_folders.get("epic") or system.epic_folder()


def account():
    return os.path.basename(os.path.dirname(library_files()[1])), ""  # Epic doesn't keep the name in a readable file


def library_files():
    """(launcher data folder, library file of the account used last)"""
    root = home()
    if not root or not os.path.isdir(root):
        raise StoreMissing("The Epic Games Launcher isn't installed on this PC.")
    libraries = [os.path.join(folder, "library-cache.json") for folder in files_in(os.path.join(root, "cache", "prod", "account"))]
    libraries = [path for path in libraries if os.path.exists(path)]
    if not libraries:
        raise StoreError("Epic hasn't saved your library yet. Open the Epic launcher, sign in, then refresh.")
    return root, max(libraries, key=os.path.getmtime)


def collection_names(names):
    """Update names, {collection id: name}, from Epic's list. False if Epic has no list saved now.

    Epic deletes the list after every change to a collection and saves it again later, so the
    caller keeps the names it has seen.
    """
    try:
        path = os.path.join(os.path.dirname(library_files()[1]), "collections-cache.json")
        listed = {c["collectionId"]: c["name"] for c in load_json(path)["items"] if isinstance(c["name"], str)}
    except (StoreError, OSError, ValueError, KeyError, TypeError):
        return False
    names.clear()
    names.update(listed)
    return True


def collections(names):
    """({collection name: [game ids]}, [what the user should do about any that couldn't be read])"""
    try:
        library = library_files()[1]
    except StoreError:
        return {}, []
    listed = collection_names(names)
    folder = os.path.dirname(library)
    prefix = "collection-items-"
    saved = {os.path.basename(p)[len(prefix):-len(".json")]: p
             for p in glob.glob(os.path.join(folder, prefix + "*.json"))}
    apps = {(e["appId"]["namespaceId"], e["appId"]["itemId"]): e["appId"]["appName"]
            for e in load_json(library).get("items", [])}
    found, unread = {}, []
    for key, name in names.items():
        try:
            items = load_json(saved[key])["items"]
        except (KeyError, OSError, ValueError):
            unread.append(name)
            continue
        ids = [f"epic:{apps[i['sandbox'], i['catalogId']]}" for i in items if (i["sandbox"], i["catalogId"]) in apps]
        if ids:
            found.setdefault(name, []).extend(ids)
    notes = []
    if unread:
        notes.append("Epic hasn't saved the games in " + ", ".join(f"“{n}”" for n in unread)
                     + " since the last change. Open it in the Epic launcher, then import again.")
    if not listed and (set(saved) - set(names) or not names):
        notes.append("Epic hasn't saved the names of your collections since the last change. Restart the Epic "
                     "launcher, open its Library, then import again.")
    return found, notes


def read_installs(root):
    """The newest line for each install in Epic's journal, and when each was first complete."""
    latest, finished = {}, {}
    journal = os.path.join(root, "installations.jsonl")
    if os.path.exists(journal):
        with open(journal, encoding="utf-8") as f:
            for line in f:  # one line per change
                entry = parsed(line) if line.strip() else {}
                if entry.get("installationId"):
                    latest[entry["installationId"]] = entry
                    if entry.get("complete"):  # the first one is the install, later ones are updates
                        finished.setdefault(entry["installationId"], entry.get("writtenAt"))
    return latest, finished


def last_played(root, account):
    """{game's name: when it was started last}. The launcher notes this for each account, and drops a game that's uninstalled."""
    try:
        noted = load_json(os.path.join(root, "last-played.json"))[account]
        return {key.rpartition(":")[2]: iso_to_unix(when) for key, when in noted.items()}
    except PermissionError:
        raise
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return {}  # nothing was started yet, or it's written differently now


def pictures(root):
    """{fingerprint: path} of the covers Epic has here. Listed once, since looking for each game's own takes as long as all of this."""
    folder = os.path.join(root, "images")
    try:
        names = os.listdir(folder)
    except OSError:
        return {}
    return {name.partition(".")[0].lower(): os.path.join(folder, name) for name in reversed(names)}  # of two, the first


def features_of(entry, item):
    names = [f for t in entry.get("tags") or [] if t.get("groupName") == "feature" for f in FEATURES.get(t.get("name"), [])]
    # The tags never mention cloud saves, but the game's details say which folder they're made of.
    return names + ["Cloud saves"] * bool(((item.get("customAttributes") or {}).get("CloudSaveFolder") or {}).get("value"))


def read(known=frozenset()):
    root, library = library_files()
    catalog_path = os.path.join(root, "cache", "prod", "catalog-cache.json")
    catalog = load_json(catalog_path).get("items", {}) if os.path.exists(catalog_path) else {}

    seconds = {}
    playtime = os.path.join(os.path.dirname(library), "playtime-cache.json")
    if os.path.exists(playtime):
        seconds = {p["artifactId"]: p["totalTime"] for p in load_json(playtime).get("items", [])}

    played = last_played(root, os.path.basename(os.path.dirname(library)))
    installed, when, updated = {}, {}, {}
    latest, finished = read_installs(root)
    for entry in latest.values():
        if entry.get("complete") and entry.get("dir") and os.path.isdir(entry["dir"]):
            installed[entry["artifactId"]] = entry["dir"]
            updated[entry["artifactId"]] = iso_to_unix(entry.get("writtenAt"))
            when[entry["artifactId"]] = iso_to_unix(finished.get(entry["installationId"])) or folder_made(entry["dir"])

    library_items = load_json(library).get("items", [])
    add_ons = {}  # {game's item: {owned add-on's item: its name}}
    for entry in library_items:
        number = entry["appId"]["itemId"]
        item = (catalog.get(number) or {}).get("item") or {}
        parent = (item.get("mainGameItem") or {}).get("id")
        if parent and entry.get("owned"):
            add_ons.setdefault(parent, {})[number] = item.get("title") or entry.get("title") or "Unnamed DLC"

    games, covers = [], pictures(root)
    for entry in library_items:
        ids = entry["appId"]
        item = (catalog.get(ids["itemId"]) or {}).get("item") or {}
        categories = {c["path"] for c in item.get("categories") or []}
        folder = installed.get(ids["appName"])
        if not entry.get("owned"):
            continue
        # Add-ons and Unreal Engine items share this list with the games.
        if item and (item.get("mainGameItem") or "games" not in categories) and not folder:
            continue
        images = {i["type"]: i for i in item.get("keyImages") or []}
        image = images.get("DieselGameBoxTall") or images.get("OfferImageTall") or images.get("DieselGameBox")
        cover = covers.get(str(image["md5"]).lower()) if image and image.get("md5") else None
        games.append(make_game(
            "epic", ids["appName"], entry.get("title") or item.get("title") or ids["appName"],
            genres=[t["name"] for t in entry.get("tags") or [] if t.get("groupName") == "genre"],
            features=features_of(entry, item), developer=item.get("developer") or "",
            minutes=seconds.get(ids["appName"], 0) // 60, lastPlayed=played.get(ids["appName"]),
            added=iso_to_unix(entry.get("acquisitionDate")), installed=bool(folder), path=folder,
            installedAt=when.get(ids["appName"]), updatedAt=updated.get(ids["appName"]),
            _cover=cover, _coverUrl=image and image["url"] + "?h=480&w=360&resize=1",
            dlc=dlc_list(add_ons.get(ids["itemId"], {}), [d["id"] for d in item.get("dlcItemList") or []]),
            _link=f"{ids['namespaceId']}:{ids['itemId']}:{ids['appName']}"))
    return games


def link(game, action):
    if action == "view":
        return "com.epicgames.launcher://library"
    return f"com.epicgames.launcher://apps/{game['_link']}?action={'launch' if action == 'play' else action}"


def uninstalled(game, number):
    return not os.path.isdir(game["path"]) or not any(
        e.get("artifactId") == number and e.get("dir") for e in read_installs(home())[0].values())


def installing():
    """Names of the games Epic hasn't finished installing, also paused ones."""
    return {e.get("artifactId") for e in read_installs(home())[0].values() if e.get("dir") and not e.get("complete")}


def install_state(game, number):
    for e in read_installs(home())[0].values():
        if e.get("artifactId") == number and e.get("dir") and os.path.isdir(e["dir"]):
            return {"done": True} if e.get("complete") else {"path": e["dir"]}
    return None


def launcher_logs():
    return glob.glob(os.path.join(home() or "", "logs", "EpicGamesLauncher_*.log"))


def install_size(game, number):
    """The full size of a game that's being installed."""
    return newest_in_logs(launcher_logs(), rb"ManifestSizesComputed app_id=\S*:" + re.escape(number).encode() + rb" bytes=\d+ total_bytes=(\d+)")


def logged_sizes():
    """{name: install size in bytes} of the games looked at in the launcher. Epic deletes its logs after a while."""
    found = {}
    for path in sorted(launcher_logs(), key=os.path.getmtime):
        with open(path, "rb") as f:
            for name, size in re.findall(rb"ManifestSizesComputed app_id=\S*:(\S+) bytes=\d+ total_bytes=(\d+)", f.read()):
                if int(size):
                    found[name.decode("ascii", "replace")] = int(size)
    return found
