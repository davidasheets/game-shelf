"""Runs tests/page_tests.js in the page itself, in Microsoft Edge without a window, and reports each of its tests here.

Some mistakes only show in a real browser. It's cut off from the internet and uses a temporary profile.
"""
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest

import app
import addons
import gameinfo
import giveaways
import online
import stores
import updates

from . import HOME, remove
from .test_app import AppCase

SCRIPT = os.path.join(HOME, "tests", "page_tests.js")
EDGE = next((p for p in (os.path.join(os.environ.get(v, ""), "Microsoft", "Edge", "Application", "msedge.exe")
                         for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")) if os.path.isfile(p)), None)


class Handler(app.Handler):
    def do_POST(self):
        if self.path != "/test-results":
            return super().do_POST()
        found = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.reply(200, {})
        self.server.found = found
        self.server.finished.set()

    def log_message(self, *args):
        pass


def fill():
    """Four games, see page_tests.js."""
    now = int(time.time())
    full = stores.make_game("steam", "1", "Full", genres=["RPG"], developer="Able", publisher="Public", year=2001, minutes=600, lastPlayed=now - 864000,
                            added=now - 10**8, installed=True, installedAt=now - 10**7, updatedAt=now - 10**6, path=r"D:\Invented\Full", size=5 * 10**9, installSize=5 * 10**9,
                            reviews=90, reviewLevel=8, critics=88, features=["Single-player", "Achievements"], tags=["Turn-Based", "Dark"], series=["Saga"],
                            dlc={"owned": [{"name": "Extra", "id": "11"}], "total": 3, "missing": ["12", "13"]})
    gameinfo.table["steam"]["1"] = {"checked": now, "rating": gameinfo.american("t")}
    app.games.clear()
    app.games.update((g["id"], g) for g in (full, stores.make_game("gog", "2", "Bare"), stores.make_game("epic", "3", "Tucked", gone=True),
                                            stores.make_game("steam", "4", "Lent", sharedBy="Friend", minutes=30)))
    app.categories.update({"Later": ["steam:1"], "Secret": ["epic:3"]})
    app.imported.update({"Steam": {"Later": {"to": "Later", "ids": ["steam:1"]}}})
    app.hidden.add("Secret")
    app.favorites.add("steam:1")
    app.my_details["steam:1"] = {"progress": "done", "score": 8}


def run_page():
    """{test: what went wrong, or ""}"""
    case = AppCase()
    case.setUp()
    server = app.Server(("127.0.0.1", 0), Handler)
    server.found, server.finished = {}, threading.Event()
    browser = None
    try:
        case.replace(gameinfo, "table", {"gog": {}, "steam": {}})
        case.replace(addons, "table", {"steam": {}, "gog": {}})
        fill()
        case.replace(app, "refresh", lambda: None)  # the page does that by itself now and then, and the games here, which no store has, would change
        case.replace(online, "ALL", {name: lambda games, name=name: f"{name}: {len(games)} games" for name in online.ALL})  # none goes online

        def offline(source):
            raise OSError("No internet in tests")
        case.replace(giveaways, "fetch", offline)
        case.replace(addons, "check_today", lambda games: None)  # the page's daily check
        case.replace(updates, "check", lambda current, in_window: {"current": current, "version": current, "newer": False, "canInstall": in_window, "page": ""})
        with open(os.path.join(HOME, "page.html"), encoding="utf-8") as f, open(SCRIPT, encoding="utf-8") as tests:
            before, end, after = f.read().rpartition("</script>")
            case.write("page.html", text=before + "\n" + tests.read() + "\n" + end + after)
        case.replace(app, "HERE", case.folder)
        case.replace(app, "PORT", server.server_address[1])
        app.KEY = "the-key"
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        profile = tempfile.mkdtemp(prefix="Game-Shelf-tests-")
        try:
            browser = subprocess.Popen(
                [EDGE, "--headless=new", "--window-size=1280,900", "--disable-gpu", "--no-first-run", "--disable-extensions", "--disable-sync", "--disable-background-networking",
                 "--disable-component-update", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", f"--user-data-dir={profile}",
                 f"http://127.0.0.1:{app.PORT}/?key=the-key"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, "TEMP": profile, "TMP": profile})
            try:
                if not server.finished.wait(120):
                    raise AssertionError("The page didn't finish its tests within two minutes.")
            finally:  # with everything it started itself
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                browser.wait(20)
        finally:
            remove(profile)  # Edge may hold on to it for a moment
        return server.found
    finally:
        server.shutdown()
        server.server_close()
        case.doCleanups()


@unittest.skipIf(not EDGE and not os.environ.get("GITHUB_ACTIONS"), "Microsoft Edge isn't here")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = run_page()

    def test_the_page(self):
        self.assertNotIn("", self.found, self.found.get(""))
        self.assertGreater(len(self.found), 50)
        for name, problem in self.found.items():
            with self.subTest(name):
                self.assertEqual(problem, "")
