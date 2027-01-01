"""Every data file, damaged in many ways: Game-Shelf has to start, keep what's still good and send the page only what it can use."""
import contextlib
import io
import json
import os
from unittest import mock

import addons
import app
import custom
import datafiles
import deals
import details
import gameinfo
import giveaways
import region
import reviews
import saves
import sizes
import stores

from .test_app import AppCase

WRONG = (None, 5, -1.5, True, "x", [], {}, [None], [[]], {"a": None}, {"a": {}})
RATING = {"board": "PEGI", "name": "12+", "age": 12}
GAME = {**stores.make_game("gog", "1", "Moon", genres=["Puzzle"], tags=["Space"], series=["Moons"], developer="Me", year=2020, minutes=5, added=9, path="C:\\Moon", size=7),
        "dlc": {"owned": [{"name": "More", "id": "2"}], "total": 3, "missing": ["gog_8", "gog_9"]}, "ageRating": RATING}
GOOD = {
    "library.json": {"gog:1": GAME, "steam:2": stores.make_game("steam", "2", "Sun")},
    "categories.json": {"Mine": ["gog:1"], "Other": []},
    "category-info.json": {"hidden": ["Mine"], "imported": {"Steam": {"Mine": {"to": "Mine", "ids": ["gog:1"]}}},
                           "importedNotes": {"Steam": {"hidden": ["steam:2"], "scores": []}}, "epicNames": {"a": "b"}},
    "cover-key.json": {"key": "x" * 32},
    "custom-games.json": {"c1": {**custom.blank(), "title": "Own", "genres": ["Puzzle"]}, "c2": {**custom.blank(), "title": "Two"}},
    "dlc-names.json": {"steam": {"7": {"checked": 1, "name": "Extra", "sold": True, "page": "", "price": None, "priced": 1, "new": 0, "hidden": True, "unseen": False}},
                       "gog": {"8": {"checked": 1, "name": "Extra", "sold": True, "page": "extra", "price": [0, 5, "EUR"], "priced": 1, "new": 1, "hidden": False, "unseen": True}}, "whole": ["gog", "steam"], "daily": True, "checked": 1.5, "tried": 1.5},
    "favorites.json": {"games": ["gog:1"]},
    "folder-sizes.json": {"C:\\Moon": 7},
    "game-info.json": {"gog": {"1": {"checked": 1, "features": ["single"], "tags": ["Space"], "rating": RATING}}, "steam": {"2": {"checked": 1, "rating": RATING}}},
    "giveaways.json": {"found": {"epic": {"games": [{"id": "epic:moon", "store": "epic", "title": "Moon", "link": "https://store.epicgames.com/", "image": "",
                                                     "worth": "", "steam": "", "starts": 1, "ends": 2, "endDay": ""}],
                                          "checked": 1.5, "tried": 1.5, "problem": ""},
                                 "items": {"games": [{"id": "items:moonhat", "store": "items", "title": "Moon: Hat", "link": "https://www.gamerpower.com/x", "image": "", "worth": "", "steam": "",
                                                      "starts": None, "ends": None, "endDay": "", "works": "steam", "added": "2026-12-17"}], "checked": 1.5, "tried": 1.5, "problem": ""}}, "hidden": ["x"], "seen": ["y"], "daily": True, "lunaAt": 1.5},
    "install-sizes.json": {"gog": {"1": ["build", 5]}, "epic": {"3": 6}, "checked": 1},
    "last-view.json": {"settings": {"q": ""}, "name": "All"},
    "loaders.json": {"gog:1": {"path": "C:\\x.exe", "args": ""}},
    "my-details.json": {"gog:1": {"score": 5}},
    "save-locations.json": {"checked": 1.5, "etag": "x", "games": {"Moon": {"ids": ["gog:1"], "also": [], "files": {}}}},
    "settings.json": {"messages": "10", "skippedVersion": "1.3.0", "preferredStore": "gog", "saveList": "asked", "country": "DE"},
    "steam-reviews.json": {"checked": 1, "games": {"gog:1": {"app": 4, "name": "Moon", "percent": 80, "level": 8, "count": 9}}, "none": ["steam:2"], "part": {"since": 1700000000, "ids": ["gog:1"]}},
    "store-settings.json": {"folders": {"steam": "C:\\Steam"}, "accounts": {"steam": "5"}, "agreed": {"gog": "away"}, "sharingChecked": True, "quickStart": True, "lookups": {"version": app.VERSION, "since": 5, "left": {"saves": 0, "reviews": 9, "sizes": 5, "details": 0, "dlc": 7}}, "pace": {"files": {"seconds": .2, "count": 9}}},
    "turned-off.json": {"options": ["store"]},
    "views.json": {"All": {"q": ""}},
    "wishlist.json": {"games": [{**deals.blank(), "id": "9", "title": "Star", "want": 5, "from": ["steam"], "gog": "3", "gogAt": 7, "low": [1.5, 1700000000], "ownSeen": True, "usual": 9, "page": "https://www.gog.com/game/star", "deals": [{"store": "Steam", "price": 4.5, "usual": 9, "link": "x"}],
                                 "localDeals": [{"store": "GOG", "price": 4, "usual": 8, "link": "y", "currency": "EUR"}], "localIn": "DE", "localAt": 8, "localWant": 3, "localCurrency": "EUR", "localTold": True}],
                      "settings": {"daily": False, "lastDay": "", "stores": {"1": "Steam"}, "storesAt": 1.5, "waitUntil": 0, "dropped": ["gog:4"], "off": 50}},
}
BROKEN = {"empty": b"", "cut off": b'{"version": 1, "data": {"a": ', "zeros": b"\0" * 99, "not UTF-8": b'{"a": "\xff\xfe"}', "too deep": b"[" * 200_000,
          "two in one": b"{}{}", "a comma too many": b'{"version": 1, "data": {},}', "a list": b"[]", "null": b"null", "a number": b"5", "a text": b'"x"'}


