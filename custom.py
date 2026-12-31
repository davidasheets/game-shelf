"""Games the user adds by hand: a title, the program that starts it, and whatever else they want to note down.

Covers are looked up by title at Steam, GOG, PCGamingWiki and Wikipedia when the user is adding or editing a game. The
chosen picture is saved in the data folder, so it doesn't depend on those sites afterwards. PCGamingWiki also gives the
developer, publisher, year and genres. Its rules (https://www.pcgamingwiki.com/wiki/PCGamingWiki:API) allow 60 requests
a minute from a program that says which one it is; one lookup is two or three.
"""
import json
import os
import re
import secrets
import shutil
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import datafiles
import loaders
import logs
import stores
import system
import web

DATA = os.environ.get("GAME_SHELF_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
FILE = os.path.join(DATA, "custom-games.json")
COVERS = os.path.join(DATA, "covers")
PICTURES = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"GIF8": ".gif", b"RIFF": ".webp"}
MOST_PICTURE = 20_000_000

lock = threading.RLock()
mine = {}  # {number: {"title", "program", "args", "folder", "autoSize", "size", "cover", ...}}
TEXTS = {"title": 200, "args": 1000, "developer": 200, "publisher": 200, "summary": 5000}


class CustomError(Exception):
    pass


def blank():
    return {"title": "", "program": "", "args": "", "folder": "", "autoSize": True, "size": None, "cover": "", "developer": "",
            "publisher": "", "genres": [], "year": None, "critics": None, "minutes": 0, "summary": "", "added": None, "lastPlayed": None}


def load():
    try:
        saved = datafiles.load(FILE)
        good = {n: datafiles.fitted(g, blank()) for n, g in saved.items() if isinstance(g, dict) and isinstance(g.get("title"), str)}
        if len(good) < len(saved):
            shutil.copy2(FILE, FILE + ".damaged")  # the next save leaves the others out, so keep them for repair
        mine.update(good)
    except FileNotFoundError:
        pass
    except (ValueError, LookupError, TypeError, AttributeError):
        mine.clear()
        os.replace(FILE, FILE + ".damaged")  # set aside for repair
    else:
        clear_covers()


def save():
    datafiles.save(FILE, mine)


def listed():
    """The games in the form the rest of the program uses. One whose program is gone counts as not installed."""
    out = {}
    with lock:
        for number, g in mine.items():
            here = bool(g["program"]) and os.path.isfile(g["program"])
            folder = g["folder"] if here and os.path.isdir(g["folder"]) else os.path.dirname(g["program"]) if here else None
            game = stores.make_game(
                "custom", number, g["title"], genres=list(g["genres"]), developer=g["developer"], publisher=g["publisher"],
                year=g["year"], minutes=g["minutes"], lastPlayed=g["lastPlayed"], added=g["added"], installed=here,
                installedAt=stores.folder_made(folder) if here else None, critics=g["critics"], path=folder,
                size=None if g["autoSize"] or not here else g["size"], installSize=None if g["autoSize"] else g["size"],
                summary=g["summary"], _cover=os.path.join(COVERS, g["cover"]) if g["cover"] else None)
            game["custom"] = {k: g[k] for k in ("program", "args", "folder", "autoSize", "size", "cover")}
            out[game["id"]] = game
    return out


# ---------------------------------------------------------------- finding out about a game from its files

def readable(name):
    return re.sub(r"\s+", " ", name if " " in name.strip() else re.sub(r"[-_.]+", " ", name)).strip()


def key(title):
    return "".join(c for c in title.casefold() if c.isalnum())


INSIDE = re.compile(r"bin(aries)?|win(dows)?(_?(x?64|x?86|32))?|x64|x86|release|retail|shipping", re.I)


def top_folder(program):
    """The game's own folder, for programs that sit deeper, as in "Game\\Binaries\\Win64"."""
    folder = os.path.dirname(program)
    while INSIDE.fullmatch(os.path.basename(folder)) and len(os.path.dirname(folder)) > 3:
        folder = os.path.dirname(folder)
    return folder


