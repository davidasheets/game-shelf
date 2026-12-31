"""Steam: its library, installs and links. See stores.py for what each store's file offers."""
import glob
import html
import os
import re
import struct
import time

import steam_tags
import system
from datafiles import parsed
from store_common import (StoreError, StoreMissing, chosen_folders, dlc_list, files_in, folder_made, load_json, make_game, proto_fields, score,
                          tidy, year_of)

LABEL = "Steam"
LAUNCHER = "Steam"
MARK = os.path.join("appcache", "packageinfo.vdf")
CATEGORIES = "Steam"
HIDDEN = "hidden"  # the id of the collection Steam keeps hidden games in
OPEN = "steam://open/main"
PAGE = {"name": "Steam", "time": True, "sells": True,
        "gives": ["cats", "own", "added", "installedAt", "updatedAt", "lastPlayed", "year", "genres", "series", "features", "tags", "rating", "reviews", "critics", "developer", "publisher", "installSize", "dlc", "dlcOwned", "dlcUnowned"],
        "folderHelp": "Paste the path of the folder Steam is in, such as D:\\Steam."}


GENRES = {
    1: "Action", 2: "Strategy", 3: "RPG", 4: "Casual", 9: "Racing", 18: "Sports", 23: "Indie",
    25: "Adventure", 28: "Simulation", 29: "Massively Multiplayer", 37: "Free to Play",
    70: "Early Access",
}
# Steam's store categories that say what a game can do. Games marked for a kind of multiplayer aren't always marked "Multi-player" too.
FEATURES = {
    1: ["Multiplayer"], 2: ["Single-player"], 9: ["Co-op", "Multiplayer"], 18: ["Partial controller support"], 20: ["MMO", "Multiplayer"],
    22: ["Achievements"], 23: ["Cloud saves"], 24: ["Local multiplayer", "Multiplayer"], 27: ["Cross-platform play", "Multiplayer"],
    28: ["Controller support"], 31: ["VR"], 36: ["PvP", "Online multiplayer", "Multiplayer"], 37: ["PvP", "Local multiplayer", "Multiplayer"],
    38: ["Co-op", "Online co-op", "Online multiplayer", "Multiplayer"], 39: ["Co-op", "Local co-op", "Local multiplayer", "Multiplayer"],
    47: ["PvP", "Multiplayer"], 48: ["Co-op", "Multiplayer"], 49: ["PvP", "Multiplayer"], 53: ["VR"], 54: ["VR"],
}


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


# Steam calls it a franchise, and publishers also use it for their own name or a label, such as "tinyBuild" or "EA Play".
LABELS = {"eaplay", "frontierdev", "mastermindstrategies", "playstationstudios"}
LIKE_A_LABEL = re.compile(r"^more from\b|\b(games|publishing|publisher|official|studios?|media|entertainment|interactive|digital|indies?)$", re.I)
COMPANY = re.compile(r"(inc|ltd|llc|gmbh|games?|studios?|entertainment|interactive|software|publishing|digital)+$")


def letters(text):
    return re.sub(r"[\W_]+", "", str(text).casefold())


def associated(details, kind):
    """The names Steam has under "associations" for a developer, publisher or franchise."""
    common = details.get("common") if isinstance(details, dict) else None
    found = common.get("associations") if isinstance(common, dict) else None
    return [str(a.get("name", "")) for a in found.values() if isinstance(a, dict) and a.get("type") == kind] if isinstance(found, dict) else []


