"""Closing Game-Shelf in the middle of a look-up, and going on at the next start. This runs the real program, with made-up websites."""
import contextlib
import http.client
import io
import json
import os
import re
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import addons
import app
import datafiles
import gameinfo
import online
import reviews
import sizes
import stores

from . import HOME, Case
from .test_app import AppCase

GAMES = 250
# The program itself. Request number STOP never gets an answer, so it's in the middle of something when it's closed.
PROGRAM = r"""
import io, os, runpy, sys, threading, time
folder, port, stop = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.environ["GAME_SHELF_TEST_FOLDER"] = folder
import tests  # nothing real can be reached with this
os.environ.update(GAME_SHELF_DATA=folder, GAME_SHELF_PORT=port)
import web, store_gog
lock, asked = threading.Lock(), []
def answer(request, timeout):
    with lock:
        asked.append(request.full_url)
        number = len(asked)
        with open(os.path.join(folder, "asked.txt"), "a") as f:
            f.write(request.full_url + "\n")
    if stop and number >= stop:
        time.sleep(100)
    return io.BytesIO(b'{"response": {"store_items": []}, "items": []}')
web.opener.open = answer
store_gog.builds_and_owned = lambda: ({str(n): f"https://example.com/{n}" for n in range(250)}, set())
sys.argv = ["app.py", "--window"]
runpy.run_path("app.py", run_name="__main__")
"""


