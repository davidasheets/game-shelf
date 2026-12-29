"""Writes the files Steam, Epic and GOG keep on a PC, for a few games that don't exist."""
import json
import os
import sqlite3
import struct

import stores

ME, FRIEND = 1001, 2002  # Steam account numbers


# ---------------------------------------------------------------- Steam

def text_vdf(tree, depth=0):
    pad, out = "\t" * depth, ""
    for key, value in tree.items():
        if isinstance(value, dict):
            out += f'{pad}"{key}"\n{pad}{{\n{text_vdf(value, depth + 1)}{pad}}}\n'
        else:
            out += pad + '"%s"\t\t"%s"\n' % (key, str(value).replace("\\", "\\\\").replace('"', '\\"'))
    return out


def binary_vdf(tree, keys=None):
    """keys collects the names in a shared table, as in Steam's app info. Without it the names are inline."""
    out = b""
    for key, value in tree.items():
        if keys is None:
            name = key.encode() + b"\0"
        else:
            if key not in keys:
                keys.append(key)
            name = struct.pack("<I", keys.index(key))
        if isinstance(value, dict):
            out += b"\0" + name + binary_vdf(value, keys)
        elif isinstance(value, str):
            out += b"\1" + name + value.encode() + b"\0"
        elif abs(value) < 2**31:
            out += b"\2" + name + struct.pack("<i", value)
        else:
            out += b"\7" + name + struct.pack("<q", value)
    return out + b"\x08"


def app_info(apps):
    keys, index, body = [], b"", b""
    for number, details in apps.items():
        index += struct.pack("<2I", number, len(body)).ljust(80, b"\0")
        body += bytes(20) + binary_vdf({"appinfo": details}, keys)
    names = b"".join(k.encode() + b"\0" for k in keys)
    return b"\x2a\x44\x56\x07" + bytes(12) + struct.pack("<4I", len(apps), len(index), len(keys), len(names)) + bytes(12) + index + names + body


def package_info(packages):
    """packages: {number: (app ids, extended)}"""
    out = b"\x28\x55\x56\x06" + bytes(4)
    for number, (apps, extended) in packages.items():
        out += struct.pack("<I", number) + bytes(32)
        out += binary_vdf({str(number): {"appids": {str(i): a for i, a in enumerate(apps)}, "extended": extended}})
    return out + struct.pack("<I", 0xFFFFFFFF)


def varint(number):
    out = b""
    while number > 127:
        out += bytes([number & 127 | 128])
        number >>= 7
    return out + bytes([number])


def license_cache(owners):
    """owners: [(package, account number)]"""
    out = b""
    for package, account in owners:
        entry = varint(1 << 3) + varint(package) + varint(12 << 3) + varint(account)
        out += varint(2 << 3 | 2) + varint(len(entry)) + entry
    return stores.unscramble(out + bytes(4), ME)  # scrambling it twice gives the original


def steam(case, apps, packages, installed=(), played=None, owners=None, family=None):
    """A Steam folder. installed: [(app id, state)]. owners and family as in license_cache and {account number: name}."""
    root, user = os.path.join(case.folder, "Steam"), ("Steam", "userdata", str(ME), "config")
    case.write("Steam", "appcache", "appinfo", "appinfo_1.vdf", text=app_info(apps))
    case.write("Steam", "appcache", "packageinfo.vdf", text=package_info(packages))
    members = {str(i): {"accountid": number, "name": name} for i, (number, name) in enumerate((family or {}).items())}
    case.write(*user, "localconfig.vdf", text=text_vdf({"UserLocalConfigStore": {
        "Software": {"Valve": {"Steam": {"apps": played or {}}}}, "familygroup": {"members": members}}}))
    if owners is not None:
        case.write(*user, "licensecache", text=license_cache(owners))
    for number, state in installed:
        state = {"appid": number, "name": f"App {number}", "StateFlags": 4, "installdir": f"app{number}", "SizeOnDisk": 500, **state}
        case.write("Steam", "steamapps", f"appmanifest_{number}.acf", text=text_vdf({"AppState": state}))
        os.makedirs(os.path.join(root, "steamapps", "common", state["installdir"]), exist_ok=True)
    return root


# ---------------------------------------------------------------- Epic

