"""Ways to damage made-up files, and a whole set of launcher files to damage. Used by test_damage.py."""
import contextlib
import copy
import faulthandler
import io
import json
import os
import re
import sqlite3
import struct
import sys
import time
from unittest import mock

import app
import datafiles
import logs
import sizes
import store_battlenet
import store_common
import store_epic
import store_steam
import stores
import system

from . import made_up
from .made_up import FRIEND, ME, varint
from .test_app import AppCase

SOURCES, NOTED = dict(app.SOURCES), dict(app.NOTED)  # AppCase takes them away
STUCK = 60  # seconds one damaged file may take before it counts as an endless loop
BROKEN = {"missing": None, "empty": b"", "zeros": b"\0" * 99, "all ones": b"\xff" * 5000, "not UTF-8": b'{"a": "\xff\xfe"}', "too deep": b"[" * 100_000,
          "too deep in Steam's form": b'"a"{' * 5000, "two in one": b"{}{}", "a list": b"[]", "an object": b"{}", "null": b"null", "a number": b"5", "a text": b'"x"'}
WRONG = (None, 5, -1.5, True, "x", "", [], {}, [None], {"a": None})
TOKENS = [t.encode() for t in ('""', '"x"', '"-1"', '"99999999999999999999"', '"' + "9" * 5000 + '"', "null", "true", "-1", "0", "1.5", "1e999", "NaN", "-Infinity", "9" * 25, "9" * 5000,
                               '"\\ud800"', '"\\u0000"', '"..\\\\..\\\\x"', "[]", "{}", "[[]]", "}", "{", ",", '"')]


# ---------------------------------------------------------------- damage at random

def one_in_bytes(rng, data):
    size = len(data)
    if not size:
        return rng.randbytes(rng.randrange(1, 40))
    at, some = rng.randrange(size), min(rng.choice((1, 2, 4, 8, 64, 1024)), size)
    kind = rng.randrange(8)
    if kind == 0:  # one bit
        return data[:at] + bytes([data[at] ^ 1 << rng.randrange(8)]) + data[at + 1:]
    if kind == 1:  # cut off
        return data[:at]
    if kind == 2:  # a piece is missing
        return data[:at] + data[at + some:]
    if kind == 3:  # a piece is there twice
        return data[:at] + data[at:at + some] + data[at:]
    if kind == 4:  # a piece was never written
        return data[:at] + bytes([rng.choice((0, 255))]) * len(data[at:at + some]) + data[at + some:]
    if kind == 5:
        return data[:at] + rng.randbytes(some) + data[at:]
    if kind == 6:  # a number that makes no sense, where one could be
        return data[:at] + struct.pack("<I", rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF))) + data[at + 4:]
    other = rng.randrange(size)  # two pieces changed places
    low, high = min(at, other), max(at, other)
    return data[:low] + data[high:high + some] + data[low + some:high] + data[low:low + some] + data[high + some:]


def one_in_text(rng, data):
    """Replace, remove or repeat one word or number, so that the rest still makes sense."""
    words = list(re.finditer(rb'"(?:\\.|[^"\\])*"|-?\d[\d.]*|\w+', data))
    if not words:
        return one_in_bytes(rng, data)
    word = rng.choice(words)
    new = rng.choice([*TOKENS, b"", word[0] * 2, rng.choice(words)[0]])
    return data[:word.start()] + new + data[word.end():]


def one_in_tree(rng, value):
    """Change one value anywhere in lists and dicts."""
    if not isinstance(value, (dict, list)) or not value or rng.random() < .1:
        return rng.choice([*WRONG, 10 ** 30, "\ud800", "9" * 30, value])
    now = copy.copy(value)
    key = rng.choice(list(value) if isinstance(value, dict) else range(len(value)))
    if rng.random() < .2:
        del now[key]
    else:
        now[key] = one_in_tree(rng, value[key])
    return now


def spoil(rng, data):
    """The bytes with one to four things wrong with them."""
    for _ in range(rng.choice((1, 1, 1, 2, 4))):
        kind = rng.random()
        if kind < .3:
            try:
                data = json.dumps(one_in_tree(rng, json.loads(data))).encode()
                continue
            except (ValueError, RecursionError):
                pass
        data = one_in_text(rng, data) if kind < .7 else one_in_bytes(rng, data)
    return data


