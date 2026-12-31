import http.client
import json
import os
import re
import threading
import time
from unittest import mock

import app
import custom
import datafiles
import deals
import addons
import gameinfo
import giveaways
import reviews
import saves
import sizes
import stores
import system

from . import DATA, Case


class AppCase(Case):
    """Game-Shelf with three invented games and nothing saved."""

    def setUp(self):
        super().setUp()
        self.addCleanup(app.wait_for_sizes)  # it may still be saving
        self.replace(app.pace, "usual", {})
        for kept in (app.games, app.errors, app.sizes, app.measured, app.categories, app.views, app.last_view, app.turned_off, app.chosen, app.favorites, app.my_details, app.chosen_loaders, app.accounts, app.held, app.agreed,
                     app.hidden, app.imported, app.imported_notes, app.epic_names, custom.mine):
            kept.clear()
        app.online.unfinished.clear()
        app.online.begun.update(version="", since=0, over=False)
        app.quick.update(due=False, reading=False, done=0, total=0, store="")
        self.replace(app, "SOURCES", {})
        self.replace(app, "NOTED", {})
        self.replace(saves, "update", lambda again=False: None)  # the weekly list, which a refresh gets in the background
        app.games.update((g["id"], g) for g in (stores.make_game("steam", "1", "Apple"), stores.make_game("steam", "2", "Banana"),
                                                stores.make_game("gog", "3", "Cherry")))

    def saved(self, name):
        return datafiles.load(os.path.join(DATA, name))


class FolderSizes(AppCase):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.folder, "Cherry")
        self.write("Cherry", "game.exe", text="x" * 1000)
        app.games["gog:3"].update(installed=True, path=self.path)

    def measure(self):
        before = app.sizes_version
        app.start_sizing()
        self.assertTrue(app.wait_for_sizes()["done"])
        return app.sizes_version - before

    def start_again(self):
        app.sizes.clear()
        app.measured.clear()
        app.sizes.update(app.load_folder_sizes())

    def size(self):
        return next(g["size"] for g in app.snapshot()["games"] if g["id"] == "gog:3")

    def test_sizes_are_there_at_the_next_start_before_measuring(self):
        self.assertIsNone(self.size())
        self.assertEqual(self.measure(), 1)
        self.assertEqual(self.saved("folder-sizes.json"), {self.path: 1000})
        self.start_again()
        self.assertEqual(self.size(), 1000)

    def test_each_start_measures_again_and_says_only_when_a_size_changed(self):
        self.measure()
        self.start_again()
        self.assertEqual((self.measure(), self.size()), (0, 1000))
        self.write("Cherry", "more", "data.bin", text="x" * 500)
        self.start_again()
        self.assertEqual((self.measure(), self.size()), (1, 1500))
        self.assertEqual(self.saved("folder-sizes.json"), {self.path: 1500})

    def test_it_measures_once_per_start(self):
        self.measure()
        self.replace(app, "folder_size", lambda path, **more: self.fail("It was measured again"))
        self.assertEqual(self.measure(), 0)

    def test_a_folder_on_a_drive_that_is_away_keeps_its_size(self):
        self.measure()
        os.rename(self.path, self.path + " away")
        self.start_again()
        self.assertEqual((self.measure(), self.size()), (0, 1000))

    def test_an_uninstalled_game_is_measured_when_it_comes_back(self):
        self.measure()
        app.games["gog:3"].update(installed=False, path=None)
        self.measure()
        self.assertEqual(app.sizes, {})
        self.write("Cherry", "game.exe", text="x" * 300)
        app.games["gog:3"].update(installed=True, path=self.path)
        self.assertEqual((self.measure(), self.size()), (1, 300))

    def test_the_page_is_told_as_soon_as_measuring_is_done(self):
        go = threading.Event()
        self.replace(app, "folder_size", lambda path, **more: go.wait(10) and 7)
        app.start_sizing()
        self.assertTrue(app.snapshot()["sizing"])
        answers = []
        waiting = threading.Thread(target=lambda: answers.append((app.wait_for_sizes(), self.size())))
        waiting.start()
        waiting.join(0.1)
        self.assertEqual(answers, [])  # and snapshot() above shows the rest isn't held up
        go.set()
        waiting.join(5)
        self.assertEqual(answers, [({"done": True, "version": app.sizes_version}, 7)])

    def test_a_failure_does_not_keep_the_page_waiting(self):
        def broken(path, **more):
            raise RuntimeError("made up")
        self.replace(app, "folder_size", broken)
        self.replace(threading, "excepthook", lambda problem: None)
        app.start_sizing()
        self.assertTrue(app.wait_for_sizes()["done"])

    def test_damaged_sizes_are_left_out(self):
        datafiles.save(app.FOLDER_SIZES, {"a": 5, "b": "5", "c": -1, "d": None, "e": True})
        self.assertEqual(app.load_folder_sizes(), {"a": 5})
        self.write_data("folder-sizes.json", "{")
        self.assertEqual(app.load_folder_sizes(), {})

    def write_data(self, name, text):
        with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
            f.write(text)


