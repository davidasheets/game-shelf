"""Everything the page can ask for: with good requests, with wrong values in them, and while nothing can be saved."""
import contextlib
import copy
import errno
import http.client
import json
import os
import re
import subprocess
import threading
import time
from unittest import mock

import addons
import app
import custom
import datafiles
import deals
import export
import giveaways
import loaders
import logs
import online
import region
import saves
import settings
import stores
import system
import updates
import wishlists

from . import DATA, HOME, Case
from .test_malformed import GOOD, Files

IMPORT = app.import_categories
WRONG = (None, 5, -1.5, True, "x", "", [], {}, [None], [[]], ["x"], {"a": None}, "\ud800", "9" * 30, float("inf"), 10 ** 30)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
GONE = {**GOOD["library.json"], "steam:3": stores.make_game("steam", "3", "Left", gone=True)}


class Page(Files):
    """The server with something in every data file, asked as the page does."""

    def setUp(self):
        super().setUp()
        self.game = os.path.dirname(self.write_file("Moon", "moon.exe", text=b"MZ"))
        self.loader, self.picture = self.write_file("Moon", "loader.exe"), self.write_file("cover.png", text=PNG)
        self.write_file("Steam", stores.MARKS["steam"])
        self.steam = os.path.join(self.folder, "Steam")
        self.started, self.opened = [], []
        for module, name, instead in (
                (logs, "problem", lambda: None), (logs, "note", lambda *args: None), (app, "refresh", lambda: None), (app, "import_categories", IMPORT),
                (app, "SOURCES", {"Steam": lambda: ({"Later": ["steam:2"], "Mine": ["steam:2"]}, [])}), (app, "NOTED", {"Steam": lambda: {"hidden": ["gog:1"], "scores": {"steam:2": 9}}}),
                (online, "start", lambda names, listed: [n for n in online.ALL if n in names]), (updates, "check", lambda *args: {}), (updates, "state", {"done": 0, "total": 0, "stop": False}),
                (wishlists, "accounts", lambda: {"steam": ("1", "Me"), "gog": ("Me", "Me")}), (wishlists, "READ", {s: self.wishlist for s in ("steam", "gog")}),
                (deals, "check", lambda *args: 0), (deals, "search", lambda text: [str(text)]), (deals, "local_search", lambda text: ([str(text)], "")), (deals, "local_prices", lambda *args, **more: ""), (deals, "due", lambda: False), (giveaways, "ask", lambda source: None),
                (addons, "update_prices", lambda ids: {"prices": {i: 1 for i in ids}}), (addons, "check_today", lambda games: None), (addons, "daily", dict(addons.daily)), (addons, "whole", set()),
                (custom, "find_covers", lambda title, *files: {"covers": [str(title)]}), (export, "save", lambda found: "x"), (system, "browse", lambda what, start: ""),
                (system, "open_folder", self.opened.append), (system, "open_address", self.opened.append), (system, "start_program", lambda *args: self.started.append(args)),
                (deals, "offered", {}), (app, "last_seen", 0), (app, "removing", {})):
            self.replace(module, name, instead)
        self.settings, self.marks = copy.deepcopy(deals.settings), copy.deepcopy(giveaways.marks)
        self.kept = [app.categories, app.hidden, app.imported, app.imported_notes, app.views, app.last_view, app.turned_off, app.chosen, app.favorites, app.my_details, app.chosen_loaders,
                     app.games, app.held, app.agreed, custom.mine, deals.wishes, deals.settings, giveaways.marks, addons.table, addons.daily, stores.chosen_folders, app.quick, online.unfinished, region.now]
        server = app.Server(("127.0.0.1", 0), app.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.replace(app, "PORT", server.server_address[1])
        self.connection = http.client.HTTPConnection("127.0.0.1", app.PORT, timeout=20)
        self.addCleanup(self.connection.close)

    write_file = Case.write

    def wishlist(self, who):
        return [{"number": "77", "title": "Pear", "thumb": "", "added": 0}], {"77"}

    def fresh(self):
        """As after a start with these files."""
        for name in os.listdir(DATA):
            if os.path.isfile(os.path.join(DATA, name)):
                os.remove(os.path.join(DATA, name))
        for kept, first in ((deals.settings, self.settings), (giveaways.marks, self.marks)):
            kept.clear()
            kept.update(copy.deepcopy(first))
        self.all_good()
        game = {**GONE["gog:1"], "path": self.game, "installed": True, "size": 7}
        self.write("library.json", data={**GONE, "gog:1": game})
        self.write("custom-games.json", data={"c1": {**GOOD["custom-games.json"]["c1"], "program": os.path.join(self.game, "moon.exe"), "folder": self.game, "size": 5, "autoSize": False}, "c2": GOOD["custom-games.json"]["c2"]})
        self.write("favorites.json", data={"games": ["gog:1", "steam:3", "custom:c2"]})
        self.write("categories.json", data={"Mine": ["gog:1", "steam:3", "custom:c2"], "Other": []})
        self.write("my-details.json", data={"gog:1": {"score": 5}, "steam:3": {"score": 6}, "custom:c2": {"score": 7}})
        self.write("loaders.json", data={i: {"path": self.loader, "args": ""} for i in ("gog:1", "steam:3")})
        self.write("views.json", data={"All": {"q": "", "filters": [{"k": "cats", "on": ["Mine"]}]}})
        self.start()
        self.kept[18] = addons.table  # start puts a new one there
        deals.offered.update({"900": {"id": "900", "ids": ["900"], "title": "Fig", "steam": "", "thumb": "", "cheapest": None}})

    def commands(self):
        """[(address, a good request)]. Each address of the server has at least one."""
        one, ids = {"id": "gog:1"}, {"ids": ["gog:1", "steam:2"]}
        new = {"action": "save", "title": "New", "program": self.loader, "args": "-x", "folder": self.game, "autoSize": True, "size": "5", "cover": self.picture, "developer": "Me", "publisher": "You",
               "genres": "A, B", "year": "2020", "critics": "80", "hours": "2", "summary": "Text", "added": "2024-01-02"}
        return [
            ("ping", {}), ("refresh", {}), ("import", {}), ("uninstalled", ids), ("installing", ids), ("stores", {}), ("quick-start", {"action": "progress"}), ("quick-start", {"action": "offer"}), ("quick-start", {"action": "done"}), ("store", {"action": "folder", "store": "steam", "folder": self.steam}),
            ("store", {"action": "folder", "store": "steam", "folder": ""}), ("store", {"action": "agree", "store": "steam", "why": "away", "name": ""}), ("store", {"action": "sharing", "store": "steam"}), ("store", {"action": "open", "store": "steam"}),
            ("licenses", {}), ("data-folder", {}), ("export", {}), ("category", {"op": "add", "name": "New", **ids}), ("category", {"op": "remove", "name": "Mine", **ids}), ("category", {"op": "delete", "name": "Mine"}),
            ("category", {"op": "rename", "name": "Mine", "to": "Yours"}), ("category", {"op": "hide", "name": "Other"}), ("category", {"op": "show", "name": "Mine"}), ("view", {"op": "save", "name": "New", "settings": {"q": "x"}}),
            ("view", {"op": "delete", "name": "All"}), ("options", {"names": ["tags"], "on": False}), ("last-view", {"name": "New", "settings": {"q": "y"}}), ("forget", {"ids": ["steam:3"]}), ("favorite", {"ids": ["steam:2"], "on": True}),
            ("updates", {"action": "check"}), ("updates", {"action": "progress"}), ("updates", {"action": "cancel"}), ("settings", {"name": "messages", "value": settings.SETTINGS["messages"]["choices"][0][0]}),
            ("settings", {"name": "country", "value": "JP"}), ("details", {**ids, "hidden": True, "progress": "done", "score": 9}), ("loader", {**one, "op": "set", "path": self.loader, "args": "-x"}), ("loader", {**one, "op": "clear"}), ("loader-choices", one), ("wiki", ids),
            ("online", {"start": ["dlc"], "about": True}), ("online", {"action": "forget"}), ("dlc-prices", {"ids": ["steam:7"]}), ("dlc-daily", {"action": "turn", "on": False}), ("dlc-daily", {"action": "check"}),
            *(("dlc-mark", {"ids": ["gog:8", "steam:7"], "what": what}) for what in addons.MARKS), ("folder-sizes", {}),
            ("custom", new), ("custom", {**new, "id": "custom:c1", "cover": None}), ("custom", {"action": "remove", "id": "custom:c2"}), ("custom", {"action": "inspect", "path": self.game}), ("custom", {"action": "covers", "title": "Moon"}),
            ("custom", {"action": "browse", "what": "folder", "start": self.game}), ("custom", {"action": "scan", "folder": self.folder}), ("wishlist", {"action": "stores"}), ("wishlist", {"action": "bring", "store": "steam"}), ("wishlist", {"action": "bringing"}), ("wishlist", {"action": "list"}),
            ("wishlist", {"action": "search", "text": "Fig"}), ("wishlist", {"action": "checking"}), ("wishlist", {"action": "check", "all": True, "id": "9"}), ("wishlist", {"action": "add", "id": "900"}), ("wishlist", {"action": "remove", "id": "9"}),
            ("wishlist", {"action": "want", "id": "9", "want": "3.5"}), ("wishlist", {"action": "told", "ids": ["9"]}), ("wishlist", {"action": "own-seen", "ids": ["9"]}), ("wishlist", {"action": "daily", "on": True}), ("wishlist", {"action": "off", "percent": 40}), ("settings", {"name": "cheapshark", "value": "on"}),
            ("giveaways", {"action": "check"}), ("giveaways", {"action": "seen"}), ("giveaways", {"action": "daily", "on": False}), ("giveaways", {"action": "luna"}), ("giveaways", {"action": "list"}),
            ("saves", one), ("launch", {**one, "action": "folder"}), ("launch", {**one, "action": "play"}), ("launch", {"id": "custom:c1", "action": "play"}), ("launch", {"id": "steam:2", "action": "install"})]

    def ask(self, what, body):
        self.connection.request("POST", "/api/" + what, json.dumps(body), {"X-Token": app.TOKEN})
        answer = self.connection.getresponse()
        text = answer.read()
        found = json.loads(text, parse_constant=lambda name: self.fail(f"The page can't read {name}"))
        if answer.status != 200:
            self.assertEqual(found.keys(), {"error"})
        return answer.status, found

    def memory(self):
        return copy.deepcopy(self.kept) + [app.sharing_checked]

    def after_a_start(self):
        """What the page would show from what was saved."""
        now = self.sent()
        self.check(now)
        again = self.start()
        self.kept[18] = addons.table
        for part in ("games", "categories", "hidden", "views", "lastView", "turnedOff", "settings", "favorites", "details"):
            self.assertEqual(again["library"][part], now["library"][part], part)
        for part in ("deals", "giveaways"):
            self.assertEqual(again[part], now[part])


class Good(Page):
    def test_every_command_works_and_is_kept(self):
        with open(os.path.join(HOME, "app.py"), encoding="utf-8") as f:
            self.assertEqual({what for what, _ in self.commands()}, set(re.findall(r'"/api/([\w-]+)"', f.read())) - {"library", "hello"})
        for what, body in self.commands():
            with self.subTest(what=what, body=body):
                self.fresh()
                status, found = self.ask(what, body)
                self.assertEqual(status, 200, found)
                self.after_a_start()


class WrongRequests(Page):
    def try_wrong(self, part):
        """Every field with every wrong value: it's either done or refused with a reason, and then nothing has changed."""
        self.fresh()
        before, tried = self.memory(), 0
        for what, good in self.commands()[part::2]:
            for field in good:
                for body in [{k: v for k, v in good.items() if k != field}, *({**good, field: wrong} for wrong in WRONG)]:
                    with self.subTest(what=what, field=field, body=body):
                        try:
                            status, found = self.ask(what, body)
                            self.assertIn(status, (200, 400), found)
                            if status == 400:
                                self.assertEqual(self.memory(), before)
                            elif self.memory() != before:
                                self.after_a_start()
                        finally:
                            if self.memory() != before:
                                self.fresh()
                                before = self.memory()
                    tried += 1
        self.assertGreater(tried, 700)

    def test_a_wrong_value_in_every_field(self):
        self.try_wrong(0)

    def test_a_wrong_value_in_every_field_of_the_others(self):
        self.try_wrong(1)

    def test_requests_that_are_no_request(self):
        for body in (None, 5, "x", [], [[]]):
            self.assertEqual(self.ask("category", body)[0], 400)


class NotSaved(Page):
    """A full disk, or another program such as a virus scanner that has the file open."""

    def disk(self):
        found = {}
        for name in os.listdir(DATA):
            if name.endswith(".json"):
                with open(os.path.join(DATA, name), "rb") as f:
                    found[name] = json.loads(f.read())
        return found

    @contextlib.contextmanager
    def failing(self, at):
        """The file that's saved as number "at" can't be replaced."""
        real, done, self.stuck = os.replace, [], None

        def replace(old, new):
            if new.endswith(".json"):
                if new not in done:
                    done.append(new)
                if done.index(new) == at:
                    self.stuck = os.path.basename(new)
                    raise PermissionError(errno.EACCES, "Access is denied", new)
            real(old, new)
        with mock.patch.object(os, "replace", replace), mock.patch.object(time, "sleep", lambda seconds: None):
            yield

    def test_a_change_is_saved_whole_or_not_at_all(self):
        tried = 0
        for what, body in self.commands():
            for at in range(5):
                with self.subTest(what=what, body=body, at=at):
                    self.fresh()
                    memory, disk = self.memory(), self.disk()
                    with self.failing(at):
                        status, found = self.ask(what, body)
                    if not self.stuck:  # all was saved
                        break
                    tried += 1
                    if (what, body.get("action")) == ("launch", "play") or self.stuck == "folder-sizes.json":
                        self.assertEqual(status, 200, found)  # the game runs whether or not that could be noted, and sizes are measured again
                        continue
                    self.assertEqual(status, 500)
                    self.assertIn("couldn't be saved", found["error"])
                    self.assertEqual(self.memory(), memory)
                    self.assertEqual(self.disk(), disk)
                    self.assertEqual([n for n in os.listdir(DATA) if n.endswith(".tmp")], [])
                    self.assertEqual(self.ask(what, body)[0], 200)  # and it works once saving does
                    self.after_a_start()
        self.assertGreater(tried, 25)


class Saving(Case):
    """datafiles.save and change, on their own."""

    def setUp(self):
        super().setUp()
        self.one, self.two = (os.path.join(self.folder, name) for name in ("favorites.json", "views.json"))
        self.waits = []
        self.replace(time, "sleep", self.waits.append)

    def left(self):
        return sorted(os.listdir(self.folder))

    def test_a_file_that_is_held_for_a_moment_is_tried_again(self):
        real, times = os.replace, []

        def busy(old, new):
            times.append(new)
            if len(times) < 4:
                raise PermissionError(errno.EACCES, "Access is denied", new)
            real(old, new)
        with mock.patch.object(os, "replace", busy):
            datafiles.save(self.one, {"games": []})
        self.assertEqual((datafiles.load(self.one), len(times), self.waits), ({"games": []}, 4, list(datafiles.WAITS[:3])))

    def test_a_file_another_program_really_has_open(self):
        datafiles.save(self.one, {"games": ["a"]})
        with open(self.one, "rb"):  # Windows lets nobody replace it now
            with self.assertRaisesRegex(datafiles.NotSaved, "favorites.json couldn't be saved"):
                datafiles.save(self.one, {"games": ["b"]})
        self.assertEqual((datafiles.load(self.one), self.left()), ({"games": ["a"]}, ["favorites.json"]))

    def test_a_full_drive(self):
        datafiles.save(self.one, {"games": ["a"]})
        real = datafiles.write

        def full(path, content):
            real(path, content[:5])
            if path.startswith(self.two):
                raise OSError(errno.ENOSPC, "No space left on device", path)
        kept = {"a"}
        with mock.patch.object(datafiles, "write", full), self.assertRaisesRegex(datafiles.NotSaved, "No space left"):
            with datafiles.change(kept):
                kept.add("b")
                datafiles.save(self.one, {"games": ["b"]})
                datafiles.save(self.two, {})
        self.assertEqual((kept, datafiles.load(self.one), self.left(), self.waits), ({"a"}, {"games": ["a"]}, ["favorites.json"], []))

    def test_nothing_is_written_when_the_change_itself_fails(self):
        kept, many = {"a": [1]}, [1]
        with self.assertRaises(ZeroDivisionError), datafiles.change(kept, many):
            kept["a"].append(2)
            many.append(2)
            datafiles.save(self.one, {})
            1 / 0
        self.assertEqual((kept, many, self.left()), ({"a": [1]}, [1], []))
        datafiles.save(self.one, {})  # and the next save isn't held back
        self.assertEqual(self.left(), ["favorites.json"])

    def test_a_change_within_a_change_waits_for_the_outer_one(self):
        with self.assertRaises(ZeroDivisionError), datafiles.change():
            with datafiles.change():
                datafiles.save(self.one, {})
            self.assertEqual(self.left(), [])
            1 / 0
        self.assertEqual(self.left(), [])

    def test_a_change_holds_back_only_its_own_saves(self):
        with datafiles.change():
            datafiles.save(self.one, {})
            other = threading.Thread(target=datafiles.save, args=(self.two, {}))
            other.start()
            other.join(20)
            self.assertEqual(self.left(), ["views.json"])
        self.assertEqual(self.left(), ["favorites.json", "views.json"])


class AtOnce(Page):
    def test_changes_at_the_same_time_are_all_kept(self):
        """Every part of the page sends its changes without waiting for the others."""
        self.fresh()
        problems = []

        def work(n):
            try:
                for i in range(8):
                    app.change_category({"op": "add", "name": f"Group {n}.{i}", "ids": ["steam:2"]})
                    app.change_view({"op": "save", "name": f"View {n}.{i}", "settings": {}})
                    app.change_custom({"action": "save", "title": f"Game {n}.{i}"})
                    app.change_favorite({"ids": [f"custom:{next(k for k, g in list(custom.mine.items()) if g['title'] == f'Game {n}.{i}')}"], "on": True})
            except Exception as e:
                problems.append(e)
        workers = [threading.Thread(target=work, args=(n,)) for n in range(6)]
        for w in workers:
            w.start()
        for w in workers:
            w.join(60)
        self.assertEqual(problems, [])
        self.assertEqual((len(app.categories), len(app.views), len(custom.mine), len(app.favorites)), (2 + 48, 1 + 48, 2 + 48, 3 + 48))
        self.after_a_start()


class CannotSaveAtAll(Page):
    def test_it_starts_and_refreshes_anyway(self):
        """Without the list of games being saved, which the next refresh makes up for."""
        self.fresh()
        app.accounts.clear()  # Steam is only a reader here, which can't say who's signed in
        self.replace(app, "unsaved", False)
        self.replace(stores, "READERS", {"steam": lambda known: [stores.make_game("steam", "50", "Brand new")]})
        self.replace(stores, "find_root", lambda store: self.folder)
        with mock.patch.object(datafiles, "place", mock.Mock(side_effect=datafiles.NotSaved("library.json", OSError(errno.ENOSPC, "No space left")))):
            app.COVER_KEY = app.cover_key()
            app.read_stores()
            app.note_accounts()
        self.assertIn("steam:50", app.games)
        self.assertNotIn("steam:50", datafiles.load(app.LIBRARY))
        app.read_stores()  # nothing new this time
        self.assertIn("steam:50", datafiles.load(app.LIBRARY))


class Yours(Page):
    """What the good requests do, beyond being answered."""

    def setUp(self):
        super().setUp()
        self.fresh()

    def good(self, where, **body):
        status, found = self.ask(where, body)
        self.assertEqual(status, 200, found)
        return found

    def refused(self, why, where, **body):
        before, disk = self.memory(), datafiles.load(custom.FILE)
        status, found = self.ask(where, body)
        self.assertEqual(status, 400)
        self.assertIn(why, found["error"])
        self.assertEqual((self.memory(), datafiles.load(custom.FILE)), (before, disk))

    def test_a_stores_folder(self):
        for folder in (self.game, os.path.join(self.folder, "Nowhere"), "Steam", "\\\\nas\\Steam"):
            self.refused("doesn't look like Steam's folder", "store", action="folder", store="steam", folder=folder)
        self.good("store", action="folder", store="steam", folder=f' "{self.steam}\\." ')
        self.assertEqual(stores.chosen_folders, {"steam": self.steam})
        self.assertEqual(self.good("stores")["steam"], {**self.good("stores")["steam"], "folder": self.steam, "chosen": self.steam})
        stores.chosen_folders.clear()
        app.load_store_settings()
        self.assertEqual(stores.chosen_folders, {"steam": self.steam})
        self.good("store", action="folder", store="steam", folder="")
        self.assertEqual(stores.chosen_folders, {})
        self.refused("isn't one Game-Shelf knows", "store", action="folder", store="origin", folder=self.steam)
        self.refused("isn't something", "store", action="burn", store="steam")

    def test_agreeing_to_another_account_is_kept(self):
        def another(name="Other"):
            app.held["steam"] = {"why": "account", "id": "7", "name": name}
        another("Someone else by now")
        self.good("store", action="agree", store="steam", why="account", name="Other")
        self.assertEqual((set(app.held), app.accounts["steam"]), ({"steam"}, "5"))  # that isn't what the user saw
        another()
        self.good("store", action="agree", store="steam", why="account", name="Other")
        app.accounts.clear()
        app.load_store_settings()
        self.assertEqual((app.held, app.accounts["steam"]), ({}, "7"))
        app.held["steam"] = {"why": "away", "id": "", "name": ""}
        self.good("store", action="agree", store="steam", why="away", name="")
        app.agreed.clear()
        app.load_store_settings()
        self.assertEqual((app.held, app.agreed["steam"]), ({}, "away"))

    def test_a_loader(self):
        self.assertEqual([(c["name"], c["likely"]) for c in self.good("loader-choices", id="gog:1")["choices"]], [("loader.exe", True), ("moon.exe", False)])
        self.refused("isn't installed", "loader-choices", id="steam:2")
        self.refused("There's no file at that path", "loader", id="gog:1", op="set", path=os.path.join(self.game, "gone.exe"))
        self.refused("Use the full path", "loader", id="gog:1", op="set", path="loader.exe")
        self.refused("no longer in your library", "loader", id="gog:99", op="set", path=self.loader)
        found = self.good("loader", id="gog:1", op="set", path=f'"{self.loader}"', args=" -x ")
        self.assertEqual(next(g for g in found["games"] if g["id"] == "gog:1")["loader"], {"path": self.loader, "args": "-x"})
        self.good("launch", id="gog:1", action="play")
        self.assertEqual(self.started, [(self.loader, "-x")])
        for problem, said in ((system.Declined(), "permission prompt was declined"), (OSError(errno.ENOEXEC, "Bad program"), "couldn't start the loader (Bad program)")):
            with mock.patch.object(system, "start_program", mock.Mock(side_effect=problem)):
                self.refused(said, "launch", id="gog:1", action="play")
        os.remove(self.loader)
        self.refused("no longer at", "launch", id="gog:1", action="play")
        self.good("loader", id="gog:1", op="remove")
        self.assertNotIn("gog:1", app.load_loaders())

    def test_adding_a_custom_game(self):
        found = self.good("custom", action="save", title=" Moon ", program=self.loader, args="-w", autoSize=True, cover=self.picture, genres="RPG, rpg, Old", year="1999", critics="80", hours="1.5", added="2024-01-02")
        game = next(g for g in found["games"] if g["id"] == found["id"])
        self.assertEqual((game["title"], game["genres"], game["year"], game["critics"], game["minutes"], game["path"], game["installed"]), ("Moon", ["Old", "RPG"], 1999, 80, 90, self.game, True))
        self.assertEqual(game["size"], app.folder_size(self.game))
        with open(app.games[found["id"]]["_cover"], "rb") as f:
            self.assertEqual(f.read(), PNG)
        self.good("launch", id=found["id"], action="play")
        self.assertEqual(self.started, [(self.loader, "-w")])
        self.assertAlmostEqual(datafiles.load(custom.FILE)[found["id"].removeprefix("custom:")]["lastPlayed"], time.time(), delta=60)

    def test_what_a_custom_game_cannot_have(self):
        covers = os.listdir(custom.COVERS) if os.path.isdir(custom.COVERS) else []
        for field, value, why in (("title", "  ", "Give the game a title"), ("program", "moon.exe", "Use the full path of the program"), ("program", self.picture, "The program has to be"),
                                  ("program", os.path.join(self.game, "gone.exe"), "no program at that path"), ("folder", os.path.join(self.folder, "Gone"), "no folder at that path"),
                                  ("folder", os.path.splitdrive(self.folder)[0] + "\\", "not a whole drive"), ("year", "1200", "release year"), ("critics", "many", "critic score"), ("hours", "-1", "Hours played"),
                                  ("size", "x", "size in GB"), ("added", "2024-13-45", "date can't be used"), ("cover", self.loader, "isn't a picture"), ("cover", os.path.join(self.folder, "gone.png"), "no picture at that path"),
                                  ("cover", "picture.png", "Use the full path of the picture"), ("id", "custom:none", "no longer in Game-Shelf")):
            with self.subTest(field, value=value):
                self.refused(why, "custom", **{"action": "save", "title": "Moon", field: value})
        with mock.patch.object(custom, "fetch", mock.Mock(side_effect=OSError("No internet"))):
            self.refused("couldn't be fetched", "custom", action="save", title="Moon", cover="https://example.com/a.png")
        self.assertEqual(os.listdir(custom.COVERS) if os.path.isdir(custom.COVERS) else [], covers)

    def test_covers_come_and_go_with_the_game(self):
        def here():
            return len(os.listdir(custom.COVERS))
        before = here() if os.path.isdir(custom.COVERS) else 0
        number = self.good("custom", action="save", title="Moon", cover=self.picture)["id"]
        self.assertEqual(here(), before + 1)
        self.good("custom", action="save", id=number, title="Moon", cover=self.picture)
        self.assertEqual(here(), before + 1)
        self.good("custom", action="save", id=number, title="Moon 2", cover=None)
        self.assertEqual(here(), before + 1)
        real = os.replace
        with mock.patch.object(os, "replace", mock.Mock(side_effect=OSError(errno.ENOSPC, "No space left"))):
            for body in ({"action": "save", "title": "Moon 3", "cover": self.picture}, {"action": "remove"}):
                self.assertEqual(self.ask("custom", {"id": number, **body})[0], 500)
        self.assertIs(os.replace, real)
        self.assertEqual(here(), before + 1)  # the cover it had, and it's still shown
        self.assertTrue(os.path.isfile(app.games[number]["_cover"]))
        self.good("custom", action="remove", id=number)
        self.assertEqual(here(), before)

    def test_looking_at_a_program_or_folder(self):
        deep = self.write_file("Sun", "Binaries", "Win64", "sun.exe", text=b"MZ")
        self.write_file("Sun", "Binaries", "Win64", "setup-helper.exe", text=b"MZ" * 50)
        top = os.path.join(self.folder, "Sun")
        with mock.patch.object(system, "about_program", lambda path: ("Unreal Engine", "Epic Games, Inc.")):
            for path in (deep, top):
                found = self.good("custom", action="inspect", path=path)
                self.assertEqual((found["program"], found["folder"], found["title"], found["developer"]), (deep, top, "Sun", ""))
        self.refused("nothing at that path", "custom", action="inspect", path=os.path.join(self.folder, "Gone"))
        self.refused("The program has to be", "custom", action="inspect", path=self.picture)

    def test_choosing_a_file(self):
        asked = []
        with mock.patch.object(system, "browse", lambda what, start: asked.append((what, start)) or self.loader):
            self.assertEqual(self.good("custom", action="browse", what="program", start=os.path.join(self.game, "gone", "gone.exe")), {"path": self.loader})
        self.assertEqual(asked, [("program", self.game)])
        with custom.choosing:
            self.refused("already open", "custom", action="browse", what="program", start="")
        self.refused("isn't something", "custom", action="browse", what="registry")

    def test_starting_a_custom_game_that_cannot(self):
        for problem, said in ((system.Declined(), "permission prompt was declined"), (OSError(errno.ENOEXEC, "Bad program"), "couldn't start the game (Bad program)")):
            with mock.patch.object(system, "start_program", mock.Mock(side_effect=problem)):
                self.refused(said, "launch", id="custom:c1", action="play")
        os.remove(os.path.join(self.game, "moon.exe"))
        self.refused("no longer at", "launch", id="custom:c1", action="play")
        self.refused("no store can open it", "launch", id="custom:c1", action="install")

    def test_forgetting_a_game_leaves_no_trace(self):
        self.good("forget", ids=["steam:3"])
        for name in ("library.json", "categories.json", "favorites.json", "loaders.json", "my-details.json"):
            with open(os.path.join(DATA, name), encoding="utf-8") as f:
                self.assertNotIn("steam:3", f.read(), name)


class FolderLinks(Case):
    """Windows lets a folder point to another one, even to one it's in itself."""

    def link(self, at, to):
        done = subprocess.run(["cmd", "/c", "mklink", "/J", at, to], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.addCleanup(lambda: os.path.isjunction(at) and os.rmdir(at))  # the link alone

    def setUp(self):
        super().setUp()
        self.program = self.write("Game", "bin", "game.exe", text=b"x" * 10)
        self.game, self.other = os.path.join(self.folder, "Game"), os.path.join(self.folder, "Other")
        self.write("Other", "other.exe", text=b"x" * 1000)

    def test_a_link_back_to_the_game_is_no_endless_loop(self):
        self.link(os.path.join(self.game, "bin", "again"), self.game)
        self.assertEqual(app.folder_size(self.game), 10)
        self.assertEqual([c["path"] for c in loaders.choices(self.game)], [self.program])
        self.assertEqual(list(saves.matches(os.path.join(self.game, "**", "*.exe"))), [self.program])

    def test_a_link_to_another_folder_adds_its_programs_but_not_its_size(self):
        self.link(os.path.join(self.game, "mods"), self.other)
        self.assertEqual(app.folder_size(self.game), 10)
        self.assertEqual([c["name"] for c in loaders.choices(self.game)], [os.path.join("bin", "game.exe"), os.path.join("mods", "other.exe")])

    def test_a_game_moved_to_another_drive_behind_a_link_counts(self):
        moved = os.path.join(self.folder, "Moved")
        self.link(moved, self.other)
        self.assertEqual(app.folder_size(moved), 1000)
        self.assertEqual([c["name"] for c in loaders.choices(moved)], ["other.exe"])

    def test_a_link_to_a_folder_that_is_gone(self):
        self.link(os.path.join(self.game, "old"), self.other)
        os.remove(os.path.join(self.other, "other.exe"))
        os.rmdir(self.other)
        self.assertEqual(app.folder_size(self.game), 10)
        self.assertEqual(len(loaders.choices(self.game)), 1)
