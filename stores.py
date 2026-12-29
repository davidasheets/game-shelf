"""Read the Steam, Epic and GOG libraries from the files their launchers keep on this PC.

Everything here is read-only and offline. Each read_* function returns a list of games
in the same shape (see make_game) and raises StoreError if the store can't be read.
"""
import glob
import json
import os
import re
import sqlite3
import struct
import time
from datetime import datetime, timezone

import system


class StoreError(Exception):
    pass


class StoreMissing(StoreError):
    """The launcher isn't on this PC, which is fine: not everyone uses all three."""


GENRE_NAMES = {  # so the same genre has one name in every store
    "Role-playing (RPG)": "RPG", "Simulator": "Simulation", "Platform": "Platformer",
    "Turn-based strategy (TBS)": "Turn-Based Strategy", "Real Time Strategy (RTS)": "RTS",
    "Sport": "Sports", "Card & Board Game": "Card Game", "Quiz/Trivia": "Trivia",
    "Hack and slash/Beat 'em up": "Hack and Slash", "MMO": "Massively Multiplayer",
}
STEAM_GENRES = {
    1: "Action", 2: "Strategy", 3: "RPG", 4: "Casual", 9: "Racing", 18: "Sports", 23: "Indie",
    25: "Adventure", 28: "Simulation", 29: "Massively Multiplayer", 37: "Free to Play",
    70: "Early Access",
}


chosen_folders = {}  # {store: folder the user picked}, for a launcher that isn't where the system says it is


def steam_root():
    return chosen_folders.get("steam") or system.steam_folder()


def epic_root():
    return chosen_folders.get("epic") or system.epic_folder()


def gog_root():
    return chosen_folders.get("gog") or system.gog_folder()


ROOTS = {"steam": steam_root, "gog": gog_root, "epic": epic_root}
MARKS = {  # what the right folder has in it
    "steam": os.path.join("appcache", "packageinfo.vdf"), "gog": os.path.join("storage", "galaxy-2.0.db"),
    "epic": os.path.join("cache", "prod", "account"),
}


def find_root(store):
    """The store's folder on this PC, or None."""
    root = ROOTS[store]()
    return os.path.normpath(root) if root and os.path.exists(os.path.join(root, MARKS[store])) else None


def account(store):
    """(id, name) of the account whose library is being read, as far as the store's files say. Either can be ""."""
    root = find_root(store)
    try:
        if not root:
            return "", ""
        if store == "steam":
            user = steam_user_dir(root)
            if not user:
                return "", ""
            number = os.path.basename(os.path.dirname(user))
            with open(os.path.join(root, "config", "loginusers.vdf"), encoding="utf-8", errors="replace") as f:
                users = parse_text_vdf(f.read()).get("users", {})
            return number, users.get(str(int(number) + 76561197960265728), {}).get("personaname", "")
        if store == "epic":
            return os.path.basename(os.path.dirname(epic_files()[1])), ""  # Epic doesn't keep the name in a readable file
        number, name = system.gog_account()
        return number, name
    except (OSError, ValueError, StoreError):
        return "", ""


def tidy(text):
    """Text from a store without the stray spaces, tabs and invisible characters that would make it look like another one."""
    return re.sub(r"[\0-\x1f\x7f-\x9f\u200b\ufeff]+", " ", str(text or "")).strip()


def one_spelling(listed):
    """Write names that differ only in capitals or spaces, such as SEGA and Sega, the same way: the one most games use.

    Developers and publishers are counted together. This is only for what's shown, so the stored names stay as the stores wrote them.
    """
    def key(name):
        return "".join(name.split()).casefold()

    for fields in (("developer", "publisher"), ("genres",)):
        spellings = {}  # {key: {spelling: number of games}}
        for g in listed:
            for name in {tidy(n) for f in fields for n in (g[f] if f == "genres" else [g[f]])}:
                counts = spellings.setdefault(key(name), {})
                counts[name] = counts.get(name, 0) + 1
        best = {k: min(counts, key=lambda n: (-counts[n], not n[:1].isupper(), sum(c.isupper() for c in n), len(n), n))
                for k, counts in spellings.items()}  # when it's a tie, "Atlus" rather than "ATLUS" or "atlus"
        for g in listed:
            for f in fields:
                g[f] = list(dict.fromkeys(best[key(n)] for n in g[f])) if f == "genres" else best[key(g[f])]