class Categories(AppCase):
    def sources(self, **found):
        self.replace(app, "SOURCES", {name: (lambda groups=groups: (groups, [])) for name, groups in found.items()})

    def change(self, op, name, **more):
        app.change_category({"op": op, "name": name, **more})

    def test_add_and_remove_games(self):
        self.change("add", "Fruit", ids=["steam:1", "gog:3", "steam:unknown"])
        self.change("remove", "Fruit", ids=["steam:1"])
        self.assertEqual((app.categories, self.saved("categories.json")), ({"Fruit": ["gog:3"]}, {"Fruit": ["gog:3"]}))

    def test_names_are_checked(self):
        self.change("add", "Fruit")
        self.change("add", "Other")
        for op, name, more in (("add", " ", {}), ("add", "x" * 61, {}), ("rename", "Fruit", {"to": "Other"}), ("delete", "None", {}), ("nonsense", "Fruit", {})):
            with self.assertRaises(app.BadRequest):
                self.change(op, name, **more)
        self.assertEqual(set(app.categories), {"Fruit", "Other"})

    def test_importing_again_adds_only_what_is_new(self):
        self.sources(Steam={"Best": ["steam:1"]})
        app.import_categories()
        self.change("remove", "Best", ids=["steam:1"])  # the user doesn't want it there
        self.change("add", "Best", ids=["gog:3"])  # but this one, which Steam knows nothing about
        self.sources(Steam={"Best": ["steam:1", "steam:2"]})
        self.assertEqual(app.import_categories()["added"], {"Best": 1})
        self.assertEqual(app.categories, {"Best": ["gog:3", "steam:2"]})

    def test_an_import_follows_a_renamed_category(self):
        self.sources(Steam={"Best": ["steam:1"]})
        app.import_categories()
        self.change("rename", "Best", to="Favourites")
        self.sources(Steam={"Best": ["steam:1", "steam:2"]})
        app.import_categories()
        self.assertEqual(app.categories, {"Favourites": ["steam:1", "steam:2"]})

    def test_imported_names_can_be_used_here(self):
        """A store may allow names that Game-Shelf doesn't, and then the category couldn't be hidden or renamed."""
        self.sources(Steam={" Best\t": ["steam:1"], "": ["steam:2"], "x" * 80: ["steam:1"], "Two\nlines": ["steam:1"]})
        app.import_categories()
        self.assertEqual(set(app.categories), {"Best", "Unnamed", "x" * 60, "Two lines"})
        for name in list(app.categories):
            self.change("hide", name)
        app.import_categories()
        self.assertEqual((set(app.categories), len(app.hidden)), ({"Best", "Unnamed", "x" * 60, "Two lines"}, 4))

    def test_a_deleted_category_comes_back_whole(self):
        self.sources(Steam={"Best": ["steam:1", "steam:2"]})
        app.import_categories()
        self.change("delete", "Best")
        app.import_categories()
        self.assertEqual(app.categories, {"Best": ["steam:1", "steam:2"]})

    def test_a_store_that_fails_does_not_stop_the_others(self):
        self.sources(GOG={"Mine": ["gog:3"]})
        app.SOURCES["Steam"] = lambda: 1 / 0
        with self.logged("lambda: 1 / 0"):
            self.assertEqual(app.import_categories()["failed"], ["Steam"])
        self.assertEqual(app.categories, {"Mine": ["gog:3"]})

    def test_hidden_stays_with_a_renamed_category(self):
        self.change("add", "Fruit")
        self.change("hide", "Fruit")
        self.change("rename", "Fruit", to="Food")
        self.assertEqual((app.hidden, self.saved("category-info.json")["hidden"]), ({"Food"}, ["Food"]))

    def test_saved_views_follow_a_renamed_category(self):
        self.change("add", "Fruit")
        boxes = [{"k": "cats", "mode": "any", "on": ["Fruit", "Other"]}, {"k": "genres", "mode": "any", "on": ["Fruit"]}]
        app.change_view({"op": "save", "name": "Mine", "settings": {"filters": boxes}})
        app.change_view({"op": "save", "name": "Old form", "settings": {"cat": "Fruit"}})
        self.change("rename", "Fruit", to="Food")
        saved = self.saved("views.json")
        self.assertEqual([b["on"] for b in saved["Mine"]["filters"]], [["Food", "Other"], ["Fruit"]])
        self.assertEqual(saved["Old form"], {"cat": "Food"})

    def test_all_of_it_survives_a_restart(self):
        self.sources(Steam={"Best": ["steam:1"]})
        app.import_categories()
        self.change("hide", "Best")
        before = dict(app.categories), set(app.hidden), json.loads(json.dumps(app.imported))
        for kept in (app.categories, app.hidden, app.imported):
            kept.clear()
        app.load_category_data()
        self.assertEqual((app.categories, app.hidden, app.imported), before)

    def test_a_damaged_file_stops_the_start_instead_of_losing_it(self):
        with open(app.CATEGORIES, "w", encoding="utf-8") as f:
            f.write('{"version": 1, "da')
        with self.assertRaisesRegex(datafiles.CantStart, "damaged"):
            app.load_category_data()
        self.assertTrue(os.path.exists(app.CATEGORIES))


