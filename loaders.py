"""Programs you choose to start in place of a game, such as a script extender or a mod manager."""
import os
import re

import system

KINDS = system.PROGRAMS + system.SHORTCUTS
LIKELY = re.compile(r"loader|(sk|f4|nv|fo|ob|sf|mw)se(64|vr)?[_.]|script.?extender|modorganizer|vortex|modengine|launchmod", re.I)
JUNK = re.compile(r"^unins|redist|dxsetup|dxwebsetup|crash|dotnet|^vc_|oalinst|installscript|cefprocess|subprocess", re.I)


class LoaderError(Exception):
    pass


def leads_back(link, top):
    """Whether it's a folder link to a place in this folder, or to one this folder is in. Its programs would be listed twice."""
    if not os.path.isjunction(link) and not os.path.islink(link):
        return False
    there, here = (os.path.normcase(os.path.realpath(p)) + os.sep for p in (link, top))
    return there.startswith(here) or here.startswith(there)


def choices(folder):
    """Programs in the game's folder that could be a loader, the likeliest first."""
    found, top = [], os.path.normpath(folder)
    for where, dirs, files in os.walk(top):
        if os.path.relpath(where, top).count(os.sep) >= 2:
            dirs.clear()
        dirs[:] = [d for d in dirs if not leads_back(os.path.join(where, d), top)]
        found += [os.path.join(where, f) for f in files if f.lower().endswith(system.PROGRAMS) and not JUNK.search(f)]
    found.sort(key=lambda p: (not LIKELY.search(os.path.basename(p)), p.count(os.sep), p.lower()))
    return [{"path": p, "name": os.path.relpath(p, top), "likely": bool(LIKELY.search(os.path.basename(p)))}
            for p in found[:60]]


def check(path, args):
    """Tidy what the user entered into {"path", "args"}, or say what's wrong with it."""
    path = os.path.expandvars(str(path or "").strip().strip('"').strip())
    args = str(args or "").strip()
    if not path:
        raise LoaderError("Choose a program, or paste the full path to one.")
    if len(path) > 1000 or len(args) > 1000 or re.search(r"[\0\r\n]", path + args):
        raise LoaderError("That path or those options are too long or contain a line break.")
    if not system.is_full_path(path):
        raise LoaderError(f"Use the full path, such as {system.EXAMPLE_LOADER}.")
    if not path.lower().endswith(KINDS):
        raise LoaderError(f"The loader has to be {system.KINDS_TEXT}.")
    if not os.path.isfile(path):
        raise LoaderError("There's no file at that path.")
    return {"path": os.path.normpath(path), "args": args}


def start(loader):
    if not os.path.isfile(loader["path"]):
        raise LoaderError(f"The loader is no longer at {loader['path']}. Choose it again or remove it with the Loader button.")
    try:
        system.start_program(loader["path"], loader["args"])
    except system.Declined:
        raise LoaderError(f"The loader wasn't started, because the {system.NAME} permission prompt was declined.")
    except OSError as e:
        raise LoaderError(f"{system.NAME} couldn't start the loader ({e.strerror or e}).")
