"""Starting and stopping the real program, opening it twice, and installing an update. Websites and the browser are made up."""
import hashlib
import http.client
import http.server
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from unittest import mock

import app
import datafiles
import stores
import updates

from . import HOME, Case
from .test_app import AppCase

# The program itself. What it opens in the browser is written down, and GitHub's answers come from the folder "release".
PROGRAM = r"""
import json, os, runpy, sys, time
folder, port, wants = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
os.environ["GAME_SHELF_TEST_FOLDER"] = folder
import tests  # nothing real can be reached with this
os.environ.update(GAME_SHELF_DATA=folder, GAME_SHELF_PORT=port)
import stores, web, webbrowser
def note(address):
    with open(os.path.join(folder, "opened.txt"), "a") as f:
        f.write(address + "\n")
webbrowser.open = note
web.opener.open = lambda request, timeout: open(os.path.join(folder, "release", request.full_url.rpartition("/")[2]), "rb")
if wants.get("slow"):
    stores.READERS["steam"] = lambda known: time.sleep(wants["slow"]) or []
    stores.find_root = lambda store: folder if store == "steam" else None
if wants.get("hours"):  # its clock runs faster, so five minutes don't take that long
    clock, sleep = time.monotonic, time.sleep
    time.monotonic, time.sleep = lambda: clock() * wants["hours"], lambda s: sleep(s / wants["hours"] if s == 20 else s)
sys.argv = ["app.py", *wants["options"]]
runpy.run_path("app.py", run_name="__main__")
"""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Folders(Case):
    def test_a_program_that_is_ended_leaves_no_folder(self):
        """Each one made its own and was ended before it could delete it: about 30 every time the tests ran."""
        for place in ("temp", "given"):
            os.mkdir(os.path.join(self.folder, place))
        temp, given = os.path.join(self.folder, "temp"), os.path.join(self.folder, "given")
        subprocess.run([sys.executable, "-B", "-c", "import os, tests; os._exit(0)"], cwd=HOME, check=True, env={**os.environ, "TEMP": temp, "TMP": temp, "GAME_SHELF_TEST_FOLDER": given})
        self.assertEqual(os.listdir(temp), [])
        for name in ("test_closing.py", "test_running.py"):  # and those that start programs give them the folder
            with open(os.path.join(HOME, "tests", name), encoding="utf-8") as f:
                self.assertRegex(f.read(), r'os\.environ\["GAME_SHELF_TEST_FOLDER"\] = folder\nimport tests')


