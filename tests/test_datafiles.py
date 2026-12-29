import json
import os
from unittest import mock

import datafiles

from . import DATA, Case


def path(name):
    return os.path.join(DATA, name)


def put(name, text):
    with open(path(name), "w", encoding="utf-8") as f:
        f.write(text if isinstance(text, str) else json.dumps(text))


def text_of(name):
    with open(path(name), encoding="utf-8") as f:
        return f.read()


class Saving(Case):
    def test_what_is_saved_can_be_loaded(self):
        data = {"Größe “x”": ["steam:1"], "version": ["steam:2"], "data": []}
        datafiles.save(path("categories.json"), data)
        self.assertEqual(datafiles.load(path("categories.json")), data)

    def test_the_version_comes_first_in_every_layout(self):
        for form in ({}, {"indent": 0}, {"separators": (",", ":")}):
            datafiles.save(path("views.json"), {"a": {}}, **form)
            self.assertRegex(text_of("views.json"), r'^\{\s*"version":\s*1,\s*"data"')

    def test_a_failed_save_keeps_the_old_file(self):
        datafiles.save(path("favorites.json"), {"games": ["steam:1"]})
        with self.assertRaises(TypeError):
            datafiles.save(path("favorites.json"), {"games": {1, 2}})  # a set can't be written as JSON
        self.assertEqual(datafiles.load(path("favorites.json")), {"games": ["steam:1"]})

    def test_damaged_files_are_reported(self):
        for text in ("", '{"version": 1, "da', "nonsense"):
            put("views.json", text)
            with self.assertRaises(ValueError):
                datafiles.load(path("views.json"))


class Upgrading(Case):
    def setUp(self):
        super().setUp()
        for name in ("FORMATS", "UPGRADES"):  # so that a test can add its own
            change = mock.patch.dict(getattr(datafiles, name))
            change.start()
            self.addCleanup(change.stop)

    def upgrade(self):
        with mock.patch("builtins.print"):
            datafiles.upgrade(DATA)

    def backups(self):
        top = path("backup")
        return [os.path.join(top, d, f) for d in sorted(os.listdir(top)) for f in sorted(os.listdir(os.path.join(top, d)))] if os.path.exists(top) else []

    def test_every_older_version_has_a_step(self):
        for name, version in datafiles.FORMATS.items():
            for step in range(version):
                self.assertIn((name, step), datafiles.UPGRADES)

    def test_files_without_a_version_are_upgraded_and_backed_up(self):
        put("categories.json", '{"Mine": ["steam:1"]}')
        self.upgrade()
        self.assertEqual(json.loads(text_of("categories.json")), {"version": 1, "data": {"Mine": ["steam:1"]}})
        with open(self.backups()[0], encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"Mine": ["steam:1"]}')

    def test_categories_named_version_and_data_are_not_mistaken_for_ours(self):
        put("categories.json", {"version": ["steam:1"], "data": ["steam:2"]})
        self.upgrade()
        self.assertEqual(datafiles.load(path("categories.json")), {"version": ["steam:1"], "data": ["steam:2"]})

    def test_nothing_happens_when_all_is_current(self):
        datafiles.save(path("views.json"), {"a": {}})
        before = text_of("views.json")
        self.upgrade()
        self.assertEqual((text_of("views.json"), self.backups()), (before, []))

    def test_skipped_releases_go_through_every_step_in_order(self):
        datafiles.save(path("favorites.json"), {"games": []})
        datafiles.FORMATS["favorites.json"] = 3
        datafiles.UPGRADES["favorites.json", 1] = lambda d: {**d, "steps": ["1 to 2"]}
        datafiles.UPGRADES["favorites.json", 2] = lambda d: {**d, "steps": d["steps"] + ["2 to 3"]}
        self.upgrade()
        self.assertEqual(datafiles.load(path("favorites.json"))["steps"], ["1 to 2", "2 to 3"])

    def test_a_failing_step_changes_no_file_at_all(self):
        put("categories.json", '{"Mine": []}')
        put("views.json", '{"v": {}}')
        datafiles.UPGRADES["views.json", 0] = lambda d: d["missing"]
        with self.assertRaisesRegex(datafiles.CantStart, "views.json"):
            self.upgrade()
        self.assertEqual((text_of("categories.json"), text_of("views.json"), self.backups()), ('{"Mine": []}', '{"v": {}}', []))

    def test_data_from_a_newer_version_is_left_alone(self):
        put("favorites.json", '{"version": 9, "data": {}}')
        put("categories.json", '{"Mine": []}')
        with self.assertRaisesRegex(datafiles.CantStart, "newer version"):
            self.upgrade()
        self.assertEqual((text_of("favorites.json"), text_of("categories.json")), ('{"version": 9, "data": {}}', '{"Mine": []}'))

    def test_a_list_can_be_dropped_to_be_downloaded_again(self):
        put("save-locations.json", {"version": 1, "games": {}})  # an early form, from before "data"
        self.upgrade()
        self.assertFalse(os.path.exists(path("save-locations.json")))
        self.assertEqual(len(self.backups()), 1)

    def test_a_full_disk_leaves_a_backup_and_can_be_tried_again(self):
        put("categories.json", '{"Mine": []}')
        with mock.patch.object(datafiles, "save", side_effect=OSError("disk full")), self.assertRaisesRegex(datafiles.CantStart, "disk full"):
            self.upgrade()
        self.assertEqual(text_of("categories.json"), '{"Mine": []}')
        self.assertTrue(self.backups())
        self.upgrade()
        self.assertEqual(datafiles.load(path("categories.json")), {"Mine": []})

    def test_damaged_files_are_left_for_whoever_reads_them(self):
        put("library.json", '{"a":')
        self.upgrade()
        self.assertEqual(text_of("library.json"), '{"a":')