def series_of(apps, titles):
    """{app id: [series]} for the games in titles, {app id: title}, without what is really a maker or a label."""
    makers = {letters(name) for details in apps.values() for kind in ("developer", "publisher") for name in associated(details, kind)}
    companies = makers | {COMPANY.sub("", m) for m in makers} - {""}
    found = {}  # {its letters: [(app id, how it's written there)]}
    for app_id, title in titles.items():
        for name in associated(apps.get(app_id), "franchise"):
            name = re.sub(r"\s+(game )?(series|franchise)$", "", tidy(re.sub("[\u2060\xad]", "", html.unescape(name))), flags=re.I)
            short = re.sub(r"\s+games$", "", name, flags=re.I)
            if letters(short) and letters(short) in letters(title):
                name = short  # "The Crew Games"
            if letters(name):
                found.setdefault(letters(name), []).append((app_id, name))
    out = {}
    for key, where in found.items():
        in_title = sum(key in letters(titles[app_id]) for app_id, _ in where) * 2 >= len(where)
        spellings = [name for _, name in where]
        name = max(sorted(set(spellings)), key=spellings.count)  # XCOM and X-COM are one
        if key in LABELS or not in_title and (key in companies or COMPANY.sub("", key) in companies or LIKE_A_LABEL.search(name)):
            continue
        for app_id, _ in where:
            if name not in out.setdefault(app_id, []):
                out[app_id].append(name)
    return {app_id: sorted(names, key=str.casefold) for app_id, names in out.items()}


def read_apps(root):
    """{appid: details} from appcache/appinfo/appinfo_XX.vdf."""
    header, row = 44, 80
    apps = {}
    for path in files_in(os.path.join(root, "appcache", "appinfo"), "appinfo_*.vdf"):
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


def read_packages(root):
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


def family_members(user):
    """{account number: name} of the user's Steam family, themselves included. Empty without one."""
    try:
        with open(os.path.join(user, "localconfig.vdf"), encoding="utf-8", errors="replace") as f:
            settings = parse_text_vdf(f.read())
        members = settings.get("userlocalconfigstore", settings).get("familygroup", {}).get("members", {})
        return {int(m["accountid"]): str(m.get("name") or "") for m in members.values()}
    except PermissionError:
        raise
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


licenses = {}  # {(file, time, size): {package: {owner account number: when they got it, or 0}}}, only for the newest file


def read_licenses(user):
    path = os.path.join(user, "licensecache")
    info = os.stat(path)
    key = path, info.st_mtime_ns, info.st_size
    if key not in licenses:
        account_id = int(os.path.basename(os.path.dirname(user)))
        with open(path, "rb") as f:
            data = unscramble(f.read(), account_id if account_id < 2**31 else 2**32 - account_id)
        owners = {}
        for number, part in proto_fields(data, 0, len(data) - 4):  # the last four bytes are a checksum
            if number == 2:
                entry = dict(proto_fields(data, *part))
                who = owners.setdefault(entry[1], {})
                who[entry[12]] = min(filter(None, (who.get(entry[12]), entry.get(2))), default=0)
        if not any(account_id in who for who in owners.values()):
            raise ValueError("No license belongs to this account.")
        licenses.clear()
        licenses[key] = owners
    return licenses[key]


def bought_dates(root, packages):
    """{app id: when the user first got it}, also for gifts, keys and free games. Empty if Steam's license file can't be read."""
    user, dates = user_folder(root), {}
    try:
        owners = read_licenses(user) if user else {}
    except PermissionError:
        raise
    except (OSError, ValueError, LookupError, TypeError):
        return {}
    me = int(os.path.basename(os.path.dirname(user))) if user else 0
    for package, apps in packages.items():
        when = owners.get(package, {}).get(me)
        for app in apps if when else ():
            dates[app] = min(when, dates.get(app, when))
    return dates


sharing = {"problem": ""}  # why family-share games can't be told apart: "missing", "changed" or ""


def find_shared(root, packages):
    """{app id: who shares it} for the apps that are only there through Steam Families."""
    sharing["problem"] = ""
    user = user_folder(root)
    family = family_members(user) if user else {}
    try:
        owners = read_licenses(user) if user else {}
    except FileNotFoundError:
        sharing["problem"] = "missing" if len(family) > 1 else ""  # nothing is shared without a family
        return {}
    except PermissionError:
        raise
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


def user_folder(root):
    found = [os.path.join(folder, "config", "localconfig.vdf") for folder in files_in(os.path.join(root, "userdata"))]
    found = [path for path in found if os.path.exists(path)]
    return os.path.dirname(max(found, key=os.path.getmtime)) if found else None