def make_game(store, app_id, title, **extra):
    game = {
        "id": f"{store}:{app_id}", "store": store, "title": tidy(title), "genres": [],
        "developer": "", "publisher": "", "year": None, "minutes": 0, "lastPlayed": None,
        "added": None, "installed": False, "installedAt": None, "updatedAt": None,
        "reviews": None, "reviewLevel": None, "critics": None, "path": None, "size": None, "installSize": None, "summary": "",
        "dlc": None,  # {"owned": [{"name", "id"}], "total": how many the store lists}, or None if it lists none
        "sharedBy": None,  # who shares it, for games that are only there through Steam Families
        "gone": False,  # known from before, but its store no longer lists it
        # Used only by the server, never sent to the page:
        "_cover": None, "_coverUrl": None, "_link": app_id,
        "_keep": True,  # False for demos and betas, which are forgotten once uninstalled
    }
    game.update(extra)
    game["developer"], game["publisher"] = tidy(game["developer"]), tidy(game["publisher"])
    game["genres"] = sorted({GENRE_NAMES.get(g, g) for g in map(tidy, game["genres"]) if g})
    return game


def dlc_list(owned, listed):
    """owned: {id: name} of the add-ons the user has. listed: ids of all the store knows of."""
    total = len(set(listed) | set(owned))
    return {"owned": sorted(({"name": n.strip(), "id": str(i)} for i, n in owned.items()), key=lambda d: d["name"].casefold()),
            "total": total} if total else None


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


def gog_updated(folder, number, installed_at):
    """GOG doesn't record updates, but Galaxy writes this file list whenever it changes the game's files."""
    try:
        changed = int(os.path.getmtime(os.path.join(folder, f"goggame-{number}.hashdb")))
    except OSError:
        changed = 0
    return max(changed, installed_at or 0) or None


def score(value):
    """A score from 1 to 100 as a whole number, or None. Stores write 0 or nothing when there isn't one."""
    try:
        value = round(float(value))
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 100 else None


def year_of(unix):
    return time.gmtime(unix).tm_year if unix and unix > 0 else None


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- Steam

def parse_text_vdf(text):
    root, stack, key = {}, [], None
    node = root
    for m in re.finditer(r'"((?:\\.|[^"\\])*)"|([{}])', text):
        if m[2] == "{":
            child = {}
            node[key] = child
            stack.append(node)
            node, key = child, None
        elif m[2] == "}":
            node = stack.pop()
        else:
            word = re.sub(r"\\(.)", r"\1", m[1])
            if key is None:
                key = word.lower()
            else:
                node[key] = word
                key = None
        if m[2]:
            key = None
    return root


def parse_binary_vdf(buf, pos, keys=None):
    """keys is the shared key table (app info); without one, keys are inline (packages)."""
    out = {}
    while True:
        kind = buf[pos]
        pos += 1
        if kind == 8:
            return out, pos
        if keys is None:
            end = buf.index(0, pos)
            key = buf[pos:end].decode("utf-8", "replace")
            pos = end + 1
        else:
            key = keys[struct.unpack_from("<I", buf, pos)[0]]
            pos += 4
        if kind == 0:
            value, pos = parse_binary_vdf(buf, pos, keys)
        elif kind == 1:
            end = buf.index(0, pos)
            value = buf[pos:end].decode("utf-8", "replace")
            pos = end + 1
        elif kind in (2, 3, 4, 6):
            value = struct.unpack_from("<f" if kind == 3 else "<i", buf, pos)[0]
            pos += 4
        elif kind in (7, 10):
            value = struct.unpack_from("<q", buf, pos)[0]
            pos += 8
        else:
            raise ValueError(f"unknown field type {kind}")
        out[key.lower()] = value


def steam_app_info(root):
    """{appid: details} from appcache/appinfo/appinfo_XX.vdf."""
    header, row = 44, 80
    apps = {}
    for path in glob.glob(os.path.join(root, "appcache", "appinfo", "appinfo_*.vdf")):
        with open(path, "rb") as f:
            buf = f.read()
        if buf[:4] != b"\x2a\x44\x56\x07":
            raise StoreError("Steam changed its app info format, so this viewer needs an update.")
        count, index_len, key_count, keys_len = struct.unpack_from("<4I", buf, 16)
        keys_at = header + index_len
        keys = [k.decode("utf-8", "replace") for k in buf[keys_at:keys_at + keys_len].split(b"\0")][:key_count]
        for i in range(count):
            app_id, offset = struct.unpack_from("<2I", buf, header + row * i)
            if app_id:  # zero marks an unused slot
                # each record opens with a 20-byte hash
                data, _ = parse_binary_vdf(buf, keys_at + keys_len + offset + 20, keys)
                apps[app_id] = data.get("appinfo", data)
    if not apps:
        raise StoreError("Steam's app info cache is empty. Open Steam once, then refresh.")
    return apps


