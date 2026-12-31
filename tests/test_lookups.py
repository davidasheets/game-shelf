"""The five look-ups of "Get online information": their order, how far they are, and what the window says of each."""
import threading
import time

import addons
import app
import gameinfo
import online
import reviews
import saves
import sizes
import store_gog
import stores

from .test_app import AppCase


class Lookups(AppCase):
    """Steam has 1 and 2, and GOG has 3."""

    def setUp(self):
        super().setUp()
        self.replace(online, "waiting", [])
        self.replace(online, "results", {})
        self.replace(online, "state", {"now": "", "finished": 0})
        self.replace(gameinfo, "table", {"gog": {}, "steam": {}})
        self.replace(addons, "table", {"steam": {}, "gog": {}})
        self.replace(reviews, "table", {"checked": 0, "games": {}, "none": []})
        self.replace(sizes, "table", {"gog": {}, "epic": {}, "checked": 0})
        self.replace(saves, "table", {"checked": 0, "etag": "", "games": {}})
        self.replace(saves, "by_id", {})
        self.replace(saves, "by_title", {})

    def wait(self):
        for _ in range(500):
            if not online.status()["now"]:
                return online.status()
            time.sleep(.01)
        self.fail("It's still busy")

    def about(self, name):
        return online.about(app.listed_games())[name]


class Order(Lookups):
    def setUp(self):
        super().setUp()
        self.done, self.gate = [], threading.Event()
        self.replace(online, "ALL", {name: lambda games, name=name: self.one(name) for name in online.ALL})

    def one(self, name):
        self.gate.wait(5)
        self.done.append(name)
        return f"{name} done"

    def test_everything_goes_in_order_and_one_at_a_time(self):
        online.start(["dlc", "details", "sizes", "reviews", "saves"], list)
        now = online.status()
        self.assertEqual((now["now"], now["waiting"], now["message"], app.snapshot()["online"]), ("saves", ["reviews", "sizes", "details", "dlc"], "Downloading", True))
        self.gate.set()
        now = self.wait()
        self.assertEqual((self.done, now["finished"], now["message"], app.snapshot()["online"]), (["saves", "reviews", "sizes", "details", "dlc"], 5, "", False))
        self.assertEqual(now["results"]["sizes"], {"text": "sizes done", "ok": True})

    def test_a_second_press_adds_nothing_and_another_one_waits(self):
        online.start(["sizes"], list)
        online.start(["sizes"], list)
        online.start(["saves"], list)
        online.start(["saves", "nonsense"], list)
        self.assertEqual(online.status()["waiting"], ["saves"])
        self.gate.set()
        self.wait()
        self.assertEqual(self.done, ["sizes", "saves"])

    def test_nothing_to_do(self):
        online.start(["nonsense"], list)
        self.assertEqual((online.status()["now"], online.status()["finished"]), ("", 0))

    def test_old_results_go_when_something_new_starts(self):
        self.gate.set()
        online.start(["sizes"], list)
        self.wait()
        online.start(["saves"], list)
        self.assertEqual(list(self.wait()["results"]), ["saves"])

    def test_a_problem_with_one_does_not_stop_the_others(self):
        def broken(kind):
            raise kind
        online.ALL.update(saves=lambda games: broken(stores.StoreError("Not reached.")), reviews=lambda games: broken(ZeroDivisionError()),
                          details=lambda games: ("Half of it", "GOG couldn't be reached."))
        self.gate.set()
        with self.logged("broken(ZeroDivisionError())"):
            online.start(list(online.ALL), list)
            found = self.wait()["results"]
        self.assertEqual(found, {
            "saves": {"text": "Not reached.", "ok": False}, "reviews": {"text": "The lookup failed (ZeroDivisionError).", "ok": False},
            "sizes": {"text": "sizes done", "ok": True}, "details": {"text": "GOG couldn't be reached.", "ok": False}, "dlc": {"text": "dlc done", "ok": True}})


class Real(Lookups):
    def test_the_list(self):
        self.replace(saves, "update_now", lambda: {"games": 1200, "changed": 0})
        self.assertEqual(online.ALL["saves"]([]), "Save information downloaded for 1,200 games. Nothing has changed since last time.")

    def test_reviews_without_the_list_keep_the_earlier_ones(self):
        with self.assertRaisesRegex(stores.StoreError, "PCGamingWiki .* first. The scores you have are kept."):
            online.ALL["reviews"](app.listed_games())