def programs(folder):
    """Programs in the folder, the one most likely to be the game first."""
    name = key(os.path.basename(folder))

    def rank(c):
        stem = key(os.path.splitext(os.path.basename(c["path"]))[0])
        return (not (len(stem) > 2 and name and (stem in name or name in stem)), c["name"].count(os.sep), -os.path.getsize(c["path"]))

    skip = re.compile(r"elevate|helper|setup|install|updat|report|server|editor|config", re.I)
    found = [c for c in loaders.choices(folder) if c["path"].lower().endswith(system.PROGRAMS[0])] or loaders.choices(folder)
    return [c["path"] for c in sorted(found, key=lambda c: (bool(skip.search(os.path.basename(c["path"]))), *rank(c)))]


def tidy_path(value, what):
    path = os.path.expandvars(str(value or "").strip().strip('"').strip())
    if not path:
        return ""
    if len(path) > 1000 or re.search(r"[\0\r\n]", path) or not system.is_full_path(path):
        raise CustomError(f"Use the full path of the {what}, such as {system.EXAMPLE_FOLDER if what == 'folder' else system.EXAMPLE_PROGRAM}.")
    return os.path.normpath(path)


def tidy_program(value):
    path = tidy_path(value, "program")
    if path and not path.lower().endswith(loaders.KINDS):
        raise CustomError(f"The program has to be an {', '.join(system.PROGRAMS)} or {system.SHORTCUTS[0]} file.")
    return path


def inspect(path):
    """What can be filled in from a program, or from a folder with a program in it."""
    path = tidy_path(path, "program")
    if os.path.isdir(path):
        folder, choices = path, programs(path)
        program = choices[0] if choices else ""
    elif os.path.isfile(path):
        program = tidy_program(path)
        folder = top_folder(program)
        choices = [program]
    else:
        raise CustomError("There's nothing at that path.")
    product, company = system.about_program(program) if program else ("", "")
    if not product or re.search(r"unreal|unity|bootstrap|electron|^game$|launcher", product, re.I):
        product = os.path.basename(folder) or os.path.splitext(os.path.basename(program))[0]
    if re.search(r"epic games|unity tech|github|electron", company, re.I):  # the maker of the engine, not of the game
        company = ""
    return {"program": program, "folder": folder, "choices": choices[:20], "title": readable(product), "developer": company}


# ---------------------------------------------------------------- choosing a file or folder

choosing = threading.Lock()


def browse(what, start):
    """Let the user pick a program, picture or folder. Returns its path, or "" if they cancelled."""
    while start and not os.path.isdir(start) and os.path.dirname(start) != start:
        start = os.path.dirname(start)
    return choose(what, start)


def choose(what, start):
    """Show the system's own window for it, one at a time."""
    if not choosing.acquire(blocking=False):
        raise CustomError("A window for choosing a file is already open. It may be behind this one.")
    try:
        return system.browse(what, start)
    finally:
        choosing.release()


# ---------------------------------------------------------------- covers

def fetch(address, most=5_000_000):
    request = urllib.request.Request(address, headers={"User-Agent": "Game-Shelf/1.0"})
    with web.urlopen(request, timeout=12) as r:
        data = r.read(most + 1)
    if len(data) > most:
        raise ValueError("too big")
    return data


def ask_json(address, **query):
    return datafiles.parsed(fetch(address + "?" + urllib.parse.urlencode(query)))