def spoil_database(rng, path):
    """Change something in the database that leaves it one."""
    db = sqlite3.connect(path)
    try:
        for _ in range(rng.choice((1, 1, 2, 4))):
            table = rng.choice([r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")])
            column = rng.choice([r[1] for r in db.execute(f"PRAGMA table_info({table})")])
            rows = db.execute(f"SELECT rowid, {column} FROM {table}").fetchall()
            kind = rng.randrange(12)
            if kind == 0:
                db.execute(f"DROP TABLE {table}")
                break
            if kind == 1:
                db.execute(f"ALTER TABLE {table} RENAME COLUMN {column} TO renamed{rng.randrange(10**6)}")
            elif rows:
                row, old = rng.choice(rows)
                new = rng.choice((None, "", "x", -1, 0, 2**62, 1.5, float("inf"), b"\xff\xfe", "[]", "{}", "null", "5", "[" * 5000, spoil(rng, str(old).encode()).decode("utf-8", "replace")))
                db.execute(f"UPDATE {table} SET {column} = ? WHERE rowid = ?", (new, row))
        db.commit()
    finally:
        db.close()


def spoiled_everywhere(value):
    """Copies of the data with one value anywhere in it wrong or gone: (where, copy)."""
    for key in value if isinstance(value, dict) else range(len(value)):
        def put(*new):
            now = copy.copy(value)
            if new:
                now[key] = new[0]
            else:
                del now[key]
            return now
        yield f"{key} gone", put()
        for wrong in (None, 5, "x", [], {"a": None}):
            yield f"{key}={wrong}", put(wrong)
        if isinstance(value[key], (dict, list)):
            for where, inner in spoiled_everywhere(value[key]):
                yield f"{key}.{where}", put(inner)


# ---------------------------------------------------------------- what is damaged

class Launchers(AppCase):
    """Files of all four launchers, with everything in them that Game-Shelf reads."""

    def setUp(self):
        super().setUp()
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        for name in ("problem", "note"):
            self.replace(logs, name, lambda *args: None)
        for module, name in ((app, "SOURCES"), (app, "NOTED")):
            self.replace(module, name, {"SOURCES": SOURCES, "NOTED": NOTED}[name])
        self.replace(app, "sharing_checked", True)
        self.saved = {}  # {file: text}, as writing thousands of files takes a while
        for module, name in ((app, "save_json"), (datafiles, "save")):
            self.replace(module, name, self.keep)
        self.replace(sizes, "table", {"gog": {}, "epic": {}, "checked": 0})
        self.replace(stores, "READERS", dict(stores.READERS))
        self.replace(store_battlenet, "judged", set())
        self.replace(store_steam, "sharing", {"problem": ""})
        self.replace(store_steam, "piece_sizes", {})
        self.readers = dict(stores.READERS)
        app.games.clear()
        self.contents = {}  # {path: what's in it}. Read from here, as opening the real files thousands of times takes a while
        for module in (store_common, store_steam, store_epic, store_battlenet):
            change = mock.patch.object(module, "open", self.opened, create=True)
            change.start()
            self.addCleanup(change.stop)
        roots = {"steam": self.steam(), "epic": self.epic(), "gog": self.gog(), "battlenet": self.battlenet()}
        self.files = {}  # {store: {path: contents}}
        for store, root in roots.items():
            for folder, _, names in os.walk(root):
                for name in sorted(names):
                    path = os.path.join(folder, name)
                    if not name.startswith("art") and not name.endswith(".jpg"):
                        with open(path, "rb") as f:
                            self.contents[path] = self.files.setdefault(store, {})[path] = f.read()
        self.usual = {}
        for store in self.files:
            app.games.clear()
            self.look(store)
            self.assertEqual(app.errors, {})
            self.assertTrue(all(g["title"] and not g["gone"] for g in app.games.values()), store)
            self.usual[store] = copy.deepcopy(app.games)

    def steam(self):
        def info(name, kind="game", **more):
            return {"common": {"name": name, "type": kind, **more.pop("common", {})}, **more}
        apps = {10: info("Quest", common={
                    "genres": {"0": 3}, "category": {"category_38": 1, "category_2": 1}, "store_tags": {"0": 122, "1": 21}, "steam_release_date": 1000000000,
                    "associations": {"0": {"type": "developer", "name": "Nobody"}, "1": {"type": "publisher", "name": "No One"}, "2": {"type": "franchise", "name": "Quest"}}, "review_percentage": 91, "review_score": 8,
                    "metacritic_score": 77, "library_assets_full": {"library_capsule": {"image": {"english": "a.jpg"}}}},
                    extended={"listofdlc": "11,12"}, depots={"100": {"manifests": {"public": {"gid": "5", "size": "900"}}, "config": {"oslist": "windows"}}}),
                11: info("Quest Extra", "dlc", common={"parent": "10"}), 20: info("Borrowed"), 30: info("Arriving")}
        root = made_up.steam(self, apps, {1: ([10, 11], {}), 2: ([20], {}), 3: ([30], {"expirytime": 5, "freepromotion": 1})},
                             installed=[(10, {"LastUpdated": 1700000000}), (30, {"StateFlags": 1026, "BytesToDownload": 900, "BytesDownloaded": 300, "StagedDepots": {"301": {"manifest": "7"}}})],
                             played={"10": {"Playtime": 95, "LastPlayed": 1700000000}}, owners=[(1, ME, 1600000000), (2, FRIEND), (3, ME, 1650000000)], family={ME: "Me", FRIEND: "Friend"})
        user = ("Steam", "userdata", str(ME))
        self.write(*user, "config", "cloudstorage", "cloud-storage-namespace-1.json", text=json.dumps([
            ["user-collections.a", {"value": json.dumps({"id": "a", "name": "Best", "added": [10]})}], ["user-collections.hidden", {"value": json.dumps({"id": "hidden", "name": "Hidden", "added": [20]})}]]))
        self.write("Steam", "config", "loginusers.vdf", text=made_up.text_vdf({"users": {str(ME + 76561197960265728): {"PersonaName": "Me"}}}))
        self.write("Steam", "steamapps", "libraryfolders.vdf", text=made_up.text_vdf({"libraryfolders": {"0": {"path": root}}}))

        def part(number, value):
            return varint(number << 3) + varint(value) if isinstance(value, int) else varint(number << 3 | 2) + varint(len(value)) + value
        pieces = part(1, b"".join(part(6, part(1, bytes([n]) * 20) + part(5, 100 * n)) for n in (1, 2)))
        self.write("Steam", "depotcache", "301_7.manifest", text=struct.pack("<II", 0x71F617D0, len(pieces)) + pieces)
        self.write("Steam", "steamapps", "downloading", "state_30_301.patch", text=b"MO42" + bytes(20) + b"\2" * 20 + bytes(4))
        self.replace(system, "steam_folder", lambda: root)
        return root

    def epic(self):
        folder, coming = (os.path.dirname(self.write("Installed", n, "x")) for n in ("One", "Two"))
        plain = {"categories": [{"path": "games"}], "developer": "Nobody"}
        root = made_up.epic(self, [
            ("One", "Invented One", {**plain, "dlcItemList": [{"id": "item-Extra"}, {"id": "item-More"}], "keyImages": [{"type": "DieselGameBoxTall", "url": "https://example.com/a", "md5": "abc"}],
                                     "customAttributes": {"CloudSaveFolder": {"value": "x"}}},
             {"acquisitionDate": "2024-01-02T03:04:05Z", "tags": [{"groupName": "genre", "name": "RPG"}, {"groupName": "feature", "name": "VR"}]}),
            ("Extra", "Extra", {**plain, "title": "Extra level", "mainGameItem": {"id": "item-One"}}, {}), ("Two", "Two", plain, {})],
            [{"installationId": "i1", "artifactId": "One", "complete": True, "dir": folder, "writtenAt": "2024-01-01T00:00:00Z"}, {"installationId": "i2", "artifactId": "Two", "complete": False, "dir": coming}],
            collections={"c1": ("Cozy", ["One"])})
        self.write("Epic", "last-played.json", text=json.dumps({"abc123": {"ns:item-One:One": "2024-01-02T03:04:05.786819700+00:00"}}))
        self.write("Epic", "logs", "EpicGamesLauncher_1.log", text="[x] ManifestSizesComputed app_id=ns:item-Two:Two bytes=5 total_bytes=700\n")
        self.replace(system, "epic_folder", lambda: root)
        return root

    def gog(self):
        folder = os.path.dirname(self.write("Installed", "Realm", "x"))
        root = made_up.gog(self, [
            (1, {"title": {"title": "Invented Realm"}, "meta": {"genres": ["Role-playing (RPG)"], "developers": ["Nobody"], "publishers": ["No One"], "releaseDate": 1000000000, "criticsScore": 80.4},
                 "dlcs": {"dlcs": ["gog_2", "gog_9"]}, "summary": {"summary": "A realm."}, "originalImages": {"verticalCover": "https://example.com/a"}, "myRating": {"myRating": 4}}, {"minutes": 30}),
            (2, {"title": {"title": "Extra"}}, {"dlc": 1}), (4, {"originalTitle": {"title": "Arriving"}}, {})], installed=[(1, folder, "2024-01-01 00:00:00")], tags=[(1, "Someday")], unseen=(4,))
        db = sqlite3.connect(os.path.join(root, "storage", "galaxy-2.0.db"))
        db.execute("CREATE TABLE Builds (productId INTEGER, manifest TEXT)")
        db.execute("INSERT INTO Builds VALUES (1, ?)", (json.dumps({"items": [{"os": "windows", "date_published": "2024", "urls": [{"url": "https://cdn.gog.com/a"}]}]}),))
        db.execute("INSERT INTO BaseModificationTargets VALUES (4, ?)", (folder,))
        db.execute("INSERT INTO LastPlayedDates VALUES ('gog_1', '2024-01-01 00:00:00')")
        db.execute("INSERT INTO ProductPurchaseDates VALUES ('gog_1', '2023-01-01 00:00:00', NULL)")
        db.execute("INSERT INTO WebCache VALUES (1, 'gog_1', 77)")
        db.execute("INSERT INTO WebCacheResources VALUES (1, 1, 'a.webp')")
        db.execute("INSERT INTO WebCacheResourceTypes VALUES (1, 'verticalCover')")
        db.commit()
        db.close()
        self.write("Galaxy", "logs", "GalaxyClient.log", text="[x] Initializing download for product 4 a target file count 3 (uncompressed size 700)\n")
        self.replace(system, "gog_folder", lambda: root)
        self.replace(system, "gog_account", lambda: ("77", "me"))
        return root

    def battlenet(self):
        made_up.battlenet(self, {"Quest": {"title": "Invented Quest", "license": 40}, "Arena": {"title": "Free Arena", "free": True}, "Realm": {"title": "Realm", "license": 41}},
                          licenses=[40, 41], programs=["Arena"], installed={"quest": {}, "arena": {}, "unknown": {}, "realm": {"done": False}}, played={"quest": 1700000000})
        self.write("bn", "Agent", "Agent.1", "Logs", "AgentUpdate-1.log", text=time.strftime("[I %Y-%m-%d %H:%M:%S.0101] ", time.gmtime()) + "realm Update Progress - 0.5 (0.5)\n")
        return os.path.join(self.folder, "bn")

    # ---------------------------------------------------------------- what has to hold

    def look(self, store):
        """Everything Game-Shelf does with a store's files. No error may get out, and what's kept and sent has to be usable."""
        for kept in (app.categories, app.imported, app.imported_notes, app.my_details, app.epic_names, app.errors, app.accounts, app.held, app.agreed, app.arriving, app.moves, store_steam.licenses, store_steam.piece_sizes):
            kept.clear()
        store_steam.sharing["problem"] = ""
        stores.READERS.clear()
        stores.READERS[store] = self.readers[store]
        before = copy.deepcopy(app.games)
        faulthandler.dump_traceback_later(STUCK, exit=True, file=sys.__stderr__)
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            app.read_stores()
            if store in app.errors:
                self.assertEqual((app.games, bool(app.errors[store].strip())), (before, True), "The last good list stays when there's an error")
            self.assertFalse({i for i, g in before.items() if g["_keep"]} - app.games.keys(), "Games were lost")
            for i, g in app.games.items():
                self.assertIsInstance(g["title"], str)
                self.assertEqual((g["id"], stores.from_file(g, i.partition(":")[2])), (i, g), "A value of the wrong kind")
            app.note_accounts()
            app.import_categories()
            listed = list(app.games.values())
            sent = [app.removal(listed), app.installs(listed), app.all_installs([]), app.store_details(), sizes.about(listed)]
            sizes.note_epic()
            sent.append(app.snapshot())
            app.save_store_settings()
        json.dumps(sent, ensure_ascii=False, allow_nan=False).encode()  # what the page gets
        if "library.json" in self.saved:
            saved = datafiles.parsed(self.saved["library.json"])
            self.assertEqual({i: stores.from_file(g, i.partition(":")[2]) for i, g in saved.items()}, app.games)

    def keep(self, path, data, **form):
        text = json.dumps(data, ensure_ascii=False, allow_nan=False)
        text.encode()
        self.saved[os.path.basename(path)] = text

    def look_at_damage(self, store, files):
        """files: {path: what's in it now, or None for a file that's gone}"""
        app.games.clear()
        app.games.update(copy.deepcopy(self.usual[store]))
        app.save_json(app.LIBRARY, app.games)
        try:
            for path, data in files.items():
                self.put(path, data)
            self.look(store)
        finally:
            for path in files:
                self.put(path, self.files[store][path])

    def opened(self, path, mode="r", **how):
        data = self.contents.get(os.path.normpath(path))
        return open(path, mode, **how) if data is None else io.BytesIO(data) if "b" in mode else io.TextIOWrapper(io.BytesIO(data), **how)

    def put(self, path, data):
        self.contents[path] = data
        if data is None:
            os.remove(path)
        else:
            with open(path, "wb") as f:
                f.write(data)