class About(Lookups):
    def test_nothing_was_ever_fetched(self):
        links = {"3": "link"}
        self.replace(store_gog, "builds_and_owned", lambda: (links, set()))
        self.assertEqual(self.about("saves"), {"at": 0, "games": 3, "covered": 0})
        self.assertEqual(self.about("reviews"), {"at": 0, "games": 1, "could": 1, "nothing": 0})
        self.assertEqual(self.about("sizes"), {"at": 0, "games": 1, "known": 0, "could": 1, "newer": 0, "nothing": 0})
        self.assertEqual(self.about("details"), {"at": 0, "rating": 3, "features": 1, "borrowed": 0, "nothing": 0, "waiting": 0})
        self.assertEqual(self.about("dlc"), {"at": 0, "could": 0, "again": 0, "nothing": 0})

    def test_the_list_covers_games_by_number_or_title(self):
        saves.use({"checked": 1700000000.5, "etag": "", "games": {"Some Page": {"ids": ["steam:1"], "also": [], "files": []}}})
        self.assertEqual(self.about("saves"), {"at": 1700000000, "games": 3, "covered": 1})

    def test_reviews(self):
        app.games["epic:4"] = stores.make_game("epic", "4", "Damson")
        app.games["epic:5"] = stores.make_game("epic", "5", "Elder")
        saves.by_id = {"steam:77": "Other"}
        self.replace(reviews, "search", lambda title: [])
        self.replace(reviews, "best", lambda apps, names, info, main=(): {"app": 40, "percent": 90, "level": 8} if "damson" in names else None)
        self.assertIn("1 of 3", reviews.look_up(app.listed_games()))
        about = self.about("reviews")
        self.assertLess(time.time() - about.pop("at"), 60)
        self.assertEqual(about, {"games": 3, "could": 0, "nothing": 2})
        reviews.table = {"checked": 0, "games": {}}
        reviews.load()
        self.assertEqual(self.about("reviews")["nothing"], 2)
        app.games["epic:6"] = stores.make_game("epic", "6", "Fig")
        self.assertEqual(self.about("reviews")["could"], 1)
        del reviews.table["none"]  # as saved before the ones without a result were kept
        self.assertEqual((self.about("reviews")["could"], self.about("reviews")["nothing"]), (3, 0))

    def test_sizes(self):
        app.games.update((f"gog:{n}", stores.make_game("gog", str(n), f"G{n}")) for n in range(4, 7))
        links = {"3": "a", "4": "b", "5": "c"}  # 6 has no download
        self.replace(store_gog, "builds_and_owned", lambda: (links, set()))
        sizes.table["gog"] = {"3": ["a", 500, [], []], "4": ["old", 500, [], []]}
        self.assertEqual(self.about("sizes"), {"at": None, "games": 4, "known": 2, "could": 1, "newer": 1, "nothing": 1})  # from before the date was kept
        self.replace(sizes, "fetch", lambda url: {})
        self.replace(store_gog, "total", lambda *args: 700)
        self.replace(store_gog, "add_ons", lambda *args: set())
        self.assertEqual(sizes.look_up(app.listed_games()), "Install sizes are known for 3 of 4 GOG games.")
        sizes.table["checked"] = 0
        sizes.load()
        about = self.about("sizes")
        self.assertLess(time.time() - about.pop("at"), 60)
        self.assertEqual(about, {"games": 4, "known": 3, "could": 0, "newer": 0, "nothing": 1})

    def test_sizes_that_failed_do_not_count_as_fetched(self):
        def fail(url):
            raise sizes.LookupFailed("No.")
        self.replace(store_gog, "builds_and_owned", lambda: ({"3": "a"}, set()))
        self.replace(sizes, "fetch", fail)
        with self.assertRaises(sizes.LookupFailed):
            sizes.look_up(app.listed_games())
        self.assertEqual(self.about("sizes")["at"], 0)

    def test_no_gog_games(self):
        del app.games["gog:3"]
        self.assertEqual(sizes.look_up(app.listed_games()), "You have no GOG games.")
        self.assertEqual(self.about("sizes"), {"at": 0, "games": 0, "known": 0, "could": 0, "newer": 0, "nothing": 0})

    def test_details(self):
        for n in ("4", "5", "6"):
            app.games[f"epic:{n}"] = stores.make_game("epic", n, f"E{n}")
        app.games["epic:7"] = stores.make_game("epic", "7", "Left", gone=True)
        app.games["custom:8"] = stores.make_game("custom", "8", "Mine")
        reviews.table["games"] = {"epic:4": {"app": 40, "percent": 9, "level": 1}, "epic:5": {"app": 50, "percent": 9, "level": 1}}
        gameinfo.table["steam"] = {"1": {"checked": 5, "rating": gameinfo.american("t")}, "2": {"checked": 9, "rating": None},
                                   "40": {"checked": 7, "rating": None, "publisher": "", "year": None, "tags": []}}
        self.assertEqual(self.about("details"), {"at": 9, "rating": 2, "features": 1, "borrowed": 1, "nothing": 2, "waiting": 1})