def from_steam(title):
    apps = [(str(i["id"]), i["name"]) for i in ask_json("https://store.steampowered.com/api/storesearch/", term=title, l="english", cc="US")["items"][:6]]
    if not apps:
        return []
    wanted = {"ids": [{"appid": int(n)} for n, _ in apps], "context": {"language": "english", "country_code": "US"},
              "data_request": {"include_assets": True}}
    items = ask_json("https://api.steampowered.com/IStoreBrowseService/GetItems/v1/", input_json=json.dumps(wanted))["response"]["store_items"]
    pictures = {}
    for i in items:
        assets = i.get("assets") or {}
        name = assets.get("library_capsule_2x") or assets.get("library_capsule")
        if name and assets.get("asset_url_format"):
            pictures[str(i.get("appid"))] = "https://shared.fastly.steamstatic.com/store_item_assets/" + assets["asset_url_format"].replace("${FILENAME}", name)
    return [(name, pictures[n]) for n, name in apps if n in pictures]


def from_gog(title):
    found = ask_json("https://catalog.gog.com/v1/catalog", limit=6, query="like:" + title, countryCode="US", currencyCode="USD", locale="en-US")
    return [(p["title"], p["coverVertical"]) for p in found["products"] if p.get("coverVertical")]


def from_wikipedia(title):
    found = ask_json("https://en.wikipedia.org/w/api.php", action="query", format="json", generator="search", gsrsearch=title + " video game",
                     gsrlimit=6, prop="pageimages", piprop="original", pilicense="any")
    pages = sorted((found.get("query") or {}).get("pages", {}).values(), key=lambda p: p["index"])
    return [(re.sub(r"\s*\((\d{4} )?video game\)$", "", p["title"]), p["original"]["source"]) for p in pages if p.get("original")]


WIKI = "https://www.pcgamingwiki.com/w/api.php"


