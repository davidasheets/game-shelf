"""GOG: its library, installs, links and download sizes. See stores.py for what each store's file offers."""
import glob
import os
import re
import sqlite3
import urllib.parse

import system
from datafiles import parsed
from store_common import (StoreError, StoreMissing, accounts, chosen_folders, dlc_list, folder_made, iso_to_unix, make_game, newest_in_logs, score,
                          year_of)

LABEL = "GOG Galaxy"
LAUNCHER = "GOG Galaxy"
MARK = os.path.join("storage", "galaxy-2.0.db")
CATEGORIES = "GOG Galaxy"
OPEN = "goggalaxy://"
PAGE = {"name": "GOG", "time": True, "sells": True,
        "gives": ["cats", "added", "installedAt", "updatedAt", "lastPlayed", "year", "genres", "features", "tags", "rating", "critics", "developer", "publisher", "installSize", "dlc", "dlcOwned", "dlcUnowned"],
        "folderHelp": "Paste the path of GOG Galaxy's data folder. It's normally C:\\ProgramData\\GOG.com\\Galaxy, even when Galaxy itself is on another drive.",
        "opening": {"view": "Opening {title} in GOG Galaxy.",
                    "install": "Opening GOG Galaxy's install window for {title}. Finish there, then come back.",
                    "uninstall": "Opening {title} in GOG Galaxy. Uninstall is in its settings menu, under Manage installation."}}


def home():
    return chosen_folders.get("gog") or system.gog_folder()


def account():
    return system.gog_account()


def updated_at(folder, number, installed_at):
    """GOG doesn't record updates, but Galaxy writes this file list whenever it changes the game's files."""
    try:
        changed = int(os.path.getmtime(os.path.join(folder, f"goggame-{number}.hashdb")))
    except OSError:
        changed = 0
    return max(changed, installed_at or 0) or None


def open_galaxy():
    path = os.path.join(home(), "storage", "galaxy-2.0.db")
    if not os.path.exists(path):
        raise StoreMissing("GOG Galaxy isn't installed on this PC.")
    with open(path, "rb"):  # PermissionError if we may not. The database would only say that it's unable to open it
        pass
    return sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True, timeout=10)


def read(known=frozenset()):
    db = open_galaxy()
    try:
        # GOG's own releases only: Galaxy's copies of other stores are ignored on purpose.
        # Galaxy can keep the library of an account used before, so only the one signed in now counts.
        user = system.gog_account()[0] or accounts.get("gog", "")  # the one seen last, if Windows doesn't say now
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
            pieces.setdefault(key, {})[kind] = parsed(value)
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
            path = os.path.join(home(), "webcache", str(user), "gog", number, name)
            cover = path if os.path.exists(path) else None
        games.append(make_game(
            "gog", number,
            (info.get("title") or {}).get("title") or (info.get("originalTitle") or {}).get("title") or f"GOG game {number}",
            genres=meta.get("genres") or [], developer=", ".join(meta.get("developers") or []),
            publisher=", ".join(meta.get("publishers") or []), year=year_of(meta.get("releaseDate")),
            minutes=minutes.get(key, 0), lastPlayed=iso_to_unix(last.get(key)), added=iso_to_unix(bought.get(key)),
            installed=bool(folder), installedAt=installed_at,
            updatedAt=folder and updated_at(folder, number, installed_at), critics=score(meta.get("criticsScore")),
            dlc=dlc_list({k: title_of(k) or f"GOG DLC {k[4:]}" for k in add_ons if k in have}, add_ons),
            path=folder, summary=(info.get("summary") or {}).get("summary") or "",
            _cover=cover, _coverUrl=(info.get("originalImages") or {}).get("verticalCover")))
    return games


def collections(kept_names):
    """The labels the user added by hand in GOG Galaxy."""
    try:
        db = open_galaxy()
    except StoreError:
        return {}, []
    out = {}
    try:
        for key, tag in db.execute("SELECT releaseKey, tag FROM UserReleaseTags"):
            out.setdefault(tag, []).append(key.replace("_", ":", 1))
    finally:
        db.close()
    return out, []


def own_notes():
    """The games hidden in Galaxy, and the ratings of 1 to 5 stars given there, which are 2 to 10 here."""
    try:
        db = open_galaxy()
    except StoreError:
        return {"hidden": [], "scores": {}}
    try:
        hidden = [key.replace("_", ":", 1) for key, in db.execute("SELECT releaseKey FROM UserReleaseProperties WHERE isHidden = 1")]
        stars = {key.replace("_", ":", 1): (parsed(value) or {}).get("myRating") for key, value in db.execute(
            "SELECT g.releaseKey, g.value FROM GamePieces g JOIN GamePieceTypes t ON t.id = g.gamePieceTypeId WHERE t.type = 'myRating'")}
    finally:
        db.close()
    return {"hidden": hidden, "scores": {i: round(n * 2) for i, n in stars.items() if type(n) in (int, float) and .5 <= n <= 5}}


