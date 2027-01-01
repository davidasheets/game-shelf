"""The wishlist outside the US: Steam's and GOG's prices there, kept apart from CheapShark's US dollars."""
import io
import json
import urllib.error
import urllib.parse
from unittest import mock

import addons
import deals
import gogshop
import region
import reviews
import saves
import web
import wishlists

from . import Case


class LocalWishlist(Case):
    def setUp(self):
        super().setUp()
        region.now["country"] = "DE"
        self.replace(deals, "wishes", [])
        change = mock.patch.dict(deals.settings, dropped=[], off=0, daily=False, lastDay="", waitUntil=0, stores={"1": "Steam", "3": "Humble"}, storesAt=9e9)
        change.start()
        self.addCleanup(change.stop)
        self.addCleanup(deals.offered.clear)
        self.replace(addons, "currencies", {})
        self.replace(deals.time, "sleep", lambda seconds: None)
        self.replace(saves, "table", {"games": {"Portal 2": {"ids": ["steam:620", "gog:6"]}}})
        self.replace(saves, "by_id", {"steam:620": "Portal 2", "gog:6": "Portal 2"})
        self.replace(saves, "by_title", {})
        self.on = False
        self.replace(deals, "cheapshark_wanted", lambda: self.on)
        self.replace(web, "urlopen", self.urlopen)
        self.steam = {"620": (193, 969), "70": (819, 819)}  # in cents
        self.gog = {"6": [("EUR", 149, 799), ("USD", 129, 875)], "5": [("USD", 200, 400), ("EUR", 180, 360)]}
        self.currency, self.broken, self.asked, self.during = "EUR", (), [], None
        self.add("steam:620", "Portal 2", steam="620")
        self.add("steam:70", "Half-Life", steam="70")
        self.add("gog:5", "Moon", gog="5")
        self.add("steam:9", "Gone", steam="9")

    def add(self, number, title, **more):
        deals.wishes.append({**deals.blank(), "id": number, "title": title, "from": [number.split(":")[0]], **more})

    def urlopen(self, request, timeout):
        url = request.full_url
        self.asked.append(url)
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        who = "shark" if url.startswith(deals.API) else "gog" if ".gog.com/" in url else "steam"
        if who in self.broken:
            raise urllib.error.HTTPError(url, 404, "no", {}, io.BytesIO(b"no"))
        if url.startswith(addons.STEAM_PRICES):
            found = {"620": {"data": {"price_overview": {"currency": self.currency}}}}
        elif url.startswith(reviews.ITEMS):
            wanted = json.loads(query["input_json"])
            self.assertEqual(wanted["context"]["country_code"], region.country())
            found = {"response": {"store_items": [{"appid": i["appid"], "visible": True, "best_purchase_option": dict(zip(("final_price_in_cents", "original_price_in_cents"), self.steam[str(i["appid"])]))}
                                                  for i in wanted["ids"] if str(i["appid"]) in self.steam]}}
        elif url.startswith(deals.STEAM_SEARCH):
            found = {"items": [{"type": "app", "name": "Portal 2", "id": 620, "price": {"currency": "EUR", "initial": 969, "final": 193}, "tiny_image": "https://x/a.jpg"},
                               {"type": "app", "name": "Portal Soon", "id": 71}, {"type": "bundle", "name": "Portal Bundle", "id": 8}]}
        elif url.startswith(gogshop.SEARCH):
            found = {"products": [{"id": "6", "title": "PORTAL 2", "slug": "portal_2", "coverHorizontal": "https://images.gog-statics.com/ab.png"}, {"id": "5", "title": "Port Royale 2", "slug": "x"},
                                  {"id": "7", "title": "Portal 2 Art", "slug": "../x", "coverHorizontal": "javascript:x"}]}
        elif url.startswith(gogshop.PRODUCTS):
            found = [{"id": int(n), "slug": "page_" + n} for n in query["ids"].split(",")]
        elif who == "gog":
            self.assertEqual(query["countryCode"], region.country())
            found = {"_embedded": {"items": [{"_embedded": {"product": {"id": int(n)}, "prices": [{"currency": {"code": c}, "basePrice": f"{usual} {c}", "finalPrice": f"{now} {c}"} for c, now, usual in self.gog[n]]}}
                                             for n in query["ids"].split(",") if n in self.gog]}}
        elif url.startswith(deals.API + "deals"):
            found = [{"gameID": "36", "steamAppID": "620"}]
        elif "ids" in query:
            found = {"36": {"cheapestPriceEver": {"price": "0.99", "date": 5}, "deals": [{"storeID": "3", "dealID": "abc", "price": "1.00", "retailPrice": "9.99"}]}}
        else:
            found = []
        if self.during:
            self.during()
        return io.BytesIO(json.dumps(found).encode())

    def ask(self, action, **body):
        return deals.handle({"action": action, **body})

    def shown(self, now):
        return {g["title"]: [(d["store"], d["price"], d.get("currency")) for d in g["deals"]] for g in now["games"]}

    def to_shark(self):
        return [u for u in self.asked if "cheapshark" in u]

    LOCAL = {"Portal 2": [("GOG", 1.49, "EUR"), ("Steam", 1.93, "EUR")], "Half-Life": [("Steam", 8.19, "EUR")], "Moon": [("GOG", 1.8, "EUR")], "Gone": []}

    def test_steam_and_gog_are_asked_and_cheapshark_is_not(self):
        now = self.ask("check", all=True)
        self.assertEqual((self.shown(now), self.to_shark()), (self.LOCAL, []))
        self.assertEqual((now["view"], now["both"], now["left"], deals.settings["lastDay"]), ("local", False, 0, deals.today()))
        self.assertTrue(all(g["checked"] for g in now["games"]))
        self.assertEqual([d["link"] for d in now["games"][0]["deals"]], ["https://www.gog.com/en/game/page_6", "https://store.steampowered.com/app/620"])
        kept = [dict(w) for w in deals.wishes]
        deals.wishes.clear()
        deals.load()
        self.assertEqual(deals.wishes, kept)

    def test_one_game_asks_for_that_game(self):
        now = self.ask("check", id="gog:5")
        self.assertEqual(self.shown(now), {**dict.fromkeys(self.LOCAL, []), "Moon": self.LOCAL["Moon"]})
        self.assertFalse([u for u in self.asked if "steam" in u])

    def test_both_are_kept_when_cheapshark_is_turned_on(self):
        self.on = True
        now = self.ask("check", all=True)
        self.assertEqual((self.shown(now), now["both"], now["games"][0]["low"]), (self.LOCAL, True, None))
        dollars = self.ask("list", view="us")
        self.assertEqual(self.shown(dollars)["Moon"], [])  # GOG's own US price isn't one of CheapShark's deals
        self.assertEqual((self.shown(dollars)["Portal 2"], dollars["view"], dollars["games"][0]["low"]), ([("Humble", 1.0, None)], "us", [0.99, 5]))
        self.ask("want", id="steam:620", want=1.5, currency="EUR")
        self.ask("want", id="steam:620", want=0.5, view="us")
        self.assertEqual([(g["want"], g["told"]) for g in (self.ask("list")["games"][0], self.ask("list", view="us")["games"][0])], [(1.5, True), (0.5, False)])
        self.on = False  # the dollars aren't shown any more, and come back with the setting
        self.assertEqual(self.ask("list", view="us")["view"], "local")
        self.on = True
        self.assertEqual(self.shown(self.ask("list", view="us"))["Portal 2"], [("Humble", 1.0, None)])

    def test_the_us_has_only_cheapshark(self):
        region.now["country"] = "US"
        now = self.ask("check", all=True, view="local")
        self.assertEqual((now["view"], "both" in now, self.shown(now)["Portal 2"], self.shown(now)["Moon"]), ("us", False, [("Humble", 1.0, None)], [("GOG", 2.0, None)]))
        self.assertFalse([w for w in deals.wishes if w["localDeals"] or w["localAt"]])

    def test_only_prices_in_the_same_currency_are_compared(self):
        region.now["country"], self.currency = "TR", "USD"
        self.gog["6"] = [("TRY", 4900, 9800), ("USD", 129, 875)]
        now = self.ask("check", all=True)
        self.assertEqual(self.shown(now)["Portal 2"], [("GOG", 49.0, "TRY"), ("Steam", 1.93, "USD")])
        for want, currency, hit in ((5, "USD", True), (5, "TRY", False), (50, "TRY", True), (1, "USD", False), (100, "EUR", False)):
            with self.subTest(want=want, currency=currency):
                game = self.ask("want", id="steam:620", want=want, currency=currency)["games"][0]
                self.assertEqual((game["want"], game["wantIn"] or "USD", game["told"]), (want, currency, hit))

    def test_another_country_shows_nothing_of_the_one_before(self):
        self.ask("check", all=True)
        self.ask("want", id="steam:620", want=5, currency="EUR")
        region.now["country"] = "PL"
        now = self.ask("list")
        self.assertEqual((set(map(tuple, self.shown(now).values())), {g["checked"] for g in now["games"]}), ({()}, {0}))
        self.assertEqual((now["games"][0]["want"], now["games"][0]["wantIn"]), (5, "EUR"))
        self.currency, self.gog["6"] = "PLN", [("PLN", 449, 2999)]
        self.assertFalse(self.ask("check", all=True)["games"][0]["told"])  # 4.49 zloty isn't under 5 euros as far as Game-Shelf can tell

    def test_a_country_changed_during_a_check_gets_no_wrong_prices(self):
        self.during = lambda: region.now.update(country="PL")
        with self.assertRaisesRegex(deals.DealsError, "country was changed"):
            self.ask("check", id="gog:5")
        self.assertFalse([w for w in deals.wishes if w["localDeals"] or w["localIn"]])

    def test_a_store_that_does_not_answer_keeps_its_last_price(self):
        self.ask("check", all=True)
        self.broken, self.gog["6"] = ("steam",), [("EUR", 99, 799)]
        with self.assertRaisesRegex(deals.DealsError, "^Steam answered with error 404.$"):
            self.ask("check", all=True)
        self.assertEqual(self.shown(self.ask("list"))["Portal 2"], [("GOG", 0.99, "EUR"), ("Steam", 1.93, "EUR")])
        self.broken = ("steam", "gog")
        with self.assertRaisesRegex(deals.DealsError, "Steam.*GOG"):
            self.ask("check", all=True)
        self.assertEqual(len(self.shown(self.ask("list"))["Portal 2"]), 2)

    def test_local_prices_come_while_cheapshark_does_not_answer(self):
        self.on, self.broken = True, ("shark",)
        with self.assertRaisesRegex(deals.DealsError, "CheapShark"):
            self.ask("check", all=True)
        self.assertEqual(self.shown(self.ask("list")), self.LOCAL)

    def test_a_country_where_steam_sells_nothing(self):
        self.currency, self.steam = None, {}
        now = self.ask("check", all=True)
        self.assertEqual(self.shown(now), {"Portal 2": self.LOCAL["Portal 2"][:1], "Half-Life": [], "Moon": self.LOCAL["Moon"], "Gone": []})
        self.steam["70"] = (0, 0)
        self.assertEqual(self.shown(self.ask("check", all=True))["Half-Life"], [])
        self.steam["70"] = (819, 819)
        with self.assertRaisesRegex(deals.DealsError, "which currency"):
            self.ask("check", all=True)

    def test_strange_answers_are_a_plain_failure(self):
        for answer in (b"[]", b"5", b"null", b'{"response": {"store_items": [5]}}', b'{"_embedded": 5}', b'{"items": [5], "products": [5]}'):
            self.replace(web, "urlopen", lambda request, timeout, answer=answer: io.BytesIO(answer))
            with self.subTest(answer), self.logged("Error"):
                with self.assertRaises(deals.DealsError):
                    self.ask("check", all=True)
                with self.assertRaises(deals.DealsError):
                    self.ask("search", text="Portal")

    def test_search_finds_games_at_both_stores(self):
        found = self.ask("search", text="portal 2")
        self.assertEqual([(g["id"], g["title"], g["cheapest"], g["currency"]) for g in found["found"]],
                         [("own:steam:620", "Portal 2", 1.49, "EUR"), ("own:gog:7", "Portal 2 Art", None, ""), ("own:steam:71", "Portal Soon", None, "")])
        self.assertEqual((found["found"][1]["thumb"], found["problem"], self.to_shark()), ("", "", []))
        self.broken = ("gog",)
        self.assertEqual((len(self.ask("search", text="portal 2")["found"]), self.ask("search", text="portal 2")["problem"]), (2, "GOG couldn't search (error 404). Try again later."))
        with self.logged("Error"), self.assertRaises(deals.DealsError):
            self.ask("search", text="\ud800\ud800")
        with self.assertRaisesRegex(deals.DealsError, "two letters"):
            self.ask("search", text=" x ")

    def test_a_found_game_is_added_once_and_stays(self):
        self.ask("search", text="portal 2")
        with self.assertRaisesRegex(deals.DealsError, "already"):
            self.ask("add", id="own:steam:620")
        deals.wishes.clear()
        game = self.ask("add", id="own:steam:620")["games"][0]
        self.assertEqual((game["id"], game["steam"], game["page"], deals.wishes[0]["gog"]), ("own:steam:620", "620", "https://www.gog.com/en/game/portal_2", "6"))
        with self.assertRaisesRegex(deals.DealsError, "already"):
            self.ask("add", id="own:steam:620")
        one = {"number": "620", "title": "Portal 2", "thumb": "", "added": 0}
        deals.bring_in("steam", [one], {"620"})
        deals.bring_in("steam", [], {"1"})  # taken off there, but it was added by hand
        self.assertEqual([(w["id"], w["from"]) for w in deals.wishes], [("own:steam:620", [])])

    def test_a_price_to_wait_for_keeps_a_game_gone_from_its_store(self):
        self.ask("want", id="steam:70", want=5, currency="EUR")
        self.assertEqual(deals.bring_in("steam", [], {"1"})["gone"], 2)
        self.assertEqual([w["id"] for w in deals.wishes], ["steam:70", "gog:5"])

    def test_the_news_of_both_views(self):
        self.on = True
        self.ask("check", all=True)
        self.ask("off", percent=50)
        for w in deals.wishes:
            w["told"] = w["localTold"] = False
        self.assertEqual([(n["title"], n["price"], n["currency"], n["off"]) for n in self.ask("list", view="us")["otherNews"]], [("Portal 2", 1.49, "EUR", 81), ("Moon", 1.8, "EUR", 50)])
        self.assertEqual(self.ask("list")["otherNews"], [])  # the percentage doesn't count for US deals here
        deals.wishes[0]["want"] = 2
        self.assertEqual([(n["store"], n["want"]) for n in self.ask("list")["otherNews"]], [("Humble", 2)])
        self.ask("told", ids=["steam:620", "gog:5"])
        self.assertEqual((self.ask("list")["otherNews"], self.ask("list", view="us")["otherNews"]), ([], []))

    def test_the_daily_check(self):
        self.ask("daily", on=True)
        self.assertEqual((self.shown(self.ask("daily-check")), self.to_shark()), (self.LOCAL, []))
        self.asked.clear()
        self.ask("daily-check")
        self.assertEqual(self.asked, [])

    def test_prices_come_along_with_a_store_wishlist(self):
        self.replace(wishlists, "accounts", lambda: {"steam": ("1", "Me"), "gog": ("", "")})
        self.replace(wishlists, "READ", {"steam": lambda who: ([{"number": "70", "title": "Half-Life", "thumb": "", "added": 0}], {"70", "620", "9"})})
        now = wishlists.handle({"action": "bring", "store": "steam"})
        self.assertEqual((self.shown(now), self.to_shark()), (self.LOCAL, []))
        self.asked.clear()
        wishlists.handle({"action": "bring", "store": "steam"})
        self.assertEqual(self.asked, [])  # nothing is missing any more

    def test_yen_can_be_waited_for(self):
        for want, kept in ((15000, 15000), ("", None), (-1, None), ("x", None), (1e10, None)):
            self.assertEqual(self.ask("want", id="steam:70", want=want, currency="JPY")["games"][1]["want"], kept)
        self.assertEqual(self.ask("want", id="steam:70", want=5, currency="bad")["games"][1]["wantIn"], "")

    def test_gog_numbers_only_where_the_name_is_the_same(self):
        self.assertEqual(gogshop.gog_numbers([("620", "PORTAL 2™"), ("620", "Portal 2 Soundtrack"), ("1", "Other")]), {"620": "6"})
