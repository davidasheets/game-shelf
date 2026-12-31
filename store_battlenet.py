"""Battle.net: its library, installs and commands. See stores.py for what each store's file offers.

Battle.net keeps no list of the games on the account. But its log says which licenses and game accounts there are, and its
catalog says which game each license is for. The log also holds names and account numbers: those are never read out or kept.
"""
import glob
import os
import re
import threading
import time
from datetime import datetime, timezone

import system
from datafiles import parsed
from store_common import StoreError, StoreMissing, chosen_folders, folder_made, load_json, make_game, proto_fields

LABEL = "Battle.net"
LAUNCHER = "Battle.net"
MARK = "Battle.net.exe"
STARTER = "Battle.net Launcher.exe"  # what the Start menu opens. It updates Battle.net first if needed
PAGE = {"name": "Battle.net", "slowStart": True,
        "gives": ["installedAt", "updatedAt", "lastPlayed", "genres", "developer", "publisher"],
        "folderHelp": "Paste the path of the folder Battle.net is in, such as D:\\Battle.net.",
        "opening": {"install": "Opening Battle.net's install window for {title}. Finish there, then come back.",
                    "uninstall": "Starting Battle.net's uninstaller for {title}."}}
SIGN_IN_WAIT, ANSWER_WAIT, TRIES = 60, 5, 5  # seconds, seconds, and how often a command is given before giving up

COUNTS_AS_BOUGHT = {"S1"}  # free now, but having it on the account means more than having tried it
NOT_FOR_PLAYERS = re.compile(r"_(ptr|alpha|dev|rc|vendor|event|submission|artbook)")  # test versions and extras, by the names of their installs
NOT_THE_GAME = re.compile("ptr|alpha|beta|dev|event|trial|demo|starter|artbook")  # the same, by the kind of product a license is for
GENRES = {
    "ACTION_ADVENTURE": ["Action", "Adventure"], "ACTION_RPG": ["Action", "RPG"], "ACTION_SHOOTER": ["Action", "Shooter"],
    "ACTION_STRATEGY": ["Action", "Strategy"], "EXTREME_ACTION_SPORTS": ["Action", "Sports"], "FIRST_PERSON_FANTASY_RPG": ["RPG"],
    "MMRPG": ["Massively Multiplayer", "RPG"], "MOBA": ["MOBA"], "PLATFORMER": ["Platformer"], "REAL_TIME_STRATEGY": ["RTS", "Strategy"],
    "STRATEGY_CARD_GAME": ["Card Game", "Strategy"], "TEAM_BASED_ACTION": ["Action", "Shooter"],
}
BLIZZARD = {"ANBS", "D1", "D3", "Fen", "GRY", "Hero", "OSI", "Pro", "RTRO", "S1", "S2", "W1", "W1R", "W2", "W2R", "W3", "WTCG", "WoW", "WoWC", "WoWF"}
UNREADABLE = (OSError, ValueError, TypeError, AttributeError, LookupError, OverflowError)

judged = set()  # the games whose ownership was clear at the last read. Battle.net may delete a log or part of its catalog


def home():
    return chosen_folders.get("battlenet") or system.battlenet_folder()


def account():
    return "", "Account found" if on_account() else ""


def still_owned(number):
    return number not in judged


# ---------------------------------------------------------------- the catalog

def read_catalog(refused):
    """{product: {"title", "genres", "cover", "free", "program", "parts", "uids"}} and the rules that say which license is for which product.

    The catalog is in parts, among the other files Battle.net has downloaded, all named by their fingerprint.
    refused gets the errors for those we weren't allowed to read. Whether that matters depends on what else is found.
    """
    parts, files = {}, {}  # {part: (time, contents)} and {fingerprint: path}
    for folder, _, names in os.walk(os.path.join(system.battlenet_places()["cache"], "Cache"), onerror=lambda e: isinstance(e, PermissionError) and refused.append(e)):
        for name in names:
            path = files[name] = os.path.join(folder, name)
            try:
                with open(path, "rb") as f:
                    if f.read(1) != b"{":
                        continue
                    f.seek(0)
                    part = parsed(f.read())
                key, when = part.get("fragment_id"), os.path.getmtime(path)
            except UNREADABLE as e:
                if isinstance(e, PermissionError):
                    refused.append(e)
                continue
            if key and when >= parts.get(key, (0,))[0]:  # an older copy can stay behind
                parts[key] = when, part
    products, rules = {}, []
    for _, part in parts.values():
        try:
            found = products_in(part, files)
            granting = [c.get(kind) or [] for c in (part.get("program_configuration") or {}).values() for kind in ("run_first_rule", "run_each_rule")]
        except UNREADABLE:
            continue
        rules += granting
        for number, product in found.items():
            if number not in products or product["program"]:  # a few are listed again for China, without a program
                products[number] = product
    return products, rules


