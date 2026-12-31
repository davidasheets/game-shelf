"""Reading, saving and upgrading the files Game-Shelf keeps in its data folder.

Every file starts with the version of its format: {"version": 1, "data": ...}. To change a format in a later release:

1. Raise the file's number in FORMATS.
2. Add a step to UPGRADES under (file, the old number): a function that takes the old data and returns the new.
   For a list that can simply be downloaded again, it may return None, which removes the file.

Never change or remove an old step. Someone who skipped a few releases goes through all of them in turn.
"""
import contextlib
import copy
import json
import math
import os
import re
import shutil
import threading
import time

FORMATS = {
    "categories.json": 1,
    "category-info.json": 1,
    "cover-key.json": 1,
    "custom-games.json": 1,
    "dlc-names.json": 1,
    "favorites.json": 1,
    "folder-sizes.json": 1,
    "game-info.json": 1,
    "giveaways.json": 1,
    "install-sizes.json": 1,
    "last-view.json": 2,  # its settings have the same form as those in views.json, so change both together
    "library.json": 1,
    "loaders.json": 1,
    "my-details.json": 1,
    "save-locations.json": 1,
    "settings.json": 1,
    "steam-reviews.json": 1,
    "store-settings.json": 1,
    "turned-off.json": 1,
    "views.json": 2,
    "wishlist.json": 1,
}
# Files from before December 28, 2026 have no version and count as 0. Their data has the same form as version 1.
UPGRADES = {(name, 0): lambda data: data for name in FORMATS}
UPGRADES["save-locations.json", 0] = lambda data: {k: v for k, v in data.items() if k != "version"} if data.get("version") == 2 else None
KEPT_BACKUPS = 3


def one_size(view):
    """A view's settings from when "Size on disk" (size) and "Install size" (installSize) were two things.

    Now there's one, under the second name: the size on disk of an installed game, else what it needs. "Size on disk" only
    ever found installed games, so a view that filters by it gets the filter for those too.
    """
    if not isinstance(view, dict):
        return view
    view = {k: "installSize" if k in ("sort", "sort2", "group") and v == "size" else v for k, v in view.items()}
    for k in ("columns", "overlay"):
        if isinstance(view.get(k), list):
            view[k] = ["installSize" if f == "size" else f for f in view[k] if f != "size" or "installSize" not in view[k]]
    boxes = view.get("filters")
    if not isinstance(boxes, list) or not all(isinstance(f, dict) for f in boxes):
        return view

    def limit(f, end):
        try:
            return float(f.get(end))
        except (TypeError, ValueError):
            return None  # empty

    def on(f):
        low, high = limit(f, "lo"), limit(f, "hi")
        return (low, high) != (None, None) and not (None not in (low, high) and low > high)

    disk, other = (next((f for f in boxes if f.get("k") == k), None) for k in ("size", "installSize"))
    if not disk:
        return view
    merged = {**disk, "k": "installSize"} if on(disk) or not other else other
    if other and on(disk) and on(other):  # both counted, so what fits both
        for end, pick in (("lo", max), ("hi", min)):
            both = [(limit(f, end), f[end]) for f in (disk, other) if limit(f, end) is not None]
            merged[end] = pick(both)[1] if both else ""
        merged["blank"] = disk.get("blank") is True and other.get("blank") is True
    boxes = [merged if f is (other or disk) else dict(f) for f in boxes if f is not disk or not other]
    if on(disk) and disk.get("blank") is not True:  # with "blank", games that aren't installed were found too
        status = next((f for f in boxes if f.get("k") == "status"), None)
        if not status:
            boxes.append(status := {"k": "status", "mode": "any", "on": []})
        chosen = [v for v in status.get("on") or [] if isinstance(v, str)] if isinstance(status.get("on"), list) else []
        mode = status.get("mode")
        if mode == "none" and chosen:
            status["on"] = sorted({*chosen, "out", "gone"})
        elif not chosen or mode != "all" and "in" in chosen:
            status.update(mode="any", on=["in"])
        elif mode == "all" or len(chosen) == 1:
            status.update(mode="all", on=sorted({*chosen, "in"}))
    view["filters"] = boxes
    return view