class InstallsFromElsewhere(AppCase):
    """Installs that weren't started here, or before Game-Shelf was opened."""

    def setUp(self):
        super().setUp()
        self.clock, self.got = 1000, {"steam:1": 5, "gog:2": 5}
        self.replace(app, "moves", {})
        self.replace(app, "arriving", {})
        self.replace(app.time, "monotonic", lambda: self.clock)
        self.replace(stores, "installing", lambda listed: [g for g in listed if g["id"] in self.got])
        self.replace(stores, "install_state", lambda g: {"got": self.got[g["id"]], "total": 100} if g["id"] in self.got else None)
        app.games.clear()
        app.games.update((g["id"], g) for g in (stores.make_game("steam", "1", "x"), stores.make_game("gog", "2", "x"), stores.make_game("epic", "3", "x")))

    def look(self, *ids, after=5):
        self.clock += after
        found = app.all_installs(list(ids))
        self.unsure = found["unsure"]
        return sorted(found["progress"]), found["still"]

    def test_one_shows_once_it_moves_and_goes_after_a_standstill(self):
        self.assertEqual(self.look(), ([], []))
        self.assertEqual(self.look(), ([], []))
        self.assertTrue(self.unsure)
        del self.got["steam:1"]
        self.got["gog:2"] = 6
        self.assertEqual(self.look(), (["gog:2"], []))
        self.assertFalse(self.unsure)
        self.assertEqual(self.look(after=app.STANDSTILL), (["gog:2"], []))
        self.assertEqual(self.look(after=1), ([], []))
        self.got["gog:2"] = 7
        self.assertEqual(self.look(), (["gog:2"], []))

    def test_one_that_was_asked_for_shows_right_away_and_says_when_it_stands_still(self):
        self.assertEqual(self.look("steam:1"), (["steam:1"], ["steam:1"]))
        self.got["steam:1"] = 6
        self.assertEqual(self.look("steam:1"), (["steam:1"], []))
        self.assertEqual(self.look("steam:1", after=app.STANDSTILL + 1), (["steam:1"], ["steam:1"]))

    def test_a_cancelled_one_is_forgotten(self):
        self.look()
        self.got["steam:1"] = 6
        self.assertEqual(self.look()[0], ["steam:1"])
        del self.got["steam:1"]
        self.assertEqual(self.look(), ([], []))
        self.assertNotIn("steam:1", app.moves)

    def test_installed_gone_and_custom_games_are_left_out(self):
        app.games["steam:1"]["installed"] = app.games["gog:2"]["gone"] = True
        app.games["custom:9"] = stores.make_game("custom", "9", "x")
        asked = []
        self.replace(stores, "installing", lambda listed: asked.extend(g["id"] for g in listed) or [])
        app.all_installs([])
        self.assertEqual(asked, ["epic:3"])