def products_in(part, files):
    def for_here(kind):
        """What's said for every language, with the English on top."""
        return {**((part.get(kind) or {}).get("default") or {}), **((part.get(kind) or {}).get("enUS") or {})}

    texts, pictures, found = for_here("strings"), for_here("files"), {}
    for product in part.get("products") or []:
        base = product.get("base") or {}
        cover = pictures.get(base.get("key_art"))
        if not texts.get(base.get("name")) or not cover:  # those without a picture are tests and code names
            continue
        genre = str(base.get("genre") or "").rpartition("#GENRE_")[2]
        found[product["id"]] = {
            "title": texts[base["name"]], "genres": GENRES.get(genre, [genre.replace("_", " ").capitalize()]),
            "cover": files.get(cover.get("hash")), "program": base.get("program_id") or "",
            "free": bool({"play_for_free", "try_for_free"} & set(base.get("misc_flags") or [])),
            "parts": set(product.get("variants") or {}), "kind": base.get("default_product_type") or "", "uids": []}
    # Some games share a part, such as World of Warcraft and its Classic version. An install belongs to the game whose kind begins its name.
    for uid in part.get("installs") or {}:
        if found and not NOT_FOR_PLAYERS.search(uid):
            fitting = [n for n, p in found.items() if p["kind"] and uid.startswith(p["kind"])]
            others = [n for n, p in found.items() if p["kind"] == "retail"] or list(found)
            found[(fitting or others)[0]]["uids"].append(uid)
    return found


# ---------------------------------------------------------------- what's on the account

def log_files():
    return sorted(glob.glob(os.path.join(system.battlenet_places()["cache"], "Logs", "battle.net-*.log")), key=os.path.getmtime)


def read_log(path, start=0):
    with open(path, "rb") as f:
        f.seek(start)
        return f.read().decode("utf-8", "replace")


def on_account():
    """(numbers of the licenses, programs with a game account) from the newest log with a sign-in, or None.

    Every command given to Battle.net makes a small log of its own, so the newest log usually has none.
    """
    for path in reversed(log_files()):
        try:
            text = read_log(path)
        except PermissionError:  # an older one may be about another account
            raise
        except OSError:
            continue
        last = text.rfind("accountLevelInfo=")
        if last < 0:
            continue
        text = text[max(0, text.rfind("Login triggered", 0, last)):]  # someone else may have signed in before
        licenses = {int(i) for part in re.findall(r"\|licenses:(.*?)\|:licenses", text) for i in re.findall(r"\|id=(\d+)", part)}
        programs = {family for family, rest in re.findall(r"GameAccount added to family: family=(\w+) account=GameAccount\(\w+:retail\b(.*)", text)
                    if not re.search("unbound|hidden", rest)}
        return licenses, programs
    return None


def fits(match, licenses, programs):
    """Whether the account meets a condition of the catalog. None if it asks for something the log doesn't say."""
    if isinstance(match, bool):
        return match
    answers = []
    for kind, value in match.items():
        if kind == "license_id":
            answers.append(not licenses.isdisjoint(value if isinstance(value, list) else [value]))
        elif kind == "game_account":
            answers.append(value.get("program_id") in programs)
        elif kind == "igr":  # an internet café
            answers.append(not value)
        elif kind in ("any_of", "none_of"):
            each = [fits(m, licenses, programs) for m in value]
            answer = True if True in each else None if None in each else False
            answers.append(answer if kind == "any_of" or answer is None else not answer)
        elif kind == "all_of":
            each = [fits(m, licenses, programs) for m in value]
            answers.append(False if False in each else None if None in each else True)
        elif kind == "not":
            answer = fits(value, licenses, programs)
            answers.append(None if answer is None else not answer)
        else:
            answers.append(None)
    return False if False in answers else None if None in answers else True


