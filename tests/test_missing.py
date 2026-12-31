"""Everything keeps working when some or all of the stores aren't on this PC."""
import http.client
import itertools
import json
import os
import shutil
import threading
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