class ImportedNotes(AppCase):
    """Hidden games and scores from the stores."""

    def bring(self, hidden=(), scores=None, source="GOG Galaxy"):
        app.NOTED[source] = lambda: {"hidden": list(hidden), "scores": scores or {}}
        found = app.import_categories()
        return found["hidden"], found["scores"]

    def test_they_are_added_and_saved(self):
        self.assertEqual(self.bring(["steam:1", "gog:unknown"], {"gog:3": 10, "steam:1": 4}), (1, 2))
        want = {"steam:1": {"hidden": True, "score": 4}, "gog:3": {"score": 10}, "gog:unknown": {"hidden": True}}
        self.assertEqual((app.my_details, self.saved("my-details.json")), (want, want))

    def test_what_was_set_here_wins(self):
        app.change_details({"ids": ["gog:3"], "score": 6, "progress": "done"})
        self.assertEqual(self.bring(["gog:3"], {"gog:3": 10}), (1, 0))
        self.assertEqual(app.my_details, {"gog:3": {"hidden": True, "progress": "done", "score": 6}})

    def test_what_was_undone_here_stays_undone(self):
        self.bring(["gog:3"], {"gog:3": 10})
        app.change_details({"ids": ["gog:3"], "hidden": False, "score": None})
        self.assertEqual(self.bring(["gog:3", "steam:2"], {"gog:3": 8}), (1, 0))
        self.assertEqual(app.my_details, {"steam:2": {"hidden": True}})
        app.imported_notes.clear()  # and after a restart
        app.my_details.clear()
        self.replace(app, "COVER_KEY", app.COVER_KEY)
        app.load_everything()
        self.assertEqual(self.bring(["gog:3", "steam:2"], {"gog:3": 8}), (0, 0))

    def test_what_a_store_takes_back_stays_here(self):
        self.bring(["gog:3"], {"gog:3": 10})
        self.assertEqual(self.bring(), (0, 0))
        self.assertEqual(app.my_details, {"gog:3": {"hidden": True, "score": 10}})

    def test_the_first_start_keeps_details_that_are_already_there(self):
        app.change_details({"ids": ["steam:1"], "score": 6})
        app.my_details.clear()
        app.NOTED["Steam"] = lambda: {"hidden": ["steam:1"], "scores": {}}
        self.assertFalse(os.path.exists(app.CATEGORIES))
        self.replace(app, "COVER_KEY", app.COVER_KEY)
        app.load_everything()
        self.assertEqual((app.my_details, self.saved("my-details.json")), ({"steam:1": {"hidden": True, "score": 6}},) * 2)

    def test_a_store_that_fails_is_named_once_and_the_rest_goes_on(self):
        app.SOURCES["Steam"] = app.NOTED["Steam"] = lambda: 1 / 0
        app.NOTED["GOG Galaxy"] = lambda: {"hidden": [], "scores": {"gog:3": 2}}
        with self.logged("in read_sources", "in read_noted"):
            found = app.import_categories()
        self.assertEqual((found["failed"], found["scores"]), (["Steam"], 1))