def granted(rules, licenses, programs):
    """The products these rules give, apart from free ones and tests."""
    found = set()
    for rule in rules:
        if fits(rule.get("match", True), licenses, programs) is False:
            continue
        actions = rule.get("actions") or []
        if {(a.get("add_tag") or {}).get("name") for a in actions} & {"play_for_free", "trial"}:
            continue
        for action in actions:
            product = (action.get("add_product") or {}).get("product_id") or {}
            if product.get("id") and not NOT_THE_GAME.search(product.get("type") or ""):
                found.add(product["id"])
            for kind in ("run_first_rule", "run_each_rule"):
                found |= granted(action.get(kind) or [], licenses, programs)
    return found


def bought(products, rules, licenses, programs):
    """The products that are on the account because they were bought or given."""
    by_license = set()
    for group in rules:
        try:  # what the account would have without any license is there for everyone
            by_license |= granted(group, licenses, programs) - granted(group, set(), programs)
        except UNREADABLE:
            pass
    return {number for number, p in products.items()
            if by_license & {number, *p["parts"]}
            # Older games have no license in the log. A game account does for one that isn't free, if it's for this game alone.
            or number in programs and p["program"] == number and (not p["free"] or number in COUNTS_AS_BOUGHT)}


# ---------------------------------------------------------------- what's on this PC