class Closing(Case):
    def begin(self, name, stop, folder):
        """Start the program. Returns (process, function that asks it something)."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        log = open(os.path.join(folder, "output.txt"), "ab")
        self.addCleanup(log.close)
        process = subprocess.Popen([sys.executable, "-B", "-c", PROGRAM, folder, str(port), str(stop)], cwd=HOME, stdin=subprocess.PIPE, stdout=log, stderr=log)
        self.addCleanup(process.stdin.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)

        def ask(method, path, body=None, **headers):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
            try:
                connection.request(method, path, json.dumps(body) if body is not None else None, headers)
                return connection.getresponse().read().decode()
            finally:
                connection.close()
        for _ in range(400):
            try:
                page = ask("GET", "/?key=key-for-tests")
                break
            except OSError:
                self.assertIsNone(process.poll(), "It didn't start")
                time.sleep(.05)
        token = re.search(r'TOKEN="([\w-]+)"', page)[1]
        return process, lambda path, body=None: json.loads(ask("GET" if body is None else "POST", "/api/" + path, body, **{"X-Token": token}))

    def asked(self, folder):
        path = os.path.join(folder, "asked.txt")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return f.read().split()

    def until(self, ready):
        for _ in range(600):
            if ready():
                return
            time.sleep(.05)
        self.fail("It took too long")

    def close_and_go_on(self, name, stop, kill, version=None):
        """Returns (what was asked before it was closed, how far it said it was, what was asked after that)."""
        folder = os.path.join(self.folder, f"{name}-{kill}-{version}")
        os.makedirs(folder)
        store = {"reviews": "epic", "dlc": "steam"}.get(name, "gog")
        games = {f"{store}:{n}": stores.make_game(store, str(n), f"Game {n}") for n in range(GAMES)}
        games[f"{store}:0"]["dlc"] = {"owned": [], "total": 500, "missing": [str(n) for n in range(1000, 1450)]}
        datafiles.save(os.path.join(folder, "library.json"), games)
        datafiles.save(os.path.join(folder, "categories.json"), {})
        datafiles.save(os.path.join(folder, "save-locations.json"), {"checked": time.time(), "etag": "", "games": {"Other": {"ids": ["steam:1"], "also": [], "files": []}}})
        process, ask = self.begin(name, stop, folder)
        self.assertFalse(ask("library")["unfinished"])
        ask("online", {"start": [name]})
        self.until(lambda: len(self.asked(folder)) >= stop)
        self.assertFalse(ask("library")["unfinished"])  # it's busy, so there's nothing to offer
        before = self.asked(folder)
        if kill:
            process.kill()
        else:
            started = time.monotonic()
            process.stdin.close()  # what the window does
            self.assertEqual(process.wait(20), 0)
            self.assertLess(time.monotonic() - started, 4)  # after that the window would end it by force
            if name == "sizes":
                self.assertGreater(datafiles.load(os.path.join(folder, "store-settings.json"))["pace"]["files"]["count"], 20)  # for how long the rest takes
        process.wait(20)
        os.remove(os.path.join(folder, "asked.txt"))
        settings = os.path.join(folder, "store-settings.json")
        if version:
            saved = datafiles.load(settings)
            saved["lookups"]["version"] = version
            datafiles.save(settings, saved)
        process, ask = self.begin(name, 0, folder)
        self.assertTrue(ask("library")["unfinished"])
        offer = ask("online", {"about": True})
        self.assertEqual((list(offer["unfinished"]), self.asked(folder)), ([name], []))  # and it waits for the user's answer
        ask("online", {"start": [name]})
        self.until(lambda: not ask("online", {})["now"])
        self.assertTrue(ask("online", {})["results"][name]["ok"])
        self.assertFalse(ask("library")["unfinished"])
        self.assertEqual(datafiles.load(settings)["lookups"]["left"], {})
        return before, {**offer["unfinished"][name], "over": offer["over"]}, self.asked(folder)

    def test_every_look_up_goes_on_where_it_was(self):
        """name, the request it's closed at, how many were saved for sure by then, how many there are in all, and how it's closed"""
        cases = [("sizes", 150, 100, GAMES, True), ("sizes", 150, 100, GAMES, False), ("details", 150, 100, GAMES, True), ("reviews", 150, 100, GAMES, True), ("dlc", 3, 2, 5, True), ("dlc", 3, 2, 5, False)]
        with ThreadPoolExecutor(len(cases)) as pool:
            for (name, stop, kept, every, kill), result in [(c, pool.submit(self.close_and_go_on, c[0], c[1], c[4])) for c in cases]:
                with self.subTest(name, kill=kill):
                    before, far, after = result.result()
                    self.assertEqual(set(before[:kept]) & set(after), set())  # none of these is asked for again
                    self.assertEqual((len(after), len(set(before) | set(after))), (every - kept, every))
                    self.assertFalse(far["over"])
                    self.assertEqual(far["total"] - far["left"], {"dlc": 200}.get(name, kept))

    def test_after_an_update_it_starts_from_the_beginning(self):
        cases = [("sizes", 150, GAMES), ("details", 150, GAMES), ("reviews", 150, GAMES), ("dlc", 3, 5)]
        with ThreadPoolExecutor(len(cases)) as pool:
            for (name, stop, every), result in [(c, pool.submit(self.close_and_go_on, c[0], c[1], True, "0.9.0")) for c in cases]:
                with self.subTest(name):
                    _, far, after = result.result()
                    self.assertEqual((len(set(after)), far["total"], far["over"]), (every, 0, True))


class Unfinished(AppCase):
    """When what's unfinished is kept, dropped or starts over, without running the program."""

    def setUp(self):
        super().setUp()
        for module, table in ((gameinfo, {"gog": {}, "steam": {}}), (addons, {"steam": {}, "gog": {}}), (reviews, {"checked": 0, "games": {}, "none": []}), (sizes, {"gog": {}, "epic": {}, "checked": 0})):
            self.replace(module, "table", table)
        self.over = []
        for name, module in online.PROGRESS.items():
            self.replace(module, "start_over", lambda since, name=name: self.over.append((name, since)))
        self.save({"version": app.VERSION, "since": 5, "left": {"sizes": 9, "dlc": 0}})

    def save(self, lookups):
        datafiles.save(app.STORE_SETTINGS, {"lookups": lookups})

    def test_the_same_version_goes_on(self):
        app.load_everything()
        self.assertEqual((online.unfinished, online.begun["over"], self.over), ({"sizes": 9, "dlc": 0}, False, []))

    def test_another_version_starts_over(self):
        self.save({"version": "1.2.9", "since": 5, "left": {"sizes": 9, "dlc": 0}})
        app.load_everything()
        self.assertEqual((online.unfinished, online.begun["over"], self.over), ({"sizes": 0, "dlc": 0}, True, [("sizes", 5)]))  # dlc hadn't begun
        self.assertEqual(self.saved("store-settings.json")["lookups"]["version"], app.VERSION)

    def test_a_converted_data_file_starts_over(self):
        with open(app.FAVORITES, "w", encoding="utf-8") as f:
            f.write('{"games": []}')  # the form without a version
        with contextlib.redirect_stdout(io.StringIO()) as said:
            app.load_everything()
        self.assertIn("Upgraded 1 data files", said.getvalue())
        self.assertEqual((online.begun["over"], self.over), (True, [("sizes", 5)]))

    def test_the_user_does_not_want_to_go_on(self):
        app.load_everything()
        self.assertTrue(app.snapshot()["unfinished"])
        online.forget()
        self.assertFalse(app.snapshot()["unfinished"])

    def test_a_look_up_that_failed_is_not_offered_again(self):
        """The user was told already."""
        self.replace(online, "ALL", {"sizes": lambda games: (_ for _ in ()).throw(sizes.LookupFailed("GOG couldn't be reached."))})
        online.unfinished.clear()
        online.state["now"] = "sizes"
        online.run(lambda: [])
        self.assertEqual((online.unfinished, online.results["sizes"]["ok"]), ({}, False))

    def test_an_old_look_up_of_reviews_starts_over(self):
        reviews.table["part"] = {"since": int(time.time()) - 8 * 86400, "ids": ["gog:3"]}
        self.assertEqual(reviews.begun(), set())
        reviews.table["part"]["since"] = int(time.time()) - 86400
        self.assertEqual(reviews.begun(), {"gog:3"})