class Library(AppCase):
    def read(self, **readers):
        def missing(known):
            raise stores.StoreMissing("not here")
        self.replace(stores, "READERS", {name: readers.get(name, missing) for name in ("steam", "gog", "epic")})
        app.read_stores()

    def test_a_store_that_fails_keeps_its_last_list(self):
        def broken(known):
            raise stores.StoreError("Steam changed.")
        self.replace(stores, "find_root", lambda store: self.folder)  # it's there, unlike in test_missing.py
        self.read(steam=broken, gog=lambda known: [stores.make_game("gog", "3", "Cherry")])
        self.assertEqual(set(app.games), {"steam:1", "steam:2", "gog:3"})
        self.assertEqual(app.errors, {"steam": "Steam changed."})

    def test_a_crash_while_reading_is_reported_too(self):
        self.replace(stores, "find_root", lambda store: self.folder)
        with self.logged("lambda known: 1 / 0"):
            self.read(steam=lambda known: 1 / 0)
        self.assertIn("ZeroDivisionError", app.errors["steam"])

    def test_a_game_the_store_dropped_stays_as_gone(self):
        self.replace(stores, "find_root", lambda store: self.folder)
        self.read(steam=lambda known: [stores.make_game("steam", "1", "Apple")], gog=lambda known: [stores.make_game("gog", "3", "Cherry")])
        self.assertEqual({i: g["gone"] for i, g in app.games.items()}, {"steam:1": False, "steam:2": True, "gog:3": False})
        self.assertEqual(app.games["steam:2"]["title"], "Banana")

    def test_only_games_that_are_gone_can_be_forgotten(self):
        self.replace(stores, "find_root", lambda store: self.folder)
        app.games["steam:2"]["gone"] = True
        app.categories["Fruit"] = ["steam:1", "steam:2"]
        app.favorites.add("steam:2")
        with self.assertRaises(app.BadRequest):
            app.forget({"ids": ["steam:1", "steam:2"]})
        app.forget({"ids": ["steam:2"]})
        self.assertEqual((set(app.games), app.categories, app.favorites), ({"steam:1", "gog:3"}, {"Fruit": ["steam:1"]}, set()))

    def test_the_page_gets_names_in_one_spelling_and_the_saved_ones_stay(self):
        for number, name in (("1", "SEGA"), ("2", "SEGA"), ("3", "Sega")):
            app.games[("gog:" if number == "3" else "steam:") + number]["developer"] = name
        self.assertEqual({g["developer"] for g in app.snapshot()["games"]}, {"SEGA"})
        self.assertEqual(app.games["gog:3"]["developer"], "Sega")

    def test_damaged_favorites_are_set_aside(self):
        with open(app.FAVORITES, "w", encoding="utf-8") as f:
            f.write("oops")
        self.assertEqual(app.load_favorites(), set())
        self.assertTrue(os.path.exists(app.FAVORITES + ".damaged"))

    def test_favorites_and_views_are_saved(self):
        app.change_favorite({"ids": ["steam:1"], "on": True})
        app.change_view({"op": "save", "name": "Mine", "settings": {"sort": "title"}})
        self.assertEqual((app.load_favorites(), app.load_views()), ({"steam:1"}, {"Mine": {"sort": "title"}}))
        app.change_view({"op": "delete", "name": "Mine"})
        self.assertEqual(app.load_views(), {})

    def test_the_last_view_is_kept_apart_from_the_saved_ones(self):
        app.keep_last_view({"name": "Mine", "settings": {"sort": "title"}})
        self.assertEqual(self.saved("last-view.json"), {"name": "Mine", "settings": {"sort": "title"}})
        self.assertEqual(app.snapshot()["lastView"], {"name": "Mine", "settings": {"sort": "title"}})
        self.assertFalse(os.path.exists(app.VIEWS))
        for settings in (None, [], {"q": "x" * 20001}):
            with self.assertRaises(app.BadRequest):
                app.keep_last_view({"settings": settings})
        self.assertEqual(self.saved("last-view.json")["name"], "Mine")

    def test_filters_can_be_turned_off_and_on(self):
        app.turn_options({"names": ["genres", "tags"], "on": False})
        app.turn_options({"names": ["year"], "on": False})
        self.assertEqual((app.snapshot()["turnedOff"], app.load_turned_off()), (["genres", "tags", "year"], {"genres", "tags", "year"}))
        app.turn_options({"names": ["tags", "critics"], "on": True})
        self.assertEqual((app.snapshot()["turnedOff"], self.saved("turned-off.json")), (["genres", "year"], {"options": ["genres", "year"]}))
        for names, on in ((None, True), ([], True), ("year", True), ([5], True), (["<b>"], False), (["a" * 41], False), (["a"] * 201, False), (["year"], None), (["year"], 1)):
            with self.assertRaises(app.BadRequest, msg=str((names, on))):
                app.turn_options({"names": names, "on": on})
        self.assertEqual(app.load_turned_off(), {"genres", "year"})

    def test_a_strange_list_of_turned_off_filters_is_ignored(self):
        for found, wanted in ((None, set()), ("year", set()), (["year", 5, None], {"year"})):
            app.save_json(app.TURNED_OFF, {"options": found})
            self.assertEqual(app.load_turned_off(), wanted)

    def test_removing_a_custom_game_leaves_no_trace(self):
        game = app.change_custom({"action": "save", "title": "My own"})
        self.assertEqual(app.games[game]["title"], "My own")
        app.change_category({"op": "add", "name": "Fruit", "ids": [game]})
        app.change_favorite({"ids": [game], "on": True})
        app.change_custom({"action": "remove", "id": game})
        self.assertNotIn(game, app.games)
        self.assertEqual((self.saved("custom-games.json"), self.saved("categories.json"), app.load_favorites()), ({}, {"Fruit": []}, set()))


