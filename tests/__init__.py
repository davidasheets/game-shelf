"""Unit tests: py -m unittest, from the folder above this one.

They only use made-up data in a temporary folder. Reaching the internet or starting a game or launcher is an error here, so a test
that forgets to replace such a call fails instead of doing it.
"""
import atexit
import contextlib
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# A program that a test starts uses that test's folder: it's often ended in the middle, and couldn't delete one of its own.
GIVEN = os.environ.get("GAME_SHELF_TEST_FOLDER")
DATA = os.path.realpath(GIVEN or tempfile.mkdtemp(prefix="Game-Shelf-tests-Игры-游戏-é-"))  # as with a user name in another alphabet


def remove(folder):
    """Delete a test's folder. A virus scanner or a thread that's finishing may have a file in use for a moment, so try again."""
    for _ in range(40):
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            return
        time.sleep(0.05)
    print(f"This test folder couldn't be deleted: {folder}", file=sys.stderr)


if not GIVEN:
    atexit.register(remove, DATA)
os.environ["GAME_SHELF_DATA"] = DATA  # before the modules are loaded, which is when they look at it
os.environ["GAME_SHELF_KEY"] = "key-for-tests"
sys.path.insert(0, HOME)

import logs  # noqa: E402
import region  # noqa: E402
import system  # noqa: E402
import web  # noqa: E402


def forbidden(what):
    def call(*args, **more):
        raise AssertionError(f"A test tried to {what}: {args[:1]}")
    return call


web.opener.open = forbidden("reach the internet")
for name in ("open_address", "start_program", "start_gog", "bring_forward_program", "open_folder", "browse", "show_problem"):
    setattr(system, name, forbidden(f"use system.{name}"))
for name in ("steam_folder", "epic_folder", "gog_folder", "battlenet_folder"):  # the stores on this PC are never found, only those a test makes up
    setattr(system, name, lambda name=name: os.path.join(DATA, "no-" + name))
system.home_country = lambda: "US"  # wherever this PC is
system.number_style = lambda: (",", ".")
system.gog_account = lambda: ("", "")
system.battlenet_places = lambda: {name: os.path.join(DATA, "no-battlenet", name) for name in ("agent", "cache", "settings")}
system.uninstall_commands = lambda: []
system.is_running = lambda program: False
system.can_open = lambda address: True  # whether or not this PC has the launchers


class Case(unittest.TestCase):
    """Starts every test with an empty data folder. self.folder is another empty folder, for made-up files."""

    def setUp(self):
        for name in os.listdir(DATA):
            path = os.path.join(DATA, name)
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
        self.folder = os.path.realpath(tempfile.mkdtemp(prefix="Game-Shelf-tests-Игры-游戏-é-"))
        self.addCleanup(remove, self.folder)
        self.replace(region, "now", {"country": "US"})

    def replace(self, target, name, value):
        """Replace something for this test only."""
        change = mock.patch.object(target, name, value)
        change.start()
        self.addCleanup(change.stop)

    @contextlib.contextmanager
    def logged(self, *words):
        """What's done in here has to log an error with each of these words, which isn't shown then. Any other one is, as always.
        The words should fit only the error made on purpose, such as the line of the test that causes it."""
        found, real = set(), logs.note

        def note(text, about=None):
            these = {word for word in words if word in text}
            found.update(these)
            if not these:
                real(text, about)
        with mock.patch.object(logs, "note", note):
            yield
        self.assertEqual(found, set(words), "These errors should have been logged")

    def write(self, *path, text=""):
        """Write a file in self.folder and return its path. text can be bytes."""
        full = os.path.join(self.folder, *path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode("utf-8"))
        return full