def link(game, action):
    if action == "install":  # not "installGame": this shows Galaxy's install window, where the folder and language are chosen
        return f"goggalaxy://installationScreen/{game['_link']}"
    return f"goggalaxy://openGameView/gog_{game['_link']}"  # Galaxy uninstalls from this page


def play(game):
    if not system.start_gog(game["_link"], game["path"]):
        raise StoreError("GOG Galaxy couldn't be found, so the game can't be started from here.")


def uninstalled(game, number):
    if not os.path.isdir(game["path"]):
        return True
    db = open_galaxy()
    try:
        return not db.execute("SELECT 1 FROM InstalledBaseProducts WHERE productId = ?", (int(number),)).fetchone()
    finally:
        db.close()


def installing():
    """Numbers of the games Galaxy hasn't finished installing, also paused ones."""
    db = open_galaxy()
    try:
        return {str(n) for n, in db.execute("SELECT productId FROM BaseModificationTargets WHERE productId NOT IN (SELECT productId FROM InstalledBaseProducts)")}
    finally:
        db.close()


def install_state(game, number):
    db = open_galaxy()
    try:
        if db.execute("SELECT 1 FROM InstalledBaseProducts WHERE productId = ?", (int(number),)).fetchone():
            return {"done": True}
        row = db.execute("SELECT installationPath FROM BaseModificationTargets WHERE productId = ?", (int(number),)).fetchone()
        return {"path": row[0]} if row and isinstance(row[0], str) else None
    finally:
        db.close()


def arrived(path, size):
    """Galaxy gives every file its full size at the start, and a name that ends in .download until it's finished."""
    return min(size, system.bytes_written(path)) if path.endswith(".download") else size


def install_size(game, number):
    """The full size of a game that's being installed."""
    return newest_in_logs(glob.glob(os.path.join(home(), "logs", "GalaxyClient.log*")),
                          rb"Initializing download for product " + re.escape(number).encode() + rb" .*?target file count \d+ \(uncompressed size (\d+)\)")


# ---------------------------------------------------------------- how big a game is before it's installed, see sizes.py

def builds_and_owned():
    """({number: address of the details of its current version}, numbers of the games and add-ons owned)"""
    db = open_galaxy()
    try:
        links = {str(n): newest_build(m) for n, m in db.execute("SELECT productId, manifest FROM Builds")}
        owned = {k[4:] for k, in db.execute("SELECT DISTINCT releaseKey FROM LibraryReleases WHERE releaseKey LIKE 'gog\\_%' ESCAPE '\\'")}
    finally:
        db.close()
    return links, owned


def newest_build(manifest):
    """The address of the details of GOG's current Windows version of a game, or None if the manifest doesn't say."""
    try:
        builds = [b for b in parsed(manifest).get("items") or [] if b.get("os") == "windows" and not b.get("branch")]
        if not builds:
            return None
        build = max(builds, key=lambda b: b.get("date_published") or "")
        url = (build.get("urls") or [{}])[0].get("url") or build.get("link") or ""
        parts = urllib.parse.urlsplit(url)
        safe = parts.scheme == "https" and (parts.hostname or "").endswith((".gog.com", ".gcdn.co"))
        return url if safe else None
    except (ValueError, TypeError, AttributeError, LookupError):
        return None


def products_of(part, number):
    return [str(part["productId"])] if part.get("productId") else [str(i) for i in part.get("gameIDs") or [number]]


def add_ons(details, number):
    parts = (details.get("product") or details).get("depots") or []
    return {p for part in parts for p in products_of(part, number)} - {number}


def total(details, number, owned):
    """Add up the parts that a 64-bit English install gets, with the add-ons the user owns."""
    size = 0
    for part in (details.get("product") or details).get("depots") or []:
        products = products_of(part, number)
        languages = {str(x).lower() for x in part.get("languages") or ["*"]}
        if (part.get("size") and (number in products or owned.intersection(products))
                and languages & {"*", "en", "en-us", "english", "neutral"}
                and "64" in (part.get("osBitness") or ["64"])
                and "Windows" in (part.get("systems") or ["Windows"])):
            size += int(part["size"])
    return size
