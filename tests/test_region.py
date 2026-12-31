"""Prices of the user's own country: which one it is, what the stores are asked, and which currency goes with a price."""
import io
import json
import os
import re
import threading
import time
import unittest
import urllib.error
import urllib.parse

import addons
import app
import datafiles
import giveaways
import gogshop
import region
import reviews
import settings
import store_common
import system
import web
import windows

from . import HOME, Case
from .test_app import AppCase

DLC = {"checked": 5, "name": "Hat", "sold": True, "page": "", "price": [5, 9], "priced": 5, "new": 0, "hidden": False, "unseen": False}


class Prices(unittest.TestCase):
    def test_dollars_are_kept_as_they_always_were(self):
        self.assertEqual((region.tagged(1, 2, "USD"), region.tagged(1, 2, "EUR")), ([1, 2], [1, 2, "EUR"]))

    def test_what_counts_as_a_price(self):
        for value, good in (([1, 2], True), ([1.5, 2, "JPY"], True), ([1], False), ([1, 2, "eur"], False), ([1, 2, "EURO"], False), ([1, 2, None], False), ([1, 2, ["EUR"]], False),
                            ([1, 2, "EUR", 4], False), ([None, 2, "EUR"], False), (["1", 2], False), ("12", False), (None, False)):
            with self.subTest(value):
                self.assertIs(region.is_price(value), good)

    def test_what_windows_says(self):
        self.assertRegex(windows.home_country(), r"^(|[A-Z]{2}|\d{3})$")  # a number stands for a part of the world

    def test_all_the_app_takes_from_windows_is_offered(self):
        """home_country wasn't at first, so no start worked, and no test saw it: they put their own in its place."""
        used = set()
        for name in os.listdir(HOME):
            if name.endswith(".py"):
                with open(os.path.join(HOME, name), encoding="utf-8") as f:
                    used.update(re.findall(r"\bsystem\.([A-Za-z_]+)\b(?<!\.py)", f.read()))
        self.assertIn("home_country", used)
        self.assertEqual(used - set(windows.__all__), set())

    def test_the_table_of_currencies(self):
        for store, listed in region.CURRENCIES.items():
            countries = " ".join(listed.values()).split()
            self.assertEqual((len(countries), set(countries) - set(region.COUNTRIES)), (len(set(countries)), set()), store)
            self.assertTrue(all(c == "" or region.is_currency(c) for c in listed), store)
            for country, (currency, *_) in COUNTRIES.items():
                self.assertIn(country, listed[currency].split())

    def test_the_countries(self):
        self.assertEqual((len(region.COUNTRIES), region.COUNTRIES), (249, sorted(set(region.COUNTRIES))))


class Start(AppCase):
    """Which country is used after a start."""

    def start(self, home, first=False, **saved):
        self.replace(system, "home_country", lambda: home)
        self.replace(app, "quick", {**app.quick, "due": first})
        app.chosen.clear()
        app.chosen.update(saved)
        app.settle_country()
        return region.country(), app.snapshot()["askCountry"]

    def test_the_first_start_takes_the_one_of_windows(self):
        self.assertEqual(self.start("DE", first=True), ("DE", ""))
        self.assertEqual(self.saved("settings.json"), {"country": "DE"})

    def test_someone_who_knows_us_prices_is_asked(self):
        self.assertEqual(self.start("DE"), ("US", "DE"))
        self.assertFalse(os.path.exists(app.CHOSEN))
        app.change_setting({"name": "country", "value": "US"})
        self.assertEqual((region.country(), app.snapshot()["askCountry"]), ("US", ""))
        self.assertEqual(self.start("DE", **self.saved("settings.json")), ("US", ""))  # not asked again

    def test_nothing_changes_in_the_us_or_when_windows_doesnt_say(self):
        for home in ("US", "", "XX", "001", "de"):
            for first in (True, False):
                with self.subTest(home=home, first=first):
                    self.assertEqual(self.start(home, first), ("US", ""))
        self.assertFalse(os.path.exists(app.CHOSEN))

    def test_the_chosen_one_wins(self):
        self.assertEqual((self.start("DE", country="JP"), self.start("DE", first=True, country="US")), (("JP", ""), ("US", "")))

    def test_a_first_start_that_cant_save_still_works(self):
        def full(*args):
            raise datafiles.NotSaved("settings.json", OSError("Disk full"))
        self.replace(app, "save_json", full)
        with self.logged("Disk full"):
            self.assertEqual(self.start("DE", first=True), ("DE", ""))