def read_installs():
    """{uid: {"path", "done", "size"}} from the list Battle.net's helper keeps, also of games still arriving."""
    try:
        with open(os.path.join(system.battlenet_places()["agent"], "product.db"), "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return {}

    def inside(part):
        return dict(proto_fields(data, *part)) if isinstance(part, tuple) else {}

    def text(part):
        return data[slice(*part)].decode("utf-8", "replace") if isinstance(part, tuple) else ""

    out = {}
    for field, part in proto_fields(data, 0, len(data)):
        if field == 1 and isinstance(part, tuple):
            entry = inside(part)
            state = inside(entry.get(4))
            uid, path = text(entry.get(1)), text(inside(entry.get(3)).get(1))
            if uid and path and text(entry.get(2)) not in ("agent", "bna"):  # Battle.net itself
                size = inside(state.get(4)).get(4)
                out[uid] = {"path": os.path.normpath(path), "done": inside(state.get(1)).get(1) == 1, "size": size if isinstance(size, int) and size else None}
    return out


def installed_as(uids, installs):
    """The name of the install that's ready to play, the plainest one if there are more."""
    return next((u for u in sorted(uids, key=lambda u: (len(u), u)) if installs.get(u, {}).get("done") and os.path.isdir(installs[u]["path"])), None)


def updated_at(path):
    """Battle.net writes this file in the game's folder at the end of an install or update, and not when the game is played."""
    try:
        return int(os.path.getmtime(os.path.join(path, ".build.info")))
    except OSError:
        return None


def last_played():
    """{uid: when}. The rest of this file isn't looked at."""
    try:
        listed = load_json(system.battlenet_places()["settings"]).get("Games") or {}
        return {uid: int(g["LastPlayed"]) for uid, g in listed.items() if isinstance(g, dict) and str(g.get("LastPlayed") or "").isdigit()}
    except PermissionError:
        raise
    except UNREADABLE:
        return {}


def read(known=frozenset()):
    root = home()
    if not root or not os.path.exists(os.path.join(root, MARK)):
        raise StoreMissing("Battle.net isn't installed on this PC.")
    try:
        installs = read_installs()
    except PermissionError:
        raise
    except UNREADABLE as e:
        raise StoreError("Battle.net changed its list of installed games, so this viewer needs an update.") from e
    refused = []
    (products, rules), mine, played = read_catalog(refused), on_account(), last_played()
    in_catalog = {*products, *(uid for p in products.values() for uid in p["uids"])}
    if refused and not in_catalog.issuperset({*known, *(uid for uid in installs if installed_as([uid], installs))}):
        raise refused[0]  # what's missing may be in there
    owned = bought(products, rules, *mine) if mine else set()
    judged.clear()
    judged.update(products if mine else ())

    games = []
    for number, p in products.items():
        uid = installed_as(p["uids"], installs)
        if number in owned or uid:
            here = installs[uid] if uid else {}
            company = "Blizzard Entertainment" if number in BLIZZARD else ""
            games.append(make_game(
                "battlenet", number, p["title"], genres=p["genres"], developer=company,
                publisher=company or ("Activision" if p["title"].startswith("Call of Duty") else ""),
                lastPlayed=max((played.get(u, 0) for u in p["uids"]), default=0) or None,
                installed=bool(uid), path=here.get("path"), size=here.get("size"),
                installedAt=folder_made(here["path"]) if uid else None, updatedAt=updated_at(here["path"]) if uid else None,
                _cover=p["cover"], _uids=p["uids"],
                _keep=number in owned or number not in judged))  # a free game is listed only while it's installed
    for uid, here in installs.items():  # not in the catalog, or not yet
        if installed_as([uid], installs) and not NOT_FOR_PLAYERS.search(uid) and not any(uid in p["uids"] for p in products.values()):
            games.append(make_game("battlenet", uid, os.path.basename(here["path"]), installed=True, path=here["path"], size=here["size"],
                                   installedAt=folder_made(here["path"]), updatedAt=updated_at(here["path"]), lastPlayed=played.get(uid), _uids=[uid], _keep=False))
    if not games and not mine and not known:
        raise StoreError("Battle.net hasn't saved your games yet. Open Battle.net, sign in, then refresh.")
    return games


def uninstalled(game, number):
    return not os.path.isdir(game["path"]) or not installed_as(game["_uids"], read_installs())


def moving():
    """{uid: part done, from 0 to 1} of what's being installed or updated now.

    Battle.net's helper logs this about twice a second. When the lines stop, it was paused, cancelled or finished.
    """
    logs = glob.glob(os.path.join(system.battlenet_places()["agent"], "Agent.*", "Logs", "AgentUpdate-*.log"))
    newest = max(logs, key=os.path.getmtime, default=None)
    if not newest or time.time() - os.path.getmtime(newest) > 60:
        return {}
    found = {}
    for when, uid, part in re.findall(r"^\[\w (\d+-\d+-\d+ \d+:\d+:\d+)[^\]]*\] (\S+) Update Progress - ([\d.]+)", read_log(newest), re.M):
        found.pop(uid, None)  # so that the last one logged comes last
        found[uid] = when, part
    return {uid: min(1, float(part)) for uid, (when, part) in found.items()
            if time.time() - datetime.strptime(when, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp() < 60}


def installing():
    return set(moving())


def install_state(game, number):
    if installed_as(game["_uids"], read_installs()):
        return {"done": True}
    parts = [part for uid, part in moving().items() if uid in game["_uids"]]
    return {"part": parts[-1]} if parts else None


# ---------------------------------------------------------------- having Battle.net do something
#
# Battle.net ignores a command it gets while it's starting, without saying so. So this opens it, waits until its log says
# someone is signed in, and gives the command again until the log says it was taken.

commanding = threading.Lock()


def program(name):
    path = os.path.join(home() or "", name)
    if not home() or not os.path.isfile(path):
        raise StoreError("Battle.net couldn't be found on this PC. Install it, or open it once if it moved, then try again.")
    return path


def start(path, args):
    try:
        system.start_program(path, args)
    except system.Declined as e:
        raise StoreError(f"Nothing was started, because the {system.NAME} permission prompt was declined.") from e
    except OSError as e:
        raise StoreError(f"{system.NAME} couldn't start Battle.net ({e.strerror or e}).") from e


def show():
    """Bring its window to the front, which Windows doesn't let it do itself when it's told something by another program."""
    if not system.bring_forward_program(MARK):  # closed to its icon beside the clock: opening it again brings the window back
        start(program(STARTER), "")
        until = time.monotonic() + ANSWER_WAIT
        while not system.bring_forward_program(MARK) and time.monotonic() < until:
            time.sleep(0.25)


def open_launcher():
    if system.is_running(MARK):
        show()
    else:
        start(program(STARTER), "")


def log_ends():
    return {path: os.path.getsize(path) for path in log_files()}


def logged(pattern, before, seconds):
    """Wait for a line like this in what's added to the logs from now on. before: where they ended, from log_ends."""
    until = time.monotonic() + seconds
    while True:
        for path in log_files():
            if os.path.getsize(path) > before.get(path, 0) and re.search(pattern, read_log(path, before.get(path, 0))):
                return True
        if time.monotonic() >= until:
            return False
        time.sleep(0.25)


class NotTaken(StoreError):
    """Battle.net is there, but didn't do what it was told."""


def command(args, taken, trouble, tries=TRIES):
    """Give Battle.net a command, opening it first if needed. taken: the line that says it was taken. trouble: what to say if it isn't.
    tries: how often to give it when Battle.net is open already, as each time can bring its window to the front."""
    client, starter = program(MARK), program(STARTER)
    if not commanding.acquire(blocking=False):
        return  # a second click, while Battle.net is still opening for the first
    try:
        before = log_ends()
        if not system.is_running(MARK):
            tries = TRIES
            start(starter, "")
            if not logged("Logged into Battle.net successfully", before, SIGN_IN_WAIT):
                show()
                raise StoreError("Battle.net is waiting for you to sign in. Do that, then try again.")
        for _ in range(tries):
            start(client, args)
            if logged(taken, before, ANSWER_WAIT):
                return
        show()
        raise NotTaken(trouble)
    finally:
        commanding.release()


def safe_name(game):
    """The game's name in commands. It comes from a file, so make sure that's all it is."""
    if not re.fullmatch(r"\w+", game["_link"], re.A):
        raise StoreError("Battle.net's name for this game can't be used in a command.")
    return game["_link"]


def running(uids):
    """Whether one of these is being played now, going by the last thing Battle.net's log says about it."""
    for path in reversed(log_files()):
        found = re.findall(r"Game is (running|no longer running): (?:" + "|".join(map(re.escape, uids)) + r")\s", read_log(path))
        if found:
            return found[-1] == "running"
    return False


def play(game):
    if game["_uids"] and system.is_running(MARK) and running(game["_uids"]):
        return start(program(MARK), f'--exec="launch {safe_name(game)}"')  # it's brought forward, and nothing new is logged
    command(f'--exec="launch {safe_name(game)}"', r"LaunchBinary: uid=(" + "|".join(map(re.escape, game["_uids"])) + r")\s",
            f"Battle.net didn't start {game['title']}. See if it wants an update or a sign-in there, then try again.")


def install_window(game):
    """Open Battle.net's install window. False if it has some of the game on record already, or doesn't open it: its page is the place then."""
    uids = [u for u in game["_uids"] if re.fullmatch(r"\w+", u, re.A)]
    if not uids or read_installs().keys() & set(uids):
        return False
    uid = min(uids, key=lambda u: (len(u), u))  # the plainest one, not a test version
    try:
        command(f"--game={uid} --install", r"Starting InstallFlow\. uid=" + uid + r"\b|Ignoring the install request; an install flow is already open",
                "Battle.net didn't open its install window.", tries=1)
    except NotTaken:
        return False
    return True


def open_game(game, action):
    if action == "uninstall":
        return uninstall(game)
    name = safe_name(game)
    if action == "install" and install_window(game):
        return show()
    command(f'--uri="battlenet://{name}"', r"Handling URI: battlenet://" + name + r"\b",
            f"Battle.net didn't open {game['title']}. See if it wants a sign-in there, then try again.")
    show()


def uninstall(game):
    """Run the command that Windows has for removing this game, from its list of installed programs."""
    program(MARK)  # says so if Battle.net isn't here
    uid = installed_as(game["_uids"], read_installs())
    for line in system.uninstall_commands() if uid else []:
        found = re.match(r'"([^"]+\\Blizzard Uninstaller\.exe)" (.+)', line)
        if found and re.search(r"--uid=" + re.escape(uid) + r"(\s|$)", found[2]) and os.path.isfile(found[1]):
            return start(found[1], found[2])
    raise StoreError(f"{system.NAME} has no uninstaller on record for {game['title']}. Uninstall it in Battle.net instead.")