def library_folders(root):
    folders = [root]
    listing = os.path.join(root, "steamapps", "libraryfolders.vdf")
    if os.path.exists(listing):
        with open(listing, encoding="utf-8") as f:
            for entry in parse_text_vdf(f.read()).get("libraryfolders", {}).values():
                if isinstance(entry, dict) and entry.get("path"):
                    folders.append(entry["path"])
    return list({os.path.normcase(os.path.normpath(p)): p for p in folders}.values())


def installing():
    """Numbers of the games Steam hasn't finished installing, also paused ones."""
    found = set()
    for folder in library_folders(home()):
        for path in glob.glob(os.path.join(folder, "steamapps", "appmanifest_*.acf")):
            with open(path, encoding="utf-8", errors="replace") as f:
                state = parse_text_vdf(f.read()).get("appstate", {})
            if not int(state.get("stateflags", 0)) & 4:
                found.add(str(state.get("appid")))
    return found


def read_installed(root):
    out = {}
    for folder in library_folders(root):
        for path in files_in(os.path.join(folder, "steamapps"), "appmanifest_*.acf"):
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


def find_cover(root, app_id, common):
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


def download_size(details, owned):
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


def features_of(common):
    numbers = [re.fullmatch(r"category_(\d+)", key) for key in common.get("category") or {}]
    return [name for n in numbers if n for name in FEATURES.get(int(n[1]), [])]


def tags_of(common):
    """The most used tag first, as Steam lists them."""
    listed = sorted((common.get("store_tags") or {}).items(), key=lambda t: int(t[0]) if t[0].isdigit() else 0)
    return [steam_tags.NAMES[number] for _, number in listed if number in steam_tags.NAMES]


def read(known=frozenset()):
    """known: ids listed before or used in a category. They're returned even if Steam dropped them."""
    root = home()
    if not root or not os.path.isdir(root):
        raise StoreMissing("Steam isn't installed on this PC.")
    root = os.path.normpath(root)
    apps, packages, installed = read_apps(root), read_packages(root), read_installed(root)
    owned = set().union(*packages.values())
    shared, bought = find_shared(root, packages), bought_dates(root, packages)

    played = {}
    user = user_folder(root)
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
        cover, cover_url = find_cover(root, app_id, common)
        released = common.get("original_release_date") or common.get("steam_release_date")
        games.append(make_game(
            "steam", str(app_id), str(common.get("name") or (here or {}).get("name") or ""),
            gone=not here and app_id not in owned, sharedBy=shared.get(app_id),
            _keep=kind in ("", "game"),
            genres=[GENRES[int(g)] for g in common.get("genres", {}).values() if int(g) in GENRES],
            features=features_of(common), tags=tags_of(common),
            developer=", ".join(makers["developer"]), publisher=", ".join(makers["publisher"]),
            year=year_of(int(released or 0)), minutes=int(stats.get("playtime", 0)),
            lastPlayed=last if last > 86400 else None,  # Steam writes 86400 for "unknown"
            added=bought.get(app_id),
            # Level 0 means too few reviews for a rating; 1 to 9 run from Overwhelmingly Negative to Positive.
            reviews=score(common.get("review_percentage")) if score(common.get("review_score")) else None,
            reviewLevel=score(common.get("review_score")), critics=score(common.get("metacritic_score")),
            # Steam only records its last update; the folder is made when the install starts.
            installed=bool(here), installedAt=here and folder_made(here["path"]),
            updatedAt=here and here["updated"], path=here and here["path"], size=here and here["size"],
            installSize=download_size(apps.get(app_id, {}), owned),
            dlc=dlc_list(add_ons.get(app_id, {}), [int(i) for i in re.findall(
                r"\d+", str(apps.get(app_id, {}).get("extended", {}).get("listofdlc") or ""))]),
            _cover=cover, _coverUrl=cover_url))
    series = series_of(apps, {int(g["id"][6:]): g["title"] for g in games})
    for g in games:
        g["series"] = series.get(int(g["id"][6:]), [])
    return games