def infobox(text):
    """The cover's file name and the facts in the box at the top of a PCGamingWiki page."""
    text = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->", "", text, flags=re.S | re.I)

    def rows(name):
        found = re.findall(r"\{\{\s*Infobox game/row/" + name + r"\s*\|([^{}]*)\}\}", text, re.I)
        return [[re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]|<[^>]*>", r"\1", p).strip() for p in row.split("|")] for row in found]

    def names(name):
        return ", ".join(dict.fromkeys(r[0] for r in rows(name) if r[0] and "=" not in r[0]))[:200]

    cover = re.search(r"^\s*\|\s*cover\s*=[ \t]*([^|\n{}\[\]]+)", text, re.I | re.M)
    years = [int(y) for r in rows("date") for y in re.findall(r"\b(?:19|20)\d\d\b", " ".join(r[1:2]))]
    genres = [g.strip() for r in rows("taxonomy/genres") for g in r[0].split(",") if g.strip()]
    facts = {"developer": names("developer"), "publisher": names("publisher").split(", ")[0],  # the others are mostly for other countries or later years
              "year": min(years, default=""), "genres": ", ".join(genres)}
    return cover[1].strip() if cover else "", {k: str(v) for k, v in facts.items() if v}


def from_pcgamingwiki(title):
    """[(page title, cover address, facts)]"""
    def pages_for(**which):
        found = ask_json(WIKI, action="query", format="json", prop="revisions", rvprop="content", rvslots="main", rvsection=0, **which)
        pages = (found.get("query") or {}).get("pages", {}).values()
        return sorted((p for p in pages if p.get("revisions")), key=lambda p: p.get("index", 0))

    # The search can leave out the page with exactly this name, so that's asked for first.
    pages = pages_for(titles=title.replace("|", " "), redirects=1) or pages_for(generator="search", gsrsearch=title, gsrlimit=4, gsrnamespace=0)
    boxes = [(p["title"], *infobox(p["revisions"][0]["slots"]["main"]["*"])) for p in pages]
    files, urls = ["File:" + cover for _, cover, _ in boxes if cover], {}
    if files:
        answer = ask_json(WIKI, action="query", format="json", titles="|".join(files), prop="imageinfo", iiprop="url")["query"]
        proper = {n["to"]: n["from"] for n in answer.get("normalized") or []}
        for page in answer["pages"].values():
            if page.get("imageinfo"):
                urls[proper.get(page["title"], page["title"])] = page["imageinfo"][0]["url"]
    return [(name, urls.get("File:" + cover, ""), facts) for name, cover, facts in boxes]


SOURCES = {"Steam": from_steam, "GOG": from_gog, "Wikipedia": from_wikipedia, "PCGamingWiki": from_pcgamingwiki}  # best covers first


def find_covers(title):
    """{"covers": [{"title", "from", "url", "exact"}], exact titles first, "facts": of the game with exactly this title, "failed"}"""
    title = str(title or "").strip()[:100]
    if not key(title):
        raise CustomError("Fill in the title first, so there's something to look for.")

    def one(source):
        try:
            return [row for row in SOURCES[source](title) if isinstance(row[0], str) and isinstance(row[1], str)]
        except (OSError, ValueError, LookupError, TypeError, AttributeError):
            return None

    with ThreadPoolExecutor(len(SOURCES)) as pool:
        answers = dict(zip(SOURCES, pool.map(one, SOURCES)))
    facts = {}
    want, words, found = key(title), set(re.findall(r"\w{3,}", title.casefold())), []
    for source, rows in answers.items():
        for name, url, *more in rows or []:
            if "soundtrack" in name.casefold() and "soundtrack" not in title.casefold():
                continue
            same = key(name) == want
            if same and more:
                facts = facts or more[0]
            alike = same or want in key(name) or (key(name) in want and len(key(name)) > 5) or \
                len(words & set(re.findall(r"\w{3,}", name.casefold()))) * 2 > len(words)
            if alike and re.fullmatch(r"https://[^\s\"'<>\\]+\.(png|jpe?g|webp|gif)(\?[^\s\"'<>\\]*)?", url, re.I):
                found.append({"title": name, "from": source, "url": url, "exact": same})
    found.sort(key=lambda c: not c["exact"])
    return {"covers": found[:12], "facts": facts, "failed": [s for s, rows in answers.items() if rows is None]}


def keep_cover(choice, number):
    """Copy the chosen picture into the data folder and return its file name."""
    try:
        if choice.startswith("https://"):
            data = fetch(choice, MOST_PICTURE)
        else:
            path = tidy_path(choice, "picture")
            if not os.path.isfile(path) or os.path.getsize(path) > MOST_PICTURE:
                raise CustomError("There's no picture at that path, or it's over 20 MB.")
            with open(path, "rb") as f:
                data = f.read()
    except (OSError, ValueError) as e:
        raise CustomError("That cover couldn't be fetched. Choose another one, or save without a cover.") from e
    kind = next((ext for start, ext in PICTURES.items() if data.startswith(start)), None)
    if not kind or kind == ".webp" and data[8:12] != b"WEBP":
        raise CustomError("That file isn't a picture Game-Shelf can show. Use a PNG, JPG, WebP or GIF.")
    os.makedirs(COVERS, exist_ok=True)
    name = f"{number}-{secrets.token_hex(3)}{kind}"  # a new name each time, so the page doesn't show the old one
    try:
        datafiles.write(os.path.join(COVERS, name), data)
    except OSError as e:
        drop_cover(name)  # what there is of it
        raise datafiles.NotSaved(name, e) from e
    return name


def clear_covers():
    """Remove covers no game uses, which a crash can leave. Not while a damaged list that may need them waits for repair."""
    if os.path.exists(FILE + ".damaged") or not os.path.isdir(COVERS):
        return
    used = {g["cover"] for g in mine.values()}
    for name in os.listdir(COVERS):
        if name not in used:
            drop_cover(name)


def drop_cover(name):
    if name and re.fullmatch(r"[0-9a-f]+-[0-9a-f]+\.\w+", name):
        try:
            os.remove(os.path.join(COVERS, name))
        except OSError:
            pass


# ---------------------------------------------------------------- saving

def number_in(value, low, high, what, whole=True):
    if value in (None, ""):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        n = None
    if n is None or not low <= n <= high:
        raise CustomError(f"{what} should be a number from {low} to {high}.")
    return round(n) if whole else n


def change(body):
    """Add a game, or change one when the id is given. Returns its number."""
    number = str(body.get("id") or "").removeprefix("custom:")
    with lock:
        if number and number not in mine:
            raise CustomError("That game is no longer in Game-Shelf.")
        before = mine.get(number) or blank()
    now = dict(before)
    for name, most in TEXTS.items():
        now[name] = str(body.get(name) or "").strip()[:most]
    if not now["title"]:
        raise CustomError("Give the game a title.")
    now["program"] = tidy_program(body.get("program"))
    if now["program"] and now["program"] != before["program"] and not os.path.isfile(now["program"]):
        raise CustomError("There's no program at that path.")
    now["folder"] = tidy_path(body.get("folder"), "folder") or (top_folder(now["program"]) if now["program"] else "")
    if now["folder"] and now["folder"] != before["folder"] and not os.path.isdir(now["folder"]):
        raise CustomError("There's no folder at that path.")
    if len(now["folder"]) <= 3 and now["folder"]:
        raise CustomError("Choose the game's own folder, not a whole drive.")
    now["genres"] = list({g.strip().casefold(): g.strip()[:60] for g in reversed(str(body.get("genres") or "").split(",")) if g.strip()}.values())[::-1][:20]
    now["year"] = number_in(body.get("year"), 1950, 2100, "The release year")
    now["critics"] = number_in(body.get("critics"), 1, 100, "The critic score")
    now["minutes"] = round((number_in(body.get("hours"), 0, 200000, "Hours played", False) or 0) * 60)
    now["autoSize"] = body.get("autoSize") is not False
    size = number_in(body.get("size"), 0, 100000, "The size in GB", False)
    now["size"] = None if now["autoSize"] or not size else round(size * 1e9)
    added = str(body.get("added") or "")
    try:
        now["added"] = int(time.mktime(time.strptime(added, "%Y-%m-%d"))) if added else None
    except (ValueError, OverflowError) as e:
        raise CustomError("That date can't be used.") from e
    number = number or secrets.token_hex(6)
    choice = body.get("cover")  # None leaves it as it is, "" removes it
    if isinstance(choice, str):
        now["cover"] = keep_cover(choice, number) if choice else ""
    with lock:
        if before["lastPlayed"] is None and number in mine:
            now["lastPlayed"] = mine[number]["lastPlayed"]
        old = mine.get(number)
        mine[number] = now
        try:
            save()
        except BaseException:
            if old:
                mine[number] = old
            else:
                del mine[number]
            if now["cover"] != before["cover"]:
                drop_cover(now["cover"])
            raise
    if before["cover"] != now["cover"]:
        drop_cover(before["cover"])
    return number


def remove(game_id):
    """Returns its cover, to be dropped once this is saved for sure."""
    with lock:
        game = mine.pop(str(game_id).removeprefix("custom:"), None)
        if not game:
            raise CustomError("That game is no longer in Game-Shelf.")
        save()
    return game["cover"]


def play(game):
    number = game["id"].removeprefix("custom:")
    with lock:
        g = dict(mine[number])
    if not os.path.isfile(g["program"]):
        raise CustomError(f"The program is no longer at {g['program']}. Choose it again with Edit.")
    try:
        system.start_program(g["program"], g["args"])
    except system.Declined as e:
        raise CustomError(f"The game wasn't started, because the {system.NAME} permission prompt was declined.") from e
    except OSError as e:
        raise CustomError(f"{system.NAME} couldn't start the game ({e.strerror or e}).") from e
    with lock:
        if number in mine:
            mine[number]["lastPlayed"] = int(time.time())
            try:
                save()
            except datafiles.NotSaved:  # the game was started, and that's what was asked
                logs.problem()