class Program(Case):
    def setUp(self):
        super().setUp()
        self.port = free_port()
        datafiles.save(os.path.join(self.folder, "library.json"), {})  # so it isn't the first start

    def begin(self, *options, **wants):
        process = subprocess.Popen([sys.executable, "-B", "-c", PROGRAM, self.folder, str(self.port), json.dumps({"options": options, **wants})],
                                   cwd=HOME, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stdin.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def ask(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request(method, path, json.dumps(body) if body is not None else None, headers)
            answer = connection.getresponse()
            return answer.status, answer.read().decode()
        finally:
            connection.close()

    def token(self):
        """Wait for it to answer, and return what the page's commands need."""
        for _ in range(400):
            try:
                return {"X-Token": re.search(r'TOKEN="([\w-]+)"', self.ask("GET", "/?key=key-for-tests")[1])[1]}
            except OSError:
                time.sleep(.05)
        self.fail("It didn't start")

    def opened(self):
        path = os.path.join(self.folder, "opened.txt")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return f.read().split()

    def until(self, ready, what):
        for _ in range(400):
            if ready():
                return
            time.sleep(.05)
        self.fail(what)

    # ---- opening it twice
    def test_a_second_copy_shows_the_page_of_the_first_and_ends(self):
        first = self.begin()
        self.token()
        self.until(self.opened, "The page wasn't opened")
        page = f"http://127.0.0.1:{self.port}/?key=key-for-tests"
        second = self.begin()
        self.assertEqual((second.wait(30), self.opened()), (0, [page, page]))
        self.assertEqual(self.begin("--no-browser").wait(30), 0)
        self.assertEqual((len(self.opened()), first.poll()), (2, None))

    def test_a_second_copy_waits_for_one_that_is_still_starting(self):
        """Such as after a double click too many, while a big library is read."""
        self.begin("--no-browser", slow=4)

        def listening():
            with socket.socket() as s:
                return s.connect_ex(("127.0.0.1", self.port)) == 0
        self.until(listening, "It didn't start")
        second = self.begin()
        self.assertEqual((second.wait(30), len(self.opened())), (0, 1))

    def test_a_port_that_another_program_has(self):
        class Other(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"Something else")

            def log_message(self, *args):
                pass
        server = http.server.HTTPServer(("127.0.0.1", self.port), Other)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        process = self.begin()
        self.assertEqual((process.wait(30), self.opened()), (1, []))
        self.assertIn(f"Port {self.port} is used by another program", process.stdout.read())

    # ---- the list from last time
    def test_the_last_list_is_there_before_the_stores_are_read(self):
        datafiles.save(os.path.join(self.folder, "library.json"), {"steam:1": stores.make_game("steam", "1", "From last time")})
        self.begin("--no-browser", slow=4)
        token = self.token()

        def library():
            return json.loads(self.ask("GET", "/api/library", **token)[1])
        at_once = library()
        self.assertEqual((at_once["reading"], [(g["title"], g["gone"]) for g in at_once["games"]]), (True, [("From last time", False)]))
        self.until(lambda: not json.loads(self.ask("POST", "/api/quick-start", {"action": "progress"}, **token)[1])["reading"], "It never finished reading")
        self.assertFalse(library()["reading"])

    # ---- stopping
    def test_it_ends_by_itself_after_a_while_without_a_page(self):
        process = self.begin("--no-browser", hours=200)
        self.token()
        self.assertEqual(process.wait(30), 0)

    def test_in_the_window_it_ends_with_that_and_not_before(self):
        process = self.begin("--window", hours=200)
        self.token()
        time.sleep(4)  # more than ten minutes for its clock
        self.assertIsNone(process.poll())
        process.stdin.close()
        self.assertEqual(process.wait(20), 0)

    # ---- an update, from the button on
    def release(self, exe, digest=None):
        """What GitHub says about version 99.0.0, and its files."""
        sha = hashlib.sha256(exe).hexdigest()
        signature = f"Game-Shelf update\nversion: 99.0.0\nsha256: {sha}\nalgorithm: rsa-3072-pss-sha256\nsignature: {'A' * 512}\n".encode()
        os.makedirs(os.path.join(self.folder, "release"), exist_ok=True)
        about = {"tag_name": "v99.0.0", "assets": [
            {"name": name, "size": len(data), "digest": "sha256:" + (digest or hashlib.sha256(data).hexdigest()),
             "browser_download_url": f"https://github.com/davidasheets/game-shelf/releases/download/v99.0.0/{name}"} for name, data in (("Game-Shelf.exe", exe), ("Game-Shelf.exe.sig", signature))]}
        for name, data in (("latest", json.dumps(about).encode()), ("Game-Shelf.exe", exe), ("Game-Shelf.exe.sig", signature)):
            with open(os.path.join(self.folder, "release", name), "wb") as f:
                f.write(data)

    def test_an_update_ends_the_server_with_the_code_the_window_waits_for(self):
        """What the window does then is checked with the real exe, by standalone/check.py."""
        exe, update = b"MZ" + b"new version " * 60_000, os.path.join(self.folder, "update")
        self.release(exe)
        process = self.begin("--window")
        token = self.token()
        status, found = self.ask("POST", "/api/updates", {"action": "check"}, **token)
        self.assertEqual((status, json.loads(found)["newer"], json.loads(found)["canInstall"]), (200, True, True))
        self.ask("POST", "/api/favorite", {"ids": [], "on": True}, **token)
        self.assertEqual(self.ask("POST", "/api/updates", {"action": "install", "version": "99.0.0"}, **token), (200, "{}"))  # the page hears of it before the end
        self.assertEqual(process.wait(20), updates.RESTART)
        self.assertEqual(sorted(os.listdir(update)), ["Game-Shelf.exe", "Game-Shelf.exe.sig"])
        with open(os.path.join(update, "Game-Shelf.exe"), "rb") as f:
            self.assertEqual(f.read(), exe)
        again = self.begin("--window")  # as the new version does
        self.token()
        self.assertIsNone(again.poll())

    def test_an_update_that_arrives_damaged_changes_nothing(self):
        self.release(b"MZ new", digest="0" * 64)
        process = self.begin("--window")
        token = self.token()
        status, answer = self.ask("POST", "/api/updates", {"action": "install", "version": "99.0.0"}, **token)
        self.assertEqual((status, "Your version is unchanged" in answer or "wasn't used" in answer), (400, True), answer)
        time.sleep(1)
        self.assertEqual((process.poll(), os.path.exists(os.path.join(self.folder, "update"))), (None, False))
        self.assertEqual(self.ask("GET", "/api/library", **token)[0], 200)

    def test_in_the_browser_no_update_is_installed(self):
        self.release(b"MZ new")
        process = self.begin("--no-browser")
        self.assertEqual(self.ask("POST", "/api/updates", {"action": "install", "version": "99.0.0"}, **self.token())[0], 400)
        self.assertIsNone(process.poll())


class Idle(AppCase):
    """The clock that decides when it has been left alone. Time is made up here."""

    def ended(self, happens):
        """How long it runs, in seconds. happens(now) is called each time it looks, and may return seconds that the PC sleeps."""
        now = [1000.0]

        def sleep(seconds):
            now[0] += seconds
            now[0] += happens(now[0] - 1000) or 0
            if now[0] > 9000:
                raise TimeoutError
        clock = mock.Mock(monotonic=lambda: now[0], sleep=sleep)
        self.replace(app, "time", clock)
        self.replace(app, "last_seen", 1000.0)
        server = mock.Mock()
        try:
            app.stop_when_idle(server)
        except TimeoutError:
            return None
        server.shutdown.assert_called_once()
        return now[0] - 1000

    def test_after_five_minutes(self):
        self.assertEqual(self.ended(lambda now: None), app.IDLE_LIMIT + 20)

    def test_not_while_a_page_is_open(self):
        def page(now):
            app.last_seen = 1000 + now
        self.assertIsNone(self.ended(page))

    def test_the_page_gets_time_after_the_pc_slept(self):
        slept = []

        def nap(now):
            if not slept:
                slept.append(now)
                return 3600
        self.assertEqual(self.ended(nap), 3620 + app.IDLE_LIMIT + 20)


class Large(AppCase):
    """Limits far above what it takes now, a tenth of a second or so each. They're for something that takes many times longer with each game."""
    MANY = {"steam": 5000, "gog": 3000, "epic": 2000}

    def setUp(self):
        super().setUp()
        self.replace(app, "start_sizing", lambda: None)
        self.replace(app.saves, "load", lambda: None)

        def read(store):
            return [stores.make_game(store, str(n), f"Game {n} of {store}", genres=["RPG", "Action"], developer=f"Dev {n % 700}", publisher=f"Pub {n % 300}", year=1990 + n % 35, minutes=n, features=["Single-player"],
                                     tags=["Dark", "Slow"], dlc={"owned": [], "total": 3, "missing": [str(n * 3 + k) for k in range(3)]} if n % 4 == 0 else None) for n in range(self.MANY[store])]
        self.replace(stores, "READERS", {store: lambda known, store=store: read(store) for store in self.MANY})
        app.games.clear()

    def within(self, seconds, do):
        begun = time.perf_counter()
        found = do()
        self.assertLess(time.perf_counter() - begun, seconds)
        return found

    def test_ten_thousand_games(self):
        self.within(5, app.refresh)
        self.within(5, app.refresh)
        sent = self.within(5, lambda: json.dumps(app.snapshot()))
        self.assertEqual(len(json.loads(sent)["games"]), sum(self.MANY.values()))
        listed = app.listed_games()
        self.within(5, lambda: (app.online.about(listed), app.online.seconds(listed)))
        app.games.clear()
        self.within(5, app.load_library)
        self.within(5, lambda: app.change_category({"op": "add", "name": "All", "ids": list(app.games)}))
        self.within(5, lambda: app.forget({"ids": [i for i in app.games if i.startswith("epic:")]}))