class QuickStart(AppCase):
    """The window that shows the first time only."""

    def start(self):
        app.quick["due"] = None
        app.load_store_settings()
        return app.snapshot()["quickStart"]

    def test_it_shows_until_it_was_gone_through(self):
        self.assertTrue(self.start())
        app.save_json(app.LIBRARY, {})  # the stores have been read, but the window was closed before the questions
        self.assertTrue(self.start())
        app.handle_quick_start({"action": "done"})
        self.assertFalse(app.snapshot()["quickStart"])
        self.assertFalse(self.start())

    def test_not_for_someone_who_used_game_shelf_before(self):
        for path in (app.LIBRARY, app.CATEGORIES):
            with self.subTest(path):
                app.save_json(path, {})
                self.assertFalse(self.start())
                self.assertFalse(os.path.exists(app.STORE_SETTINGS))
                os.remove(path)

    def test_it_comes_back_when_that_could_not_be_saved(self):
        self.start()
        self.replace(datafiles, "place", lambda files: (_ for _ in ()).throw(datafiles.NotSaved("x", OSError("full"))))
        with self.assertRaises(datafiles.NotSaved):
            app.handle_quick_start({"action": "done"})
        self.assertTrue(app.quick["due"])

    def test_reading_the_stores_says_how_far_it_is(self):
        self.replace(stores, "find_root", lambda store: self.folder)
        seen = []
        self.replace(stores, "READERS", {store: lambda known, store=store: seen.append((store, dict(app.quick))) or [] for store in ("steam", "gog")})
        self.replace(app, "start_sizing", lambda: None)
        self.replace(app.saves, "load", lambda: None)
        app.quick["reading"] = True
        app.first_refresh()
        self.assertEqual([(store, q["store"], q["done"], q["total"], q["reading"]) for store, q in seen], [("steam", "steam", 0, 2, True), ("gog", "gog", 1, 2, True)])
        self.assertFalse(app.quick["reading"])

    def test_a_second_refresh_waits_so_the_newer_reading_stays(self):
        self.replace(stores, "find_root", lambda store: self.folder)
        self.replace(app, "start_sizing", lambda: None)
        begun, go, title = threading.Event(), threading.Event(), ["Old"]

        def read(known):
            found = [stores.make_game("steam", "1", title[0])]
            if title[0] == "Old":
                begun.set()
                go.wait(5)
            return found
        self.replace(stores, "READERS", {"steam": read})
        first = threading.Thread(target=app.refresh)
        first.start()
        self.assertTrue(begun.wait(5))
        title[0] = "New"
        second = threading.Thread(target=app.refresh)
        second.start()
        second.join(.2)
        self.assertTrue(second.is_alive())
        go.set()
        first.join(5)
        second.join(5)
        self.assertEqual(app.games["steam:1"]["title"], "New")

    def test_nothing_goes_online_by_itself_before_the_user_was_asked(self):
        self.start()
        asked, wait = [], threading.Event()
        self.replace(saves, "update", lambda again=False: asked.append("list") or wait.set())
        self.replace(saves, "table", {"checked": 0, "etag": "", "games": {}})
        self.replace(saves, "retry_at", 0)
        self.replace(saves, "ready", False)
        self.replace(saves, "problem", "")
        self.replace(giveaways, "stale", lambda source: True)
        for handle, more in ((giveaways.handle, ()), (deals.handle, ()), (addons.handle_daily, (app.listed_games,))):
            answer = app.by_itself(handle, {"action": "daily-check" if not more else "check"}, "daily-check" if not more else "check", *more)
            self.assertFalse(answer["due"])  # and a request would have failed this test
        saves.load()
        self.assertEqual((asked, saves.ready, "isn't on this PC yet" in saves.problem), ([], True, True))
        app.handle_quick_start({"action": "done"})
        self.assertTrue(wait.wait(5))
        self.assertEqual(asked, ["list"])
        self.assertTrue(app.by_itself(giveaways.handle, {"action": "list"}, "daily-check")["due"])

    def test_the_list_is_fetched_once_when_the_look_up_does_it(self):
        self.start()
        begun = []
        self.replace(saves, "load", lambda: begun.append(1))
        app.handle_quick_start({"action": "done", "getting": True})
        app.handle_quick_start({"action": "done"})  # the page's second one
        time.sleep(.05)
        self.assertEqual(begun, [])

    def test_the_weekly_list_can_be_turned_off_and_on(self):
        begun = threading.Event()
        self.replace(saves, "load", begun.set)
        app.change_setting({"name": "saveList", "value": "asked"})
        self.assertFalse(saves.allowed() or begun.is_set())
        app.change_setting({"name": "saveList", "value": "weekly"})
        self.assertTrue(saves.allowed() and begun.wait(5))

    def test_the_page_never_waits_for_reading_that_failed(self):
        self.replace(app, "refresh", lambda: 1 / 0)
        self.replace(app.logs, "problem", lambda: None)
        app.quick["reading"] = True
        app.first_refresh()
        self.assertFalse(app.quick["reading"])

    def test_the_time_it_takes_fits_the_games(self):
        for module, table in ((gameinfo, {"gog": {}, "steam": {}}), (addons, {"steam": {}, "gog": {}}), (reviews, {"checked": 0, "games": {}, "none": []})):
            self.replace(module, "table", table)
        few = app.online.seconds(app.listed_games())
        self.assertEqual((few["dlc"], few["sizes"]), (0, 0))
        self.assertTrue(few["saves"] and few["reviews"] and few["details"])
        many = [stores.make_game("gog", str(n), f"Game {n}") for n in range(3000)]
        self.assertTrue(200 < sum(app.online.seconds(many).values()) < 1200)
        self.assertEqual(set(app.online.seconds([]).values()), {0})
        self.assertEqual(set(few), set(app.online.ALL))