def steam_packages(root):
    """{package: its app ids} for the packages on the account, leaving out expired ones such as free weekends.

    Free-to-keep giveaways also carry an expiry time, but there it's only when the offer ended.
    """
    with open(os.path.join(root, "appcache", "packageinfo.vdf"), "rb") as f:
        buf = f.read()
    if buf[:4] != b"\x28\x55\x56\x06":
        raise StoreError("Steam changed its package format, so this viewer needs an update.")
    found, pos, now = {}, 8, time.time()
    while struct.unpack_from("<I", buf, pos)[0] != 0xFFFFFFFF:
        number = struct.unpack_from("<I", buf, pos)[0]
        data, pos = parse_binary_vdf(buf, pos + 36)
        for package in data.values():
            extended = package.get("extended", {})
            expiry = extended.get("expirytime", 0)
            if isinstance(expiry, str):
                expiry = int(expiry) if expiry.isdigit() else 0
            if not 0 < expiry < now or str(extended.get("freepromotion", 0)) == "1":
                found.setdefault(number, set()).update(package.get("appids", {}).values())
    return found


def steam_family(user):
    """{account number: name} of the user's Steam family, themselves included. Empty without one."""
    try:
        with open(os.path.join(user, "localconfig.vdf"), encoding="utf-8", errors="replace") as f:
            settings = parse_text_vdf(f.read())
        members = settings.get("userlocalconfigstore", settings).get("familygroup", {}).get("members", {})
        return {int(m["accountid"]): str(m.get("name") or "") for m in members.values()}
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return {}


def unscramble(data, seed):
    """Undo the scrambling of Steam's licensecache: each byte is combined with Valve's published random number stream."""
    big, start, table, out = 0x7FFFFFFF, max(seed, 1), [0] * 32, bytearray(len(data))
    state = start

    def step(x):
        k = x // 127773
        x = 16807 * (x - k * 127773) - 2836 * k
        return x + big if x < 0 else x

    for i in range(39, -1, -1):
        state = step(state)
        if i < 32:
            table[i] = state
    last, limit = table[0], big - (big + 1) % 95
    for i, byte in enumerate(data):
        while True:
            state = step(state)
            slot = last // 0x4000000
            last, table[slot] = table[slot], state
            if last <= limit:
                break
        out[i] = byte ^ (32 + last % 95)
    return bytes(out)


license_owners = {}  # {(file, time, size): {package: {owner account numbers}}}, only for the newest file


def steam_license_owners(user):
    path = os.path.join(user, "licensecache")
    info = os.stat(path)
    key = path, info.st_mtime_ns, info.st_size
    if key not in license_owners:
        account_id = int(os.path.basename(os.path.dirname(user)))
        with open(path, "rb") as f:
            data = unscramble(f.read(), account_id if account_id < 2**31 else 2**32 - account_id)
        owners = {}
        for number, part in proto_fields(data, 0, len(data) - 4):  # the last four bytes are a checksum
            if number == 2:
                entry = dict(proto_fields(data, *part))
                owners.setdefault(entry[1], set()).add(entry[12])
        if not any(account_id in who for who in owners.values()):
            raise ValueError("No license belongs to this account.")
        license_owners.clear()
        license_owners[key] = owners
    return license_owners[key]


sharing = {"problem": ""}  # why family-share games can't be told apart: "missing", "changed" or ""


def steam_shared(root, packages):
    """{app id: who shares it} for the apps that are only there through Steam Families."""
    sharing["problem"] = ""
    user = steam_user_dir(root)
    family = steam_family(user) if user else {}
    try:
        owners = steam_license_owners(user) if user else {}
    except FileNotFoundError:
        sharing["problem"] = "missing" if len(family) > 1 else ""  # nothing is shared without a family
        return {}
    except (OSError, ValueError, LookupError, TypeError):
        sharing["problem"] = "changed" if len(family) > 1 else ""
        return {}
    me, mine, shared = int(os.path.basename(os.path.dirname(user))) if user else 0, set(), {}
    for package, apps in packages.items():
        who = owners.get(package, {me})
        if me in who:
            mine |= apps
        else:
            for app in apps:
                shared.setdefault(app, family.get(min(who)) or "a family member")
    return {app: name for app, name in shared.items() if app not in mine}


def steam_user_dir(root):
    found = glob.glob(os.path.join(root, "userdata", "*", "config", "localconfig.vdf"))
    return os.path.dirname(max(found, key=os.path.getmtime)) if found else None