def spoiled(value, depth=5):
    """Copies of the data with one value anywhere in it replaced by something wrong: (where, copy)."""
    for key in value if isinstance(value, dict) else range(len(value)):
        def put(new):
            copy = dict(value) if isinstance(value, dict) else list(value)
            copy[key] = new
            return copy
        for wrong in WRONG:
            yield f"{key}={wrong}", put(wrong)
        if depth and isinstance(value[key], (dict, list)):
            for where, inner in spoiled(value[key], depth - 1):
                yield f"{key}.{where}", put(inner)


def fits(value, like):
    """Whether two values are of the same kind, for what the page is sent."""
    if like is None or value is None:
        return True
    numbers = (int, float)
    return type(value) is type(like) or type(value) in numbers and type(like) in numbers


class Files(AppCase):
    """Starts Game-Shelf with the data files a test has written. test_damage.py uses this too."""

    def setUp(self):
        super().setUp()
        for module, name in ((reviews, "table"), (sizes, "table"), (gameinfo, "table"), (addons, "table"), (saves, "table"), (saves, "by_id"), (saves, "by_title"),
                             (saves, "read"), (saves, "ready"), (app, "COVER_KEY"), (app, "sharing_checked")):
            self.replace(module, name, getattr(module, name))
        for change in (mock.patch.dict(deals.settings), mock.patch.dict(giveaways.marks), mock.patch.dict(giveaways.found), mock.patch.dict(stores.chosen_folders),
                       mock.patch.object(saves, "update"), mock.patch.object(app, "import_categories")):
            change.start()
            self.addCleanup(change.stop)
        self.replace(reviews, "PART_KEPT", 10 ** 10)  # so the unfinished look-up in GOOD still counts
        self.addCleanup(custom.mine.clear)
        self.addCleanup(deals.wishes.clear)

    def write(self, name, raw=None, data=None):
        with open(os.path.join(app.DATA, name), "wb") as f:
            f.write(raw if raw is not None else json.dumps({"version": datafiles.FORMATS[name], "data": data}).encode())

    def start(self):
        """What the page gets from a new start with these files."""
        for kept in (app.games, app.categories, app.hidden, app.imported, app.imported_notes, app.epic_names, app.views, app.last_view, app.turned_off,
                     app.chosen, app.favorites, app.my_details, app.chosen_loaders, app.accounts, app.held, app.agreed, custom.mine, giveaways.found, stores.chosen_folders):
            kept.clear()
        deals.wishes.clear()
        reviews.table = {"checked": 0, "games": {}, "none": []}
        sizes.table = {"gog": {}, "epic": {}, "checked": 0}
        gameinfo.table = {"gog": {}, "steam": {}}
        addons.table = {"steam": {}, "gog": {}}
        saves.table, saves.by_id, saves.by_title, saves.read = {"checked": 0, "etag": "", "games": {}}, {}, {}, False
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            app.load_everything()
            app.games.update(custom.listed())  # as a refresh does
            saves.load_saved()
            return self.sent()

    def sent(self):
        """What the page gets now."""
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            sent = {"library": app.snapshot(), "online": app.online.about(app.listed_games()), "deals": deals.public(), "giveaways": giveaways.public(),
                    "goOn": {"unfinished": app.online.far(app.listed_games()), "over": app.online.begun["over"], "seconds": app.online.seconds(app.listed_games())},
                    "quickStart": app.handle_quick_start({"action": "progress"})}
        text = json.dumps(sent)
        json.dumps(sent, ensure_ascii=False).encode()  # as the server sends it
        for bad in ("NaN", "Infinity"):  # JavaScript can't read these
            self.assertNotIn(bad, text)
        return json.loads(text)

    def check(self, sent):
        usual = {**json.loads(json.dumps(GAME)), "custom": {}}
        for game in sent["library"]["games"]:
            for field, value in game.items():
                if field in usual:
                    self.assertTrue(fits(value, usual[field]), f"{game['id']} {field}: {value!r}")
            for field in ("genres", "tags", "features", "series"):
                self.assertTrue(datafiles.are_texts(game[field]), field)
            self.assertTrue(all(isinstance(d["name"], str) for d in (game["dlc"] or {"owned": []})["owned"]))
            for d in (game["dlc"] or {"unowned": []})["unowned"]:
                self.assertTrue(isinstance(d["name"], str) and datafiles.is_number(d["priced"]) and (d["price"] is None or region.is_price(d["price"])), d)
        go_on = sent["goOn"]
        self.assertTrue(set(go_on["unfinished"]) <= set(app.online.ALL) and all(type(n) is int for x in go_on["unfinished"].values() for n in (x["total"], x["left"])), go_on)
        self.assertTrue(type(go_on["over"]) is bool and all(datafiles.is_number(n) and n >= 0 for n in go_on["seconds"].values()), go_on)
        self.assertEqual([type(v) for v in (sent["library"]["quickStart"], sent["library"]["unfinished"], sent["quickStart"]["due"])], [bool] * 3)
        for wish in sent["deals"]["games"]:
            self.assertTrue(all(fits(wish[k], v) for k, v in GOOD["wishlist.json"]["games"][0].items() if k in wish), wish)

    def all_good(self):
        for name in datafiles.FORMATS:
            self.write(name, data=GOOD[name])