def each_view(data, wanted=lambda name: True):
    return {name: one_size(v) if wanted(name) else v for name, v in data.items()} if isinstance(data, dict) else data


UPGRADES["views.json", 1] = each_view
UPGRADES["last-view.json", 1] = lambda data: each_view(data, lambda name: name == "settings")
TOP = re.compile(rb'\s*\{\s*"version":\s*(\d+),\s*"data":')


class CantStart(Exception):
    """The saved data can't be used as it is. The text is shown to the user."""


def parsed(text):
    """What a JSON text says. ValueError if it's damaged. Python also reads NaN and Infinity, which the page can't."""
    def finite(number):
        return float(number) if math.isfinite(float(number)) else None
    try:
        if isinstance(text, bytes):
            text = text.decode("utf-8-sig")
        found = json.loads(text, parse_constant=lambda name: None, parse_float=finite)
        if "\\ud" in text.lower():  # maybe half a character, which can't be saved
            found = json.loads(json.dumps(found, ensure_ascii=False).encode("utf-8", "replace"))
        return found
    except RecursionError:
        raise ValueError("It's nested too deeply.") from None


# Whether a value from a file is of the right kind. Someone may have edited the file, or another program damaged it.

def is_text(value):
    return isinstance(value, str)


def is_number(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def are_texts(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


KINDS = {str: is_text, int: is_number, float: is_number, type(None): is_number, list: are_texts,
         bool: lambda v: type(v) is bool, dict: lambda v: isinstance(v, dict)}


def or_none(fits):
    return lambda value: value is None or fits(value)


def fitted(found, usual, **kinds):
    """found, with the usual value for whatever is missing or of another kind than usual. None stands for a number or None.

    kinds: {name: function that says if a value fits}, for those that need another rule.
    """
    def fits(name, value):
        if name in kinds:
            return kinds[name](value)
        return name not in usual or value is None and usual[name] is None or KINDS[type(usual[name])](value)

    return {**usual, **{name: value for name, value in found.items() if fits(name, value)}}


def opened(found):
    """(version, data) of what was read from a file."""
    if isinstance(found, dict) and type(found.get("version")) is int and "data" in found:
        return found["version"], found["data"]
    return 0, found


class CantRead(CantStart, OSError):
    """One of our files is there, but can't be opened now. It's not damaged, so nothing may take its place."""

    def __init__(self, path, error):
        super().__init__(f"{os.path.basename(path)} couldn't be read ({error.strerror or error}). Another program, such as a virus scanner or a backup, may be using it, "
                         f"or {os.path.dirname(path)} may not be open to your account. Your data is unchanged. Try again in a moment.")


def contents(path):
    """The bytes of one of our files. FileNotFoundError if it isn't there, CantRead if it can't be opened, also after trying for a moment."""
    def read():
        with open(path, "rb") as f:
            return f.read()
    try:
        return patiently(read)
    except FileNotFoundError:
        raise
    except OSError as e:
        raise CantRead(path, e) from e


def load(path):
    """The data in a file. ValueError if it's damaged."""
    version, data = opened(parsed(contents(path).decode("utf-8")))
    if version != FORMATS[os.path.basename(path)]:
        raise ValueError(f"{path} has version {version}")
    return data


# ---------------------------------------------------------------- saving

WAITS = (.05, .1, .2, .4)  # seconds before each new try, when another program such as a virus scanner has the file open
held = threading.local()  # .files: {path: text} of what this thread saves within change()


class NotSaved(OSError):
    """What went wrong, in words for the user."""

    def __init__(self, path, error):
        super().__init__(f"{os.path.basename(path)} couldn't be saved ({error.strerror or error}). "
                         "Check that the drive isn't full and that no other program is using the file, then try again.")


def patiently(do, *args):
    for wait in (*WAITS, None):
        try:
            return do(*args)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def write(path, content):
    with open(path, "wb") as f:
        f.write(content)


def place(files):
    """Put these files in place: all of them, or none. {path: content}"""
    before, path = {}, ""
    try:
        for path, content in files.items():
            os.makedirs(os.path.dirname(path), exist_ok=True)
            patiently(write, path + ".tmp", content)  # all of them first, so a full drive is noticed before anything is replaced
        for path in files:
            old = None
            if len(files) > 1 and os.path.exists(path):  # one alone never has to be put back
                with open(path, "rb") as f:
                    old = f.read()
            patiently(os.replace, path + ".tmp", path)
            before[path] = old
    except OSError as e:
        for done, old in before.items():
            with contextlib.suppress(OSError):
                if old is None:
                    os.remove(done)
                else:
                    patiently(write, done + ".tmp", old)
                    patiently(os.replace, done + ".tmp", done)
        for name in files:
            with contextlib.suppress(OSError):
                os.remove(name + ".tmp")
        raise NotSaved(path, e) from e


def save(path, data, **form):
    """NotSaved if that fails, and then the file is as it was."""
    text = json.dumps({"version": FORMATS[os.path.basename(path)], "data": data}, ensure_ascii=False, **(form or {"indent": 1})).encode("utf-8")
    files = getattr(held, "files", None)
    if files is None:
        place({path: text})
    else:
        files[path] = text


@contextlib.contextmanager
def change(*kept):
    """For a change to these dicts, lists and sets that's saved too, maybe in several files. Hold the locks they need.

    The files are written at the end, all or none. If that or anything before it fails, all is as it was.
    """
    before = [copy.deepcopy(k) for k in kept]
    outer = getattr(held, "files", None)
    held.files = {}
    try:
        try:
            yield
            files = held.files
        finally:
            held.files = outer
        if outer is None:
            place(files)
        else:
            outer.update(files)
    except BaseException:
        for now, old in zip(kept, before):
            now.clear()
            (now.extend if isinstance(now, list) else now.update)(old)
        raise


def upgrade(folder):
    """Bring every file to the version used now, before anything else reads or writes them.

    All new contents are worked out first and the old files copied to "backup", so a step that fails changes nothing.
    Returns the names of the files that were changed.
    """
    ready, newer = {}, []
    for name, wanted in FORMATS.items():
        path = os.path.join(folder, name)
        try:
            found = contents(path)
            top = TOP.match(found[:200])
            if top and int(top[1]) == wanted:
                continue
            version, data = opened(parsed(found.decode("utf-8")))
        except (FileNotFoundError, ValueError):
            continue  # not there, or damaged: whoever loads it deals with that
        if not isinstance(data, dict):
            continue  # damaged too: all of them have a dict
        if version > wanted:
            newer.append(name)
        elif version < wanted:
            try:
                for step in range(version, wanted):
                    data = UPGRADES[name, step](data)
                    if data is None:
                        break
            except Exception as e:
                raise CantStart(f"{name} is from an older version of Game-Shelf and couldn't be upgraded ({type(e).__name__}: {e}). "
                                f"Nothing was changed. Your data is in {folder}") from e
            ready[name] = data
    if newer:
        raise CantStart(f"Your data was saved by a newer version of Game-Shelf, so this older one can't use it ({', '.join(newer)}). "
                        "Nothing was changed. Open it with the newer version.")
    if not ready:
        return []
    backup = os.path.join(folder, "backup", time.strftime("%Y-%m-%d %H%M%S"))
    try:
        os.makedirs(backup, exist_ok=True)
        for name in ready:
            shutil.copy2(os.path.join(folder, name), backup)
        for name, data in ready.items():
            if data is None:
                os.remove(os.path.join(folder, name))
            else:
                save(os.path.join(folder, name), data)
    except OSError as e:
        raise CantStart(f"Your data is from an older version of Game-Shelf and couldn't all be upgraded: {e}. "
                        f"Try again. Copies of the old files are in {backup}") from e
    old = sorted(name for name in os.listdir(os.path.dirname(backup)) if re.fullmatch(r"\d{4}-\d\d-\d\d \d{6}", name))
    for name in old[:-KEPT_BACKUPS]:
        shutil.rmtree(os.path.join(os.path.dirname(backup), name), ignore_errors=True)
    print(f"Upgraded {len(ready)} data files. The old ones are in {backup}")
    return sorted(ready)
