"""Bringing in the wishlists kept at Steam and GOG. Both, and CheapShark, are made up here."""
import contextlib
import io
import json
import urllib.error
import urllib.parse
from unittest import mock

import deals
import gogshop
import saves
import stores
import wishlists

from . import Case


class GogShop(Case):
    def test_steam_numbers_only_where_the_name_is_the_same(self):
        table = {"games": {"Rim": {"ids": ["steam:1", "gog:10"]}, "Two": {"ids": ["steam:2", "steam:3"]}, "Bare": {"ids": []}}}
        self.replace(saves, "table", table)
        self.replace(saves, "by_id", {"gog:10": "Rim", "gog:11": "Rim", "gog:14": "Rim", "steam:9": "Bare"})
        self.replace(saves, "by_title", {saves.title_key(t): t for t in table["games"]})
        asked = [("10", "RIM™"), ("11", "Rim - Biology"), ("12", "Two"), ("13", "Unknown"), ("14", "Bare")]
        self.assertEqual(gogshop.steam_numbers(asked), {"10": "1", "14": "9"})
        self.replace(saves, "table", {"games": {}})
        self.replace(saves, "by_id", {})
        self.replace(saves, "by_title", {})
        self.assertEqual(gogshop.steam_numbers(asked), {})

    def test_prices(self):
        asked = []

        def answer(request, timeout):
            asked.append(request.full_url)
            return io.BytesIO(self.answer)
        self.replace(gogshop.web, "urlopen", answer)
        one = lambda n, code, base, final: {"_embedded": {"product": {"id": n}, "prices": [{"currency": {"code": code}, "basePrice": base, "finalPrice": final}]}}
        self.answer = json.dumps({"_embedded": {"items": [one(1, "USD", "999 USD", "149 USD"), one(2, "EUR", "9 EUR", "1 EUR"), one(3, "USD", None, "0 USD"), one(4, "USD", "x", "-5 USD")]}}).encode()
        self.assertEqual(gogshop.prices(["1", "2", "3", "4"]), {"1": (1.49, 9.99), "3": (0.0, None)})
        gogshop.prices([str(n) for n in range(120)])
        self.assertEqual(len(asked), 4)
        for self.answer in (b"[]", b"5", b"<html>", b'{"_embedded": {"items": [5]}}', b'{"_embedded": {"items": [{"_embedded": {"prices": [{"finalPrice": "1 USD"}]}}]}}'):
            with self.subTest(answer=self.answer), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(gogshop.GogError):
                gogshop.prices(["1"])


