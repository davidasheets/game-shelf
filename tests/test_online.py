"""The wishlist, giveaways and downloads, with made-up answers from the sites."""
import email.message
import io
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from unittest import mock

import deals
import giveaways
import web

from . import Case

SHOPS = [{"storeID": "1", "storeName": "Shop A"}, {"storeID": "2", "storeName": "Shop B"}]
FOUND = [{"gameID": "5", "external": "Quest 2", "cheapest": "9"}, {"gameID": "7", "external": "Quest", "steamAppID": "10", "cheapest": "4.99", "thumb": "https://x.example/a.jpg"},
         {"gameID": "8", "external": "Quest (GOG)", "cheapest": "3.99"}, {"gameID": "bad"}]


def offer(store, price, link="abc%3D", usual="20"):
    return {"storeID": store, "price": price, "retailPrice": usual, "dealID": link}


class Wishlist(Case):
    def setUp(self):
        super().setUp()
        self.replace(deals, "wishes", [])
        self.replace(deals, "offered", {})
        self.replace(deals, "settings", {"daily": False, "lastDay": "", "stores": {}, "storesAt": 0, "waitUntil": 0, "dropped": [], "off": 0})
        self.replace(deals, "last_request", 0.0)
        self.answers, self.asked = {"7": {"deals": [offer("1", "5.00"), offer("2", "4.00")], "cheapestPriceEver": {"price": "2.50", "date": 100}}}, []
        self.replace(deals, "fetch", self.fetch)

    def fetch(self, path, **query):
        self.asked.append((path, query))
        if path == "stores":
            return SHOPS
        return FOUND if "title" in query else {i: self.answers[i] for i in query["ids"].split(",") if i in self.answers}

    def add(self):
        deals.handle({"action": "search", "text": "quest"})
        return deals.handle({"action": "add", "id": "7"})["games"][0]

    def test_search_puts_the_exact_title_first_and_joins_double_listings(self):
        found = deals.handle({"action": "search", "text": "Quest"})["found"]
        self.assertEqual([(g["title"], g["ids"], g["cheapest"]) for g in found], [("Quest", ["7", "8"], 3.99), ("Quest 2", ["5"], 9.0)])

    def test_only_games_that_were_offered_can_be_added_and_only_once(self):
        with self.assertRaises(deals.DealsError):
            deals.handle({"action": "add", "id": "7"})
        self.add()
        with self.assertRaisesRegex(deals.DealsError, "already"):
            deals.handle({"action": "add", "id": "7"})

    def test_prices(self):
        self.add()
        game = deals.handle({"action": "check", "id": "7"})["games"][0]
        self.assertEqual([(d["store"], d["price"]) for d in game["deals"]], [("Shop B", 4.0), ("Shop A", 5.0)])
        self.assertEqual((game["low"], game["usual"]), ([2.5, 100], 20.0))
        self.assertEqual(game["deals"][0]["link"], "https://www.cheapshark.com/redirect?dealID=abc%3D")

    def test_strange_offers_are_skipped(self):
        self.answers["7"]["deals"] = [offer("1", "free"), offer("1", "-1"), offer("2", "3", 'x"><script>')]
        self.add()
        self.assertEqual(deals.handle({"action": "check", "id": "7"})["games"][0]["deals"], [])

    def test_a_reached_price_is_news_once_until_it_rises_again(self):
        self.add()
        deals.handle({"action": "want", "id": "7", "want": "4.50"})
        deals.handle({"action": "check", "id": "7"})
        self.assertFalse(deals.wishes[0]["told"])
        deals.handle({"action": "told", "ids": ["7"]})
        deals.handle({"action": "check", "id": "7"})
        self.assertTrue(deals.wishes[0]["told"])
        self.answers["7"]["deals"] = [offer("1", "9")]
        deals.handle({"action": "check", "id": "7"})
        self.assertFalse(deals.wishes[0]["told"])

    def test_a_discount_counts_for_games_without_a_price_of_their_own(self):
        def wish(number, price, want=None, usual=20):
            return {**deals.blank(), "id": number, "title": number, "want": want, "deals": [{"store": "Steam", "price": price, "usual": usual, "link": "x"}]}
        deals.wishes += [wish("half", 10), wish("nearly", 10.2), wish("own price", 5, want=4), wish("no usual", 1, usual=None), {**deals.blank(), "id": "unchecked"}]
        self.assertEqual([w["id"] for w in deals.wishes if deals.reached(w)], [])
        self.assertEqual(deals.handle({"action": "off", "percent": 50})["off"], 50)
        self.assertEqual([w["id"] for w in deals.wishes if deals.reached(w)], ["half"])
        self.assertEqual([w["id"] for w in deals.wishes if w["told"]], ["half"])  # it's in view, so not news
        for wrong in (0, 101, 5.5, "50", True):
            with self.assertRaises(deals.DealsError):
                deals.handle({"action": "off", "percent": wrong})
        deals.load()
        self.assertEqual(deals.settings["off"], 50)
        self.assertEqual(deals.handle({"action": "off", "percent": None})["off"], 0)
        self.assertEqual([w["id"] for w in deals.wishes if w["told"]], [])

    def test_a_reached_discount_is_news(self):
        self.add()
        deals.handle({"action": "off", "percent": 50})
        self.answers["7"]["deals"] = [offer("1", "12")]
        self.assertFalse(deals.reached(deals.handle({"action": "check", "id": "7"})["games"][0]))
        self.answers["7"]["deals"] = [offer("1", "4")]
        game = deals.handle({"action": "check", "id": "7"})["games"][0]
        self.assertEqual((deals.reached(game), game["told"]), (True, False))

    def test_never_more_than_25_games_in_a_request(self):
        deals.wishes += [{**deals.blank(), "id": str(i), "ids": [str(i)], "title": str(i)} for i in range(100, 160)]
        deals.check()
        self.assertEqual([len(q["ids"].split(",")) for path, q in self.asked if path == "games"], [25, 25, 10])

    def test_it_survives_a_restart(self):
        self.add()
        deals.handle({"action": "want", "id": "7", "want": 3})
        deals.handle({"action": "check", "id": "7"})
        before = [dict(w) for w in deals.wishes]
        self.assertEqual((before[0]["low"], before[0]["want"]), ([2.5, 100], 3))
        deals.wishes.clear()
        deals.load()
        self.assertEqual(deals.wishes, before)


