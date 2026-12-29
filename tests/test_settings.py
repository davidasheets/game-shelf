"""What the user chose in the Settings window, and what is logged when a store can't be followed."""
import contextlib
import io
import json
import os

import app
import logs
import settings
import stores

from . import Case
from .test_app import AppCase


class Settings(AppCase):
    def test_a_choice_is_kept(self):
        self.assertEqual(app.snapshot()["settings"], {})
        self.assertEqual(app.change_setting({"name": "messages", "value": "stay"}), {"settings": {"messages": "stay"}})
        app.change_setting({"name": "games", "value": "300"})
        wanted = {"messages": "stay", "games": "300"}
        self.assertEqual((app.snapshot()["settings"], self.saved("settings.json"), app.load_settings()), (wanted,) * 3)

    def test_only_what_is_offered_can_be_chosen(self):
        for name, value in (("messages", "7"), ("messages", 5), ("messages", None), ("messages", ["5"]), ("other", "5"), (["messages"], "5"), (None, None)):
            with self.subTest((name, value)), self.assertRaises(settings.SettingsError):
                app.change_setting({"name": name, "value": value})
        self.assertFalse(os.path.exists(app.CHOSEN))

    def test_an_invalid_choice_in_the_file_is_ignored_for_every_setting(self):
        good = {name: about["choices"][-1][0] for name, about in settings.SETTINGS.items()}
        for name in settings.SETTINGS:
            for wrong in ("", "7", "nonsense", "Stay", " 5", 5, -1, 0, 1.5, True, None, [], ["5"], {}, {"5": 1}):
                with self.subTest(name=name, wrong=wrong):
                    app.save_json(app.CHOSEN, {**good, name: wrong, "unknown": "5"})
                    self.assertEqual(app.load_settings(), {k: v for k, v in good.items() if k != name})  # the others are kept

    def test_a_damaged_file_gives_the_usual_choices(self):
        for text in ("", "{", "[]", "null", '{"version": 1, "data": []}', '{"version": 1, "data": null}', '{"version": 1, "data": "5"}'):
            with self.subTest(text):
                with open(app.CHOSEN, "w", encoding="utf-8") as f:
                    f.write(text)
                self.assertEqual(app.load_settings(), {})

    def test_the_page_gets_the_choices(self):
        self.assertEqual(json.loads(app.SETTINGS_FOR_PAGE), settings.SETTINGS)
        with open(os.path.join(app.HERE, "page.html"), encoding="utf-8") as f:
            self.assertEqual(f.read().count("%SETTINGS%"), 1)


class Following(Case):
    def follow(self, error, here=True):
        """What is logged when three looks in a row fail like this."""
        def broken(*args):
            raise error
        self.replace(logs, "said", set())
        self.replace(stores, "find_root", lambda name: "x" if here else None)
        for what in ("installing", "install_state", "uninstalled", "install_size"):
            self.replace(stores.store_gog, what, broken)
        game = stores.make_game("gog", "1", "x", path=self.folder)
        with contextlib.redirect_stderr(io.StringIO()) as said:
            for _ in range(3):
                self.assertEqual((stores.installing([game]), stores.install_state(game), stores.uninstalled(game), stores.install_size(game)), ([], None, False, None))
        return said.getvalue().splitlines()

    def test_a_failure_is_logged_once(self):
        self.assertEqual(self.follow(ValueError("no such table")), ["Installing and uninstalling can't be followed for GOG Galaxy: ValueError: no such table"])

    def test_a_store_that_is_not_here_is_not_a_failure(self):
        self.assertEqual(self.follow(stores.StoreMissing("Not installed.")), [])
        self.assertEqual(self.follow(OSError("gone"), here=False), [])

    def test_the_same_failure_with_other_words_is_logged_once(self):
        self.replace(logs, "said", set())
        self.replace(stores, "find_root", lambda name: "x")
        with contextlib.redirect_stderr(io.StringIO()) as said:
            for i in range(5):
                stores.unreadable("steam", OSError(f"file {i}"))
                stores.unreadable("epic", OSError(f"file {i}"))
            stores.unreadable("steam", ValueError("new"))
        self.assertEqual([line.split("for ")[1] for line in said.getvalue().splitlines()], ["Steam: OSError: file 0", "Epic Games: OSError: file 0", "Steam: ValueError: new"])
