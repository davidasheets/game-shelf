"""Nothing may grow without end: memory, the log, backups, and files left behind."""
import contextlib
import gzip
import io
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from unittest import mock

import app
import custom
import datafiles
import logs
import saves
import stores
import system
import web

from . import DATA, Case
from .test_app import AppCase
from .test_saves import LIST

PICTURE = b"\x89PNG\r\n\x1a\n" + b"x" * 100


def link(at, to):
    """A folder link, which anyone may make on Windows."""
    subprocess.run(["cmd", "/c", "mklink", "/J", at, to], check=True, capture_output=True)


class FolderLinks(Case):
    def setUp(self):
        super().setUp()
        self.game = os.path.dirname(self.write("Game", "a.bin", text="x" * 1000))
        self.write("Game", "deep", "one.sav", text="x" * 10)
        for name in ("one", "two"):  # with two, following them never ends
            at = os.path.join(self.game, name)
            link(at, self.game)
            self.addCleanup(os.rmdir, at)

    def finishes(self, work):
        found = []
        thread = threading.Thread(target=lambda: found.append(work()), daemon=True)
        thread.start()
        thread.join(5)
        self.assertTrue(found, "It was still going after 5 seconds")
        return found[0]

    def test_measuring_a_game_ends_and_counts_each_file_once(self):
        self.assertEqual(self.finishes(lambda: app.folder_size(self.game)), 1010)

    def test_a_game_that_is_itself_behind_a_link_is_measured(self):
        at = os.path.join(self.folder, "Moved")
        link(at, self.game)
        self.addCleanup(os.rmdir, at)
        self.assertEqual(self.finishes(lambda: app.folder_size(at)), 1010)

    def test_looking_for_saves_ends(self):
        self.assertEqual(self.finishes(lambda: saves.folder_of(os.path.join(self.game, "**", "*.sav"))), os.path.join(self.game, "deep"))
        self.assertIsNone(self.finishes(lambda: saves.folder_of(os.path.join(self.game, "**", "*.none"))))


class SavePatterns(Case):
    def test_any_depth_works_as_before(self):
        for name in ("top.sav", "a/one.sav", "a/b/two.sav", "a/b/note.txt", ".hidden/three.sav", "[x]/four.sav"):
            self.write(*name.split("/"))
        found = lambda *p: sorted(os.path.relpath(m, self.folder).replace("\\", "/") for m in saves.matches(os.path.join(self.folder, *p)))
        self.assertEqual(found("**", "*.sav"), ["[x]/four.sav", "a/b/two.sav", "a/one.sav", "top.sav"])
        self.assertEqual(found("a", "**"), ["a", "a/b", "a/b/note.txt", "a/b/two.sav", "a/one.sav"])
        self.assertEqual(found("*", "**", "b", "*.sav"), ["a/b/two.sav"])
        self.assertEqual(found("a", "*.sav"), ["a/one.sav"])
        self.assertEqual(found("none", "**", "*.sav"), [])


class Log(Case):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.folder, "log.txt")
        self.replace(logs, "said", set())

    def open(self):
        log = logs.Log(self.path)
        self.addCleanup(log.file.close)
        return log

    def text(self, name="log.txt"):
        with open(os.path.join(self.folder, name), encoding="utf-8") as f:
            return f.read()

    def test_it_stops_at_its_limit(self):
        self.replace(logs, "MOST", 1000)
        log = self.open()
        for _ in range(200):
            print("a line of the log", file=log)
        self.assertTrue(900 < os.path.getsize(self.path) < 1200)
        self.assertEqual(self.text().count("The log is full"), 1)

    def test_the_one_from_the_start_before_is_kept(self):
        for number in "123":
            log = self.open()
            print("start", number, file=log)
            log.file.close()
        self.assertEqual((self.text(), self.text("log-previous.txt")), ("start 3\n", "start 2\n"))
        self.assertEqual(sorted(os.listdir(self.folder)), ["log-previous.txt", "log.txt"])

    def test_a_second_copy_adds_to_a_log_in_use(self):
        first = self.open()
        print("first", file=first)
        print("second", file=self.open())
        self.assertEqual(self.text(), "first\nsecond\n")

    def test_the_same_error_is_written_once(self):
        with mock.patch.object(sys, "stderr", io.StringIO()) as shown:
            for _ in range(5):
                for text in ("one", "two"):
                    try:
                        raise ValueError(text)
                    except ValueError:
                        logs.problem()
            self.assertEqual((shown.getvalue().count("ValueError: one"), shown.getvalue().count("ValueError: two")), (1, 1))
            for number in range(1000):
                logs.note(str(number))
        self.assertLessEqual(len(logs.said), 500)


