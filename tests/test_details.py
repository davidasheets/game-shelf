import json
import os

import app
import custom
import datafiles
import details
import export

from .test_app import AppCase
from . import DATA


class Notes(AppCase):
    def test_they_are_saved_and_read_again(self):
        app.change_details({"ids": ["steam:1", "gog:3"], "progress": "playing"})
        app.change_details({"ids": ["steam:1"], "score": 10})
        app.change_details({"ids": ["steam:1"], "hidden": True})
        wanted = {"steam:1": {"hidden": True, "progress": "playing", "score": 10}, "gog:3": {"progress": "playing"}}
        self.assertEqual((app.my_details, self.saved("my-details.json"), app.snapshot()["details"]), (wanted, wanted, wanted))
        app.my_details.clear()
        app.load_everything()
        self.assertEqual(app.my_details, wanted)

    def test_what_is_taken_away_leaves_nothing_behind(self):
        app.change_details({"ids": ["steam:1"], "hidden": True, "progress": "done", "score": 1})
        app.change_details({"ids": ["steam:1"], "progress": ""})
        self.assertEqual(app.my_details, {"steam:1": {"hidden": True, "score": 1}})
        app.change_details({"ids": ["steam:1"], "hidden": False, "score": None})
        self.assertEqual(self.saved("my-details.json"), {})

    def test_wrong_values_change_nothing(self):
        app.change_details({"ids": ["steam:1"], "score": 5})
        for wrong in ({}, {"score": 0.5}, {"score": 11}, {"score": -1}, {"score": "7"}, {"score": True}, {"score": [1]}, {"progress": "nearly"},
                      {"progress": ["done"]}, {"progress": 1}, {"hidden": 1}, {"hidden": None}, {"hidden": True, "score": 99}):
            with self.subTest(wrong), self.assertRaises(details.DetailsError):
                app.change_details({"ids": ["steam:1"], **wrong})
        for ids in (None, [], "steam:1", ["steam:1", "steam:99"], [["steam:1"]]):
            with self.subTest(ids), self.assertRaises(app.BadRequest):
                app.change_details({"ids": ids, "score": 5})
        self.assertEqual((app.my_details, self.saved("my-details.json")), ({"steam:1": {"score": 5}},) * 2)

    def test_a_file_with_odd_contents_is_read_as_far_as_it_makes_sense(self):
        self.assertEqual(details.from_file({"steam:1": {"score": 4, "progress": "lost", "hidden": "yes", "more": 1}, "steam:2": 5, "gog:3": {}, "gog:4": {"hidden": True}}),
                         {"steam:1": {"score": 4}, "gog:4": {"hidden": True}})

    def test_a_damaged_file_is_set_aside(self):
        with open(app.MY_DETAILS, "w", encoding="utf-8") as f:
            f.write("{")
        app.load_everything()
        self.assertEqual((app.my_details, os.path.exists(app.MY_DETAILS + ".damaged")), ({}, True))

    def test_removing_a_game_takes_them_along(self):
        for i in ("steam:1", "steam:2"):
            app.change_details({"ids": [i], "score": 3})
        app.games["steam:2"]["gone"] = True
        app.forget({"ids": ["steam:2"]})
        self.assertEqual(self.saved("my-details.json"), {"steam:1": {"score": 3}})

    def test_removing_a_custom_game_takes_them_along(self):
        game = app.change_custom({"action": "save", "title": "Homemade"})
        app.change_details({"ids": [game, "steam:1"], "progress": "hold"})
        app.change_custom({"action": "remove", "id": game})
        self.assertEqual((custom.mine, self.saved("my-details.json")), ({}, {"steam:1": {"progress": "hold"}}))

    def test_a_game_with_a_note_is_remembered_when_its_store_drops_it(self):
        app.change_details({"ids": ["steam:1"], "score": 3})
        app.games["steam:1"]["_keep"] = False
        self.assertIn("1", app.known_ids("steam"))

    def test_hidden_games_are_exported_too(self):
        app.change_details({"ids": ["steam:1"], "hidden": True, "progress": "dropped", "score": 2})
        lines = export.table(app.snapshot()).splitlines()
        heads = lines[0].split(",")
        rows = {line.split(",")[0]: dict(zip(heads, line.split(","))) for line in lines[1:]}
        self.assertEqual([[rows[t][h] for h in ("Hidden", "My status", "My score")] for t in ("Apple", "Banana")], [["Yes", "Abandoned", "2"], ["", "", ""]])

    def test_the_page_gets_the_statuses(self):
        self.assertEqual(json.loads(app.PROGRESS_FOR_PAGE), details.PROGRESS)
        self.assertIn("my-details.json", datafiles.FORMATS)
        with open(os.path.join(app.HERE, "page.html"), encoding="utf-8") as f:
            self.assertEqual(f.read().count("%PROGRESS%"), 1)
        self.assertFalse(os.path.exists(os.path.join(DATA, "my-details.json")))
