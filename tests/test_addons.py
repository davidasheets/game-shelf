"""The names of DLC that isn't owned: what is asked, kept and shown."""
import json
import time
import unittest
import urllib.parse

import addons
import app
import datafiles
import gogshop
import reviews
import sizes
import store_common
import stores

from .test_app import AppCase


class SteamPrice(unittest.TestCase):
    def test_prices(self):
        for item, wanted in (({"best_purchase_option": {"final_price_in_cents": "499", "original_price_in_cents": "998"}}, [4.99, 9.98]),
                             ({"best_purchase_option": {"final_price_in_cents": "499"}}, [4.99, 4.99]),
                             ({"best_purchase_option": {"final_price_in_cents": "0", "original_price_in_cents": "998"}}, [0, 9.98]),
                             ({"best_purchase_option": {"original_price_in_cents": "998"}}, [0, 9.98]),
                             ({"is_free": True}, [0, 0]), ({}, None)):
            with self.subTest(item=item):
                self.assertEqual(addons.steam_price(item), wanted)


class Dlc(AppCase):
    """Steam's 1 has 11 to 14, of which 11 is owned. GOG's 3 has 31 to 33 and none is owned. Epic's 4 has two."""

    def setUp(self):
        super().setUp()
        self.replace(addons, "table", {"steam": {}, "gog": {}})
        self.replace(addons, "whole", set())
        self.replace(addons, "daily", {"on": False, "checked": 0, "tried": 0})
        self.replace(addons, "state", {"done": 0, "total": 0, "message": "", "error": ""})
        app.games["steam:1"]["dlc"] = store_common.dlc_list({11: "Mine"}, [11, 12, 13, 14])
        app.games["gog:3"]["dlc"] = store_common.dlc_list({}, ["gog_31", "gog_32", "gog_33"])
        app.games["epic:4"] = stores.make_game("epic", "4", "Damson", dlc=store_common.dlc_list({"a": "Extra"}, ["a", "b"]))
        self.steam = [{"appid": 12, "visible": True, "name": " Zebra ", "best_purchase_option": {"final_price_in_cents": "499", "original_price_in_cents": "998"}}, {"appid": 13, "visible": True, "name": "ape", "is_free": True},
                      {"appid": 0, "id": 14, "visible": False, "name": ""}]
        self.gog = [{"id": 31, "title": "Moon", "slug": "moon_pack"}, {"id": 32, "title": "Backer gift", "slug": "../x"}]
        self.prices, self.asked = {"31": (5, 5)}, []
        self.replace(reviews, "fetch", self.ask_steam)
        self.replace(sizes, "fetch", self.ask_gog)
        self.replace(gogshop, "prices", lambda numbers: self.prices)

    def ask_steam(self, url):
        query = json.loads(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["input_json"][0])
        self.asked.append(("steam", [i["appid"] for i in query["ids"]]))
        if isinstance(self.steam, Exception):
            raise self.steam
        return {"response": {"store_items": self.steam}}

    def ask_gog(self, url):
        self.asked.append(("gog", urllib.parse.unquote(url.partition("ids=")[2]).split(",")))
        if isinstance(self.gog, Exception):
            raise self.gog
        return self.gog

    def look_up(self):
        return addons.look_up(app.listed_games())

    def shown(self):
        return {g["id"]: g["dlc"] for g in app.snapshot()["games"] if g["dlc"]}

    def test_before_anything_was_looked_up(self):
        self.assertEqual(self.shown(), {
            "steam:1": {"owned": [{"name": "Mine", "id": "11"}], "total": 4, "unowned": [], "unsold": 0, "unasked": 3},
            "gog:3": {"owned": [], "total": 3, "unowned": [], "unsold": 0, "unasked": 3},
            "epic:4": {"owned": [{"name": "Extra", "id": "a"}], "total": 2, "unowned": [], "unsold": 0, "unasked": 1}})
        self.assertEqual(addons.about(app.listed_games()), {"at": 0, "could": 6, "again": 0, "nothing": 0})

    def test_names_links_and_what_is_not_for_sale(self):
        self.assertEqual(self.look_up(), ("Names are known for 3 DLC you don't own. Another 3 aren't for sale.", ""))
        self.assertEqual(self.asked, [("steam", [12, 13, 14]), ("gog", ["31", "32", "33"])])  # numbers only, and nothing for Epic
        shown = self.shown()
        for d in shown["steam:1"]["unowned"] + shown["gog:3"]["unowned"]:
            self.assertLess(time.time() - d.pop("priced"), 60)
        self.assertEqual(shown["steam:1"], {"owned": [{"name": "Mine", "id": "11"}], "total": 4, "unsold": 1, "unasked": 0,
                                            "unowned": [{"name": "ape", "id": "13", "page": "", "price": [0, 0]}, {"name": "Zebra", "id": "12", "page": "", "price": [4.99, 9.98]}]})
        self.assertEqual(shown["gog:3"], {"owned": [], "total": 3, "unowned": [{"name": "Moon", "id": "31", "page": "moon_pack", "price": [5, 5]}], "unsold": 2, "unasked": 0})
        self.assertEqual(addons.table["gog"]["32"]["page"], "")  # a strange address isn't kept
        about = addons.about(app.listed_games())
        self.assertLess(time.time() - about.pop("at"), 60)
        self.assertEqual(about, {"could": 0, "again": 0, "nothing": 3})

    def test_only_new_and_old_ones_are_asked_again(self):
        self.look_up()
        self.asked.clear()
        self.look_up()
        self.assertEqual(self.asked, [])
        addons.table["steam"]["12"]["checked"] -= addons.KEPT + 1
        app.games["gog:3"]["dlc"] = store_common.dlc_list({}, ["gog_31", "gog_34"])
        about = addons.about(app.listed_games())
        self.assertEqual((about["could"], about["again"]), (1, 1))
        self.look_up()
        self.assertEqual(self.asked, [("steam", [12]), ("gog", ["34"])])

    def test_one_bought_since_is_no_longer_listed_as_unowned(self):
        self.look_up()
        app.games["steam:1"]["dlc"] = store_common.dlc_list({11: "Mine", 12: "Zebra"}, [11, 12, 13, 14])
        shown = self.shown()["steam:1"]
        self.assertEqual(([d["name"] for d in shown["owned"]], [d["name"] for d in shown["unowned"]], shown["unsold"]), (["Mine", "Zebra"], ["ape"], 1))

    def test_a_problem_with_one_store_keeps_the_other(self):
        for wrong, said in ((reviews.LookupFailed("Steam couldn't be reached."), "Steam couldn't be reached."), ("nonsense", "Steam's answer wasn't understood."),
                            ([5], "Steam's answer wasn't understood.")):
            with self.subTest(said=said, wrong=wrong):
                addons.table.update(steam={}, gog={})
                self.steam = wrong
                self.assertEqual(self.look_up()[1], said)
                self.assertEqual((addons.table["steam"], sorted(addons.table["gog"])), ({}, ["31", "32", "33"]))
        for wrong in (None, {}, [{}], [5]):
            with self.subTest(wrong=wrong):
                addons.table.update(steam={}, gog={})
                self.gog = wrong
                self.assertIn("GOG's answer wasn't understood.", self.look_up()[1])
                self.assertEqual(addons.table["gog"], {})

    def test_without_prices_nothing_is_taken_for_unsold(self):
        def fail(numbers):
            raise gogshop.GogError("GOG's prices couldn't be read.")
        self.replace(gogshop, "prices", fail)
        self.assertEqual(self.look_up()[1], "GOG's prices couldn't be read.")
        self.assertEqual(addons.table["gog"], {})

    def test_many_are_asked_in_parts(self):
        app.games["gog:3"]["dlc"] = store_common.dlc_list({}, [f"gog_{n}" for n in range(100, 220)])
        app.games["steam:1"]["dlc"] = store_common.dlc_list({}, range(1000, 1250))
        self.look_up()
        self.assertEqual([(store, len(numbers)) for store, numbers in self.asked], [("steam", 100), ("steam", 100), ("steam", 50), ("gog", 50), ("gog", 50), ("gog", 20)])
        self.assertEqual((addons.state["done"], addons.state["total"]), (6, 6))

    def test_prices_are_updated_and_kept(self):
        self.look_up()
        self.asked.clear()
        for found in addons.table.values():
            for f in found.values():
                f["priced"] = 5
        self.steam = [{"appid": 12, "visible": True, "best_purchase_option": {"final_price_in_cents": "999"}}]  # 13 has none now
        self.prices = {"31": (2, 4)}
        answer = addons.update_prices(["steam:12", "steam:13", "gog:31", "steam:99", "epic:a", "steam:1x", "gog:", 5, None])
        self.assertEqual(({i: p["price"] for i, p in answer["prices"].items()}, answer["problem"]), ({"steam:12": [9.99, 9.99], "steam:13": None, "gog:31": [2, 4]}, ""))
        self.assertEqual(self.asked, [("steam", [12, 13])])  # only known ones, and GOG's go through gogshop.py
        addons.table.update(steam={}, gog={})
        addons.load()
        self.assertEqual([(f["name"], f["price"]) for f in (addons.table["steam"]["12"], addons.table["steam"]["13"], addons.table["gog"]["31"])],
                         [("Zebra", [9.99, 9.99]), ("ape", None), ("Moon", [2, 4])])
        self.assertLess(time.time() - addons.table["steam"]["13"]["priced"], 60)
        self.assertEqual(addons.table["steam"]["14"]["priced"], 5)
        self.asked.clear()
        self.assertEqual((addons.update_prices([]), self.asked), ({"prices": {}, "problem": ""}, []))

    def test_prices_of_one_store_come_without_the_other(self):
        for wrong, said in ((reviews.LookupFailed("Steam couldn't be reached."), "Steam couldn't be reached."), ([5], "Steam's answer wasn't understood."),
                            ([{"appid": 12, "visible": True, "best_purchase_option": {"final_price_in_cents": "x"}}], "Steam's answer wasn't understood.")):
            with self.subTest(wrong=wrong):
                addons.table.update(steam={"12": {"checked": 1, "name": "Zebra", "sold": True, "page": "", "price": [1, 1], "priced": 5, "new": 0, "hidden": False, "unseen": False}},
                                    gog={"31": {"checked": 1, "name": "Moon", "sold": True, "page": "", "price": None, "priced": 0, "new": 0, "hidden": False, "unseen": False}})
                self.steam = wrong
                answer = addons.update_prices(["steam:12", "gog:31"])
                self.assertEqual((list(answer["prices"]), answer["prices"]["gog:31"]["price"], answer["problem"]), (["gog:31"], [5, 5], said))
                self.assertEqual([addons.table["steam"]["12"][k] for k in ("price", "priced")], [[1, 1], 5])  # the old one stays, with its date

    def news(self):
        return {f"{store}:{n}" for store, found in addons.table.items() for n, f in found.items() if f["new"]}

    def test_only_later_ones_are_new_when_always_free(self):
        self.steam = reviews.LookupFailed("Steam couldn't be reached.")
        self.look_up()
        self.assertEqual(addons.whole, {"gog"})
        self.steam = [{"appid": n, "visible": True, "name": f"No. {n}", "is_free": True} for n in (12, 13, 15)]
        self.look_up()  # Steam's first full answer
        self.assertEqual((self.news(), addons.whole), (set(), {"gog", "steam"}))
        app.games["steam:1"]["dlc"] = store_common.dlc_list({}, [11, 12, 13, 14, 15])
        self.look_up()
        self.assertEqual(self.news(), {"steam:15"})
        shown = {d["id"]: d.get("new", 0) for d in self.shown()["steam:1"]["unowned"]}
        self.assertLess(time.time() - shown.pop("15"), 60)
        self.assertEqual(shown, {"12": 0, "13": 0})
        addons.table["steam"]["15"]["new"] = 7
        addons.update_prices(["steam:15", "steam:12"])
        self.assertEqual(addons.table["steam"]["15"]["new"], 7)  # the week goes on
        addons.whole.clear()
        addons.load()
        self.assertEqual((self.news(), addons.whole), ({"steam:15"}, {"gog", "steam"}))
        self.assertEqual(addons.mark(["steam:15", "steam:99", "epic:a", "x", 5], "seen"), {})
        addons.load()
        self.assertEqual(self.news(), set())
        addons.update_prices(["steam:15"])
        self.assertEqual(self.news(), set())  # hidden for good

    def test_what_isnt_for_sale_can_be_ignored(self):
        app.games["steam:1"]["dlc"] = store_common.dlc_list({11: "Mine"}, [11, 12, 14])
        app.games["gog:3"]["dlc"] = store_common.dlc_list({}, [31, 32])
        numbers = lambda: {i: (len(d["owned"]), d["total"], len(d["unowned"]), d["unsold"], d["unasked"]) for i, d in self.shown().items() if i in ("steam:1", "gog:3")}
        self.replace(app, "chosen", {"unsoldDlc": "ignore"})
        self.assertEqual(numbers(), {"steam:1": (1, 3, 0, 0, 2), "gog:3": (0, 2, 0, 0, 2)})  # not looked up yet, so nothing is known
        off = {"checked": 1, "name": "", "sold": False, "page": "", "price": None, "priced": 1, "new": 0, "hidden": False, "unseen": False}
        addons.table["steam"] = {"12": {**off, "name": "Zebra", "sold": True}, "14": off}
        addons.table["gog"] = {"31": off, "32": {**off, "name": "Gone"}}
        self.assertEqual(numbers(), {"steam:1": (1, 2, 1, 0, 0)})  # as if GOG listed none
        for back in ({"unsoldDlc": "show"}, {}):
            app.chosen = back
            self.assertEqual(numbers(), {"steam:1": (1, 3, 1, 1, 0), "gog:3": (0, 2, 0, 2, 0)})

    def test_what_became_free_is_unseen_until_the_page_was_open(self):
        self.look_up()
        unseen = lambda: self.shown()["gog:3"]["unowned"][0].get("unseen", False)
        self.assertFalse(unseen())
        for price, what, wanted in (((0, 5), None, True), ((0, 5), "opened", False), ((0, 0), None, False), ((3, 3), None, False), ((0, 5), None, True),
                                    ((3, 3), None, False), ((0, 0), None, True), ((0, 0), "seen", False), ((3, 3), None, False), ((0, 5), "hide", False), ((0, 5), "show", False)):
            with self.subTest(price=price, what=what):
                self.prices = {"31": price}
                self.assertEqual(self.shown()["gog:3"]["unowned"][0]["id"], "31")
                sent = addons.update_prices(["gog:31"])["prices"]["gog:31"]
                if what:
                    addons.mark(["gog:31"], what)
                else:
                    self.assertEqual(sent["unseen"], wanted)
                addons.load()
                self.assertEqual(unseen(), wanted)

    def test_hiding_lasts_until_it_costs_money(self):
        self.look_up()
        hidden = lambda: [d.get("hidden", False) for d in self.shown()["gog:3"]["unowned"]]
        for price, wanted in (((0, 5), True), ((0, 0), True), ((3, 3), False), ((0, 5), False)):
            with self.subTest(price=price):
                if wanted:
                    addons.mark(["gog:31"], "hide")
                self.prices = {"31": price}
                addons.update_prices(["gog:31"])
                addons.load()
                self.assertEqual((hidden(), self.news()), ([wanted], set()))
        addons.mark(["gog:31"], "hide")
        addons.mark(["gog:31"], "show")
        self.assertEqual(hidden(), [False])

    def test_one_that_becomes_always_free_is_new(self):
        self.look_up()
        self.prices = {"31": (0, 5)}
        self.assertEqual(addons.update_prices(["gog:31"])["prices"]["gog:31"]["new"], 0)  # only for now
        self.prices = {"31": (0, 0)}
        self.assertGreater(addons.update_prices(["gog:31"])["prices"]["gog:31"]["new"], 0)
        self.prices = {"31": (3, 3)}
        addons.update_prices(["gog:31"])
        self.assertEqual(self.news(), set())
        addons.table["gog"]["31"].update(price=None, priced=0)  # its price was never asked for before
        self.prices = {"31": (0, 0)}
        addons.update_prices(["gog:31"])
        self.assertEqual(self.news(), set())

    def day(self, **body):
        return addons.handle_daily(body, app.listed_games)

    def test_the_daily_check_is_off_until_turned_on(self):
        self.assertEqual((self.day(), self.day(action="check"), self.asked), ({"on": False, "due": False}, {"on": False, "due": False}, []))
        self.assertEqual(self.day(action="turn", on="yes"), {"on": False, "due": False})
        self.assertEqual(self.day(action="turn", on=True), {"on": True, "due": True})
        addons.daily.update(on=False)
        addons.load()
        self.assertTrue(addons.daily["on"])  # kept

    def test_the_daily_check_updates_prices_and_finds_new_dlc_once_a_day(self):
        self.look_up()
        self.day(action="turn", on=True)
        app.games["steam:1"]["dlc"] = store_common.dlc_list({11: "Mine"}, [11, 12, 13, 14, 15])
        self.steam.append({"appid": 15, "visible": True, "name": "Fresh", "is_free": True})
        for f in addons.table["steam"].values():
            f["priced"] -= 86400
        self.asked.clear()
        self.assertEqual(self.day(action="check"), {"on": True, "due": False})
        self.assertEqual(self.asked, [("steam", [15]), ("steam", [12, 13])])  # not 14, which isn't for sale, nor GOG's, asked for today already
        self.assertEqual(self.news(), {"steam:15"})
        self.assertEqual([n for n, f in addons.table["steam"].items() if f["unseen"]], ["15"])
        self.asked.clear()
        self.day(action="check")
        self.assertEqual(self.asked, [])
        addons.load()
        self.assertFalse(addons.is_due())
        addons.daily.update(checked=time.time() - 86400, tried=time.time() - 86400)
        self.assertTrue(addons.is_due())

    def test_a_daily_check_that_failed_is_tried_again_an_hour_later(self):
        self.day(action="turn", on=True)
        works, self.steam = self.steam, reviews.LookupFailed("Steam couldn't be reached.")
        self.assertEqual(self.day(action="check"), {"on": True, "due": False})
        self.assertEqual((addons.daily["checked"], sorted(addons.table["gog"])), (0, ["31", "32", "33"]))
        addons.daily["tried"] -= 3601
        self.assertTrue(addons.is_due())
        self.steam = works
        self.day(action="check")
        self.assertGreater(addons.daily["checked"], 0)

    def test_games_that_are_gone_are_left_out(self):
        app.games["steam:1"]["gone"] = app.games["gog:3"]["gone"] = True
        self.assertEqual(self.look_up(), ("Your Steam and GOG games have no DLC that you don't own.", ""))
        self.assertEqual(self.asked, [])

    def test_it_is_kept(self):
        self.look_up()
        before = json.loads(json.dumps(addons.table))
        addons.table.update(steam={}, gog={})
        addons.load()
        self.assertEqual((addons.table, datafiles.FORMATS["dlc-names.json"]), (before, 1))

    def test_a_library_kept_from_before_has_no_numbers_yet(self):
        old = {"owned": [{"name": "Mine", "id": "11"}], "total": 4}
        game = stores.from_file({**app.games["steam:1"], "dlc": old}, "1")
        self.assertEqual(game["dlc"], old)
        app.games["steam:1"] = game
        self.assertEqual(self.shown()["steam:1"]["unasked"], 3)
        self.assertNotIn("steam", dict(self.asked))