def steam_libraries(root):
    folders = [root]
    listing = os.path.join(root, "steamapps", "libraryfolders.vdf")
    if os.path.exists(listing):
        with open(listing, encoding="utf-8") as f:
            for entry in parse_text_vdf(f.read()).get("libraryfolders", {}).values():
                if isinstance(entry, dict) and entry.get("path"):
                    folders.append(entry["path"])
    return list({os.path.normcase(os.path.normpath(p)): p for p in folders}.values())


def steam_installed(root):
    out = {}
    for folder in steam_libraries(root):
        for path in glob.glob(os.path.join(folder, "steamapps", "appmanifest_*.acf")):
            with open(path, encoding="utf-8", errors="replace") as f:
                state = parse_text_vdf(f.read()).get("appstate", {})
            if state.get("appid") and int(state.get("stateflags", 0)) & 4:  # 4 = fully installed
                out[int(state["appid"])] = {
                    "name": state.get("name", ""),
                    "path": os.path.join(folder, "steamapps", "common", state.get("installdir", "")),
                    "size": int(state.get("sizeondisk", 0)),
                    "updated": int(state.get("lastupdated") or 0) or None,
                }
    return out


def steam_cover(root, app_id, common):
    folder = os.path.join(root, "appcache", "librarycache", str(app_id))
    local = None
    if os.path.isdir(folder):
        found = (glob.glob(os.path.join(folder, "library_600x900.jpg"))
                 or glob.glob(os.path.join(folder, "*", "library_600x900.jpg"))
                 or glob.glob(os.path.join(folder, "*", "library_capsule.jpg"))
                 or glob.glob(os.path.join(folder, "header.jpg")))
        local = found[0] if found else None
    image = common.get("library_assets_full", {}).get("library_capsule", {}).get("image", {})
    name = image.get("english") or next(iter(image.values()), None) or "library_600x900.jpg"
    return local, f"https://shared.steamstatic.com/store_item_assets/steam/apps/{app_id}/{name}"


def steam_install_size(details, owned):
    """Bytes a 64-bit English Windows install takes, counting add-ons only if they're owned. None if Steam doesn't say."""
    total = 0
    for number, depot in (details.get("depots") or {}).items():
        if not number.isdigit() or not isinstance(depot, dict):
            continue
        config = depot.get("config") if isinstance(depot.get("config"), dict) else {}
        public = (depot.get("manifests") or {}).get("public")
        if (not isinstance(public, dict) or depot.get("sharedinstall") or depot.get("depotfromapp") or depot.get("optional")
                or config.get("optionaldlc") or config.get("lowviolence")
                or "windows" not in str(config.get("oslist") or "windows") or str(config.get("osarch") or 64) != "64"
                or (config.get("language") or "english") != "english"
                or depot.get("dlcappid") and int(depot["dlcappid"]) not in owned):
            continue
        total += int(public.get("size") or 0)
    return total or None


def read_steam(known=frozenset()):
    """known: ids listed before or used in a category. They're returned even if Steam dropped them."""
    root = steam_root()
    if not root or not os.path.isdir(root):
        raise StoreMissing("Steam isn't installed on this PC.")
    root = os.path.normpath(root)
    apps, packages, installed = steam_app_info(root), steam_packages(root), steam_installed(root)
    owned = set().union(*packages.values())
    shared = steam_shared(root, packages)

    played = {}
    user = steam_user_dir(root)
    if user:
        with open(os.path.join(user, "localconfig.vdf"), encoding="utf-8", errors="replace") as f:
            node = parse_text_vdf(f.read())
        for key in ("userlocalconfigstore", "software", "valve", "steam", "apps"):
            node = node.get(key, {})
        played = node

    add_ons = {}  # {game: {owned add-on: its name}}
    for app_id in owned:
        details = apps.get(app_id, {})
        common = details.get("common", {})
        parent = str(common.get("parent") or details.get("extended", {}).get("dlcforappid") or "")
        if str(common.get("type", "")).lower() == "dlc" and parent.isdigit():
            add_ons.setdefault(int(parent), {})[app_id] = str(common.get("name") or f"Steam DLC {app_id}")

    games = []
    wanted = {int(i) for i in known if i.isdigit()}
    for app_id in owned | set(installed) | wanted:
        common = apps.get(app_id, {}).get("common", {})
        kind = str(common.get("type", "")).lower()
        here = installed.get(app_id)
        # Demos and betas are listed only while they take up disk space. An installed game with no
        # details is one Steam hasn't saved them for yet. 228980 is Steam's shared runtime files.
        if kind != "game" and not (here and app_id != 228980 and kind in ("", "demo", "beta", "application")) and app_id not in wanted:
            continue
        makers = {"developer": [], "publisher": []}
        for a in common.get("associations", {}).values():
            if a.get("type") in makers:
                makers[a["type"]].append(str(a.get("name", "")))
        stats = played.get(str(app_id), {})
        last = int(stats.get("lastplayed", 0))
        cover, cover_url = steam_cover(root, app_id, common)
        released = common.get("original_release_date") or common.get("steam_release_date")
        games.append(make_game(
            "steam", str(app_id), str(common.get("name") or (here or {}).get("name") or ""),
            gone=not here and app_id not in owned, sharedBy=shared.get(app_id),
            _keep=kind in ("", "game"),
            genres=[STEAM_GENRES[int(g)] for g in common.get("genres", {}).values() if int(g) in STEAM_GENRES],
            developer=", ".join(makers["developer"]), publisher=", ".join(makers["publisher"]),
            year=year_of(int(released or 0)), minutes=int(stats.get("playtime", 0)),
            lastPlayed=last if last > 86400 else None,  # Steam writes 86400 for "unknown"
            # Level 0 means too few reviews for a rating; 1 to 9 run from Overwhelmingly Negative to Positive.
            reviews=score(common.get("review_percentage")) if score(common.get("review_score")) else None,
            reviewLevel=score(common.get("review_score")), critics=score(common.get("metacritic_score")),
            # Steam only records its last update; the folder is made when the install starts.
            installed=bool(here), installedAt=here and folder_made(here["path"]),
            updatedAt=here and here["updated"], path=here and here["path"], size=here and here["size"],
            installSize=steam_install_size(apps.get(app_id, {}), owned),
            dlc=dlc_list(add_ons.get(app_id, {}), [int(i) for i in re.findall(
                r"\d+", str(apps.get(app_id, {}).get("extended", {}).get("listofdlc") or ""))]),
            _cover=cover, _coverUrl=cover_url))
    return games