class Restart(AppCase):
    def test_what_was_kept_is_there_after_a_restart(self):
        for module, table in ((gameinfo, {"gog": {}, "steam": {}}), (addons, {"steam": {}, "gog": {}}), (reviews, {"checked": 0, "games": {}, "none": []}), (sizes, {"gog": {}, "epic": {}, "checked": 0})):
            self.replace(module, "table", table)
        self.replace(app, "COVER_KEY", app.COVER_KEY)
        app.save_json(app.LIBRARY, app.games)
        app.change_details({"ids": ["steam:1"], "hidden": True, "progress": "done", "score": 8})
        app.turn_options({"names": ["tags", "drive"], "on": False})
        app.change_category({"op": "add", "name": "Fruit", "ids": ["steam:2"]})
        app.change_favorite({"ids": ["gog:3"], "on": True})
        app.change_view({"op": "save", "name": "Mine", "settings": {"sort": "title"}})
        app.keep_last_view({"name": "Mine", "settings": {"sort": "year"}})
        gameinfo.table["steam"]["1"] = {"checked": 5, "rating": gameinfo.american("t")}
        gameinfo.save()
        reviews.table.update(checked=6, none=["gog:3"])
        datafiles.save(reviews.FILE, reviews.table)
        sizes.table.update(gog={"3": ["build", 7]}, checked=8)
        sizes.save()
        tables = {module: json.loads(json.dumps(module.table)) for module in (gameinfo, reviews, sizes)}
        before = app.snapshot()

        for kept in (app.games, app.categories, app.views, app.last_view, app.turned_off, app.favorites, app.my_details):
            self.assertTrue(kept)
            kept.clear()
        gameinfo.table.update(gog={}, steam={})
        reviews.table = {"checked": 0, "games": {}, "none": []}
        sizes.table.update(gog={}, epic={}, checked=0)
        app.load_everything()
        self.assertEqual({module: module.table for module in tables}, tables)
        after = app.snapshot()
        for part in ("games", "details", "turnedOff", "categories", "favorites", "views", "lastView"):
            with self.subTest(part):
                self.assertTrue(before[part])
                self.assertEqual(after[part], before[part])


