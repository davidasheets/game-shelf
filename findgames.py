"""Finds games in a folder that aren't from a store, so the user can add them as custom games. It only reads names, never starts or changes anything.

Folders of games that Game-Shelf already knows are left out, and so are the launchers themselves. A folder that has such a game
somewhere in it, such as D:\\Games\\GOG, isn't a game but a place for games, so it's looked into.
"""
import os
import re
import time

import custom
import loaders
import system

DEEPEST = 5  # folders below the chosen one
LONGEST = 20  # seconds
MOST = 300  # games

LAUNCHERS = {"steam.exe", "galaxyclient.exe", "epicgameslauncher.exe", "battle.net.exe", "battle.net launcher.exe", "launcherpatcher.exe",
             "ubisoftconnect.exe", "upc.exe", "eadesktop.exe", "ealauncher.exe", "origin.exe", "game-shelf.exe", "playnite.desktopapp.exe", "itch.exe"}
# Folders without games of the user's own: Windows' and the stores', and what comes with games or belongs to people who write programs.
NEVER = re.compile(r"\$.*|\..*|system volume information|windows(apps|\.old)?|program files( \(x86\))?|programdata|users|recovery|perflogs|steamapps|"
                   r"_?_?(commonredist|redist|redistributables?|installer|support)|directx|dotnet.*|vcredist.*|node_modules|__pycache__|venv|site-packages|obj|game-shelf-data", re.I)
HELPER = re.compile(r"elevate|helper|setup|install|updat|report|server|editor|config|crash|redist|dxwebsetup|^unins|^vc_|^dotnet|subprocess", re.I)


def plain(path):
    return os.path.normcase(os.path.normpath(path))


def is_link(path):
    return os.path.isjunction(path) or os.path.islink(path)


def readable(name):
    try:
        name.encode("utf-8")
        return True
    except UnicodeEncodeError:  # half a character, which can't be saved
        return False


def look(folder):
    """(the folders in it, the programs in it that could be a game, whether it's a launcher)"""
    folders, found, launcher = [], [], False
    try:
        with os.scandir(folder) as entries:
            for e in entries:
                if not readable(e.name):
                    continue
                if e.is_dir():
                    if not NEVER.fullmatch(e.name):
                        folders.append(e.path)
                elif e.name.lower().endswith(system.PROGRAMS[0]):
                    launcher = launcher or e.name.lower() in LAUNCHERS
                    if not HELPER.search(e.name):
                        found.append(e.path)
    except OSError:  # gone meanwhile, or not for this user
        pass
    names = {os.path.basename(f).lower() for f in folders}
    return sorted(folders, key=str.lower), sorted(found, key=str.lower), launcher or {"portal", "engine"} <= names  # the last is Epic's


def has_program(folders, deep=3):
    """(whether there's a program where some games keep it, as in "Game\\Binaries\\Win64", whether that's a launcher's)"""
    for folder in folders if deep else ():
        if custom.INSIDE.fullmatch(os.path.basename(folder)):
            inner, found, launcher = look(folder)
            if launcher or found:
                return True, launcher
            below = has_program(inner, deep - 1)
            if below[0]:
                return below
    return False, False


def scan(folder, games):
    """{"folder", "games": [{"folder", "title", "programs", "loose"}], "known": how many games were left out, "all": whether everything was seen}

    games are those in Game-Shelf. loose: the program is by itself in a folder with other games, so that folder isn't the game's.
    """
    top = custom.tidy_path(folder, "folder")
    if not top:
        raise custom.CustomError("Choose the folder that your games are in.")
    if not os.path.isdir(top):
        raise custom.CustomError("There's no folder at that path.")
    places, programs = {}, set()  # {the folder of a known game: its title}, and the programs of custom games
    for g in games:
        if g["installed"] and g["path"]:
            for path in {g["path"], os.path.realpath(g["path"])}:
                places[plain(path)] = g["title"]
        if g.get("custom") and g["custom"]["program"]:
            programs.add(plain(g["custom"]["program"]))
    above = set()  # the folders that known games are in
    for path in places:
        while (path := os.path.dirname(path)) not in above and os.path.dirname(path) != path:
            above.add(path)
    here = plain(top)
    while here not in above:
        if here in places and not any(p.startswith(here + os.sep) for p in programs):
            raise custom.CustomError(f"That's the folder of {places[here]}, which is already in Game-Shelf. Choose the folder that your games are in.")
        if os.path.dirname(here) == here:
            break
        here = os.path.dirname(here)

    end, found, known, seen, whole = time.monotonic() + LONGEST, [], set(), set(), True

    def add(where, program=None):
        try:
            about = custom.inspect(program or where)
        except (custom.CustomError, OSError):  # gone meanwhile, or a path too long to use
            return
        if about["program"]:
            found.append({"folder": where, "title": about["title"], "programs": about["choices"], "loose": bool(program)})

    def visit(where, deep):
        nonlocal whole
        if time.monotonic() > end or len(found) >= MOST:
            whole = False
            return
        path = plain(where)
        real = plain(os.path.realpath(where)) if is_link(where) else path
        if real in seen:  # a link to a place that was looked at already
            return
        seen.add(real)
        place = path == plain(top) or path in above or real in above
        if not place and (path in places or real in places):
            known.add(real)
            return
        folders, own, launcher = look(where)
        if launcher and path != plain(top):
            return
        if place:
            for program in own:
                if plain(program) not in programs and os.path.basename(program).lower() not in LAUNCHERS:
                    add(where, program)
        else:
            inside, launcher = (True, False) if own else has_program(folders)
            if launcher:
                return
            if inside:
                if any(p.startswith(path + os.sep) for p in programs):
                    known.add(real)
                else:
                    add(where)
                return
        if deep < DEEPEST:
            for f in folders:
                if not loaders.leads_back(f, top):
                    visit(f, deep + 1)

    visit(top, 0)
    return {"folder": top, "games": sorted(found, key=lambda g: (g["title"].casefold(), g["folder"].lower())), "known": len(known), "all": whole}