class Expected(Case):
    """self.logged, which keeps errors that a test makes on purpose out of the output. It may never hide any other."""

    def said(self, *words):
        with contextlib.redirect_stderr(io.StringIO()) as said, self.logged(*words):
            for number in (1, 2):
                try:
                    raise ValueError(f"trouble {number}")
                except ValueError:
                    logs.problem()
        return said.getvalue()

    def test_only_the_expected_one_is_kept_back(self):
        self.replace(logs, "said", set())
        shown = self.said("trouble 1")
        self.assertIn("ValueError: trouble 2", shown)
        self.assertNotIn("ValueError: trouble 1", shown)

    def test_one_that_does_not_come_fails_the_test(self):
        with self.assertRaisesRegex(AssertionError, "should have been logged"):
            self.said("trouble 1", "trouble 2", "trouble 3")


class Backups(Case):
    def test_the_newest_three_are_kept(self):
        for day in range(1, 6):
            self.keep("backup", f"2026-01-0{day} 120000", "views.json")
        self.keep("backup", "my own copy", "views.json")
        with open(os.path.join(DATA, "categories.json"), "w", encoding="utf-8") as f:
            f.write('{"Mine": []}')
        with mock.patch("builtins.print"):
            datafiles.upgrade(DATA)
        kept = sorted(os.listdir(os.path.join(DATA, "backup")))
        self.assertEqual((kept[:2], kept[-1], len(kept)), (["2026-01-04 120000", "2026-01-05 120000"], "my own copy", 4))
        self.assertEqual(os.listdir(os.path.join(DATA, "backup", kept[2])), ["categories.json"])

    def keep(self, *path):
        os.makedirs(os.path.join(DATA, *path[:-1]))
        with open(os.path.join(DATA, *path), "w", encoding="utf-8") as f:
            f.write("{}")


class Covers(AppCase):
    def files(self):
        return os.listdir(custom.COVERS) if os.path.isdir(custom.COVERS) else []

    def add(self, **more):
        return custom.change({"title": "Mine", "cover": self.write("cover.png", text=PICTURE), **more})

    def test_a_failed_save_leaves_no_cover_and_changes_nothing(self):
        full = mock.patch.object(custom.datafiles, "save", side_effect=OSError("disk full"))
        with full, self.assertRaises(OSError):
            self.add()
        self.assertEqual((self.files(), custom.mine), ([], {}))
        number = self.add()
        before, cover = dict(custom.mine[number]), self.files()
        with full, self.assertRaises(OSError):
            self.add(id=number, title="Other")
        self.assertEqual((custom.mine[number], self.files()), (before, cover))
        with full, self.assertRaises(OSError):
            custom.change({"id": number, "title": "Other"})  # without a new cover, the one it has stays
        self.assertEqual(self.files(), cover)

    def leave_one(self):
        self.add()
        with open(os.path.join(custom.COVERS, "abc-def.png"), "wb") as f:
            f.write(PICTURE)
        with open(os.path.join(custom.COVERS, "holiday.png"), "wb") as f:  # not named by us
            f.write(PICTURE)

    def test_covers_without_a_game_go_at_the_start(self):
        self.leave_one()
        mine = next(iter(custom.mine.values()))["cover"]
        custom.mine.clear()
        custom.load()
        self.assertEqual(sorted(self.files()), sorted([mine, "holiday.png"]))

    def test_covers_stay_while_a_damaged_list_waits_for_repair(self):
        self.leave_one()
        with open(custom.FILE, "w", encoding="utf-8") as f:
            f.write("{")
        custom.load()
        self.assertEqual(len(self.files()), 3)
        datafiles.save(custom.FILE, {})  # a new list was begun since
        custom.load()
        self.assertEqual(len(self.files()), 3)

    def test_cover_addresses_stay_the_same(self):
        key = app.cover_key()
        self.assertEqual(app.cover_key(), key)
        self.assertEqual(self.saved("cover-key.json"), {"key": key})
        for damaged in ("", "short", 5, None, "x" * 40 + "%NONCE%"):
            datafiles.save(app.COVER_KEY_FILE, {"key": damaged})
            new = app.cover_key()
            self.assertNotEqual(new, damaged)
            self.assertRegex(new, r"^[\w-]{32}$")

    def test_a_start_uses_the_saved_cover_key(self):
        key = app.cover_key()
        self.replace(app, "COVER_KEY", "from before")
        self.addCleanup(custom.mine.clear)
        app.load_everything()
        self.assertEqual(app.COVER_KEY, key)