def steam_collections():
    """{collection name: [game ids]} for the hand-made collections in the Steam library."""
    root = steam_root()
    user = steam_user_dir(root) if root else None
    path = user and os.path.join(user, "cloudstorage", "cloud-storage-namespace-1.json")
    out = {}
    if path and os.path.exists(path):
        for key, entry in load_json(path):
            if key.startswith("user-collections.") and entry.get("value") and not entry.get("is_deleted"):
                data = json.loads(entry["value"])
                if data.get("added") and data.get("name"):
                    out[data["name"]] = [f"steam:{a}" for a in data["added"]]
    return out


# ---------------------------------------------------------------- Epic

def epic_files():
    """(launcher data folder, library file of the account used last)"""
    root = epic_root()
    if not root or not os.path.isdir(root):
        raise StoreMissing("The Epic Games Launcher isn't installed on this PC.")
    libraries = glob.glob(os.path.join(root, "cache", "prod", "account", "*", "library-cache.json"))
    if not libraries:
        raise StoreError("Epic hasn't saved your library yet. Open the Epic launcher, sign in, then refresh.")
    return root, max(libraries, key=os.path.getmtime)


def epic_collection_names(names):
    """Update names, {collection id: name}, from Epic's list. False if Epic has no list saved now.

    Epic deletes the list after every change to a collection and saves it again later, so the
    caller keeps the names it has seen.
    """
    try:
        path = os.path.join(os.path.dirname(epic_files()[1]), "collections-cache.json")
        listed = {c["collectionId"]: c["name"] for c in load_json(path)["items"]}
    except (StoreError, OSError, ValueError, KeyError, TypeError):
        return False
    names.clear()
    names.update(listed)
    return True


def epic_collections(names):
    """({collection name: [game ids]}, [what the user should do about any that couldn't be read])"""
    try:
        library = epic_files()[1]
    except StoreError:
        return {}, []
    listed = epic_collection_names(names)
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


def epic_installs(root):
    """The newest line for each install in Epic's journal, and when each was first complete."""
    latest, finished = {}, {}
    journal = os.path.join(root, "installations.jsonl")
    if os.path.exists(journal):
        with open(journal, encoding="utf-8") as f:
            for line in f:  # one line per change
                entry = json.loads(line) if line.strip() else {}
                if entry.get("installationId"):
                    latest[entry["installationId"]] = entry
                    if entry.get("complete"):  # the first one is the install, later ones are updates
                        finished.setdefault(entry["installationId"], entry.get("writtenAt"))
    return latest, finished