class Malformed(Files):
    def test_every_data_file_is_tried(self):
        self.assertEqual(GOOD.keys(), datafiles.FORMATS.keys())
        tried = {(name, where.partition("=")[0]) for name in GOOD for where, _ in spoiled(GOOD[name])}
        for name, field in (("store-settings.json", "quickStart"), ("store-settings.json", "lookups"), ("store-settings.json", "lookups.version"), ("store-settings.json", "lookups.since"), ("store-settings.json", "lookups.left"),
                            ("store-settings.json", "lookups.left.sizes"), ("store-settings.json", "pace"), ("store-settings.json", "pace.files.seconds"), ("steam-reviews.json", "part"), ("steam-reviews.json", "part.since"), ("steam-reviews.json", "part.ids"), ("steam-reviews.json", "part.ids.0")):
            self.assertIn((name, field), tried)
        self.all_good()
        sent = self.start()
        self.check(sent)
        self.assertEqual(sorted(g["id"] for g in sent["library"]["games"]), ["custom:c1", "custom:c2", "gog:1", "steam:2"])
        self.assertEqual((sent["library"]["categories"], len(sent["deals"]["games"])), (GOOD["categories.json"], 1))
        self.assertFalse([n for n in os.listdir(app.DATA) if n.endswith(".damaged")])

    def test_a_broken_file_never_stops_the_start(self):
        for name in datafiles.FORMATS:
            for what, raw in BROKEN.items():
                with self.subTest(name=name, what=what):
                    self.all_good()
                    self.write(name, raw)
                    if name == "categories.json":  # the one thing made by hand here that nothing can bring back
                        with self.assertRaisesRegex(datafiles.CantStart, "damaged"):
                            self.start()
                        with open(app.CATEGORIES, "rb") as f:
                            self.assertEqual(f.read(), raw)
                    else:
                        self.check(self.start())

    def test_a_wrong_value_anywhere_never_stops_the_start(self):
        texts = {}  # read from here, as opening the real files thousands of times takes most of a minute
        self.replace(datafiles, "load", lambda path: datafiles.opened(datafiles.parsed(texts[os.path.basename(path)]))[1])
        self.replace(datafiles, "upgrade", lambda folder: None)
        for name in datafiles.FORMATS:
            self.all_good()
            texts.update((n, json.dumps({"version": datafiles.FORMATS[n], "data": GOOD[n]})) for n in GOOD)
            for where, data in spoiled(GOOD[name]):
                with self.subTest(name=name, where=where):
                    texts[name] = json.dumps({"version": datafiles.FORMATS[name], "data": data})
                    if not os.path.exists(os.path.join(app.DATA, name)):  # the one before was set aside
                        self.write(name, data={})
                    try:
                        self.check(self.start())
                    except datafiles.CantStart:
                        self.assertEqual(name, "categories.json")
                        self.assertFalse(all(map(datafiles.are_texts, data.values())))

    def test_the_good_games_are_kept(self):
        self.all_good()
        self.write("library.json", data={**GOOD["library.json"], "gog:1": {**GAME, "title": None}})
        self.write("custom-games.json", data={**GOOD["custom-games.json"], "c1": None})
        self.assertEqual(sorted(g["id"] for g in self.start()["library"]["games"]), ["custom:c2", "steam:2"])
        with open(custom.FILE + ".damaged", encoding="utf-8") as f:
            self.assertIn("c1", f.read())

    def test_a_custom_game_without_a_title_gets_one(self):
        self.write("custom-games.json", data={"c1": {**custom.blank(), "title": ""}})
        self.assertEqual([g["title"] for g in self.start()["library"]["games"]], ["Custom game c1"])

    def test_invisible_characters_in_names(self):
        self.write("library.json", data={"gog:1": {**GAME, "developer": "\0Me\u200b", "genres": ["\0", "Puz\ufeffzle"]}})
        self.assertEqual(self.start()["library"]["games"][0]["developer"], "Me")

    def test_one_wrong_field_leaves_the_others(self):
        self.all_good()
        self.write("library.json", data={"gog:1": {**GAME, "developer": 5, "tags": 5, "minutes": "x", "dlc": 5, "path": []}})
        game = app.games["gog:1"] if self.start() else None
        self.assertEqual([game[k] for k in ("title", "developer", "tags", "minutes", "dlc", "path", "year", "genres")], ["Moon", "", [], 0, None, None, 2020, ["Puzzle"]])

    def test_numbers_the_page_cannot_read_are_dropped(self):
        for number in ("NaN", "Infinity", "-Infinity", "1e999"):
            self.assertEqual(datafiles.parsed(f'{{"a": {number}, "b": 1.5}}'), {"a": None, "b": 1.5})

    def test_impossible_times_of_giveaways(self):
        """Found by test_damage: a time that Windows can't have, or one to come, means looking again."""
        for wrong in (10 ** 30, 1e300, -1, 32503680000):
            for name in ("checked", "tried"):
                with self.subTest(name=name, wrong=wrong):
                    giveaways.found.clear()
                    source = {"games": [], "checked": 5, "tried": 5, "problem": "", name: wrong}
                    datafiles.save(giveaways.FILE, {"found": {"epic": source}, "hidden": [], "seen": [], "daily": True, "lunaAt": 0})
                    giveaways.load()
                    self.assertEqual(giveaways.found["epic"][name], 0)
                    self.assertTrue(giveaways.public()["due"])

    def test_impossible_ids_in_the_list_of_save_folders(self):
        """Found by test_damage: they're left out, and the rest of the list is used."""
        self.addCleanup(saves.use, saves.table)
        ids = ["steam:10", "steam:" + "9" * 5000, "steam:²", "steam:", "steam:x", "steam:-1", "", "gog:55"]
        saves.use({"checked": 5, "etag": "", "games": {"Quest": {"ids": ids, "also": ids, "files": {}}}})
        self.assertEqual((saves.by_id, reviews.numbers()), ({"steam:10": "Quest", "gog:55": "Quest"}, {"Quest": [10]}))