class Wishlists(Case):
    def setUp(self):
        super().setUp()
        self.replace(deals, "wishes", [])
        change = mock.patch.dict(deals.settings, dropped=[])
        change.start()
        self.addCleanup(change.stop)
        self.replace(wishlists, "accounts", lambda: {"steam": ("123", "Me"), "gog": ("Me & you", "Me & you")})
        self.gog_page = '<b>Wishlisted by</b> <span class="user" gog-user="456">'
        self.steam = {620: "Portal 2", 70: "Half-Life"}
        self.gog = [{"id": 5, "title": "Moon", "image": "//images-1.gog-statics.com/abc"}, {"id": 6, "title": "PORTAL 2", "image": None}]
        self.asked, self.broken, self.no_prices, self.priced, self.no_pages, self.paged = [], None, False, [], False, []
        self.wiki = {}
        self.replace(wishlists.gogshop, "steam_numbers", lambda games: {n: self.wiki[n] for n, _ in games if n in self.wiki})
        self.replace(wishlists.web, "urlopen", self.urlopen)
        self.shark, self.lookups = [{"gameID": "36", "steamAppID": "620", "external": "Portal 2"}], []
        self.real_fetch = deals.fetch
        self.replace(deals, "fetch", self.fetch)

    def urlopen(self, request, timeout):
        url = request.full_url
        self.asked.append(url)
        self.assertEqual(dict(request.header_items()), {"User-agent": "game-shelf"})
        if self.broken:
            raise self.broken
        if url.startswith(wishlists.STEAM):
            found = {"response": {"items": [{"appid": n, "date_added": 1000 + n} for n in self.steam]} if self.steam else {}}
        elif url.startswith(wishlists.NAMES):
            wanted = json.loads(urllib.parse.unquote(url.removeprefix(wishlists.NAMES)))
            found = {"response": {"store_items": [{"appid": i["appid"], "name": self.steam[i["appid"]], "assets": {"asset_url_format": f"steam/apps/{i['appid']}/${{FILENAME}}?t=1", "small_capsule": "a.jpg"}}
                                                  if self.steam[i["appid"]] else {"appid": 0, "success": 15} for i in wanted["ids"]]}}
        elif url.startswith(wishlists.gogshop.PRICES):
            if self.no_prices:
                raise OSError("no")
            numbers = urllib.parse.unquote(url.removeprefix(wishlists.gogshop.PRICES)).split(",")
            self.priced.append(numbers)
            found = {"_embedded": {"items": [{"_embedded": {"product": {"id": int(n)}, "prices": [{"currency": {"code": "USD"}, "basePrice": "999 USD", "finalPrice": f"{n}49 USD"}]}}
                                             for n in numbers if n != "6"]}}
        elif url.startswith(wishlists.gogshop.PRODUCTS):
            self.paged.append(urllib.parse.unquote(url.removeprefix(wishlists.gogshop.PRODUCTS)).split(","))
            if self.no_pages:
                raise OSError("no")
            found = [{"id": int(n), "slug": {"5": "moon_game", "6": "../x"}.get(n)} for n in self.paged[-1]]
        elif url.startswith("https://www.gog.com/"):
            return io.BytesIO(self.gog_page.encode())
        else:
            page = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["page"][0])
            found = {"totalPages": max(1, -(-len(self.gog) // 2)), "products": self.gog[page * 2 - 2:page * 2]}
        return io.BytesIO(json.dumps(found).encode())

    def fetch(self, path, **query):
        self.lookups.append(query)
        if path == "stores":
            return []
        if "ids" in query:
            return {i: {"deals": []} for i in query["ids"].split(",")}
        if path == "deals":
            self.assertEqual((query["storeID"], query["pageSize"]), (1, 60))
            return [r for r in self.shark if r["steamAppID"] in query["steamAppID"].split(",")]
        return [r for r in self.shark if r["steamAppID"] == query.get("steamAppID") or r["external"] == query.get("title")]

    def bring(self, store, **more):
        found = wishlists.handle({"action": "bring", "store": store, **more})
        return {k: found[k] for k in ("new", "already", "leftOut", "gone", "full")}

    def here(self):
        return {w["id"]: (w["title"], w["from"]) for w in deals.wishes}

    def test_both_lists_become_one(self):
        self.assertEqual(self.bring("steam"), {"new": ["steam:620", "steam:70"], "already": 0, "leftOut": 0, "gone": 0, "full": 0})
        self.assertEqual(self.bring("gog"), {"new": ["gog:5"], "already": 1, "leftOut": 0, "gone": 0, "full": 0})
        self.assertEqual(self.here(), {"steam:620": ("Portal 2", ["gog", "steam"]), "steam:70": ("Half-Life", ["steam"]), "gog:5": ("Moon", ["gog"])})
        self.assertEqual([w["thumb"] for w in deals.wishes][1:], [wishlists.PICTURES + "steam/apps/70/a.jpg?t=1", "https://images-1.gog-statics.com/abc_196.jpg"])
        self.assertEqual(deals.wishes[0]["added"], 1620)
        self.assertEqual(self.bring("steam")["new"], [])
        self.assertEqual((len(deals.wishes), self.lookups), (3, []))  # and CheapShark wasn't asked anything
        kept = [dict(w) for w in deals.wishes]
        deals.wishes.clear()
        deals.load()
        self.assertEqual(deals.wishes, kept)

    def test_the_account_number_goes_to_its_own_store_alone(self):
        self.bring("steam")
        self.assertEqual([u.startswith("https://api.steampowered.com/") for u in self.asked], [True, True])
        self.assertIn("steamid=76561197960265851", self.asked[0])
        self.assertNotIn("76561197960265851", self.asked[1])
        self.asked.clear()
        self.bring("gog")
        self.assertEqual((self.asked[0], len(self.asked)), ("https://www.gog.com/u/Me%20%26%20you/wishlist", 4))
        self.assertEqual([("Me" in u, "456" in u) for u in self.asked[2:]], [(False, False)] * 2)
        self.assertTrue(self.asked[1].startswith("https://embed.gog.com/public_wishlist/456/"))

    def test_a_gog_page_without_a_list_says_what_to_do(self):
        self.gog_page = "<p>This user's wishlist is not public.</p>"
        with self.assertRaisesRegex(wishlists.WishlistError, "everyone see"):
            self.bring("gog")
        self.assertEqual(len(self.asked), 1)

    def test_the_accounts_come_from_the_stores(self):
        self.doCleanups()
        self.replace(stores, "account", lambda store: {"steam": ("123", "S"), "gog": ("46988214719780000", "G")}[store])
        self.assertEqual(wishlists.accounts(), {"steam": ("123", "S"), "gog": ("G", "G")})
        self.replace(stores, "account", lambda store: ("", ""))
        self.assertEqual(wishlists.accounts(), {"steam": ("", ""), "gog": ("", "")})

    def test_every_page_of_gog_is_read(self):
        self.gog = [{"id": n, "title": f"Game {n}", "image": None} for n in range(1, 6)]
        self.assertEqual((len(self.bring("gog")["new"]), len(self.asked)), (5, 6))

    def test_taken_off_there_goes_here_too(self):
        self.bring("steam")
        deals.handle({"action": "want", "id": "steam:70", "want": 5})
        self.steam = {400: "Portal"}
        self.assertEqual(self.bring("steam")["gone"], 1)
        self.assertEqual(self.here(), {"steam:70": ("Half-Life", []), "steam:400": ("Portal", ["steam"])})  # one has a price to wait for

    def test_taken_off_here_stays_off(self):
        self.bring("steam")
        deals.handle({"action": "remove", "id": "steam:70"})
        found = self.bring("steam")
        self.assertEqual((found["leftOut"], found["new"], list(self.here())), (1, [], ["steam:620"]))
        self.steam.pop(70)
        self.bring("steam")
        self.assertEqual(deals.settings["dropped"], [])  # it may come back once it's wished for again

    def test_what_was_removed_here_comes_back_only_when_asked(self):
        self.bring("steam")
        self.bring("gog")
        deals.handle({"action": "remove", "id": "steam:620"})  # on both lists
        self.assertEqual(deals.settings["dropped"], ["gog:6", "steam:620"])
        self.assertEqual((self.bring("steam", again=False)["leftOut"], self.bring("steam", again="yes")["leftOut"]), (1, 1))
        found = self.bring("steam", again=True)
        self.assertEqual((found["new"], found["leftOut"], deals.settings["dropped"]), (["steam:620"], 0, ["gog:6"]))
        self.assertEqual(self.bring("gog")["leftOut"], 1)
        self.assertEqual(self.bring("gog", again=True)["already"], 2)
        self.assertEqual((self.here()["steam:620"], deals.settings["dropped"]), (("Portal 2", ["gog", "steam"]), []))
        self.assertEqual(self.bring("steam")["leftOut"], 0)  # and it stays
        deals.handle({"action": "remove", "id": "steam:70"})
        with mock.patch.object(deals, "MOST_BROUGHT", 2):
            self.assertEqual(self.bring("steam", again=True)["full"], 1)
        self.assertEqual(deals.settings["dropped"], ["steam:70"])  # it didn't come back, so that's still known

    def test_a_list_that_is_hidden_changes_nothing(self):
        self.bring("steam")
        self.bring("gog")
        before = self.here()
        self.steam = {}
        with self.assertRaisesRegex(wishlists.WishlistError, "isn't public"):
            self.bring("steam")
        for error, words in ((urllib.error.HTTPError("u", 404, "x", {}, None), "everyone see"), (urllib.error.HTTPError("u", 500, "x", {}, None), "error 500"), (OSError("no"), "couldn't be reached")):
            self.broken = error
            self.addCleanup(getattr(error, "close", lambda: None))
            with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaisesRegex(wishlists.WishlistError, words):
                self.bring("gog")
            self.assertNotIn("Me", said.getvalue())
        self.assertEqual(self.here(), before)

    def test_games_without_a_name_are_not_taken_for_gone(self):
        self.bring("steam")
        self.steam[70] = ""
        self.assertEqual((self.bring("steam")["gone"], len(deals.wishes)), (0, 2))

    def test_strange_answers_are_a_plain_failure(self):
        for answer in (b"[]", b"5", b'{"response": 5}', b'{"response": {"items": [5]}}', b'{"products": [5]}', b"<html>"):
            self.replace(wishlists.web, "urlopen", lambda request, timeout: io.BytesIO(answer))
            for store in ("steam", "gog"):
                with self.subTest(store=store, answer=answer), contextlib.redirect_stderr(io.StringIO()):
                    with contextlib.suppress(wishlists.WishlistError):
                        self.bring(store)
                    self.assertEqual(deals.wishes, [])

    def test_without_an_account_nothing_is_asked(self):
        self.replace(wishlists, "accounts", lambda: {"steam": ("", ""), "gog": ("", "")})
        for store in ("steam", "gog", "epic", None):
            with self.assertRaises(wishlists.WishlistError):
                self.bring(store)
        self.assertEqual(self.asked, [])
        self.assertEqual(wishlists.handle({"action": "stores"})["accounts"]["steam"], {"known": False, "name": ""})

    def test_prices_are_looked_up_only_when_asked(self):
        self.bring("steam")
        now = deals.handle({"action": "check", "id": "steam:620"})
        self.assertEqual([q for q in self.lookups if "steamAppID" in q], [{"steamAppID": "620", "limit": 60}])
        self.assertEqual({w["id"]: w["ids"] for w in now["games"]}, {"steam:620": ["36"], "steam:70": []})

    def test_a_game_cheapshark_does_not_have_stops_nothing(self):
        self.steam = {70: "Half-Life", 620: "Portal 2"}
        self.bring("steam")
        self.replace(deals, "fetch", self.real_fetch)
        self.replace(deals, "last_request", -10)
        self.replace(deals.time, "sleep", lambda seconds: None)
        asked = []

        def answer(request, timeout):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url).query))
            asked.append(query.get("steamAppID"))
            if query.get("steamAppID") == "70,620":
                return io.BytesIO(json.dumps(self.shark).encode())
            if query.get("steamAppID") == "70":
                error = urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(b"[]"))
                self.addCleanup(error.close)
                raise error
            return io.BytesIO(json.dumps(self.shark if "steamAppID" in query else {"36": {"deals": []}} if "ids" in query else []).encode())
        self.replace(deals.web, "urlopen", answer)
        now = deals.handle({"action": "check", "all": True})
        self.assertEqual(({w["id"]: w["ids"] for w in now["games"]}, now["left"]), ({"steam:70": [], "steam:620": ["36"]}, 0))
        asked.clear()
        deals.handle({"action": "check", "all": True})
        self.assertNotIn("70", asked)  # not asked for again each time
        self.assertEqual(deals.handle({"action": "check", "id": "steam:70"})["games"][0]["ids"], [])
        self.assertIn("70", asked)  # but a press on the game itself looks in every shop, and a 404 only means it isn't there

    def test_any_other_404_is_still_a_failure(self):
        self.bring("steam")
        self.replace(deals, "fetch", self.real_fetch)
        self.replace(deals, "last_request", -10)

        def answer(request, timeout):
            error = urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(b"<html>"))
            self.addCleanup(error.close)
            raise error
        self.replace(deals.web, "urlopen", answer)
        with self.assertRaisesRegex(deals.DealsError, "error 404"):
            deals.handle({"action": "check", "all": True})
        self.assertEqual({w["checked"] for w in deals.wishes}, {0})

    def test_the_page_can_tell_which_games_are_being_asked_about(self):
        self.bring("steam")
        self.shark.append({"gameID": "40", "steamAppID": "70", "external": "Half-Life"})
        seen, real = [], deals.fetch

        def fetch(path, **query):
            if path != "stores":
                seen.append(deals.handle({"action": "checking"})["ids"])
            return real(path, **query)
        self.replace(deals, "fetch", fetch)
        deals.handle({"action": "check", "all": True})
        self.assertEqual(seen, [["steam:620", "steam:70"]] * 2)
        self.assertEqual(deals.handle({"action": "checking"}), {"ids": []})

        def broken(path, **query):
            raise deals.DealsError("no")
        self.replace(deals, "fetch", broken)
        with self.assertRaises(deals.DealsError):
            deals.handle({"action": "check", "all": True})
        self.assertEqual(deals.asked_now, [])

    def test_check_all_looks_up_a_few_new_ones_at_a_time(self):
        self.steam = {n: f"Game {n}" for n in range(1, 311)}
        self.bring("steam")
        self.assertEqual(deals.public()["newAtOnce"], 300)
        for left, sizes in ((10, [60] * 5), (0, [60] * 5 + [10]), (0, [60] * 5 + [10])):
            self.assertEqual(deals.handle({"action": "check", "all": True})["left"], left)
            self.assertEqual([q["steamAppID"].count(",") + 1 for q in self.lookups if "steamAppID" in q], sizes)
        self.lookups.clear()
        deals.check()  # the daily one never looks up new ones
        self.assertFalse([q for q in self.lookups if "steamAppID" in q])

    def test_games_beyond_the_most_stay_for_later(self):
        self.replace(deals, "MOST", 2)
        self.steam = {1: "A", 2: "B", 3: "C", 4: "D"}
        self.shark = [{"gameID": f"10{n}", "steamAppID": str(n), "external": "x"} for n in (1, 3, 4)]
        self.bring("steam")
        with self.assertRaisesRegex(deals.DealsError, "Prices can be checked for"):
            deals.handle({"action": "check", "all": True})
        self.assertEqual([(w["ids"], bool(w["checked"])) for w in deals.wishes], [(["101"], True), ([], True), (["103"], True), ([], False)])
        self.assertTrue([q for q in self.lookups if "ids" in q])  # the others got their prices
        deals.handle({"action": "remove", "id": "steam:1"})
        deals.handle({"action": "check", "all": True})
        self.assertEqual(deals.wishes[-1]["ids"], ["104"])

    def test_a_wait_after_the_lookup_does_not_look_like_no_shop_has_it(self):
        self.bring("steam")
        real = deals.fetch

        def fetch(path, **query):
            if "ids" in query:
                raise deals.DealsError("wait")
            return real(path, **query)
        self.replace(deals, "fetch", fetch)
        with self.assertRaises(deals.DealsError):
            deals.handle({"action": "check", "all": True})
        self.assertEqual([(w["ids"], bool(w["checked"])) for w in deals.wishes], [(["36"], False), ([], True)])

    def test_strange_lists_mark_nothing_as_not_found(self):
        self.bring("steam")
        self.replace(deals, "fetch", lambda path, **query: {"error": "x"})
        with self.assertRaisesRegex(deals.DealsError, "understood"):
            deals.handle({"action": "check", "all": True})
        self.assertEqual({w["checked"] for w in deals.wishes}, {0})
        self.replace(deals, "fetch", lambda path, **query: [5, {}, {"gameID": "x", "steamAppID": "70"}] if path == "deals" else {})
        deals.handle({"action": "check", "all": True})
        self.assertEqual([w["ids"] for w in deals.wishes], [[], []])

    def test_the_daily_check_includes_a_game_with_a_price_to_wait_for(self):
        self.bring("steam")
        deals.handle({"action": "want", "id": "steam:620", "want": 5})
        self.replace(deals, "due", lambda: True)
        deals.handle({"action": "daily-check"})
        self.assertEqual([q["steamAppID"] for q in self.lookups if "steamAppID" in q], ["620"])
        self.assertEqual([w["ids"] for w in deals.wishes], [["36"], []])

    def test_the_daily_check_includes_every_game_when_waiting_for_a_discount(self):
        self.bring("steam")
        deals.handle({"action": "off", "percent": 50})
        self.replace(deals, "due", lambda: True)
        deals.handle({"action": "daily-check"})
        self.assertEqual([q["steamAppID"] for q in self.lookups if "steamAppID" in q], ["620,70"])

    def test_adding_a_game_that_came_from_a_store(self):
        self.bring("steam")
        deals.offered["36"] = {"id": "36", "ids": ["36"], "title": "Portal 2", "steam": "620", "thumb": ""}
        self.addCleanup(deals.offered.clear)
        deals.handle({"action": "add", "id": "36"})
        self.assertEqual(self.here(), {"steam:70": ("Half-Life", ["steam"]), "36": ("Portal 2", ["steam"])})

    def test_the_same_game_under_two_titles_is_joined(self):
        deals.wishes.append({**deals.blank(), "id": "36", "ids": ["36"], "title": "Portal Two"})
        self.bring("steam")
        deals.handle({"action": "check", "id": "steam:620"})
        self.assertEqual(self.here(), {"36": ("Portal Two", ["steam"]), "steam:70": ("Half-Life", ["steam"])})

    def test_gog_prices_come_along_and_check_all_refreshes_them(self):
        self.bring("gog")
        shown = {w["id"]: [(d["store"], d["price"], d["usual"]) for d in w["deals"]] for w in deals.wishes}
        self.assertEqual(shown, {"gog:5": [("GOG", 5.49, 9.99)], "gog:6": []})
        self.assertTrue(all(w["gogAt"] and not w["checked"] for w in deals.wishes))
        deals.handle({"action": "check", "all": True})
        self.assertEqual((self.priced, self.lookups), ([["5", "6"]] * 2, []))  # and CheapShark wasn't needed

    def test_a_gog_game_without_a_page_gets_it_by_its_number(self):
        for w in self.gog:
            w.pop("url", None)
        self.no_pages = True
        with self.logged("GOG's pages couldn't be read: OSError"):
            self.bring("gog")
        self.assertEqual([(w["page"], bool(w["gogAt"])) for w in deals.wishes], [("", True)] * 2)  # the prices came anyway
        self.no_pages = False
        self.paged.clear()
        deals.handle({"action": "check", "id": "gog:5"})
        self.assertEqual({w["id"]: w["page"] for w in deals.wishes}, {"gog:5": "https://www.gog.com/en/game/moon_game", "gog:6": ""})
        deals.wishes.clear()
        deals.load()
        self.assertEqual([w["page"] for w in deals.wishes if w["id"] == "gog:5"], ["https://www.gog.com/en/game/moon_game"])
        deals.handle({"action": "check", "all": True})
        self.assertEqual(self.paged, [["5"], ["6"]])  # only for those that have none

    def test_gog_prices_come_while_cheapshark_wants_a_rest(self):
        self.no_prices = True
        with self.logged("Couldn't reach GOG for its prices"):
            self.bring("gog")
        self.assertEqual(self.priced, [])
        self.bring("steam")
        self.no_prices = False
        self.replace(deals, "fetch", self.real_fetch)
        with mock.patch.dict(deals.settings, waitUntil=deals.time.time() + 900), self.assertRaisesRegex(deals.DealsError, "asked Game-Shelf to wait"):
            deals.handle({"action": "check", "all": True})
        self.assertEqual(next(w for w in deals.wishes if w["id"] == "gog:5")["deals"][0]["price"], 5.49)

    def test_trouble_at_gog_does_not_stop_cheapshark(self):
        self.bring("gog")
        self.bring("steam")
        self.no_prices = True
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaisesRegex(deals.DealsError, "reach GOG"):
            deals.handle({"action": "check", "all": True})
        self.assertTrue([q for q in self.lookups if "ids" in q])
        self.assertEqual(next(w for w in deals.wishes if w["id"] == "gog:5")["deals"][0]["price"], 5.49)

    def test_cheapshark_deals_take_over_from_gogs_price(self):
        self.shark = [{"gameID": "50", "steamAppID": "", "external": "Moon"}]
        self.bring("gog")
        deals.handle({"action": "check", "id": "gog:5"})
        moon = next(w for w in deals.wishes if w["id"] == "gog:5")
        self.assertEqual((moon["ids"], [d["store"] for d in moon["deals"]]), (["50"], ["GOG"]))  # it had no deals, so GOG's stays
        real = deals.fetch
        self.replace(deals, "fetch", lambda path, **q: {"50": {"deals": [{"storeID": "1", "price": "2", "retailPrice": "4", "dealID": "x"}]}} if "ids" in q else real(path, **q))
        deals.handle({"action": "check", "id": "gog:5"})
        self.assertEqual([d["price"] for d in moon["deals"]], [2.0])
        self.priced.clear()
        deals.handle({"action": "check", "all": True})
        self.assertEqual(self.priced, [["6"]])

    def test_steam_numbers_make_two_entries_one(self):
        self.gog = [{"id": 5, "title": "Half-Life: Source of All", "image": None, "url": "/en/game/hl"}, {"id": 8, "title": "Other", "image": None, "url": "javascript:x"}]
        self.wiki = {"5": "70", "8": "80"}
        self.bring("steam")
        self.assertEqual((self.bring("gog")["already"], [w["steam"] for w in deals.wishes]), (1, ["620", "70", "80"]))
        self.assertEqual([w["page"] for w in deals.wishes], ["", "https://www.gog.com/en/game/hl", ""])

    def test_games_brought_in_before_get_their_steam_number_too(self):
        self.gog = [{"id": 5, "title": "Life, Half", "image": None}, {"id": 8, "title": "Other", "image": None}]
        self.bring("gog")
        self.bring("steam")
        self.wiki = {"5": "70", "8": "80"}
        deals.handle({"action": "check", "all": True})
        self.assertEqual({w["id"]: (w["steam"], w["gog"], w["from"]) for w in deals.wishes},
                         {"steam:620": ("620", "", ["steam"]), "steam:70": ("70", "5", ["gog", "steam"]), "gog:8": ("80", "8", ["gog"])})

    def test_a_closed_owned_warning_stays_closed_until_the_game_is_added_again(self):
        self.bring("steam")
        seen = lambda: {w["id"]: w["ownSeen"] for w in deals.wishes}
        deals.handle({"action": "own-seen", "ids": ["steam:70"]})
        self.assertEqual(seen(), {"steam:620": False, "steam:70": True})
        deals.wishes.clear()
        deals.load()
        self.bring("steam")
        self.bring("gog")
        self.assertEqual(seen(), {"steam:620": False, "steam:70": True, "gog:5": False})
        deals.handle({"action": "remove", "id": "steam:70"})
        deals.offered["41"] = {"id": "41", "ids": ["41"], "title": "Half-Life", "steam": "70", "thumb": ""}
        self.addCleanup(deals.offered.clear)
        deals.handle({"action": "add", "id": "41"})
        self.assertFalse(seen()["41"])

    def test_labels(self):
        self.assertTrue(all(s in stores.LABELS for s in wishlists.READ))
