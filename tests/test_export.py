import csv
import io
import os
from unittest import mock

import app
import export
import stores
import system

from .test_app import AppCase


class Export(AppCase):
    def rows(self):
        return {r["Store's number"]: r for r in csv.DictReader(io.StringIO(export.table(app.snapshot())))}

    def test_every_game_and_what_is_known_of_it(self):
        app.games["steam:1"].update(installed=True, path=r"D:\Apple", size=1_500_000_000, minutes=90, year=2001, genres=["RPG", "Indie"],
                                    installSize=2e9, reviews=91, dlc={"owned": [{"name": "Core", "id": "9"}], "total": 2})
        app.games["steam:2"].update(gone=True)
        app.games["gog:3"].update(sharedBy="Friend")
        app.categories.update({"Later": ["steam:1"], "best": ["steam:1"], "Empty": []})
        app.hidden.add("Later")
        app.favorites.add("steam:1")
        rows = self.rows()
        self.assertEqual(list(rows), ["1", "2", "3"])
        wanted = {"Title": "Apple", "Store": "Steam", "Status": "Installed", "Favorite": "Yes", "Categories": "best; Later", "Genres": "RPG; Indie",
                  "Released": "2001", "Hours played": "1.5", "Size on disk (GB)": "1.5", "Install size (GB)": "2.0", "Folder": r"D:\Apple",
                  "Steam reviews (% positive)": "91", "DLC owned": "Core", "Last played": "", "Critic score": ""}
        self.assertEqual({k: rows["1"][k] for k in wanted}, wanted)
        self.assertEqual((rows["2"]["Status"], rows["3"]["Status"], rows["3"]["Shared by"]), ("Not available", "Not installed", "Friend"))

    def test_a_size_is_not_taken_from_another_stores_copy(self):
        app.games["steam:1"]["installSize"] = 2e9
        app.games["gog:3"]["title"] = "Apple"
        self.assertEqual([self.rows()[n]["Install size (GB)"] for n in ("1", "3")], ["2.0", ""])
        self.assertEqual({g["id"]: g["installSize"] for g in app.snapshot()["games"]}, {"steam:1": 2e9, "steam:2": None, "gog:3": None})

    def test_titles_cannot_break_the_file_or_run_as_formulas(self):
        titles = ['A "quoted", title', "Größe\nzwei", '=HYPERLINK("x")', "-KLAUS-", "+1", "@home"]
        app.games.clear()
        app.games.update((f"gog:{i}", {**stores.make_game("gog", str(i), ""), "title": t}) for i, t in enumerate(titles))
        self.assertEqual([self.rows()[str(i)]["Title"] for i in range(6)], titles[:2] + ["'" + t for t in titles[2:]])

    def test_saving(self):
        path, asked = os.path.join(self.folder, "games.csv"), []
        self.replace(system, "browse", lambda what, start: asked.append((what, start)) or path)
        self.assertEqual(export.save(app.snapshot()), path)
        self.assertEqual(asked[0][0], "table")
        self.assertRegex(asked[0][1], r"^Game-Shelf games \d{4}-\d\d-\d\d\.csv$")
        with open(path, "rb") as f:
            self.assertTrue(f.read().startswith(b"\xef\xbb\xbfTitle,Store,"))

    def test_cancelling_saves_nothing(self):
        self.replace(system, "browse", lambda what, start: "")
        self.assertEqual(export.save(app.snapshot()), "")
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_file_open_in_excel_is_explained(self):
        self.replace(system, "browse", lambda what, start: os.path.join(self.folder, "games.csv"))
        with mock.patch("builtins.open", side_effect=PermissionError), self.assertRaisesRegex(export.ExportError, "close it there"):
            export.save(app.snapshot())