class CheapShark(Case):
    """The real fetch, with the connection replaced."""

    def setUp(self):
        super().setUp()
        self.replace(deals, "settings", {"daily": False, "lastDay": "", "stores": {}, "storesAt": 0, "waitUntil": 0, "dropped": [], "off": 0})
        self.replace(deals, "last_request", -100.0)

    def test_it_waits_when_told_to(self):
        headers = email.message.Message()
        headers["Retry-After"] = "600"
        error = urllib.error.HTTPError("https://x.example", 429, "", headers, io.BytesIO())
        self.addCleanup(error.close)
        busy = mock.Mock(side_effect=error)
        self.replace(web, "urlopen", busy)
        for _ in range(3):
            with self.assertRaisesRegex(deals.DealsError, "10 minutes"):
                deals.fetch("games")
        self.assertEqual(busy.call_count, 1)  # after the first answer it doesn't even ask

    def test_no_connection_and_nonsense(self):
        self.replace(deals.time, "sleep", lambda s: None)
        for answer in (mock.Mock(side_effect=OSError), mock.mock_open(read_data=b"<html>")):
            self.replace(web, "urlopen", answer)
            with self.assertRaisesRegex(deals.DealsError, "Couldn't reach"):
                deals.fetch("games")


def when(seconds):
    return datetime.fromtimestamp(time.time() + seconds, timezone.utc).isoformat().replace("+00:00", "Z")


def epic(title, begins, ends, percent=0, **more):
    promotion = {"promotionalOffers": [{"startDate": when(begins), "endDate": when(ends), "discountSetting": {"discountPercentage": percent}}]}
    return {"title": title, "productSlug": "quest", "price": {"totalPrice": {"originalPrice": 1999, "fmtPrice": {"originalPrice": "$19.99"}}},
            "promotions": {"promotionalOffers": [promotion], "upcomingPromotionalOffers": []}, **more}


def epic_list(*games):
    return {"data": {"Catalog": {"searchStore": {"elements": list(games)}}}}


def power(title, platforms="PC", **more):
    return {"title": title, "platforms": platforms, "open_giveaway_url": "https://www.gamerpower.com/open/quest", "worth": "$9.99", "end_date": "N/A", **more}