class Change(AppCase):
    def setUp(self):
        super().setUp()
        self.replace(addons, "table", {"steam": {"1": DLC, "2": {**DLC, "price": [0, 0], "new": 4}, "3": {**DLC, "price": None}}, "gog": {"4": {**DLC, "price": [0, 9, "EUR"], "hidden": True}}})
        epic = {"games": [], "checked": 5.0, "tried": 5.0, "problem": ""}
        self.replace(giveaways, "found", {s: dict(epic) for s in ("epic", "steam", "gamerpower")})

    def test_prices_of_the_country_before_go(self):
        self.assertEqual(app.change_setting({"name": "country", "value": "DE"}), {"settings": {"country": "DE"}})
        self.assertEqual((region.country(), app.load_settings()), ("DE", {"country": "DE"}))
        kept = {store: {n: (f["price"], f["priced"], f["checked"], f["name"], f["hidden"]) for n, f in found.items()} for store, found in addons.table.items()}
        self.assertEqual(kept, {"steam": {"1": (None, 0, 0, "Hat", False), "2": ([0, 0], 5, 0, "Hat", False), "3": (None, 0, 0, "Hat", False)}, "gog": {"4": (None, 0, 0, "Hat", True)}})
        self.assertEqual(self.saved("dlc-names.json")["steam"], addons.table["steam"])
        self.assertEqual({s: f["checked"] for s, f in giveaways.found.items()}, {"epic": 0, "steam": 0, "gamerpower": 5.0})

    def test_the_same_one_again_keeps_them(self):
        app.change_setting({"name": "country", "value": "US"})
        self.assertEqual((addons.table["steam"]["1"], giveaways.found["epic"]["checked"]), (DLC, 5.0))

    def test_only_real_countries(self):
        for wrong in ("XX", "de", "", None, 5, ["DE"], "DEU"):
            with self.subTest(wrong), self.assertRaises(settings.SettingsError):
                app.change_setting({"name": "country", "value": wrong})
        self.assertEqual((region.country(), addons.table["steam"]["1"]), ("US", DLC))

    def test_not_while_dlc_is_looked_up(self):
        busy, done = threading.Event(), threading.Event()

        def look_up():
            with addons.asking:
                busy.set()
                done.wait(10)
        worker = threading.Thread(target=look_up)
        worker.start()
        busy.wait(10)
        try:
            with self.assertRaisesRegex(app.BadRequest, "right now"):
                app.change_setting({"name": "country", "value": "DE"})
        finally:
            done.set()
            worker.join()
        self.assertEqual((region.country(), addons.table["steam"]["1"]), ("US", DLC))

    def test_when_it_cant_be_saved_all_stays(self):
        def full(*args):
            raise datafiles.NotSaved("settings.json", OSError("Disk full"))
        self.replace(datafiles, "place", full)
        with self.assertRaises(datafiles.NotSaved):
            app.change_setting({"name": "country", "value": "DE"})
        self.assertEqual((region.country(), app.chosen, addons.table["steam"]["1"], giveaways.found["epic"]["checked"]), ("US", {}, DLC, 5.0))

    def test_prices_that_arrive_after_a_change_are_dropped(self):
        def ask(numbers):
            region.now["country"] = "DE"
            return {"1": [1, 2]}
        self.replace(addons, "steam_prices", ask)
        self.assertEqual(addons.update_prices(["steam:1"]), {"prices": {}, "problem": ""})
        self.assertEqual(addons.table["steam"]["1"], DLC)

    def test_giveaways_that_arrive_after_a_change_are_asked_again(self):
        def fetch(source):
            region.now["country"] = "DE"
            return {"results_html": ""}
        self.replace(giveaways, "fetch", fetch)
        giveaways.ask("steam")
        self.assertEqual((giveaways.found["steam"]["checked"], giveaways.found["gamerpower"]["checked"]), (0, 5.0))


