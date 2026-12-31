"""Where games keep their saves and settings, from PCGamingWiki by way of the Ludusavi manifest.

The whole list is downloaded and searched here, so nothing about your games is sent anywhere.
"""
import glob
import gzip
import io
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

import datafiles
import logs
import stores
import system
import web

SOURCE = "https://raw.githubusercontent.com/mtkennerly/ludusavi-manifest/master/data/manifest.yaml"
FILE = os.path.join(
    os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"), "save-locations.json")
MAX_AGE = 7 * 86400
RETRY = 3600  # seconds after a download that failed
MOST = 100_000_000  # bytes, of the list as it's sent and once it's unpacked. It has about 20 million
WIKI = "https://www.pcgamingwiki.com"

lock = threading.Lock()
updating = threading.Lock()  # one download at a time
table = {"checked": 0, "etag": "", "games": {}}
by_id, by_title = {}, {}
read = False  # whether the saved list was looked for since the start
retry_at = 0  # time.monotonic() from which a failed download may be tried again
ready = False  # set once the saved list is read, or the first download has finished or failed
problem = ""


def title_key(title):
    """The same evening-out of titles as sameKey() in page.html."""
    roman = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}
    text = re.sub(r"[™®©℠'’]|\((19|20)\d\d\)", "", title).replace("&", " and ").lower()
    text = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFKD", text))
    words = [w for w in re.findall(r"[^\W_]+", text) if w not in ("the", "a", "an", "edition")]
    return "".join("gameofyear" if w == "goty" else roman.get(w, w) for w in words)


# ---- reading the list

def scalar(text):
    if text[:1] == '"':
        return json.loads(text)
    if text[:1] == "'":
        return text[1:-1].replace("''", "'")
    return text


KEY = re.compile(r'''("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|.*?):(?: (.*))?$''')


def parse_manifest(text):
    """Keep what matters on this system: {title: {"ids": [...], "also": [...], "files": {pattern: [kinds, stores]}}}.

    This reads only the plain layout the manifest is generated in, not YAML in general.
    """
    games, game, section, path, part, when, name = {}, None, "", None, "", None, ""

    def end_path():
        if path is None:
            return
        fits = [w for w in when if w.get("os", system.LISTED_AS) == system.LISTED_AS]
        if when and not fits:
            return
        where = sorted({w["store"] for w in fits if "store" in w}) if fits and all("store" in w for w in fits) else []
        if not where or set(where) & set(stores.ALL):
            game["files"][path] = [kinds, where]

    kinds = []
    for line in text.splitlines():
        body = line.lstrip(" ")
        depth = len(line) - len(body)
        if not body or body[0] == "#" or line == "---":
            continue
        if depth <= 4 and path is not None:
            end_path()
            path = None
        item = body.startswith("- ")
        if item:
            body = body[2:]
        if section == "files" and depth >= 8:
            if part == "tags" and item:
                kinds.append(body)
            elif part == "when":
                if item:
                    when.append({})
                field, _, value = body.partition(": ")
                when[-1][field] = value
            continue
        if section == "id" and depth == 6 and item:
            if part in ("steamExtra", "gogExtra"):
                game["also"].append(f"{part[:-5]}:{body}")
            continue
        found = None if item else KEY.match(body)
        if not found:
            continue
        key, value = scalar(found[1]), found[2]
        if depth == 0:
            game, section = {"ids": [], "also": [], "files": {}}, ""
            games[key] = game
        elif depth == 2:
            section = key
            if key == "alias":
                game["alias"] = scalar(value)
        elif depth == 4 and section == "files":
            path, kinds, when, part = key, [], [], ""
        elif depth == 6 and section == "files":
            part = key
        elif depth == 4 and section in ("steam", "gog") and key == "id":
            game["ids"].append(f"{section}:{value}")
        elif depth == 4 and section == "id":
            part = key
    if path is not None:
        end_path()
    return games


STORE_ID = re.compile(r"[a-z]+:[0-9]{1,20}")  # such as steam:220. The list is written by many people, so anything else in it is left out


def use(data):
    global table, by_id, by_title
    if not datafiles.is_number(data["checked"]) or not isinstance(data["etag"], str):
        raise ValueError("This isn't the list of save locations.")
    if not all(datafiles.are_texts(game["ids"]) and datafiles.are_texts(game["also"]) for game in data["games"].values()):
        raise ValueError("The list of save locations has games without proper ids.")
    ids, titles = {}, {}
    for title, game in data["games"].items():
        for kind in ("ids", "also"):
            game[kind] = [i for i in game[kind] if STORE_ID.fullmatch(i)]
        for i in game["ids"]:
            ids[i] = title
        titles.setdefault(title_key(title), title)
    for title, game in data["games"].items():
        for i in game["also"]:
            ids.setdefault(i, title)  # extra ids can be DLC or bundles, so a game's own id wins
    with lock:
        table, by_id, by_title = data, ids, titles