class Giveaways(Case):
    def setUp(self):
        super().setUp()
        self.replace(giveaways, "found", {})
        self.replace(giveaways, "marks", {"hidden": [], "seen": [], "daily": True, "lunaAt": 0})
        self.answers = {"epic": epic_list(), "steam": {"results_html": ""}, "gamerpower": [], "items": []}
        self.replace(giveaways, "fetch", self.fetch)

    def fetch(self, source):
        if isinstance(self.answers[source], Exception):
            raise self.answers[source]
        return self.answers[source]

    def check(self):
        return giveaways.handle({"action": "check"})

    def test_epic_lists_only_what_is_free_now_or_soon(self):
        self.answers["epic"] = epic_list(epic("Now", -100, 100), epic("Soon", 100, 200), epic("Over", -200, -100), epic("Half price", -100, 100, 50),
                                         {"title": "None", "promotions": None})
        games = self.check()["games"]
        self.assertEqual([g["title"] for g in games], ["Now", "Soon"])
        self.assertEqual((games[0]["link"], games[0]["worth"]), ("https://store.epicgames.com/en-US/p/quest", "$19.99"))

    def test_steam_needs_a_full_discount(self):
        row = '<a href="https://store.steampowered.com/app/%d/"><img src="https://x.example/a.jpg"><span class="title">%s</span><div data-price-final="0" data-discount="%d"></div></a>'
        self.answers["steam"] = {"results_html": row % (10, "Quest &amp; Co", 100) + row % (11, "Free part", 0)}
        self.assertEqual([(g["title"], g["steam"]) for g in self.check()["games"]], [("Quest & Co", "10")])

    def test_gamerpower_titles_and_shops(self):
        self.answers["gamerpower"] = [power("Quest (Steam) Giveaway"), power("Realm (GOG) Key Giveaway"), power("Moon (Amazon Prime) Giveaway"),
                                      power("Bad", open_giveaway_url="javascript:alert(1)")]
        self.assertEqual([(g["title"], g["store"]) for g in self.check()["games"]], [("Quest", "steam"), ("Realm", "gog"), ("Moon", "luna")])

    def test_giveaways_without_a_name_and_impossible_end_dates(self):
        """Found by test_damage: such an end date kept the whole page from being shown."""
        self.answers["gamerpower"] = [power(name) for name in ("", " ", "\u200b", "\t\0")] + [
            power(f"Quest {n}", end_date=end) for n, end in enumerate(("0000-00-00 00:00:00", "2099-13-45", "2099-02-30", "2099-12-31 23:59:00"))]
        self.assertEqual([(g["title"], g["endDay"]) for g in self.check()["games"]], [("Quest 0", ""), ("Quest 1", ""), ("Quest 2", ""), ("Quest 3", "2099-12-31")])
        saved = giveaways.datafiles.load(giveaways.FILE)
        saved["found"]["gamerpower"]["games"][0].update(endDay="0000-00-00")
        saved["found"]["gamerpower"]["games"][1].update(title="")
        giveaways.datafiles.save(giveaways.FILE, saved)
        giveaways.load()
        self.assertEqual([g["title"] for g in giveaways.public()["games"]], ["Quest 0", "Quest 2", "Quest 3"])

    def test_free_items_say_which_copies_they_work_with(self):
        page = "https://www.gamerpower.com/quest-hat"
        self.answers["items"] = [power("Quest: Hat (Steam) DLC Giveaway", "PC, Steam", gamerpower_url=page, published_date="2026-12-17 13:00:00", end_date="2099-12-31 23:59:00"),
                                 power("Quest Decal DLC Steam Key Giveaway"), power("Quest 2 Skin Key Giveaway", "PC, Playstation 5, Xbox One", worth="N/A", published_date="x"),
                                 power("Quest Box", "PC, Steam, Epic Games Store, Android"), power("Quest Cape", "PC, Itch.io"),
                                 power("Over", end_date="2020-05-31 23:59:00"), power("Bad", open_giveaway_url="javascript:alert(1)"), power(" ")]
        sent = self.check()
        self.assertEqual([(i["title"], i["works"]) for i in sent["items"]], [("Quest: Hat", "steam"), ("Quest Decal DLC", "steam"), ("Quest 2 Skin", ""), ("Quest Box", "epic steam"), ("Quest Cape", "itch")])
        self.assertEqual([sent["items"][0][k] for k in ("link", "added", "endDay", "worth")], [page, "2026-12-17", "2099-12-31", "$9.99"])
        self.assertEqual([sent["items"][2][k] for k in ("link", "added", "endDay", "worth")], ["https://www.gamerpower.com/open/quest", "", "", ""])
        self.assertEqual((sent["games"], giveaways.handle({"action": "seen"})["seen"]), ([], []))  # they're no giveaways to claim
        giveaways.handle({"action": "hide", "id": sent["items"][0]["id"]})
        giveaways.found.clear()
        giveaways.marks["hidden"] = []
        giveaways.load()
        self.assertEqual((giveaways.public()["items"], giveaways.public()["hidden"]), (sent["items"], [sent["items"][0]["id"]]))

    def test_free_items_that_were_never_looked_up_are_due(self):
        """As right after an update of Game-Shelf: the giveaways themselves are still up to date."""
        checked = self.check()["checked"]
        del giveaways.found["items"]
        now = giveaways.public()
        self.assertEqual((now["checked"], now["itemsChecked"], now["due"]), (checked, 0, True))
        asked = []
        self.replace(giveaways, "fetch", lambda source: asked.append(source) or [])
        self.assertFalse(giveaways.handle({"action": "daily-check"})["due"])
        self.assertEqual(asked, ["items"])

    def test_gamerpower_in_trouble_is_said_once(self):
        self.answers["gamerpower"] = self.answers["items"] = OSError()
        self.assertEqual(self.check()["problems"], ["Couldn't reach GamerPower."])

    def test_the_same_giveaway_in_two_lists_is_shown_once(self):
        self.answers["epic"] = epic_list(epic("Quest", -100, 100))
        self.answers["gamerpower"] = [power("Quest (Epic Games) Giveaway")]
        self.assertEqual([g["link"] for g in self.check()["games"]], ["https://store.epicgames.com/en-US/p/quest"])

    def test_a_site_that_fails_keeps_its_last_list(self):
        self.answers["epic"] = epic_list(epic("Quest", -100, 100))
        self.check()
        for trouble, said in ((OSError(), "Couldn't reach Epic."), ({"data": None}, "couldn't read"), ([], "couldn't read")):
            self.answers["epic"] = trouble
            now = self.check()
            self.assertEqual([g["title"] for g in now["games"]], ["Quest"])
            self.assertIn(said, now["problems"][0])

    def test_an_upcoming_giveaway_is_only_seen_once_it_has_started(self):
        self.answers["epic"] = epic_list(epic("Now", -100, 100), epic("Soon", 100, 200))
        now, soon = (g["id"] for g in self.check()["games"])
        self.assertEqual(giveaways.handle({"action": "seen"})["seen"], [now])
        giveaways.marks["seen"].append(soon)  # as saved by 1.2.0
        giveaways.save()
        giveaways.load()
        self.assertEqual(giveaways.public()["seen"], [now])
        giveaways.found["epic"]["games"][1]["starts"] = 1
        self.assertEqual(giveaways.handle({"action": "seen"})["seen"], [now, soon])

    def test_when_luna_was_last_opened_is_kept(self):
        self.assertEqual(self.check()["lunaAt"], 0)
        at = giveaways.handle({"action": "luna"})["lunaAt"]
        self.assertAlmostEqual(at, time.time(), delta=5)
        giveaways.marks["lunaAt"] = 0
        giveaways.load()
        self.assertEqual(giveaways.public()["lunaAt"], at)
        giveaways.datafiles.save(giveaways.FILE, {"found": {}, "hidden": [], "seen": [], "daily": True})  # as 1.2.0 saves it
        giveaways.load()
        self.assertEqual(giveaways.public()["lunaAt"], 0)

    def test_hiding_survives_a_restart(self):
        self.answers["epic"] = epic_list(epic("Quest", -100, 100))
        number = self.check()["games"][0]["id"]
        giveaways.handle({"action": "hide", "id": number})
        giveaways.found.clear()
        giveaways.marks["hidden"] = []
        giveaways.load()
        self.assertEqual(giveaways.public()["hidden"], [number])


class Connections(Case):
    def test_only_encrypted_addresses(self):
        for address in ("http://x.example/", "file:///C:/Windows/win.ini", "ftp://x.example/"):
            with self.assertRaisesRegex(urllib.error.URLError, "https"):
                with web.urlopen(urllib.request.Request(address), timeout=1):
                    pass

    def test_no_redirect_to_an_unencrypted_address(self):
        request, handler = urllib.request.Request("https://x.example/"), web.SecureRedirects()
        with self.assertRaisesRegex(urllib.error.URLError, "without encryption"):
            handler.redirect_request(request, None, 302, "", {}, "http://x.example/")
        self.assertEqual(handler.redirect_request(request, None, 302, "", {}, "https://y.example/").full_url, "https://y.example/")
