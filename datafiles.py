"""Reading, saving and upgrading the files Game-Shelf keeps in its data folder.

Every file starts with the version of its format: {"version": 1, "data": ...}. To change a format in a later release:

1. Raise the file's number in FORMATS.
2. Add a step to UPGRADES under (file, the old number): a function that takes the old data and returns the new.
   For a list that can simply be downloaded again, it may return None, which removes the file.

Never change or remove an old step. Someone who skipped a few releases goes through all of them in turn.
"""
import json
import os
import re
import shutil
import time

FORMATS = {
    "categories.json": 1,
    "category-info.json": 1,
    "cover-key.json": 1,
    "custom-games.json": 1,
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


def opened(found):
    """(version, data) of what was read from a file."""
    if isinstance(found, dict) and type(found.get("version")) is int and "data" in found:
        return found["version"], found["data"]
    return 0, found


def load(path):
    """The data in a file. ValueError if it's damaged."""
    with open(path, encoding="utf-8") as f:
        version, data = opened(json.load(f))
    if version != FORMATS[os.path.basename(path)]:
        raise ValueError(f"{path} has version {version}")
    return data


def save(path, data, **form):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"version": FORMATS[os.path.basename(path)], "data": data}, f, ensure_ascii=False, **(form or {"indent": 1}))
    os.replace(path + ".tmp", path)


def upgrade(folder):
    """Bring every file to the version used now, before anything else reads or writes them.

    All new contents are worked out first and the old files copied to "backup", so a step that fails changes nothing.
    """
    ready, newer = {}, []
    for name, wanted in FORMATS.items():
        path = os.path.join(folder, name)
        try:
            with open(path, "rb") as f:
                top = TOP.match(f.read(200))
                if top and int(top[1]) == wanted:
                    continue
                f.seek(0)
                version, data = opened(json.loads(f.read().decode("utf-8")))
        except (FileNotFoundError, ValueError):
            continue  # not there, or damaged: whoever loads it deals with that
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
        return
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