class SaveList(Case):
    def setUp(self):
        super().setUp()
        for name in ("table", "by_id", "by_title", "ready", "problem", "read", "retry_at"):
            self.replace(saves, name, getattr(saves, name))
        saves.table, saves.read, saves.retry_at, self.asked = {"checked": 0, "etag": "", "games": {}}, False, 0, 0
        self.replace(logs, "note", lambda text: None)

    def answer(self, data):
        class Reply(io.BytesIO):
            headers = {"ETag": "", "Content-Encoding": "gzip"}

        def reply(request, timeout):
            self.asked += 1
            if isinstance(data, Exception):
                raise data
            return Reply(data)
        self.replace(web, "urlopen", reply)

    def test_a_list_that_unpacks_to_far_too_much_is_refused(self):
        self.replace(saves, "MOST", 100_000)
        self.answer(gzip.compress(b"x" * 50_000_000))
        with self.assertRaisesRegex(ValueError, "bigger"):
            saves.download()

    def test_a_list_of_normal_size_is_read(self):
        self.answer(gzip.compress((LIST + "".join(f"Game {i}:\n  steam:\n    id: {i + 100}\n" for i in range(1000))).encode()))
        self.assertIn("Invented: Quest", saves.download()["games"])

    def test_the_saved_list_is_read_once_per_start(self):
        datafiles.save(saves.FILE, {"checked": 9e12, "etag": "", "games": saves.parse_manifest(LIST)})
        with mock.patch.object(datafiles, "load", wraps=datafiles.load) as loaded:
            for _ in range(5):
                saves.load()
        self.assertEqual((loaded.call_count, saves.ready), (1, True))
        self.assertIn("Invented: Quest", saves.table["games"])

    def test_a_failed_download_is_tried_again_after_an_hour(self):
        self.answer(urllib.error.URLError("offline"))
        for _ in range(5):
            saves.load()
        self.assertEqual((self.asked, saves.ready, bool(saves.problem)), (1, True, True))
        saves.retry_at -= saves.RETRY
        saves.load()
        self.assertEqual(self.asked, 2)

    def test_refreshing_does_not_queue_up_behind_a_slow_download(self):
        with saves.updating:
            saves.load()  # would wait forever
        self.assertEqual(self.asked, 0)


class RealStores(AppCase):
    def test_no_store_on_this_pc_is_ever_read(self):
        self.replace(stores, "chosen_folders", {})
        self.assertEqual([bool(stores.find_root(s)) for s in app.LABELS], [False] * len(stores.ALL))
        self.assertEqual(system.gog_account(), ("", ""))
        before = set(app.games)
        app.read_stores()
        self.assertEqual((set(app.games), app.errors), (before, {}))