class Asked(Case):
    """What the stores are asked and what their answers mean."""

    def setUp(self):
        super().setUp()
        self.replace(addons, "currencies", {})
        self.replace(time, "sleep", lambda seconds: None)
        self.replace(web, "urlopen", self.urlopen)
        self.asked, self.steam, self.gog, self.unknown = [], {"620": {"success": True, "data": []}, "220": {"success": False}, "400": {"success": True, "data": {"price_overview": {"currency": "JPY", "initial": 1}}}}, {}, ()
        self.items = [{"appid": 7, "visible": True, "name": "Hat", "best_purchase_option": {"final_price_in_cents": "28000", "original_price_in_cents": "140000"}}, {"appid": 8, "visible": True, "is_free": True}]

    def urlopen(self, request, timeout):
        url = request.full_url
        self.asked.append(url)
        if url.startswith(addons.STEAM_PRICES):
            return io.BytesIO(json.dumps(self.steam).encode())
        if url.startswith(reviews.ITEMS):
            return io.BytesIO(json.dumps({"response": {"store_items": self.items}}).encode())
        where = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        if where["countryCode"][0] in self.unknown:
            raise urllib.error.HTTPError(url, 400, "No", {}, io.BytesIO(b""))
        prices = [{"currency": {"code": c}, "basePrice": usual, "finalPrice": now} for c, usual, now in self.gog]
        return io.BytesIO(json.dumps({"_embedded": {"items": [{"_embedded": {"product": {"id": 9}, "prices": prices}}]}}).encode())

    def test_steam_is_asked_for_the_country_and_once_for_its_currency(self):
        region.now["country"] = "JP"
        for _ in range(2):
            self.assertEqual(addons.steam_prices(["7", "8"]), {"7": [280, 1400, "JPY"], "8": [0, 0]})
        self.assertEqual([u.startswith(addons.STEAM_PRICES) for u in self.asked], [True, False, False])
        self.assertTrue(self.asked[0].endswith("&cc=JP"))
        self.assertIn('"country_code":"JP"', urllib.parse.unquote(self.asked[1]))

    def test_the_us_is_asked_as_before(self):
        self.gog = [("USD", "999 USD", "149 USD")]
        self.assertEqual((addons.steam_prices(["7"])["7"], addons.gog_prices(["9"])), ([280, 1400], {"9": [1.49, 9.99]}))
        self.assertEqual([u.startswith(a) for u, a in zip(self.asked, (reviews.ITEMS, gogshop.PRICES))], [True, True])
        self.assertEqual({s: giveaways.address(s) for s in giveaways.ADDRESS}, giveaways.ADDRESS)

    def test_a_strange_answer_about_the_currency(self):
        region.now["country"] = "JP"
        for answer in ({}, {"620": None}, {"620": {"data": None}}, {"620": {"data": {"price_overview": None}}}, {"620": {"data": {"price_overview": {"currency": 5}}}}, {"620": {"data": {"price_overview": {"currency": "yen"}}}}):
            self.steam = answer
            with self.subTest(answer), self.assertRaisesRegex(reviews.LookupFailed, "which currency"):
                addons.steam_currency("JP")
        self.assertEqual(addons.currencies, {})

    def test_strange_answers_are_told_and_change_nothing(self):
        region.now["country"] = "JP"
        for answer in ([], None, 5, "x", {"620": {"data": {"price_overview": [1]}}}):
            self.steam = answer
            self.replace(addons, "table", {"steam": {"7": DLC}, "gog": {}})
            with self.subTest(answer):
                self.assertIn("Steam", addons.update_prices(["steam:7"])["problem"])
                self.assertEqual(addons.table["steam"]["7"], DLC)

    def test_gogs_own_currency_of_the_country(self):
        """GOG lists them by the alphabet, so the first one isn't always the country's."""
        for country, listed, wanted in (("HU", [("EUR", "605 EUR", "60 EUR"), ("HUF", "219000 HUF", "21900 HUF"), ("USD", "659 USD", "65 USD")], [219, 2190, "HUF"]), ("ZA", [("USD", "675 USD", "675 USD"), ("ZAR", "10900 ZAR", "10900 ZAR")], [109, 109, "ZAR"]),
                                        ("DE", [("EUR", "799 EUR", "119 EUR"), ("USD", "875 USD", "129 USD")], [1.19, 7.99, "EUR"]), ("IN", [("USD", "585 USD", "89 USD")], [.89, 5.85]), ("ID", [("IDR", "123456789900 IDR", "0 IDR")], [0, 1234567899, "IDR"]),
                                        ("DE", [("EUR", None, "119 EUR"), ("Euro", "1 Euro", "1 Euro"), (None, "", "")], [1.19, 1.19, "EUR"])):
            with self.subTest(country=country, listed=listed):
                region.now["country"], self.gog = country, listed
                self.assertEqual(addons.gog_prices(["9"]), {"9": wanted})
                self.assertEqual(self.asked[-1], f"https://api.gog.com/products/prices?countryCode={country}&ids=9")
        self.gog = [("EUR", "1 USD", "1 USD")]
        self.assertEqual(addons.gog_prices(["9"]), {})

    def test_a_country_gog_doesnt_know_gets_us_prices(self):
        region.now["country"], self.gog, self.unknown = "AQ", [("USD", "999 USD", "149 USD")], ("AQ",)
        self.assertEqual(addons.gog_prices(["9"]), {"9": [1.49, 9.99]})
        self.unknown = ("AQ", "US")
        with self.assertRaisesRegex(gogshop.GogError, "error 400"):
            addons.gog_prices(["9"])

    def test_the_wishlist_stays_in_dollars(self):
        region.now["country"], self.gog = "DE", [("EUR", "799 EUR", "119 EUR"), ("USD", "999 USD", "149 USD")]
        self.assertEqual(gogshop.prices(["9"]), {"9": (1.49, 9.99)})
        self.assertTrue(self.asked[0].startswith(gogshop.PRICES))

    def test_giveaways_of_the_country(self):
        region.now["country"] = "DE"
        found = {s: giveaways.address(s) for s in giveaways.ADDRESS}
        self.assertTrue(found["epic"].endswith("?locale=en-US&country=DE&allowCountries=DE"), found["epic"])
        self.assertIn("&cc=de&l=english&", found["steam"])
        self.assertEqual([found[s] for s in ("gamerpower", "items")], [giveaways.ADDRESS[s] for s in ("gamerpower", "items")])