def epic(case, games, installs=(), collections=None):
    """games: [(name, title, catalog item, entry)]. installs: lines of Epic's journal. collections: {id: (name, [names of games])}"""
    account = ("Epic", "cache", "prod", "account", "abc123")
    items = [{"appId": {"namespaceId": "ns", "itemId": "item-" + name, "appName": name}, "title": title, "owned": True, **entry}
             for name, title, _, entry in games]
    case.write(*account, "library-cache.json", text=json.dumps({"items": items}))
    case.write("Epic", "cache", "prod", "catalog-cache.json", text=json.dumps({"items": {"item-" + n: {"item": i} for n, _, i, _ in games if i}}))
    case.write(*account, "playtime-cache.json", text=json.dumps({"items": [{"artifactId": games[0][0], "totalTime": 7200}]}))
    case.write("Epic", "installations.jsonl", text="\n".join(json.dumps(line) for line in installs) + "\n")
    if collections is not None:
        case.write(*account, "collections-cache.json", text=json.dumps(
            {"items": [{"collectionId": i, "name": name} for i, (name, _) in collections.items()]}))
        for i, (_, names) in collections.items():
            case.write(*account, f"collection-items-{i}.json", text=json.dumps(
                {"items": [{"sandbox": "ns", "catalogId": "item-" + n} for n in names]}))
    return os.path.join(case.folder, "Epic")


# ---------------------------------------------------------------- GOG

def gog(case, games, installed=(), tags=(), user="77"):
    """games: [(number, pieces, {"dlc", "hidden", "user"})]. installed: [(number, folder, date)]. tags: [(number, tag)]"""
    path = case.write("Galaxy", "storage", "galaxy-2.0.db")
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE LibraryReleases (userId INTEGER, releaseKey TEXT);
        CREATE TABLE ReleaseProperties (releaseKey TEXT, isDlc INTEGER, isVisibleInLibrary INTEGER);
        CREATE TABLE GamePieceTypes (id INTEGER, type TEXT);
        CREATE TABLE GamePieces (releaseKey TEXT, gamePieceTypeId INTEGER, value TEXT);
        CREATE TABLE GameTimes (releaseKey TEXT, minutesInGame INTEGER);
        CREATE TABLE LastPlayedDates (gameReleaseKey TEXT, lastPlayedDate TEXT);
        CREATE TABLE ProductPurchaseDates (gameReleaseKey TEXT, purchaseDate TEXT, addedDate TEXT);
        CREATE TABLE InstalledBaseProducts (productId INTEGER, installationPath TEXT, installationDate TEXT);
        CREATE TABLE BaseModificationTargets (productId INTEGER, installationPath TEXT);
        CREATE TABLE WebCache (id INTEGER, releaseKey TEXT, userId INTEGER);
        CREATE TABLE WebCacheResources (webCacheId INTEGER, webCacheResourceTypeId INTEGER, filename TEXT);
        CREATE TABLE WebCacheResourceTypes (id INTEGER, type TEXT);
        CREATE TABLE UserReleaseTags (releaseKey TEXT, tag TEXT);""")
    kinds = ["title", "originalTitle", "meta", "originalImages", "summary", "dlcs"]
    db.executemany("INSERT INTO GamePieceTypes VALUES (?, ?)", enumerate(kinds))
    for number, pieces, more in games:
        key = number if "_" in str(number) else f"gog_{number}"
        db.execute("INSERT INTO LibraryReleases VALUES (?, ?)", (more.get("user", user), key))
        db.execute("INSERT INTO ReleaseProperties VALUES (?, ?, ?)", (key, more.get("dlc", 0), 0 if more.get("hidden") else 1))
        db.executemany("INSERT INTO GamePieces VALUES (?, ?, ?)", [(key, kinds.index(k), json.dumps(v)) for k, v in pieces.items()])
        db.execute("INSERT INTO GameTimes VALUES (?, ?)", (key, more.get("minutes", 0)))
    db.executemany("INSERT INTO InstalledBaseProducts VALUES (?, ?, ?)", installed)
    db.executemany("INSERT INTO UserReleaseTags VALUES (?, ?)", [(f"gog_{n}", t) for n, t in tags])
    db.commit()
    db.close()
    return os.path.join(case.folder, "Galaxy")
