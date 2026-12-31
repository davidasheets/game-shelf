"""Everything keeps working when some or all of the stores aren't on this PC."""
import builtins
import functools
import http.client
import itertools
import json
import os
import shutil
import sqlite3
import threading
import time
import traceback
from unittest import mock

import app
import datafiles
import stores
import system

from . import made_up
from .test_app import AppCase

SOURCES, NOTED = dict(app.SOURCES), dict(app.NOTED)  # the real ones, which AppCase replaces
STORES = ("steam", "epic", "gog", "battlenet")
IDS = {"steam": "steam:10", "epic": "epic:One", "gog": "gog:1", "battlenet": "battlenet:Pear"}


class Missing(AppCase):
    def setUp(self):
        super().setUp()
        app.games.clear()
        self.replace(app, "SOURCES", SOURCES)
        self.replace(app, "NOTED", NOTED)
        self.replace(stores, "chosen_folders", {})
        self.replace(system, "gog_account", lambda: ("", ""))
        self.replace(system, "can_open", lambda address: True)
        crashed = []
        self.addCleanup(lambda: self.assertEqual(crashed, []))
        self.replace(app.logs, "problem", lambda: crashed.append(traceback.format_exc()))

    def have(self, *present, how="never installed"):
        """Put these stores on the PC, each with one game, and leave the others out."""
        shutil.rmtree(self.folder)
        os.makedirs(self.folder)
        for store in STORES:
            if store in present:
                root = {"steam": lambda: made_up.steam(self, {10: {"common": {"name": "Apple", "type": "game"}}}, {1: ([10], {})}, installed=[(10, {})]),
                        "epic": lambda: made_up.epic(self, [("One", "Banana", {"categories": [{"path": "games"}]}, {})], collections={"c": ("Cozy", ["One"])}),
                        "gog": lambda: made_up.gog(self, [(1, {"title": {"title": "Cherry"}}, {})], tags=[(1, "Someday")]),
                        "battlenet": lambda: made_up.battlenet(self, {"Pear": {"title": "Pear", "license": 5}}, licenses=[5], installed={"pear": {}})}[store]()
            elif how == "never installed" and store != "gog":  # GOG always uses the same folder
                root = None
            else:
                root = os.path.join(self.folder, "no-" + store)
                if how == "empty folder left":
                    os.makedirs(root)
            self.replace(system, store + "_folder", lambda root=root: root)

    def serve(self):
        server = app.Server(("127.0.0.1", 0), app.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.replace(app, "PORT", server.server_address[1])

    def ask(self, method, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", app.PORT, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body and json.dumps(body), {"X-Token": app.TOKEN})
        answer = connection.getresponse()
        return answer.status, json.loads(answer.read())

    def test_every_mix_of_stores(self):
        self.serve()
        for how in ("never installed", "folder gone", "empty folder left"):
            for present in itertools.chain.from_iterable(itertools.combinations(STORES, n) for n in range(len(STORES) + 1)):
                with self.subTest(how=how, present=present):
                    for kept in (app.games, app.errors, app.categories, app.imported):
                        kept.clear()
                    self.have(*present, how=how)
                    status, found = self.ask("POST", "/api/refresh", {"all": True})
                    self.assertEqual((status, {g["id"] for g in found["games"]}), (200, {IDS[s] for s in present}))
                    self.assertEqual(found["missing"], sorted(set(STORES) - set(present)))
                    self.assertFalse(set(found["errors"]) & set(present))
                    if how != "empty folder left":  # then the store might only need to be opened once
                        self.assertEqual(found["errors"], {})
                    status, found = self.ask("POST", "/api/import", {"all": True})
                    self.assertEqual((status, set(found["categories"])), (200, {n for s, n in (("epic", "Cozy"), ("gog", "Someday")) if s in present}))
                    status, found = self.ask("POST", "/api/stores", {"all": True})
                    self.assertEqual((status, {s for s in STORES if found[s]["folder"]}), (200, set(present)))

    def test_a_launcher_removed_later_leaves_its_last_known_list(self):
        for store in STORES:
            for how in ("never installed", "folder gone", "empty folder left"):
                with self.subTest(store=store, how=how):
                    app.games.clear()
                    self.have(*STORES)
                    app.read_stores()
                    app.games[IDS[store]]["minutes"] = 95
                    self.have(*(s for s in STORES if s != store), how=how)
                    app.read_stores()
                    self.assertEqual({i: g["gone"] for i, g in app.games.items()}, dict.fromkeys(IDS.values(), False))
                    self.assertEqual(app.games[IDS[store]]["minutes"], 95)
                    self.assertFalse(app.games[IDS[store]]["installed"])  # its folder went too
                    self.assertEqual(app.snapshot()["missing"], [store])
                    self.assertEqual(app.errors, {})  # the page's own notice says it better
                    self.assertFalse(datafiles.load(app.LIBRARY)[IDS[store]]["gone"])
                    self.have(*STORES)
                    app.read_stores()
                    self.assertEqual((set(app.games), app.snapshot()["missing"]), (set(IDS.values()), []))

    def switch(self, store):
        """Someone else signs in to this store, with one game of their own. Returns that game's id."""
        later = time.time() + 60
        if store == "steam":
            os.remove(os.path.join(self.folder, "Steam", "steamapps", "appmanifest_10.acf"))  # an installed game stays, whoever's it is
            with mock.patch.object(made_up, "ME", 777):
                made_up.steam(self, {10: {"common": {"name": "Apple", "type": "game"}}, 20: {"common": {"name": "Plum", "type": "game"}}}, {2: ([20], {})})
            changed, found = os.path.join(self.folder, "Steam", "userdata", "777", "config", "localconfig.vdf"), "steam:20"
        elif store == "epic":
            entry = {"appId": {"namespaceId": "ns", "itemId": "item-Two", "appName": "Two"}, "title": "Plum", "owned": True}
            changed, found = self.write("Epic", "cache", "prod", "account", "other", "library-cache.json", text=json.dumps({"items": [entry]})), "epic:Two"
        else:
            os.remove(os.path.join(self.folder, "Galaxy", "storage", "galaxy-2.0.db"))
            made_up.gog(self, [(1, {"title": {"title": "Cherry"}}, {}), (2, {"title": {"title": "Plum"}}, {"user": "88"})])
            self.replace(system, "gog_account", lambda: ("88", "Other"))
            return "gog:2"
        os.utime(changed, (later, later))
        return found

    def test_another_account_signs_in_while_it_runs(self):
        """Battle.net's files don't say whose they are, so only the games can change there. See test_battlenet.py."""
        self.serve()
        for store in ("steam", "epic", "gog"):
            with self.subTest(store=store):
                for kept in (app.games, app.errors, app.accounts, app.switched):
                    kept.clear()
                self.have(*STORES)
                self.write("Steam", "config", "loginusers.vdf", text=made_up.text_vdf({"users": {}}))
                self.replace(system, "gog_account", lambda: ("77", "Me"))
                self.assertEqual(self.ask("POST", "/api/refresh", {"all": True})[1]["switched"], [])
                app.favorites.add(IDS[store])
                new = self.switch(store)
                status, found = self.ask("POST", "/api/refresh", {"all": True})
                self.assertEqual((status, found["switched"], found["errors"]), (200, [store], {}))
                self.assertEqual({g["id"]: g["gone"] for g in found["games"]}, {**dict.fromkeys(IDS.values(), False), new: False, IDS[store]: True})
                self.assertIn(IDS[store], found["favorites"])  # it may only be for a while
                self.assertEqual(self.ask("POST", "/api/store", {"store": store, "action": "seen"})[1]["switched"], [])
                self.assertEqual(self.ask("POST", "/api/refresh", {"all": True})[1]["switched"], [])

    def test_a_store_that_goes_while_it_is_read(self):
        """Before each file in turn that Game-Shelf opens, such as when its launcher is uninstalled just then."""
        self.replace(app.logs, "problem", lambda: None)  # that it couldn't be read is worth a line there
        self.replace(app, "save_json", lambda *a: None)
        real, connect = builtins.open, sqlite3.connect
        for store in STORES:
            for at in range(40):
                with self.subTest(store=store, at=at):
                    for kept in (app.games, app.errors):
                        kept.clear()
                    self.have(*STORES)
                    app.read_stores()
                    root, left = os.path.normcase(getattr(system, store + "_folder")()), [at]
                    roots = [root] + [os.path.normcase(p) for p in system.battlenet_places().values()] * (store == "battlenet")

                    def leave(do, path, *more, **named):
                        if any(r in os.path.normcase(str(path).replace("/", os.sep)) for r in roots):
                            if not left[0]:
                                for folder in roots:
                                    shutil.rmtree(folder, ignore_errors=True)
                            left[0] -= 1
                        return do(path, *more, **named)
                    with mock.patch.object(builtins, "open", functools.partial(leave, real)), mock.patch.object(sqlite3, "connect", functools.partial(leave, connect)):
                        app.read_stores()
                    self.assertEqual({i: g["gone"] for i, g in app.games.items()}, dict.fromkeys(IDS.values(), False))
                    self.assertLessEqual(set(app.errors), {store})
                    if left[0] >= 0:  # it was read before its turn came
                        break
                    app.read_stores()
                    self.assertEqual((app.errors, app.snapshot()["missing"], set(app.games)), ({}, [store], set(IDS.values())))
            self.assertGreater(at, 0, store)
            self.assertLess(at, 39, store)

    def test_an_earlier_error_goes_away_with_the_launcher(self):
        app.errors["steam"] = "Steam changed."
        self.have()
        app.read_stores()
        self.assertEqual(app.errors, {})

    def test_games_that_were_gone_already_stay_gone(self):
        app.games["steam:5"] = stores.make_game("steam", "5", "Old", gone=True)
        self.have()
        app.read_stores()
        self.assertTrue(app.games["steam:5"]["gone"])

    def test_a_game_that_is_still_on_the_drive_stays_installed(self):
        self.have()
        app.games["gog:1"] = stores.make_game("gog", "1", "Cherry", installed=True, path=self.folder)
        app.games["gog:2"] = stores.make_game("gog", "2", "Unplugged", installed=True, path=os.path.join(self.folder, "gone"))
        self.replace(system, "drive_ready", lambda path: False)
        app.read_stores()
        self.assertEqual((app.games["gog:1"]["installed"], app.games["gog:2"]["installed"]), (True, True))

    def test_the_list_of_a_missing_store_can_be_cleared_but_not_of_one_that_is_here(self):
        self.have(*STORES)
        app.read_stores()
        self.have("epic", "gog", "battlenet")
        app.read_stores()
        with self.assertRaises(app.BadRequest):
            app.forget({"ids": ["steam:10", "gog:1", "battlenet:Pear"]})
        app.forget({"ids": ["steam:10"]})
        app.read_stores()
        self.assertEqual(set(app.games), {"epic:One", "gog:1", "battlenet:Pear"})

    def test_opening_a_game_without_its_launcher_is_explained(self):
        """Without this, Windows shows its own message about finding an app for the link."""
        self.serve()
        self.replace(system, "can_open", lambda address: False)
        self.replace(system, "start_gog", lambda number, folder: False)
        for store, name in (("steam", "Steam"), ("epic", "The Epic Games Launcher"), ("gog", "GOG Galaxy"), ("battlenet", "Battle.net")):
            app.games[IDS[store]] = stores.make_game(store, IDS[store].partition(":")[2], "x", installed=True, path=self.folder)
            for action in ("install", "uninstall", "view", "play"):
                with self.subTest(store=store, action=action):
                    status, found = self.ask("POST", "/api/launch", {"id": IDS[store], "action": action})
                    self.assertEqual(status, 400)
                    self.assertIn(name + " couldn't be found", found["error"])
            self.assertEqual(self.ask("POST", "/api/store", {"store": store, "action": "open"})[0], 400)
        self.assertEqual(app.removing, {})