def read_epic(known=frozenset()):
    root, library = epic_files()
    catalog_path = os.path.join(root, "cache", "prod", "catalog-cache.json")
    catalog = load_json(catalog_path).get("items", {}) if os.path.exists(catalog_path) else {}

    seconds = {}
    playtime = os.path.join(os.path.dirname(library), "playtime-cache.json")
    if os.path.exists(playtime):
        seconds = {p["artifactId"]: p["totalTime"] for p in load_json(playtime).get("items", [])}

    installed, when, updated = {}, {}, {}
    latest, finished = epic_installs(root)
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

    games = []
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
        cover = None
        if image and image.get("md5"):
            found = glob.glob(os.path.join(root, "images", image["md5"] + ".*"))
            cover = found[0] if found else None
        games.append(make_game(
            "epic", ids["appName"], entry.get("title") or item.get("title") or ids["appName"],
            genres=[t["name"] for t in entry.get("tags") or [] if t.get("groupName") == "genre"],
            developer=item.get("developer") or "", minutes=seconds.get(ids["appName"], 0) // 60,
            added=iso_to_unix(entry.get("acquisitionDate")), installed=bool(folder), path=folder,
            installedAt=when.get(ids["appName"]), updatedAt=updated.get(ids["appName"]),
            _cover=cover, _coverUrl=image and image["url"] + "?h=480&w=360&resize=1",
            dlc=dlc_list(add_ons.get(ids["itemId"], {}), [d["id"] for d in item.get("dlcItemList") or []]),
            _link=f"{ids['namespaceId']}:{ids['itemId']}:{ids['appName']}"))
    return games


# ---------------------------------------------------------------- GOG

def open_galaxy():
    path = os.path.join(gog_root(), "storage", "galaxy-2.0.db")
    if not os.path.exists(path):
        raise StoreMissing("GOG Galaxy isn't installed on this PC.")
    return sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True, timeout=10)


def read_gog(known=frozenset()):
    db = open_galaxy()
    try:
        # GOG's own releases only: Galaxy's copies of other stores are ignored on purpose.
        # Galaxy can keep the library of an account used before, so only the one signed in now counts.
        user = system.gog_account()[0]
        if not db.execute("SELECT 1 FROM LibraryReleases WHERE CAST(userId AS TEXT) = ? LIMIT 1", (user,)).fetchone():
            user = ""
        keys = [r[0] for r in db.execute(
            "SELECT DISTINCT l.releaseKey FROM LibraryReleases l JOIN ReleaseProperties p USING (releaseKey) "
            "WHERE l.releaseKey LIKE 'gog\\_%' ESCAPE '\\' AND p.isDlc = 0 AND p.isVisibleInLibrary = 1 "
            "AND (? = '' OR CAST(l.userId AS TEXT) = ?)", (user, user))]
        have = {r[0] for r in db.execute(  # add-ons included
            "SELECT releaseKey FROM LibraryReleases WHERE releaseKey LIKE 'gog\\_%' ESCAPE '\\' "
            "AND (? = '' OR CAST(userId AS TEXT) = ?)", (user, user))}
        pieces = {}
        for key, kind, value in db.execute(
                "SELECT g.releaseKey, t.type, g.value FROM GamePieces g JOIN GamePieceTypes t "
                "ON t.id = g.gamePieceTypeId WHERE g.releaseKey LIKE 'gog\\_%' ESCAPE '\\' "
                "AND t.type IN ('title', 'originalTitle', 'meta', 'originalImages', 'summary', 'dlcs')"):
            pieces.setdefault(key, {})[kind] = json.loads(value)
        minutes = dict(db.execute("SELECT releaseKey, minutesInGame FROM GameTimes"))
        last = dict(db.execute("SELECT gameReleaseKey, lastPlayedDate FROM LastPlayedDates"))
        bought = dict(db.execute(
            "SELECT gameReleaseKey, coalesce(purchaseDate, addedDate) FROM ProductPurchaseDates"))
        installed, when = {}, {}
        for number, path, date in db.execute(
                "SELECT productId, installationPath, installationDate FROM InstalledBaseProducts"):
            installed[f"gog_{number}"], when[f"gog_{number}"] = path, date
        covers = {k: (u, f) for k, u, f in db.execute(
            "SELECT w.releaseKey, w.userId, r.filename FROM WebCache w JOIN WebCacheResources r ON r.webCacheId = w.id "
            "JOIN WebCacheResourceTypes t ON t.id = r.webCacheResourceTypeId WHERE t.type = 'verticalCover'")}
    except sqlite3.Error as e:
        raise StoreError(f"GOG Galaxy's library couldn't be read ({e}).")
    finally:
        db.close()

    def title_of(key):
        info = pieces.get(key, {})
        return (info.get("title") or {}).get("title") or (info.get("originalTitle") or {}).get("title")

    games = []
    for key in keys:
        info, number = pieces.get(key, {}), key[4:]
        add_ons = (info.get("dlcs") or {}).get("dlcs") or []
        meta = info.get("meta") or {}
        folder = installed.get(key)
        folder = folder if folder and os.path.isdir(folder) else None
        installed_at = folder and (iso_to_unix(when[key]) or folder_made(folder))
        cover = None
        if key in covers:
            user, name = covers[key]
            path = os.path.join(gog_root(), "webcache", str(user), "gog", number, name)
            cover = path if os.path.exists(path) else None
        games.append(make_game(
            "gog", number,
            (info.get("title") or {}).get("title") or (info.get("originalTitle") or {}).get("title") or f"GOG game {number}",
            genres=meta.get("genres") or [], developer=", ".join(meta.get("developers") or []),
            publisher=", ".join(meta.get("publishers") or []), year=year_of(meta.get("releaseDate")),
            minutes=minutes.get(key, 0), lastPlayed=iso_to_unix(last.get(key)), added=iso_to_unix(bought.get(key)),
            installed=bool(folder), installedAt=installed_at,
            updatedAt=folder and gog_updated(folder, number, installed_at), critics=score(meta.get("criticsScore")),
            dlc=dlc_list({k: title_of(k) or f"GOG DLC {k[4:]}" for k in add_ons if k in have}, add_ons),
            path=folder, summary=(info.get("summary") or {}).get("summary") or "",
            _cover=cover, _coverUrl=(info.get("originalImages") or {}).get("verticalCover")))
    return games