# What the stores answered on 2026-12-31: Steam's currency, and its price for Portal 2, now and usually. GOG's prices for The Witcher, in the order it
# lists them. How Steam writes what a giveaway usually costs. The last two are what Game-Shelf makes of them.
COUNTRIES = {
    "DE": ("EUR", "193", "969", [("EUR", "799 EUR", "119 EUR"), ("USD", "875 USD", "129 USD")], "29,99€", [1.93, 9.69, "EUR"], [1.19, 7.99, "EUR"]),
    "PL": ("PLN", "809", "4049", [("PLN", "2999 PLN", "449 PLN"), ("EUR", "689 EUR", "105 EUR"), ("USD", "759 USD", "115 USD")], "89,99 zł", [8.09, 40.49, "PLN"], [4.49, 29.99, "PLN"]),
    "BR": ("BRL", "679", "3399", [("BRL", "1699 BRL", "255 BRL"), ("USD", "345 USD", "49 USD")], "R$88,99", [6.79, 33.99, "BRL"], [2.55, 16.99, "BRL"]),
    "GB": ("GBP", "163", "819", [("GBP", "699 GBP", "105 GBP"), ("USD", "885 USD", "129 USD"), ("EUR", "805 EUR", "119 EUR")], "£24.99", [1.63, 8.19, "GBP"], [1.05, 6.99, "GBP"]),
    "CA": ("CAD", "249", "1249", [("CAD", "1099 CAD", "165 CAD"), ("USD", "809 USD", "119 USD")], "C$ 38.99", [2.49, 12.49, "CAD"], [1.65, 10.99, "CAD"]),
}