def download(again=False):
    """Fetch and read the list. Unless again is set, an unchanged one isn't sent a second time."""
    request = urllib.request.Request(SOURCE, headers={"User-Agent": "game-shelf", "Accept-Encoding": "gzip"})
    if table["games"] and table["etag"] and not again:
        request.add_header("If-None-Match", table["etag"])
    try:
        with web.urlopen(request, timeout=30) as reply:
            raw, etag = reply.read(MOST + 1), reply.headers.get("ETag", "")
            if reply.headers.get("Content-Encoding") == "gzip":
                with gzip.GzipFile(fileobj=io.BytesIO(raw)) as unpacked:
                    raw = unpacked.read(MOST + 1)
    except urllib.error.HTTPError as e:
        if e.code != 304:
            raise
        return {**table, "checked": time.time()}
    if len(raw) > MOST:
        raise ValueError("the list is far bigger than it should be")
    games = parse_manifest(raw.decode("utf-8"))
    if len(games) < 1000:
        raise ValueError("the list came back in a form this viewer can't read")
    return {"checked": time.time(), "etag": etag, "games": games}


def update(again=False):
    """Replace the list with a new download. If anything fails, the one in use stays."""
    new = download(again)
    use(new)
    datafiles.save(FILE, new, separators=(",", ":"))


def about(games):
    """For the window that offers this look-up."""
    here = [g for g in games if not g["gone"]]
    return {"at": int(table["checked"]), "games": len(here), "covered": sum(bool(page_for(g)) for g in here)}


def update_now():
    """For the button: download and read everything again, and say how many games changed."""
    global problem, ready
    with updating:
        before = table["games"]
        try:
            update(again=True)
        except Exception as e:
            logs.note(f"Save locations: {e}")
            raise stores.StoreError("The save information couldn't be downloaded, so nothing was changed. "
                                    "Check your internet connection and try again.")
        problem, ready = "", True
        after = table["games"]
        return {"games": sum(bool(g["files"]) for g in after.values()), "changed": sum(before.get(t) != after.get(t) for t in before.keys() | after.keys())}


def allowed():
    """Whether the list may be fetched without being asked for. app.py puts its own here."""
    return True


def load():
    """Called at every refresh. If it's still busy since the last one, there's nothing to add."""
    if updating.acquire(blocking=False):
        try:
            load_saved()
        finally:
            updating.release()


def load_saved():
    """Use the saved list at once, then fetch a newer one if it's more than a week old."""
    global problem, read, ready, retry_at
    if not read:
        read = True
        try:
            use(datafiles.load(FILE))
            ready = True
        except (OSError, ValueError, LookupError, TypeError, AttributeError):
            pass
    if not allowed():
        problem = "" if table["games"] else "The list of save locations isn't on this PC yet. Get it with Refresh PCGamingWiki save information, under Get online information in the settings menu."
        ready = True
        return
    if time.time() - table["checked"] < MAX_AGE or time.monotonic() < retry_at:
        return
    try:
        update()
        problem = ""
    except Exception as e:  # offline, or the list changed its layout
        logs.note(f"Save locations: {e}")
        retry_at = time.monotonic() + RETRY
        problem = "" if table["games"] else "The list of save locations couldn't be downloaded."
    ready = True


# ---- finding a game's folders

def places(game):
    root, user = stores.save_places(game["store"])
    return {"<base>": game["path"], "<root>": root, "<home>": os.path.expanduser("~"), "<storeUserId>": "*",
            "<steamUser>": user, **system.save_places()}


def page_for(game, by_store_id=True, by_name=True):
    """The game's name in the list, which is also the name of its PCGamingWiki page."""
    with lock:
        title = by_store_id and by_id.get(f"{game['store']}:{game['_link']}")
        title = title or by_name and by_title.get(title_key(game["title"]))
        for _ in range(3):  # a renamed page points to its new name
            title = table["games"].get(title, {}).get("alias") or title
        return title if title in table["games"] else None


def entry_for(game):
    return table["games"].get(page_for(game))