def galaxy_tags():
    """{tag: [game ids]} for the labels the user added by hand in GOG Galaxy."""
    try:
        db = open_galaxy()
    except StoreError:
        return {}
    out = {}
    try:
        for key, tag in db.execute("SELECT releaseKey, tag FROM UserReleaseTags"):
            out.setdefault(tag, []).append(key.replace("_", ":", 1))
    finally:
        db.close()
    return out


# ---------------------------------------------------------------- launcher links

LAUNCHERS = {"steam": "Steam", "gog": "GOG Galaxy", "epic": "The Epic Games Launcher"}


def check_launcher(store, address):
    """Say so if the launcher this link is for isn't here."""
    if not system.can_open(address):
        raise StoreError(f"{LAUNCHERS[store]} couldn't be found on this PC. Install it, or open it once if it moved, then try again.")


def open_launcher(store):
    address = {"steam": "steam://open/main", "gog": "goggalaxy://", "epic": "com.epicgames.launcher://"}[store]
    check_launcher(store, address)
    system.open_address(address)


def launcher_url(game, action):
    """The link that opens the game's own launcher. action: install, uninstall or view."""
    link = game["_link"]
    if game["store"] == "steam":
        return {"install": f"steam://install/{link}", "uninstall": f"steam://uninstall/{link}",
                "view": f"steam://nav/games/details/{link}"}[action]
    if game["store"] == "epic":
        if action == "view":
            return "com.epicgames.launcher://library"
        return f"com.epicgames.launcher://apps/{link}?action={action}"
    return f"goggalaxy://openGameView/gog_{link}"  # Galaxy installs and uninstalls from this page



def play(game):
    """Start an installed game the way the launcher's own desktop shortcut does.

    The launcher stays involved, so playtime, cloud saves and copy protection keep working.
    """
    link = game["_link"]
    if game["store"] == "gog":
        if not system.start_gog(link, game["path"]):
            raise StoreError("GOG Galaxy couldn't be found, so the game can't be started from here.")
        return
    address = f"steam://rungameid/{link}" if game["store"] == "steam" else f"com.epicgames.launcher://apps/{link}?action=launch"
    check_launcher(game["store"], address)
    system.open_address(address)


def uninstalled(game):
    """True once an installed game has really been removed. Quick enough to ask every few seconds.

    False when unsure: while it's being updated, when its drive is unplugged or a file can't be read.
    """
    number, path = game["id"].partition(":")[2], game["path"]
    if not path or not system.drive_ready(path):
        return False
    try:
        if game["store"] == "steam":  # Steam deletes this file last
            name = f"appmanifest_{number}.acf"
            return not any(os.path.exists(os.path.join(f, "steamapps", name)) for f in steam_libraries(steam_root()))
        if not os.path.isdir(path):
            return True
        if game["store"] == "epic":
            return not any(e.get("artifactId") == number and e.get("dir") for e in epic_installs(epic_root())[0].values())
        db = open_galaxy()
        try:
            return not db.execute("SELECT 1 FROM InstalledBaseProducts WHERE productId = ?", (int(number),)).fetchone()
        finally:
            db.close()
    except (OSError, ValueError, TypeError, sqlite3.Error, StoreError):
        return False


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
            pos += 8 if kind == 1 else 4
        else:
            raise ValueError("Not a protobuf message.")
        yield key >> 3, value


