"""Saves the list of games as a CSV file, for a spreadsheet."""
import csv
import io
import os
import time

import custom
import details
import stores
import system


class ExportError(Exception):
    """What went wrong, in words for the user."""


def day(seconds):
    try:
        return time.strftime("%Y-%m-%d", time.localtime(seconds)) if seconds else ""
    except (OSError, OverflowError, ValueError):
        return ""


def gigabytes(size):
    return round(size / 1e9, 2) if size else ""


STORES = {**{name: store.PAGE["name"] for name, store in stores.ALL.items()}, "custom": "Added by you"}
COLUMNS = {  # {heading: what goes under it}
    "Title": lambda g: g["title"],
    "Store": lambda g: STORES[g["store"]],
    "Status": lambda g: "Not available" if g["gone"] else "Installed" if g["installed"] else "Not installed",
    "Shared by": lambda g: g["sharedBy"] or "",
    "Favorite": lambda g: "Yes" if g["favorite"] else "",
    "Hidden": lambda g: "Yes" if g["note"].get("hidden") else "",
    "My status": lambda g: details.PROGRESS.get(g["note"].get("progress"), ""),
    "My score": lambda g: g["note"].get("score", ""),
    "Categories": lambda g: "; ".join(g["categories"]),
    "Genres": lambda g: "; ".join(g["genres"]),
    "Series": lambda g: "; ".join(g["series"]),
    "Features": lambda g: "; ".join(g["features"]),
    "Tags": lambda g: "; ".join(g["tags"]),
    "Age rating": lambda g: f'{g["ageRating"]["board"]} {g["ageRating"]["name"]}' if g["ageRating"] else "",
    "Age": lambda g: g["ageRating"]["age"] if g["ageRating"] else "",
    "Developer": lambda g: g["developer"],
    "Publisher": lambda g: g["publisher"],
    "Released": lambda g: g["year"] or "",
    "Hours played": lambda g: round(g["minutes"] / 60, 1) if g["minutes"] else 0,
    "Last played": lambda g: day(g["lastPlayed"]),
    "Bought date": lambda g: day(g["added"]),
    "Install date": lambda g: day(g["installedAt"]),
    "Last updated": lambda g: day(g["updatedAt"]),
    "Steam reviews (% positive)": lambda g: g["reviews"] or "",
    "Critic score": lambda g: g["critics"] or "",
    "Size on disk (GB)": lambda g: gigabytes(g["size"]) if g["installed"] else "",
    "Install size (GB)": lambda g: gigabytes(g["installSize"]),
    "DLC owned": lambda g: "; ".join(d["name"] for d in (g["dlc"] or {}).get("owned", [])),
    "Folder": lambda g: g["path"] or "",
    "Store's number": lambda g: g["id"].partition(":")[2],
}


def cell(value, decimal="."):
    """Spreadsheets run text that begins like a formula, and a title can be anything. An apostrophe keeps it text."""
    if isinstance(value, float):
        return str(value).replace(".", decimal)
    return "'" + value if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def table(found):
    """The CSV text for what the page is sent: a row for each copy of a game, whatever filters are on."""
    groups = {}
    for name, ids in found["categories"].items():
        for i in ids:
            groups.setdefault(i, []).append(name)
    loved, out = set(found["favorites"]), io.StringIO()
    between, decimal = system.number_style()  # with others, a spreadsheet puts all in one column, or takes 1.5 for a date
    rows = csv.writer(out, delimiter=between)
    rows.writerow(COLUMNS)
    for g in sorted(found["games"], key=lambda g: (g["title"].casefold(), g["store"], g["id"])):
        g = {**g, "favorite": g["id"] in loved, "categories": sorted(groups.get(g["id"], []), key=str.casefold),
             "note": found["details"].get(g["id"], {})}
        rows.writerow([cell(value(g), decimal) for value in COLUMNS.values()])
    return out.getvalue()


def save(found):
    """Ask where to save it. Returns the path, or "" if the user cancelled."""
    path = custom.choose("table", f"Game-Shelf games {time.strftime('%Y-%m-%d')}.csv")
    if not path:
        return ""
    text = table(found).encode("utf-8-sig", "replace")  # the mark at the start tells Excel that it's UTF-8
    try:
        with open(path, "wb") as f:
            f.write(text)
    except PermissionError as e:
        raise ExportError(f"{os.path.basename(path)} couldn't be saved. If it's open in another program, close it there, or choose another folder.") from e
    except OSError as e:
        raise ExportError(f"The file couldn't be saved ({e.strerror or e}).") from e
    return path
