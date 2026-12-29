import os

import saves
import stores
import system

from . import Case

LIST = """---
# comment
"Invented: Quest":
  files:
    "<base>/saves/*.sav":
      tags:
        - save
    "<winAppData>/Quest/settings.ini":
      tags:
        - config
      when:
        - os: windows
    "<home>/.quest":
      tags:
        - save
      when:
        - os: linux
    "<winAppData>/QuestGog":
      tags:
        - save
      when:
        - store: gog
  gog:
    id: 55
  id:
    gogExtra:
      - 56
  steam:
    id: 10
Old Name:
  alias: "Invented: Quest"
Other Game II:
  steam:
    id: 11
"""


class SaveFolders(Case):
    def setUp(self):
        super().setUp()
        self.replace(system, "LISTED_AS", "windows")
        self.replace(system, "save_places", lambda: {"<winAppData>": os.path.join(self.folder, "AppData")})
        self.replace(stores, "chosen_folders", {"steam": os.path.join(self.folder, "Steam")})
        for name in ("table", "by_id", "by_title"):
            self.replace(saves, name, getattr(saves, name))
        saves.use({"checked": 0, "etag": "", "games": saves.parse_manifest(LIST)})

    def game(self, store="steam", number="10", title="Something else"):
        return stores.make_game(store, number, title, path=os.path.join(self.folder, "Game"))

    def test_only_what_applies_to_this_system_is_kept(self):
        entry = saves.table["games"]["Invented: Quest"]
        self.assertEqual(entry["files"], {"<base>/saves/*.sav": [["save"], []], "<winAppData>/Quest/settings.ini": [["config"], []],
                                          "<winAppData>/QuestGog": [["save"], ["gog"]]})
        self.assertEqual((entry["ids"], entry["also"]), (["gog:55", "steam:10"], ["gog:56"]))

    def test_games_are_matched_by_number_then_title(self):
        self.assertEqual(saves.page_for(self.game()), "Invented: Quest")
        self.assertEqual(saves.page_for(self.game("gog", "56")), "Invented: Quest")
        self.assertEqual(saves.page_for(self.game("epic", "x", "INVENTED Quest™")), "Invented: Quest")
        self.assertEqual(saves.page_for(self.game("epic", "x", "Other Game 2")), "Other Game II")
        self.assertEqual(saves.page_for(self.game("epic", "x", "Old Name")), "Invented: Quest")
        self.assertIsNone(saves.page_for(self.game("epic", "x", "Unknown")))

    def test_titles_that_mean_the_same(self):
        for a, b in (("Batman: GOTY", "Batman - Game of the Year Edition"), ("The Witcher III", "Witcher 3"), ("Pokémon & Friends", "Pokemon and Friends")):
            self.assertEqual(saves.title_key(a), saves.title_key(b))
        self.assertNotEqual(saves.title_key("Portal"), saves.title_key("Portal 2"))

    def test_existing_folders_are_found_saves_first(self):
        save, config = self.write("Game", "saves", "one.sav"), self.write("AppData", "Quest", "settings.ini")
        found = saves.find(self.game())["folders"]
        self.assertEqual([(f["kind"], f["path"]) for f in found], [("save", os.path.dirname(save)), ("config", os.path.dirname(config))])

    def test_places_of_another_store_are_left_out(self):
        self.write("AppData", "QuestGog", "x")
        self.assertEqual(saves.find(self.game())["folders"], [])
        self.assertEqual(len(saves.find(self.game("gog", "55"))["folders"]), 1)

    def test_before_the_first_save_it_says_where_they_will_go(self):
        found = saves.find(self.game())
        self.assertEqual((found["folders"], found["usual"], found["known"]), ([], [os.path.join(self.folder, "Game", "saves")], True))

    def test_places_that_cannot_be_trusted_are_refused(self):
        known = {"<base>": os.path.join(self.folder, "Game")}
        for pattern in ("C:/Windows", "//server/share", "<unknown>/x", "../x"):
            self.assertIsNone(saves.expand(pattern, known))

    def test_brackets_in_folder_names_are_not_patterns(self):
        path = self.write("Game [v1]", "saves", "one.sav")
        self.assertEqual(saves.folder_of(saves.expand("<base>/saves/*.sav", {"<base>": os.path.join(self.folder, "Game [v1]")})), os.path.dirname(path))
