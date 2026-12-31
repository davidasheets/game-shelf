"""Finding, checking and downloading a new version. GitHub is made up here."""
import contextlib
import hashlib
import io
import json
import os
import urllib.error

import app
import online
import settings
import updates

from .test_app import AppCase

EXE = b"MZ" + b"new version " * 60_000


def signature(version="1.3.0", exe=EXE):
    """One in the right form. Only the exe can tell whether it's real, see test_signing."""
    return (f"Game-Shelf update\nversion: {version}\nsha256: {hashlib.sha256(exe).hexdigest()}\nalgorithm: rsa-3072-pss-sha256\nsignature: " + "A" * 512 + "\n").encode()


class Updates(AppCase):
    def setUp(self):
        super().setUp()
        self.replace(updates, "state", {"done": 0, "total": 0, "stop": False})
        self.release, self.sent, self.signature, self.asked = self.make("1.3.0"), EXE, signature(), []
        self.replace(updates.web, "urlopen", self.urlopen)

    def make(self, version, signed=None, **changes):
        def asset(name, data, changes):
            return {"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                    "browser_download_url": f"https://github.com/davidasheets/game-shelf/releases/download/v{version}/{name}", **changes}
        return {"tag_name": "v" + version, "assets": [{"name": "Game-Shelf.exe.sha256", "size": 9, "digest": None, "browser_download_url": "x"},
                                                       asset("Game-Shelf.exe", EXE, changes), asset("Game-Shelf.exe.sig", signature(version), signed or {})]}

    def urlopen(self, request, timeout):
        self.asked.append(request.full_url)
        self.assertEqual(dict(request.header_items())["User-agent"], "game-shelf")  # nothing about the user
        if isinstance(self.sent, Exception):
            raise self.sent
        return io.BytesIO(json.dumps(self.release).encode() if request.full_url == updates.LATEST else self.signature if request.full_url.endswith(".sig") else self.sent)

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

    def test_a_changed_answer_is_asked_for_again_in_the_default_format(self):
        formats, good = [], json.dumps(self.release).encode()

        def answer(request, timeout):
            formats.append(dict(request.header_items()).get("X-github-api-version"))
            now = usual if formats[-1] else default
            if isinstance(now, Exception):
                raise now
            return io.BytesIO(now)
        self.replace(updates.web, "urlopen", answer)

        def refused(code):
            error = urllib.error.HTTPError(updates.LATEST, code, "No", {}, None)
            self.addCleanup(error.close)
            return error
        for usual in (b"<html>", b"{}", b'{"tag_name": 5}', b'{"release": {"tag": "v1.3.0"}}', refused(400), refused(410)):
            with self.subTest(usual=usual), contextlib.redirect_stderr(io.StringIO()):
                formats.clear()
                default = good
                self.assertEqual((updates.latest()["version"], formats), ("1.3.0", [updates.FORMAT, None]))
                formats.clear()
                for default in (b"{}", refused(400)):
                    self.fails("wasn't understood", updates.latest)
                self.assertEqual(len(formats), 4)  # then it gives up
                default = urllib.error.URLError("offline")
                self.fails("internet connection", updates.latest)
        default = good
        for usual in (good, refused(403), refused(404), refused(429), refused(500), urllib.error.URLError("offline")):  # asking again wouldn't help
            with self.subTest(usual=usual):
                formats.clear()
                updates.latest() if usual == good else self.fails("internet connection", updates.latest)
                self.assertEqual(formats, [updates.FORMAT])

    def test_only_a_file_that_can_be_checked_is_installed(self):
        for wrong in ({"digest": None}, {"digest": "sha1:5"}, {"size": 0}, {"size": "9"}, {"size": 10**10}, {"name": "Other.exe"},
                      {"browser_download_url": "https://example.com/Game-Shelf.exe"}):
            with self.subTest(wrong):
                self.release = self.make("1.3.0", **wrong)
                self.assertEqual({k: updates.check("1.2.0", True)[k] for k in ("newer", "canInstall")}, {"newer": True, "canInstall": False})
                self.fails("changed", lambda: updates.download("1.2.0", "1.3.0"))

    def test_a_release_without_a_signature_is_not_installed(self):
        for wrong in ({"name": "Other.sig"}, {"digest": None}, {"size": 0}, {"size": 5000}, {"browser_download_url": "https://example.com/Game-Shelf.exe.sig"}):
            with self.subTest(wrong):
                self.release = self.make("1.3.0", signed=wrong)
                self.assertEqual({k: updates.check("1.2.0", True)[k] for k in ("newer", "canInstall", "signed")}, {"newer": True, "canInstall": False, "signed": False})
                self.fails("changed", lambda: updates.download("1.2.0", "1.3.0"))
        self.assertTrue(all(url == updates.LATEST for url in self.asked))

    def test_a_signature_for_something_else_stops_before_the_download(self):
        for other in (signature("1.2.9"), signature(exe=b"another"), signature()[:-1], signature() + b"x", signature().replace(b"\n", b"\r\n"), signature().replace(b"pss", b"xyz"), b"hello"):
            with self.subTest(other[:60]):
                self.signature, self.asked = other, []
                self.release = self.make("1.3.0", signed={"size": len(other), "digest": "sha256:" + hashlib.sha256(other).hexdigest()})
                self.fails("isn't signed", lambda: updates.download("1.2.0", "1.3.0"))
                self.assertFalse([url for url in self.asked if url.endswith(".exe")])

    def test_strange_answers_are_a_plain_failure(self):
        for answer in ([], None, {}, {"message": "Not Found"}, {"tag_name": 5, "assets": []}, {"tag_name": "nightly", "assets": []}, {"tag_name": "v1.3.0", "assets": [5]}):
            with self.subTest(answer):
                self.release = answer
                self.fails("wasn't understood", lambda: updates.check("1.2.0", True))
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
        with open(updates.READY + ".sig", "rb") as f:
            self.assertEqual(f.read(), signature())
        self.assertEqual((sorted(os.listdir(updates.FOLDER)), updates.state["done"]), (["Game-Shelf.exe", "Game-Shelf.exe.sig"], len(EXE) + len(signature())))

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
        self.replace(updates.web, "urlopen", lambda r, timeout: real(r, timeout) if r.full_url == updates.LATEST else Slow(EXE) if r.full_url.endswith(".exe") else io.BytesIO(signature()))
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