piece_sizes = {}  # {Steam depot manifest file: {piece's hash: its download size}}


def read_pieces(path):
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


def bytes_arrived(library, number, state):
    """Bytes downloaded so far. Steam's own count is only saved when a download starts or stops,

    and the folder has its full size from the start. But Steam notes each finished piece as it goes,
    in state_<game>_<depot>.patch: a 24-byte start, then 24 bytes a piece beginning with its hash.
    """
    total = 0
    try:
        for path in glob.glob(os.path.join(library, "steamapps", "downloading", f"state_{number}_*.patch")):
            depot = os.path.basename(path)[:-6].rpartition("_")[2]
            chosen = state.get("stageddepots", {}).get(depot, {}).get("manifest", "*")
            manifests = glob.glob(os.path.join(home(), "depotcache", f"{depot}_{chosen}.manifest"))
            if manifests:
                sizes = read_pieces(max(manifests, key=os.path.getmtime))
                with open(path, "rb") as f:
                    data = f.read()
                if data[:4] == b"MO42":
                    total += sum(sizes.get(h, 0) for h in {data[i:i + 20] for i in range(24, len(data) - 23, 24)})
    except (OSError, ValueError, LookupError, TypeError, AttributeError, struct.error):
        pass  # Steam may change these files one day; its own count still works
    return max(total, int(state.get("bytesdownloaded") or 0))


def home():
    return chosen_folders.get("steam") or system.steam_folder()


def account():
    user = user_folder(home())
    if not user:
        return "", ""
    number = os.path.basename(os.path.dirname(user))
    try:
        with open(os.path.join(home(), "config", "loginusers.vdf"), encoding="utf-8", errors="replace") as f:
            users = parse_text_vdf(f.read()).get("users", {})
        return number, users.get(str(int(number) + 76561197960265728), {}).get("personaname", "")
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return number, ""  # only the name is in there


def saved_collections():
    """Every collection in the Steam library as Steam saves it: {"id", "name", "added": [numbers]}."""
    root = home()
    user = user_folder(root) if root else None
    path = user and os.path.join(user, "cloudstorage", "cloud-storage-namespace-1.json")
    if not path or not os.path.exists(path):
        return []
    return [parsed(entry["value"]) for key, entry in load_json(path)
            if key.startswith("user-collections.") and entry.get("value") and not entry.get("is_deleted")]


def collections(kept_names):
    """The hand-made collections in the Steam library, without the one that holds the hidden games."""
    return {c["name"]: [f"steam:{a}" for a in c["added"]] for c in saved_collections() if c.get("added") and c.get("name") and c.get("id") != HIDDEN}, []


def own_notes():
    return {"hidden": [f"steam:{a}" for c in saved_collections() if c.get("id") == HIDDEN for a in c.get("added") or []], "scores": {}}


def link(game, action):
    number = game["_link"]
    return {"install": f"steam://install/{number}", "uninstall": f"steam://uninstall/{number}",
            "view": f"steam://nav/games/details/{number}", "play": f"steam://rungameid/{number}"}[action]


def uninstalled(game, number):
    name = f"appmanifest_{number}.acf"  # Steam deletes this file last
    return not any(os.path.exists(os.path.join(f, "steamapps", name)) for f in library_folders(home()))


def install_state(game, number):
    for folder in library_folders(home()):
        path = os.path.join(folder, "steamapps", f"appmanifest_{number}.acf")
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                state = parse_text_vdf(f.read()).get("appstate", {})
            if int(state.get("stateflags", 0)) & 4:
                return {"done": True}
            total = int(state.get("bytestodownload") or 0)
            return {"got": min(total, bytes_arrived(folder, number, state)), "total": total} if total else {}
    return None


def save_places():
    """(Steam's folder, the folder of the user signed in last), for the list of save locations."""
    root = home()
    user = root and user_folder(root)  # ...\userdata\<user>\config
    return root, user and os.path.dirname(user)
