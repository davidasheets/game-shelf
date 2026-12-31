"""Damaged files of the launchers, damaged files of Game-Shelf itself, and answers from websites that make no sense.

A launcher's file may at most give an error for its store: the last good list stays, and what's saved and sent to the page can still be
used. The same goes for the other two. test_malformed.py has the fixed damage to Game-Shelf's own files.
The fixed tests try the same damage each time. The random ones make up their own, from a fixed seed. For more of that:

    py -m tests.test_damage 10          for ten minutes, with new seeds
    py -m tests.test_damage seed 12345  that one again, when it has found something
"""
import http.client
import io
import json
import os
import random
import sqlite3
import sys
import time
import unittest
import urllib.error
import urllib.parse

import addons
import app
import custom
import datafiles
import deals
import giveaways
import logs
import online
import saves
import store_common
import store_gog
import stores
import updates
import web
import wishlists

from . import made_up
from .damage import BROKEN, Launchers, spoil, spoil_database, spoiled_everywhere
from .test_malformed import GOOD, Files

SEED = 1


class Fixed(Launchers):
    def test_every_file_broken_in_every_way(self):
        for store, files in self.files.items():
            for path, good in files.items():
                ways = {**BROKEN, "cut in half": good[:len(good) // 2], "the end is missing": good[:-1], "zeros at the end": good[:len(good) // 2] + bytes(len(good) - len(good) // 2)}
                for what, data in ways.items():
                    with self.subTest(store=store, file=os.path.basename(path), what=what):
                        self.look_at_damage(store, {path: data})

    def test_a_wrong_value_anywhere_in_a_json_file(self):
        tried = 0
        for store, files in self.files.items():
            for path, good in files.items():
                try:
                    data = json.loads(good)
                except ValueError:
                    continue
                for where, now in spoiled_everywhere(data):
                    with self.subTest(store=store, file=os.path.basename(path), where=where):
                        self.look_at_damage(store, {path: json.dumps(now).encode()})
                    tried += 1
        self.assertGreater(tried, 500)

    def test_a_wrong_value_anywhere_in_galaxys_database(self):
        path = next(p for p in self.files["gog"] if p.endswith(".db"))
        db = sqlite3.connect(path)
        columns = {t: [r[1] for r in db.execute(f"PRAGMA table_info({t})")] for t, in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
        db.close()
        changes = [f"DROP TABLE {t}" for t in columns] + [f"DELETE FROM {t}" for t in columns]
        changes += [f"UPDATE {t} SET {c} = {value}" for t, names in columns.items() for c in names for value in ("NULL", "'x'", "''", "-1", "1.5", "9e999", "x'FFFE'", "'[]'", "'{}'", "'null'")]
        for change in changes:
            with self.subTest(change):
                self.look_at_damage("gog", {path: self.changed(path, change)})

    def changed(self, path, change):
        copy = os.path.join(self.folder, "copy.db")
        self.put(copy, self.files["gog"][path])
        db = sqlite3.connect(copy)
        db.execute(change)
        db.commit()
        db.close()
        with open(copy, "rb") as f:
            return f.read()

    def test_a_number_for_a_folder(self):
        path = next(p for p in self.files["epic"] if p.endswith("installations.jsonl"))
        for number in (b"5", b"99999999999999999999"):  # Python takes a number for a file that's open
            self.look_at_damage("epic", {path: b'{"installationId": "i2", "artifactId": "Two", "complete": false, "dir": %s}' % number})

    def test_a_repaired_file_brings_everything_back(self):
        for store, files in self.files.items():
            for path in files:
                with self.subTest(store=store, file=os.path.basename(path)):
                    self.look_at_damage(store, {path: b"\0" * 9})
                    self.look(store)
                    self.assertEqual({i: g for i, g in app.games.items() if i in self.usual[store]}, self.usual[store])


class RandomLaunchers(Launchers):
    CASES = 150  # for each store

    def damaged(self, store):
        files = self.files[store]
        for n in range(self.CASES):
            rng = random.Random(f"{SEED} {store} {n}")
            some = rng.sample(sorted(files), min(rng.choice((1, 1, 1, 2)), len(files)))
            with self.subTest(seed=SEED, store=store, n=n, files=[os.path.basename(p) for p in some]):
                now = {}
                for path in some:
                    if files[path].startswith(b"SQLite") and rng.random() < .7:
                        copy = os.path.join(self.folder, "copy.db")
                        self.put(copy, files[path])
                        spoil_database(rng, copy)
                        with open(copy, "rb") as f:
                            now[path] = f.read()
                    else:
                        now[path] = spoil(rng, files[path])
                self.look_at_damage(store, now)

    def test_steam(self):
        self.damaged("steam")

    def test_epic(self):
        self.damaged("epic")

    def test_gog(self):
        self.damaged("gog")

    def test_battlenet(self):
        self.damaged("battlenet")


class RandomFiles(Files):
    CASES = 250

    def test_files_of_game_shelf(self):
        self.all_good()
        for n in range(self.CASES):
            rng = random.Random(f"{SEED} files {n}")
            some = rng.sample(sorted(GOOD), rng.choice((1, 1, 2, 4)))
            with self.subTest(seed=SEED, n=n, files=some):
                damaged = {name: spoil(rng, json.dumps({"version": datafiles.FORMATS[name], "data": GOOD[name]}).encode()) for name in some}
                try:
                    for name, raw in damaged.items():
                        self.write(name, raw)
                    self.check(self.start())
                    self.check(self.start())  # what was set aside or upgraded doesn't stop the next start either
                except datafiles.CantStart:  # this one says why, and every file is still there as it was, or in "backup" if it was upgraded. A key is made anew
                    kept = []
                    for folder, _, names in os.walk(app.DATA):
                        for name in names:
                            with open(os.path.join(folder, name), "rb") as f:
                                kept.append(f.read())
                    self.assertFalse([name for name, raw in damaged.items() if raw not in kept and name != "cover-key.json"])
                finally:
                    for name in some:
                        self.write(name, data=GOOD[name])

    def test_what_is_unfinished(self):
        """The first start and look-ups that were cut short are small parts of their files, so the test above seldom hits them."""
        self.all_good()
        for name, field in (("store-settings.json", "quickStart"), ("store-settings.json", "lookups"), ("steam-reviews.json", "part")):
            good, tried = GOOD[name][field], 0
            for n in range(self.CASES * 4):
                try:
                    wrong = datafiles.parsed(spoil(random.Random(f"{SEED} {field} {n}"), json.dumps(good).encode()))
                except ValueError:  # not JSON any more, which the test above has plenty of
                    continue
                if wrong == good and type(wrong) is type(good):
                    continue
                tried += 1
                with self.subTest(seed=SEED, field=field, n=n):
                    self.write(name, data={**GOOD[name], field: wrong})
                    self.check(self.start())
                if tried == 40:
                    break
            self.assertGreater(tried, 15, field)
            self.write(name, data=GOOD[name])


# ---------------------------------------------------------------- websites

ITEMS = "https://api.steampowered.com/IStoreBrowseService/GetItems/"


def item(number, name, **more):
    """What Steam says about one of its games, with everything that any look-up asks for."""
    return {"appid": number, "visible": True, "name": name, "reviews": {"summary_filtered": {"review_score": 8, "review_count": 100, "percent_positive": 90}},
            "best_purchase_option": {"final_price_in_cents": "499", "original_price_in_cents": "998"}, "game_rating": {"agency": 4, "rating": "16"},
            "release": {"steam_release_date": 1598540400}, "basic_info": {"publishers": [{"name": "Plum"}]}, "tags": [{"tagid": 19, "weight": 5}, {"tagid": 21, "weight": 9}],
            "assets": {"asset_url_format": "steam/apps/${FILENAME}?t=1", "small_capsule": "s.jpg", "library_capsule": "l.jpg"}, **more}


def answers():
    """{beginning of an address: a good answer from there}. The first one that fits counts."""
    soon = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 5 * 86400))
    listed = [{"gameID": "500", "external": "Portal 2", "steamAppID": "620", "cheapest": "1.99", "thumb": "https://example.com/a.jpg"}, {"gameID": "501", "external": "Moon (GOG)", "steamAppID": None, "cheapest": "2"}]
    shop = {"promotionalOffers": [{"promotionalOffers": [{"startDate": "2024-01-01T00:00:00.000Z", "endDate": soon, "discountSetting": {"discountPercentage": 0}}]}], "upcomingPromotionalOffers": []}
    page = {"title": "Damson", "index": 1, "original": {"source": "https://example.com/a.jpg"}, "imageinfo": [{"url": "https://example.com/b.jpg"}],
            "revisions": [{"slots": {"main": {"*": "{{Infobox game|cover = Damson.jpg|{{Infobox game/row/developer|Me}}{{Infobox game/row/date|Windows|May 1, 2020}}{{Infobox game/row/taxonomy/genres|RPG, Puzzle}}}}"}}}]}
    good = {
        saves.SOURCE: "".join(f"Game {n}:\n  steam:\n    id: {n + 5000}\n" for n in range(1000)) + '"Apple":\n  files:\n    <base>/save:\n      tags:\n        - save\n      when:\n        - os: windows\n'
                      "          store: steam\n  id:\n    steamExtra:\n      - 9\n  steam:\n    id: 1\n  gog:\n    id: 3\n",
        "https://store.steampowered.com/api/storesearch/": {"items": [{"id": 40, "name": "Damson"}, {"id": 41, "name": "Cherry"}]},
        ITEMS: {"response": {"store_items": [item(n, name) for n, name in ((1, "Apple"), (12, "Zebra"), (13, "Ape"), (40, "Damson"), (41, "Cherry"), (620, "Portal 2"))]}},
        wishlists.STEAM: {"response": {"items": [{"appid": 620, "priority": 1, "date_added": 1700000000}]}},
        "https://www.gog.com/u/": '<span class="user" gog-user="456">',
        "https://embed.gog.com/public_wishlist/": {"totalPages": 1, "products": [{"id": 5, "title": "Moon", "image": "//images-1.gog-statics.com/abc", "url": "/en/game/moon"}, {"id": 6, "title": "Star", "image": None}]},
        "https://api.gog.com/v2/games/": {"_embedded": {"features": [{"id": "single", "name": "x"}], "tags": [{"name": "Dark"}], "pegiRating": {"ageRating": 12}, "esrbRating": {"ageRating": 17}}},
        "https://api.gog.com/products/prices": {"_embedded": {"items": [{"_embedded": {"product": {"id": n}, "prices": [{"currency": {"code": "USD"}, "basePrice": "999 USD", "finalPrice": "149 USD"}]}} for n in (5, 6, 31)]}},
        addons.NAMES: [{"id": 31, "title": "Moon", "slug": "moon_pack"}, {"id": 32, "title": "Gift", "slug": "../x"}],
        "https://cdn.gog.com/": {"product": {"depots": [{"productId": "3", "size": 500, "languages": ["en"], "osBitness": ["64"]}, {"productId": "31", "size": 100}]}},
        deals.API + "games?ids": {n: {"info": {}, "cheapestPriceEver": {"price": "1.99", "date": 1600000000}, "deals": [{"storeID": "1", "dealID": "ab%3D", "price": "4.99", "retailPrice": "9.99"}, {"storeID": "7", "dealID": "c", "price": "3", "retailPrice": "9"}]} for n in ("500", "501")},
        deals.API + "games": listed,
        deals.API + "deals": [{"gameID": "500", "steamAppID": "620", "salePrice": "1"}],
        deals.API + "stores": [{"storeID": "1", "storeName": "Steam"}, {"storeID": "7", "storeName": "GOG"}],
        giveaways.ADDRESS["epic"]: {"data": {"Catalog": {"searchStore": {"elements": [{"title": "Plum", "promotions": shop, "offerMappings": [{"pageSlug": "plum-1"}], "catalogNs": {"mappings": []}, "categories": [{"path": "games"}],
                                    "keyImages": [{"type": "OfferImageWide", "url": "https://example.com/a.jpg"}], "price": {"totalPrice": {"originalPrice": 999, "fmtPrice": {"originalPrice": "$9.99"}}}}]}}}},
        giveaways.ADDRESS["steam"]: {"results_html": '<a href="https://store.steampowered.com/app/77/x"><img src="https://example.com/a.jpg"><span class="title">Pear</span><div data-price-final="0" data-discount="100">'
                                                     '<div class="discount_original_price">$5.00</div></a>'},
        giveaways.ADDRESS["gamerpower"]: [{"title": "Quince (GOG) Giveaway", "open_giveaway_url": "https://www.gamerpower.com/open/x", "platforms": "PC, GOG", "end_date": soon[:10] + " 23:59:00", "worth": "$3.99", "thumbnail": "https://example.com/a.jpg"}],
        giveaways.ADDRESS["items"]: [{"title": "Plum: Hat (Steam) Giveaway", "gamerpower_url": "https://www.gamerpower.com/x", "platforms": "PC, Steam", "end_date": soon[:10] + " 23:59:00", "worth": "$3.99", "published_date": "2026-12-17 13:00:00", "thumbnail": "https://example.com/a.jpg"}],
        "https://catalog.gog.com/": {"products": [{"title": "Damson", "coverVertical": "https://example.com/a.png"}]},
        "https://en.wikipedia.org/": {"query": {"pages": {"1": page}}},
        custom.WIKI: {"query": {"pages": {"1": page, "2": {**page, "title": "File:Damson.jpg"}}, "normalized": [{"from": "File:Damson.jpg", "to": "File:Damson.jpg"}]}},
        updates.LATEST: {"tag_name": "v9.0.0", "body": "New things", "assets": [{"name": name, "size": 100, "digest": "sha256:" + "a" * 64, "browser_download_url": f"{updates.RELEASES}/download/v9.0.0/{name}"}
                                                                               for name in (updates.NAME, updates.NAME + ".sig")]}}
    return {address: (text if isinstance(text, str) else json.dumps(text)).encode() for address, text in good.items()}


class Reply(io.BytesIO):
    headers = {"ETag": "x"}


class BrokenOff(Reply):
    def read(self, most=-1):
        raise http.client.IncompleteRead(b"{")


UNREACHED = [lambda code=code, after=after: urllib.error.HTTPError("https://example.com", code, "No", {"Retry-After": after}, io.BytesIO(b"[]"))
             for code, after in ((400, "5"), (401, ""), (403, "x"), (404, "5"), (429, "60"), (429, "-1"), (429, "9" * 30), (429, "\xb2"), (500, "5"), (503, "x"))]
UNREACHED += [lambda: urllib.error.URLError("no such place"), TimeoutError, ConnectionResetError, lambda: http.client.BadStatusLine("x"), lambda: http.client.RemoteDisconnected("x"), lambda: BrokenOff()]
SAID = (stores.StoreError, deals.DealsError, wishlists.WishlistError, giveaways.GiveawayError, custom.CustomError, updates.UpdateError)  # in words for the user


class Websites(Files):
    def setUp(self):
        super().setUp()
        self.good, self.used = answers(), {}
        for name in ("problem", "note"):
            self.replace(logs, name, lambda *args: None)
        self.replace(web.opener, "open", self.open)
        self.replace(time, "sleep", lambda seconds: None)
        self.replace(saves, "update", REAL_UPDATE)
        self.replace(store_gog, "builds_and_owned", lambda: ({"3": "https://cdn.gog.com/a"}, set()))
        self.replace(wishlists, "accounts", lambda: {"steam": ("123", "Me"), "gog": ("Me", "Me")})
        self.replace(online, "waiting", [])
        self.replace(online, "results", {})
        self.replace(online, "state", {"now": "", "finished": 0})
        self.settings, self.marks = json.dumps(deals.settings), json.dumps(giveaways.marks)
        self.library = {g["id"]: g for g in (
            stores.make_game("steam", "1", "Apple", dlc=store_common.dlc_list({11: "Mine"}, [11, 12, 13])), stores.make_game("gog", "3", "Cherry", dlc=store_common.dlc_list({}, ["gog_31", "gog_32"])),
            stores.make_game("epic", "4", "Damson"))}

    def open(self, request, timeout):
        address = next(a for a in self.good if request.full_url.startswith(a))
        self.asked.add(address)
        now = self.now.get(address, self.good[address])
        if isinstance(now, bytes):
            return Reply(now)
        now = now()
        if isinstance(now, BaseException):
            raise now
        return now

    # {what asks websites something: what has to be done before it}
    STEPS = {"saves": (), "reviews": (), "sizes": (), "details": ("reviews",), "dlc": (), "dlc prices": ("dlc",), "giveaways": (), "wishlists": (),
             "check": ("wishlists",), "search": (), "covers": (), "update": ()}

    def visit(self, steps=STEPS):
        """Do what asks a website something. Returns the problems the user is told of."""
        self.asked, told = set(), []

        def ask(what, *args):
            try:
                answer = what(*args)
            except SAID as e:
                told.append(str(e))
                return {}
            json.dumps(answer, ensure_ascii=False, allow_nan=False).encode()
            return answer

        self.empty()
        for kept, first in ((deals.settings, self.settings), (giveaways.marks, self.marks)):
            kept.clear()
            kept.update(json.loads(first))
        deals.offered.clear()
        self.write("library.json", data=self.library)
        self.write("save-locations.json", data={"checked": time.time(), "etag": "", "games": {"Apple": {"ids": ["steam:1", "gog:3"], "also": [], "files": {}}}})  # or each start fetches it
        self.start()
        for step in steps:
            before = set(self.asked)
            self.asked.clear()
            if step in online.ALL:
                online.state["now"] = step
                online.run(app.listed_games)
                result = online.results[step]
                self.assertEqual((type(result["text"]), type(result["ok"])), (str, bool))
                if not result["ok"]:
                    told.append(result["text"])
            elif step == "dlc prices":
                ask(addons.update_prices, ["steam:12", "gog:31"])
            elif step == "giveaways":
                told += ask(giveaways.handle, {"action": "check"}).get("problems", [])
            elif step == "wishlists":
                for store in ("steam", "gog"):
                    ask(wishlists.handle, {"store": store})
            elif step == "check":
                ask(deals.handle, {"action": "check", "all": True})
            elif step == "search":
                for game in ask(deals.handle, {"action": "search", "text": "Moon"}).get("found", []):
                    self.check_kinds(game, {"id": "1", "ids": ["1"], "title": "x", "steam": "", "thumb": "", "cheapest": None})
                    self.check_address(game["thumb"])
                    ask(deals.handle, {"action": "add", "id": game["id"]})
                    ask(deals.handle, {"action": "check", "id": game["id"]})
            elif step == "covers":
                covers = ask(custom.find_covers, "Damson")
                told += covers["failed"]
                for cover in covers["covers"]:
                    self.check_kinds(cover, {"title": "x", "from": "x", "url": "x", "exact": True})
                    self.assertTrue(cover["title"] and cover["url"] and cover["from"] in custom.SOURCES, cover)
                    self.check_address(cover["url"])
                self.assertLessEqual(covers["facts"].keys(), {"developer", "publisher", "year", "genres", "summary"})
                self.assertTrue(datafiles.are_texts(list(covers["facts"].values())), covers["facts"])
            elif step == "update":
                found = ask(updates.check, "1.2.0", True)
                if found:
                    self.check_kinds(found, {"current": "x", "version": "x", "notes": "x", "newer": True, "canInstall": True, "signed": True, "page": "x"})
                    self.assertRegex(found["version"], r"^\d+(\.\d+)+$")
            self.used[step] = set(self.asked)
            self.asked |= before
        return told

    def empty(self):
        for name in os.listdir(app.DATA):
            os.remove(os.path.join(app.DATA, name))

    def check_kinds(self, found, like):
        """Every field is there with the right kind of value. None in like stands for a number or None."""
        self.assertEqual(found.keys(), like.keys())
        for field, usual in like.items():
            fits = datafiles.or_none(datafiles.is_number) if usual is None else datafiles.KINDS[type(usual)]
            self.assertTrue(fits(found[field]), f"{field}: {found[field]!r}")

    def check_address(self, address):
        self.assertRegex(address, r"^(https://[^\s\"'<>]+)?$")

    def check(self, sent):
        super().check(sent)
        for g in sent["giveaways"]["games"] + sent["giveaways"]["items"]:
            more = ("works", "added") if g["store"] == "items" else ()
            self.check_kinds(g, {**dict.fromkeys(("id", "store", "title", "link", "image", "worth", "steam", "endDay", *more), ""), "starts": None, "ends": None})
            self.assertTrue(g["title"].strip() and g["link"], g)
            self.assertRegex(g["endDay"], r"^(\d{4}-\d\d-\d\d)?$")
            for address in (g["link"], g["image"]):
                self.check_address(address)
        self.assertTrue(datafiles.are_texts(sent["giveaways"]["problems"]))
        for w in sent["deals"]["games"]:
            self.check_address(w["thumb"])
            for d in w["deals"]:
                self.check_address(d["link"])

    def look_after(self, steps):
        """What the page gets is right, and the same after the next start."""
        self.visit(steps)
        sent = self.sent()
        self.check(sent)
        again = self.start()
        self.check(again)
        for part in ("deals", "giveaways"):
            self.assertEqual(again[part]["games"], sent[part]["games"])
        self.assertEqual({g["id"]: g for g in again["library"]["games"]}, {g["id"]: g for g in sent["library"]["games"]})


class FixedWebsites(Websites):
    def setUp(self):
        super().setUp()
        self.texts = {}  # {data file: text}, as writing thousands of files takes most of a minute
        for module, name, instead in ((datafiles, "save", self.keep), (app, "save_json", self.keep), (datafiles, "load", self.kept), (datafiles, "upgrade", lambda folder: None)):
            self.replace(module, name, instead)

    def empty(self):
        super().empty()
        self.texts.clear()

    def write(self, name, raw=None, data=None):
        super().write(name, raw, data)
        self.keep(name, data)

    def keep(self, path, data, **form):
        text = json.dumps(data, ensure_ascii=False)
        text.encode()
        self.texts[os.path.basename(path)] = text

    def kept(self, path):
        if os.path.basename(path) not in self.texts:
            raise FileNotFoundError(path)
        return datafiles.parsed(self.texts[os.path.basename(path)])

    def test_a_usual_day(self):
        self.now = {}
        self.assertEqual(self.visit(), ["That game is already on your wishlist."])
        self.assertEqual(self.asked, self.good.keys())
        sent = self.sent()
        self.check(sent)
        self.assertEqual((len(sent["deals"]["games"]), len(sent["giveaways"]["games"]), len(sent["giveaways"]["items"])), (3, 3, 1))

    def steps_for(self):
        """{address: what asks for it, with what has to be done before that}"""
        self.now = {}
        self.visit()
        used = dict(self.used)
        return {a: [s for s in self.STEPS if any(a in used[u] and (s == u or s in self.STEPS[u]) for u in self.STEPS)] for a in self.good}

    def test_every_answer_broken_in_every_way(self):
        for address, steps in self.steps_for().items():
            good = self.good[address]
            ways = {**BROKEN, "cut in half": good[:len(good) // 2], "the end is missing": good[:-1], **{f"trouble {n}": u for n, u in enumerate(UNREACHED)}}
            for what, answer in ways.items():
                with self.subTest(address=address, what=what):
                    self.now = {address: (answer or b"") if not callable(answer) else answer}
                    self.look_after(steps)

    def every_field(self, part):
        """A wrong value in every place of the answers. In four parts, so they can run at the same time."""
        tried = 0
        for address, steps in list(self.steps_for().items())[part::4]:
            try:
                data = json.loads(self.good[address])
            except ValueError:
                continue  # a page or list that isn't JSON
            ways = spoiled_everywhere(data)
            if address == ITEMS:  # the same thing wrong with all games, as each look-up asks for others
                ways = [*spoiled_everywhere({"response": {"store_items": data["response"]["store_items"][:1]}}),
                        *((where, {"response": {"store_items": [{**now, **{k: i[k] for k in ("appid", "name") if where.partition("=")[0].split()[0] != k}} for i in data["response"]["store_items"]]}})
                          for where, now in spoiled_everywhere(item(1, "Apple")))]
            for where, now in ways:
                with self.subTest(address=address, where=where):
                    self.now = {address: json.dumps(now).encode()}
                    self.look_after(steps)
                tried += 1
        self.assertGreater(tried, 100)

    def test_a_wrong_value_anywhere_1(self):
        self.every_field(0)

    def test_a_wrong_value_anywhere_2(self):
        self.every_field(1)

    def test_a_wrong_value_anywhere_3(self):
        self.every_field(2)

    def test_a_wrong_value_anywhere_4(self):
        self.every_field(3)

    def test_found_before(self):
        """What the random tests found once: (beginning of the address, the answer)."""
        steam, shop = ITEMS, deals.API + "games?ids"
        for address, answer in ((shop, b'{"500": {}}'), (shop, b'{"500": {"cheapestPriceEver": {"price": 1, "date": NaN}, "deals": []}}'), (deals.API + "games", UNREACHED[-1]), (deals.API + "games", UNREACHED[7]),
                                (giveaways.ADDRESS["gamerpower"], UNREACHED[-1]), (giveaways.ADDRESS["epic"], self.good[giveaways.ADDRESS["epic"]].replace(b"Plum", b"\\ud800")),
                                ("https://catalog.gog.com/", b'{"products": [{"title": "Damson", "coverVertical": 1.5}]}'),
                                ("https://api.gog.com/products/prices", self.good["https://api.gog.com/products/prices"].replace(b'"999 USD"', b"null")),
                                (steam, self.good[steam].replace(b'"percent_positive": 90', b'"percent_positive": {}'))):
            with self.subTest(address=address, answer=answer):
                self.now = {address: answer}
                self.look_after(self.STEPS)


class RandomWebsites(Websites):
    CASES = 120

    def test_answers_from_websites(self):
        for n in range(self.CASES):
            rng = random.Random(f"{SEED} websites {n}")
            some = rng.sample(list(self.good), rng.choice((1, 1, 2, 5)))
            self.now = {a: rng.choice(UNREACHED) if rng.random() < .15 else spoil(rng, self.good[a]) for a in some}
            with self.subTest(seed=SEED, n=n, addresses=some):
                self.look_after(self.STEPS)


REAL_UPDATE = saves.update


def longer(minutes=0, seed=None):
    """Run the random tests with new seeds until the time is up or one finds something."""
    global SEED
    until, rounds = time.monotonic() + minutes * 60, 0
    while True:
        SEED = seed or random.SystemRandom().randrange(10**9)
        print(f"Seed {SEED}", flush=True)
        done = unittest.TextTestRunner(verbosity=0).run(unittest.TestSuite(map(unittest.defaultTestLoader.loadTestsFromTestCase, (RandomLaunchers, RandomFiles, RandomWebsites))))
        rounds += 1
        if not done.wasSuccessful():
            sys.exit(f"Found something. Do the same again with: py -m tests.test_damage seed {SEED}")
        if time.monotonic() >= until:
            return print(f"{rounds} rounds, and nothing found.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["seed"]:
        longer(seed=int(sys.argv[2]))
    else:
        longer(float(sys.argv[1]) if sys.argv[1:] else 1)
