"""How long the online look-ups are said to take."""
import time

import addons
import app
import gameinfo
import pace
import reviews
import saves
import sizes
import stores

from . import Case
from .test_app import AppCase


class Pace(Case):
    def setUp(self):
        super().setUp()
        self.replace(pace, "usual", {})

    def many(self, kind, seconds, times=pace.ENOUGH):
        for _ in range(times):
            pace.add(kind, seconds)

    def test_its_own_times_are_used_once_there_are_enough(self):
        self.many("files", 2, pace.ENOUGH - 1)
        self.assertEqual(pace.seconds("files"), pace.FIXED["files"])
        self.many("files", 2, 1)
        self.assertAlmostEqual(pace.seconds("files"), 2 * pace.MARGIN)
        self.assertEqual(pace.seconds("search"), pace.FIXED["search"])  # each kind by itself
        self.many("list", 40, 1)  # one download is all there is
        self.assertAlmostEqual(pace.seconds("list"), 40 * pace.MARGIN)

    def test_it_follows_a_new_connection_but_not_one_request_that_hung(self):
        self.many("files", .1, 500)
        pace.add("files", 60)
        self.assertLess(pace.usual["files"][0], .11)
        self.many("files", .4, 200)
        self.assertAlmostEqual(pace.usual["files"][0], .4, 1)

    def test_only_what_worked_is_timed(self):
        with self.assertRaises(OSError), pace.timed("files"):
            raise OSError
        with pace.timed(""):
            pass
        self.assertEqual(pace.usual, {})
        with pace.timed("files"):
            time.sleep(.02)
        self.assertTrue(.01 < pace.usual["files"][0] < 2)

    def test_what_is_saved_comes_back_without_what_cannot_be_right(self):
        self.many("files", .25, 9)
        kept = pace.saved()
        pace.load(kept)
        self.assertEqual(pace.usual, {"files": [.25, 9]})
        for wrong in (None, [], {"files": 3}, {"files": {"seconds": .25}}, {"other": kept["files"]}, *({"files": {**kept["files"], **bad}} for bad in (
                {"seconds": 0}, {"seconds": -1}, {"seconds": "1"}, {"seconds": True}, {"seconds": 1e9}, {"seconds": float("nan")}, {"count": 0}, {"count": 2.5}, {"count": 10 ** 9}))):
            pace.load(wrong)
            self.assertEqual(pace.usual, {}, wrong)


class Estimates(AppCase):
    def setUp(self):
        super().setUp()
        for module, table in ((gameinfo, {"gog": {}, "steam": {}}), (addons, {"steam": {}, "gog": {}}), (reviews, {"checked": 0, "games": {}, "none": []}), (sizes, {"gog": {}, "epic": {}, "checked": 0})):
            self.replace(module, "table", table)
        self.games = [stores.make_game("gog", str(n), f"Game {n}") for n in range(2000)]

    def test_a_slow_connection_takes_longer(self):
        before = app.online.seconds(self.games)
        for kind, usual in pace.FIXED.items():
            for _ in range(pace.ENOUGH):
                pace.add(kind, usual * 3)
        after = app.online.seconds(self.games)
        for name in ("saves", "reviews", "details"):
            self.assertGreater(after[name], before[name] * 2.5, name)

    def test_only_what_is_left_counts(self):
        everything = app.online.seconds(self.games)
        now = int(time.time())
        reviews.table = {"checked": 0, "games": {}, "none": [], "part": {"since": now, "ids": [g["id"] for g in self.games[:1900]]}}
        gameinfo.table["gog"] = {str(n): {"checked": now, "features": [], "tags": [], "rating": None} for n in range(1900)}
        rest = app.online.seconds(self.games)
        self.assertLess(rest["reviews"], everything["reviews"] / 5)
        self.assertLess(rest["details"], everything["details"] / 3)

    def test_nothing_left_takes_no_time(self):
        now = int(time.time())
        gameinfo.table["gog"] = {str(n): {"checked": now, "features": [], "tags": [], "rating": None} for n in range(2000)}
        reviews.table["checked"] = now
        self.assertEqual(app.online.seconds(self.games)["details"], 0)

    def test_requests_of_a_look_up_are_timed(self):
        self.replace(reviews, "fetch", lambda url: {"items": [], "response": {"store_items": []}})
        self.replace(sizes, "fetch", lambda url: {})
        self.replace(saves, "by_id", {"steam:1": "Other"})
        reviews.search("Game")
        reviews.details(list(range(reviews.BATCH)))
        gameinfo.ask_gog(["1", "2"])
        reviews.details([1])  # too few to say how long a full one takes
        self.assertEqual({kind: count for kind, (_, count) in pace.usual.items()}, {"search": 1, "items": 1, "files": 2})