piece_sizes = {}  # {Steam depot manifest file: {piece's hash: its download size}}


def steam_pieces(path):
    if path not in piece_sizes:
        with open(path, "rb") as f:
            data = f.read()
        magic, size = struct.unpack_from("<II", data)
        if magic != 0x71F617D0:
            raise ValueError("Not a Steam depot manifest.")
        sizes = {}
        for number, part in proto_fields(data, 8, 8 + size):
            if number == 1:  # a file
                for field, piece in proto_fields(data, *part):
                    if field == 6:
                        piece = dict(proto_fields(data, *piece))
                        sizes[data[slice(*piece[1])]] = piece.get(5, 0)
        piece_sizes[path] = sizes
    return piece_sizes[path]


def steam_arrived(library, number, state):
    """Bytes downloaded so far. Steam's own count is only saved when a download starts or stops,

    and the folder has its full size from the start. But Steam notes each finished piece as it goes,
    in state_<game>_<depot>.patch: a 24-byte start, then 24 bytes a piece beginning with its hash.
    """
    total = 0
    try:
        for path in glob.glob(os.path.join(library, "steamapps", "downloading", f"state_{number}_*.patch")):
            depot = os.path.basename(path)[:-6].rpartition("_")[2]
            chosen = state.get("stageddepots", {}).get(depot, {}).get("manifest", "*")
            manifests = glob.glob(os.path.join(steam_root(), "depotcache", f"{depot}_{chosen}.manifest"))
            if manifests:
                sizes = steam_pieces(max(manifests, key=os.path.getmtime))
                with open(path, "rb") as f:
                    data = f.read()
                if data[:4] == b"MO42":
                    total += sum(sizes.get(h, 0) for h in {data[i:i + 20] for i in range(24, len(data) - 23, 24)})
    except (OSError, ValueError, LookupError, TypeError, AttributeError, struct.error):
        pass  # Steam may change these files one day; its own count still works
    return max(total, int(state.get("bytesdownloaded") or 0))


def install_state(game):
    """How far a game that wasn't installed has come. None if its store isn't installing it.

    Otherwise {"done": True}, or what is known of {"got", "total"} in bytes, or {"path": folder so far}.
    """
    number = game["id"].partition(":")[2]
    try:
        if game["store"] == "steam":
            for folder in steam_libraries(steam_root()):
                path = os.path.join(folder, "steamapps", f"appmanifest_{number}.acf")
                if os.path.exists(path):
                    with open(path, encoding="utf-8", errors="replace") as f:
                        state = parse_text_vdf(f.read()).get("appstate", {})
                    if int(state.get("stateflags", 0)) & 4:
                        return {"done": True}
                    total = int(state.get("bytestodownload") or 0)
                    return {"got": min(total, steam_arrived(folder, number, state)), "total": total} if total else {}
        elif game["store"] == "epic":
            for e in epic_installs(epic_root())[0].values():
                if e.get("artifactId") == number and e.get("dir") and os.path.isdir(e["dir"]):
                    return {"done": True} if e.get("complete") else {"path": e["dir"]}
        else:
            db = open_galaxy()
            try:
                if db.execute("SELECT 1 FROM InstalledBaseProducts WHERE productId = ?", (int(number),)).fetchone():
                    return {"done": True}
                row = db.execute("SELECT installationPath FROM BaseModificationTargets WHERE productId = ?", (int(number),)).fetchone()
                return {"path": row[0]} if row else None
            finally:
                db.close()
    except (OSError, ValueError, TypeError, AttributeError, sqlite3.Error, StoreError):
        pass
    return None


def install_size(game):
    """The full size of a game that GOG or Epic is installing, from the store's own log. None if it isn't there."""
    number = re.escape(game["id"].partition(":")[2]).encode()
    try:
        if game["store"] == "gog":
            return newest_in_logs(glob.glob(os.path.join(gog_root(), "logs", "GalaxyClient.log*")),
                                  rb"Initializing download for product " + number + rb" .*?target file count \d+ \(uncompressed size (\d+)\)")
        return newest_in_logs(glob.glob(os.path.join(epic_root(), "logs", "EpicGamesLauncher_*.log")),
                              rb"ManifestSizesComputed app_id=\S*:" + number + rb" bytes=\d+ total_bytes=(\d+)")
    except (OSError, ValueError, StoreError):
        return None


READERS = {"steam": read_steam, "gog": read_gog, "epic": read_epic}