def wiki(copies):
    """The PCGamingWiki link for one game, given every copy of it. A store id is a surer match than a name."""
    found = next(filter(None, [page_for(c, by_name=False) for c in copies]
                        + [page_for(c, by_store_id=False) for c in copies]), None)
    if found:
        return {"found": True, "url": f"{WIKI}/wiki/{urllib.parse.quote(found.replace(' ', '_'), safe='/:')}"}
    name = re.sub("[™®©℠]", "", copies[0]["title"])
    return {"found": False, "url": f"{WIKI}/w/index.php?" + urllib.parse.urlencode({"search": name})}


def expand(pattern, known):
    """A glob for this PC, or None if the pattern can't apply here."""
    pattern = re.sub(r"^<home>/Saved Games(?=/|$)", "<savedGames>", pattern)
    pattern = re.sub(r"^<root>/userdata/<storeUserId>(?=/|$)", "<steamUser>", pattern)
    pattern = re.sub(r"^<root>/savegames(?=/|$)", "<ubisoft>/savegames", pattern)  # Ubisoft's launcher, not Steam
    pattern = re.sub(r"\b7656119\d{10}\b", "*", pattern)  # someone else's Steam id, left in by mistake
    if not pattern.startswith("<"):
        return None  # everything real starts from a known place; this also keeps out network paths
    out = ""
    for piece in re.split(r"(<\w+>)", pattern):
        if piece.startswith("<"):
            value = known.get(piece)
            if not value:
                return None
            out += value if value == "*" else glob.escape(value)
        else:
            out += piece.replace("[", "[[]")
    out = os.path.normpath(out)
    return None if out.startswith("\\\\") else out


def matches(pattern):
    """What fits a pattern, like glob with "**" for any depth, but without following folder links: one may lead back to where it is."""
    before, deep, after = pattern.partition(os.sep + "**")
    if not deep or after and not after.startswith(os.sep):
        yield from glob.iglob(pattern)
        return
    for top in glob.iglob(before + os.sep if before.endswith(":") else before):
        for where, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.isjunction(os.path.join(where, d))]
            if after:
                yield from matches(glob.escape(where) + after)
            else:
                yield where
                yield from (os.path.join(where, f) for f in files)


def folder_of(pattern):
    """The existing folder a pattern leads to. Several matches, such as one per profile, give their parent."""
    dirs = set()
    for n, match in enumerate(matches(pattern)):
        dirs.add(os.path.normpath(match if os.path.isdir(match) else os.path.dirname(match)))
        if n > 500:
            break
    if not dirs:
        return None
    return dirs.pop() if len(dirs) == 1 else os.path.commonpath(dirs)


def empty_folder_of(pattern, known):
    """For "Some Game/*.sav" with no saves yet: Some Game, if it's there and belongs to the game."""
    fixed = re.split(r"[*?]", pattern.replace("[[]", "["))[0]
    if fixed == pattern.replace("[[]", "["):
        return None
    folder = os.path.dirname(fixed)
    shared = {os.path.normcase(os.path.normpath(p)) for name, p in known.items() if p and p != "*" and name != "<base>"}
    shared |= {os.path.join(p, "savegames") for p in shared}
    return folder if os.path.isdir(folder) and os.path.normcase(folder) not in shared else None


def find(game):
    """{"folders": [{"kind", "path"}], "usual": [paths], "known": bool}, saves first."""
    entry = entry_for(game)
    if not entry or not game["path"]:
        return {"folders": [], "usual": [], "known": False}
    known, folders, usual, empty = places(game), {}, [], []
    for pattern, (kinds, where) in entry["files"].items():
        if where and game["store"] not in where:
            continue
        full = expand(pattern, known)
        if not full:
            continue
        path = folder_of(full)
        if path:
            folders.setdefault(os.path.normcase(path), [path, set()])[1].update(kinds or ["save"])
        elif "save" in kinds:
            plain = full.replace("[[]", "[")
            fixed = re.split(r"[*?]", plain)[0]
            usual.append(plain if fixed == plain else os.path.dirname(fixed))
            empty.append(empty_folder_of(full, known))
    if not any("save" in kinds for _, kinds in folders.values()):
        for path in filter(None, empty[:]):
            folders.setdefault(os.path.normcase(path), [path, set()])[1].add("save")
    listed = [{"kind": "save" if "save" in kinds else "config", "path": path} for path, kinds in folders.values()]
    return {"folders": sorted(listed, key=lambda f: f["kind"] != "save"), "usual": usual, "known": True}
