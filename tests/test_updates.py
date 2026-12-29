"""Finding, checking and downloading a new version. GitHub is made up here."""
import contextlib
import hashlib
import io
import json
import os

import app
import online
import settings
import updates

from .test_app import AppCase

EXE = b"MZ" + b"new version " * 60_000


class Updates(AppCase):
    def setUp(self):
        super().setUp()
        self.replace(updates, "state", {"done": 0, "total": 0, "stop": False})
        self.release, self.sent, self.asked = self.make("1.3.0"), EXE, []
        self.replace(updates.web, "urlopen", self.urlopen)

    def make(self, version, **changes):
        asset = {"name": "Game-Shelf.exe", "size": len(EXE), "digest": "sha256:" + hashlib.sha256(EXE).hexdigest(),
                 "browser_download_url": f"https://github.com/davidasheets/game-shelf/releases/download/v{version}/Game-Shelf.exe", **changes}
        return {"tag_name": "v" + version, "assets": [{"name": "Game-Shelf.exe.sha256", "size": 9, "digest": None, "browser_download_url": "x"}, asset]}

    def urlopen(self, request, timeout):
        self.asked.append(request.full_url)
        self.assertEqual(dict(request.header_items())["User-agent"], "game-shelf")  # nothing about the user
        if isinstance(self.sent, Exception):
            raise self.sent
        return io.BytesIO(json.dumps(self.release).encode() if request.full_url == updates.LATEST else self.sent)

    def fails(self, words, action):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaisesRegex(updates.UpdateError, words):
            action()
        self.assertFalse(os.path.exists(updates.FOLDER))

    def test_versions_are_compared_as_numbers(self):
        for theirs, ours, newer in (("1.3.0", "1.2.0", True), ("1.10.0", "1.9.9", True), ("2.0.0", "1.9.9", True), ("1.2.0", "1.2.0", False), ("1.2.0", "1.3.0", False)):
            with self.subTest(theirs=theirs, ours=ours):
                self.release = self.make(theirs)
                found = updates.check(ours, True)
                self.assertEqual((found["newer"], found["canInstall"], found["page"]), (newer, True, f"https://github.com/davidasheets/game-shelf/releases/tag/v{theirs}"))
        self.assertFalse(updates.check("1.0.0", False)["canInstall"])  # in a browser there's no window to replace the exe
        self.assertEqual(set(self.asked), {updates.LATEST})

    def test_only_a_file_that_can_be_checked_is_installed(self):
        for wrong in ({"digest": None}, {"digest": "sha1:5"}, {"size": 0}, {"size": "9"}, {"size": 10**10}, {"name": "Other.exe"},
                      {"browser_download_url": "https://example.com/Game-Shelf.exe"}):
            with self.subTest(wrong):
                self.release = self.make("1.3.0", **wrong)
                self.assertEqual({k: updates.check("1.2.0", True)[k] for k in ("newer", "canInstall")}, {"newer": True, "canInstall": False})
                self.fails("changed", lambda: updates.download("1.2.0", "1.3.0"))

    def test_strange_answers_are_a_plain_failure(self):
        for answer in ([], None, {}, {"message": "Not Found"}, {"tag_name": 5, "assets": []}, {"tag_name": "nightly", "assets": []}, {"tag_name": "v1.3.0", "assets": [5]}):
            with self.subTest(answer):
                self.release = answer
                self.fails("couldn't be asked", lambda: updates.check("1.2.0", True))
        self.sent = OSError("offline")
        self.fails("couldn't be asked", lambda: updates.check("1.2.0", True))

    def test_the_notes_come_along(self):
        for body, notes in (("## New\r\n- One", "## New\r\n- One"), (None, ""), (5, ""), ("x" * 50_000, "x" * updates.MOST_NOTES)):
            self.release["body"] = body
            self.assertEqual(updates.check("1.2.0", True)["notes"], notes)
        del self.release["body"]
        self.assertEqual(updates.check("1.2.0", True)["notes"], "")

    def test_a_good_download_is_kept(self):
        updates.download("1.2.0", "1.3.0")
        with open(updates.READY, "rb") as f:
            self.assertEqual(f.read(), EXE)
        self.assertEqual((os.listdir(updates.FOLDER), updates.state["done"]), (["Game-Shelf.exe"], len(EXE)))

    def test_a_damaged_download_is_thrown_away(self):
        for sent in (EXE[:-1], EXE + b"x", EXE[:-1] + b"x", b""):
            self.sent = sent
            self.fails("damaged or incomplete", lambda: updates.download("1.2.0", "1.3.0"))

    def test_only_the_version_the_user_agreed_to_is_downloaded(self):
        for ours, agreed in (("1.2.0", "1.2.9"), ("1.3.0", "1.3.0"), ("1.4.0", "1.3.0"), ("1.2.0", None)):
            self.fails("changed", lambda: updates.download(ours, agreed))
        self.assertEqual(set(self.asked), {updates.LATEST})

    def test_a_download_can_be_canceled(self):
        class Slow(io.BytesIO):
            def read(self, *size):
                updates.state["stop"] = True
                return super().read(*size)
        real = self.urlopen
        self.replace(updates.web, "urlopen", lambda r, timeout: real(r, timeout) if r.full_url == updates.LATEST else Slow(EXE))
        self.fails("canceled", lambda: updates.download("1.2.0", "1.3.0"))
        self.assertTrue(updates.lock.acquire(blocking=False))
        updates.lock.release()

    def test_who_can_install(self):
        class Server:
            in_window = False
        handler = app.Handler.__new__(app.Handler)
        handler.server = Server()
        with self.assertRaises(app.BadRequest):
            handler.update({"action": "install", "version": "1.3.0"})
        handler.server.in_window = True
        self.replace(online, "state", {"now": "sizes", "finished": 0})
        with self.assertRaisesRegex(app.BadRequest, "online information"):
            handler.update({"action": "install", "version": "1.3.0"})
        self.assertEqual((self.asked, updates.restart), ([], False))

    def test_a_version_can_be_skipped(self):
        self.assertEqual(app.change_setting({"name": "skippedVersion", "value": "1.3.0"}), {"settings": {"skippedVersion": "1.3.0"}})
        self.assertEqual(app.load_settings(), {"skippedVersion": "1.3.0"})
        app.change_setting({"name": "preferredStore", "value": "gog"})
        self.assertEqual(app.load_settings(), {"skippedVersion": "1.3.0", "preferredStore": "gog"})
        for wrong in ("custom", "", None, 5, ["gog"]):
            with self.assertRaises(app.settings.SettingsError):
                app.change_setting({"name": "preferredStore", "value": wrong})
        for wrong in ("", "1.3", "v1.3.0", "1.3.0\n", 5, None, ["1.3.0"]):
            with self.assertRaises(settings.SettingsError):
                app.change_setting({"name": "skippedVersion", "value": wrong})