class Requests(AppCase):
    """What the local server gives to whom."""

    def setUp(self):
        super().setUp()
        server = app.Server(("127.0.0.1", 0), app.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.replace(app, "PORT", server.server_address[1])
        app.KEY = "the-key"  # normally set when the program starts

    def ask(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", app.PORT, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
        answer = connection.getresponse()
        return answer.status, answer.read().decode("utf-8"), answer.headers

    def post(self, path, body, **headers):
        return self.ask("POST", path, json.dumps(body) if not isinstance(body, (bytes, str)) else body, X_Token=app.TOKEN, **headers)

    def test_the_page_needs_its_key(self):
        for path in ("/", "/?key=", "/?key=wrong", "/?key=the-key&x=1", "/?key=%74he-key"):
            status, text, _ = self.ask("GET", path)
            self.assertEqual(status, 403)
            self.assertNotIn(app.TOKEN, text)
        status, text, _ = self.ask("GET", "/?key=the-key")
        self.assertEqual(status, 200)
        self.assertIn(app.TOKEN, text)

    def test_only_our_own_script_may_run(self):
        first, second = (self.ask("GET", "/?key=the-key") for _ in range(2))
        rule = first[2]["Content-Security-Policy"]
        nonce = re.search(r"script-src 'nonce-([\w-]+)'", rule)[1]
        self.assertIn(f'<script nonce="{nonce}">', first[1])
        self.assertNotIn(nonce, second[1])
        self.assertIn("default-src 'none'", rule)
        self.assertEqual(first[2]["X-Frame-Options"], "DENY")

    def test_the_library_and_commands_need_the_token(self):
        for method, path in (("GET", "/api/library"), ("POST", "/api/ping"), ("POST", "/api/category")):
            self.assertEqual(self.ask(method, path, "{}" if method == "POST" else None)[0], 403)
            self.assertEqual(self.ask(method, path, "{}" if method == "POST" else None, X_Token="wrong")[0], 403)
        self.assertEqual(self.post("/api/ping", {})[0], 200)
        self.assertEqual(self.ask("GET", "/api/library", X_Token=app.TOKEN)[0], 200)

    def test_another_site_pointing_its_name_here_gets_nothing(self):
        for host in ("evil.example", f"evil.example:{app.PORT}", f"localhost:{app.PORT}"):
            self.assertEqual(self.ask("GET", "/?key=the-key", Host=host)[0], 403)
            self.assertEqual(self.post("/api/ping", {}, Host=host)[0], 403)

    def test_covers_do_not_tell_others_which_games_are_here(self):
        self.assertEqual(self.ask("GET", "/cover/steam:1")[:2], self.ask("GET", "/cover/steam:unknown")[:2])
        self.assertEqual(self.ask("GET", "/cover/steam:1")[0], 403)

    def test_unreadable_requests(self):
        for body in ("nonsense", "[1]", "[" * 100000):
            self.assertEqual(self.post("/api/category", body)[0], 400)
        self.assertEqual(self.ask("POST", "/api/ping", None, X_Token=app.TOKEN, Content_Length=str(app.MOST_BODY + 1))[0], 400)
        self.assertEqual(self.ask("POST", "/api/ping", None, X_Token=app.TOKEN, Content_Length="-1")[0], 400)

    def test_a_mistake_is_explained(self):
        status, text, _ = self.post("/api/category", {"op": "delete", "name": "None"})
        self.assertEqual((status, json.loads(text)), (400, {"error": "That category no longer exists."}))

    def test_what_only_the_server_knows_is_not_sent(self):
        game = json.loads(self.ask("GET", "/api/library", X_Token=app.TOKEN)[1])["games"][0]
        self.assertFalse([k for k in game if k.startswith("_")])

    def test_only_folders_it_found_itself_are_opened(self):
        app.games["steam:1"].update(installed=True, path=self.folder)
        opened = []
        self.replace(system, "open_folder", opened.append)
        self.assertEqual(self.post("/api/launch", {"id": "steam:1", "action": "saves", "path": DATA})[0], 400)
        self.assertEqual(opened, [])
        self.assertEqual(self.post("/api/launch", {"id": "steam:1", "action": "folder"})[0], 200)
        self.assertEqual(opened, [self.folder])

    def test_play_uses_the_store_or_the_chosen_loader(self):
        app.games["steam:1"].update(installed=True, path=self.folder)
        done = []
        self.replace(system, "open_address", done.append)
        self.replace(system, "start_program", lambda *a: done.append(a))
        self.post("/api/launch", {"id": "steam:1", "action": "play"})
        loader = self.write("loader.exe")
        app.chosen_loaders["steam:1"] = {"path": loader, "args": "-x"}
        self.post("/api/launch", {"id": "steam:1", "action": "play"})
        self.assertEqual(done, ["steam://rungameid/1", (loader, "-x")])