class Countries(AppCase):
    """The countries with the most GOG users, and Canada: all the way from Windows's setting to what the page gets."""

    def setUp(self):
        super().setUp()
        self.replace(addons, "currencies", {})
        self.replace(addons, "table", {"steam": {}, "gog": {}})
        self.replace(addons, "whole", set())
        self.replace(giveaways, "found", {})
        self.replace(time, "sleep", lambda seconds: None)
        self.replace(web, "urlopen", self.urlopen)
        app.games["steam:1"]["dlc"] = store_common.dlc_list({}, [620])
        app.games["gog:3"]["dlc"] = store_common.dlc_list({}, ["gog_9"])
        self.asked = []

    def urlopen(self, request, timeout):
        """As the stores answer in self.country. Any other country, or anything about the user, is an error."""
        parts = urllib.parse.urlsplit(request.full_url)
        host, query = parts.hostname, dict(urllib.parse.parse_qsl(parts.query))
        self.asked.append(host + parts.path)
        currency, now, usual, gog, worth, *_ = COUNTRIES[self.country]
        if host == "store.steampowered.com" and parts.path == "/api/appdetails":
            self.assertEqual(query["cc"], self.country)
            found = {"620": {"success": True, "data": {"price_overview": {"currency": currency, "initial": int(usual), "final": int(now)}}}}
        elif host == "api.steampowered.com":
            wanted = json.loads(query["input_json"])
            self.assertEqual((wanted["context"]["country_code"], wanted["ids"]), (self.country, [{"appid": 620}]))
            found = {"response": {"store_items": [{"appid": 620, "visible": True, "name": "Portal 2", "best_purchase_option": {"final_price_in_cents": now, "original_price_in_cents": usual}}]}}
        elif host == "api.gog.com" and parts.path == "/products/prices":
            self.assertEqual(query, {"countryCode": self.country, "ids": "9"})
            found = {"_embedded": {"items": [{"_embedded": {"product": {"id": 9}, "prices": [{"currency": {"code": c}, "basePrice": u, "finalPrice": n} for c, u, n in gog]}}]}}
        elif host == "api.gog.com":
            self.assertEqual(query, {"ids": "9"})
            found = [{"id": 9, "title": "The Witcher", "slug": "the_witcher"}]
        elif host == "store.steampowered.com":
            self.assertEqual(query["cc"], self.country.lower())
            found = {"results_html": f'<a href="https://store.steampowered.com/app/77/"><span class="title">Pear</span><div data-price-final="0" data-discount="100"><div class="discount_original_price">{worth}</div></div></a>'}
        elif host == "store-site-backend-static.ak.epicgames.com":
            self.assertEqual(query, {"locale": "en-US", "country": self.country, "allowCountries": self.country})
            day = [time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + s)) for s in (-9999, 9999)]
            offers = {"promotionalOffers": [{"promotionalOffers": [{"startDate": day[0], "endDate": day[1], "discountSetting": {"discountPercentage": 0}}]}], "upcomingPromotionalOffers": []}
            found = {"data": {"Catalog": {"searchStore": {"elements": [{"title": "Plum", "productSlug": "plum", "promotions": offers, "price": {"totalPrice": {"originalPrice": 999, "fmtPrice": {"originalPrice": worth}}}}]}}}}
        else:
            self.assertEqual((host, "country" in query or "cc" in query), ("www.gamerpower.com", False))
            found = []
        return io.BytesIO(json.dumps(found).encode())

    def prices(self):
        return {d["name"]: d["price"] for g in app.snapshot()["games"] for d in (g["dlc"] or {}).get("unowned", [])}

    def test_each_country(self):
        for self.country, (*_, worth, steam, gog) in COUNTRIES.items():
            with self.subTest(self.country):
                self.setup_as_new()
                wanted = {"Portal 2": steam, "The Witcher": gog}
                self.assertEqual((region.country(), addons.look_up(app.listed_games())[1], self.prices()), (self.country, "", wanted))
                addons.table["steam"]["620"]["priced"] = addons.table["gog"]["9"]["priced"] = 5
                self.assertEqual(addons.update_prices(["steam:620", "gog:9"])["problem"], "")  # the button
                self.assertEqual(self.prices(), wanted)
                self.assertEqual([(g["title"], g["store"], g["worth"]) for g in giveaways.handle({"action": "check"})["games"]], [("Plum", "epic", worth), ("Pear", "steam", worth)])
                self.assertEqual(self.asked.count("store.steampowered.com/api/appdetails"), 1)
                # The same after a restart, without asking anyone.
                self.asked.clear()
                addons.table.update(steam={}, gog={})
                giveaways.found.clear()
                app.chosen.clear()
                app.chosen.update(app.load_settings())
                app.quick["due"] = False
                app.settle_country()
                addons.load()
                giveaways.load()
                self.assertEqual((region.country(), app.snapshot()["askCountry"], self.prices(), {g["worth"] for g in giveaways.public()["games"]}, self.asked), (self.country, "", wanted, {worth}, []))

    def setup_as_new(self):
        """The first start on a PC where Windows is set to that country."""
        self.replace(system, "home_country", lambda: self.country)
        for kept in (app.chosen, addons.currencies, giveaways.found, self.asked, addons.whole):
            kept.clear()
        addons.table.update(steam={}, gog={})
        app.quick["due"] = True
        app.settle_country()

    def test_from_one_country_to_the_next(self):
        """Someone who overrides Windows's setting, again and again: never a price or currency of the one before."""
        self.country = "DE"
        self.setup_as_new()
        for self.country in ("DE", "PL", "BR", "GB", "CA", "DE"):
            with self.subTest(self.country):
                app.change_setting({"name": "country", "value": self.country})
                self.assertIn(self.prices(), ({}, {"Portal 2": None, "The Witcher": None}))
                self.assertEqual(addons.look_up(app.listed_games())[1], "")
                self.assertEqual(self.prices(), dict(zip(("Portal 2", "The Witcher"), COUNTRIES[self.country][5:])))
