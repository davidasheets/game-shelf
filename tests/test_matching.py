"""Finding out which game a custom game is: by the files that came with it, or by its title."""
import json
import os
from unittest import mock

import custom
import system

from . import Case


def steam(number, name, picture="library.jpg", kind=0, **about):
    return {"appid": number, "name": name, "type": kind, "assets": {"library_capsule": picture, "asset_url_format": f"steam/apps/{number}/${{FILENAME}}"},
            "basic_info": {"developers": [{"name": "Dev"}, {"name": "Two"}], "publishers": [{"name": "Pub"}, {"name": "Other"}], "short_description": "Fun &amp; games", **about},
            "release": {"steam_release_date": 1303186800}}


class Matching(Case):
    def setUp(self):
        super().setUp()
        self.replace(system, "about_program", lambda path: ("", ""))
        self.replace(custom, "ask_json", self.answer)
        self.asked, self.down, self.search, self.steam, self.gog, self.wiki = [], (), [], {}, {}, {}

    def answer(self, address, **query):
        self.asked.append((address, query))
        if any(part in address for part in self.down):
            raise OSError("No internet")
        if "storesearch" in address:
            return {"items": [{"id": n, "name": self.steam[n]["name"]} for n in self.search]}
        if "GetItems" in address:
            return {"response": {"store_items": [self.steam[i["appid"]] for i in json.loads(query["input_json"])["ids"] if i["appid"] in self.steam]}}
        if "api.gog.com" in address:
            return self.gog[address.rsplit("/", 1)[1]]
        if address == custom.WIKI:
            page = self.wiki.get(query.get("titles")) or self.wiki.get(query.get("gsrsearch"))
            return {"query": {"pages": {"1": {"title": page[0], "revisions": [{"slots": {"main": {"*": page[1]}}}]}}}} if page else {}
        return {"products": []} if "catalog.gog.com" in address else {}

    def info(self, number, name, *folder, root=None, **more):
        return self.write(*folder or ("Moon",), f"goggame-{number}.info", text=json.dumps({"gameId": number, "rootGameId": root or number, "name": name, **more}))

    def numbers(self, *program):
        return custom.store_numbers(os.path.join(self.folder, "Moon"), os.path.join(self.folder, "Moon", *program) if program else "")

    def page(self, title="Moon: Enhanced Edition", **about):
        return {"_embedded": {"product": {"title": title, "globalReleaseDate": "2007-10-26T00:00:00+02:00"}, "developers": [{"name": "GOG Dev"}], "publisher": {"name": "GOG Pub"}, **about},
                "_links": {"boxArtImage": {"href": "https://images.gog-statics.com/moon.jpg"}}}

    # ---- the files

    def test_the_number_and_title_from_gogs_file(self):
        self.info("11", "Moon: Enhanced Edition")
        self.info("12", "Moon: Extra Quest", root="11")  # DLC
        self.assertEqual(self.numbers(), {"gog": "11", "title": "Moon: Enhanced Edition"})
        program = self.write("Moon", "bin", "m.exe", text=b"MZ")
        self.assertEqual(custom.inspect(program)["title"], "Moon: Enhanced Edition")

    def test_two_games_in_one_folder_are_neither(self):
        self.info("11", "Moon")
        self.info("13", "Sun")
        self.assertEqual(self.numbers(), {})

    def test_the_number_from_steams_file(self):
        for text, number in (("620", "620"), ("620\r\n", "620"), ("\ufeff620\0", "620"), ("480", None), ("0", None), ("abc", None), ("", None), ("62 0", None), ("٣", None), ("1" * 50, None)):
            with self.subTest(text):
                self.write("Moon", "steam_appid.txt", text=text)
                self.assertEqual(self.numbers().get("steam"), number)

    def test_steams_file_beside_a_program_that_sits_deeper(self):
        self.write("Moon", "Binaries", "Win64", "steam_appid.txt", text="620")
        self.assertEqual(self.numbers("Binaries", "Win64", "m.exe"), {"steam": "620"})

    def test_damaged_files_say_nothing(self):
        for text in ("", "{", "[]", "null", b"\xff\xfe\0", '{"name": "Moon"}', '{"gameId": "../x", "name": "Moon"}', '{"gameId": 1e999, "name": "Moon"}', '{"gameId": "11"}'):
            with self.subTest(text):
                self.write("Moon", "goggame-11.info", text=text)
                self.assertEqual(self.numbers(), {})
        self.write("Moon", "goggame-11.info", text='{"gameId": "11", "name": 5}')
        self.assertEqual(self.numbers(), {"gog": "11"})
        os.makedirs(os.path.join(self.folder, "Moon", "steam_appid.txt"))
        self.assertEqual(self.numbers(), {"gog": "11"})
        self.assertEqual(custom.store_numbers(os.path.join(self.folder, "Gone")), {})

    # ---- the look-up

    def find(self, title, *folder):
        return custom.find_covers(title, os.path.join(self.folder, *folder) if folder else "")

    def test_gogs_number_gives_the_game_whatever_its_title(self):
        self.info("11", "Moon: Enhanced Edition")
        self.gog["11"] = self.page()
        self.wiki["Moon: Enhanced Edition"] = ("Moon", "{{Infobox game/row/developer|Wiki Dev}} {{Infobox game/row/taxonomy/genres|RPG, Action}}")
        found = self.find("some folder", "Moon")
        self.assertEqual(found["known"], {"title": "Moon: Enhanced Edition", "at": "GOG"})
        self.assertEqual(found["covers"][0], {"title": "Moon: Enhanced Edition", "from": "GOG", "url": "https://images.gog-statics.com/moon.jpg", "exact": True})
        self.assertEqual((found["facts"], found["failed"]), ({"developer": "GOG Dev", "publisher": "GOG Pub", "year": "2007"}, []))  # the wiki's page has another title
        self.assertEqual(set(found["sources"].values()), {"GOG"})

    def test_steams_number_gives_the_game_and_its_title_the_rest(self):
        self.write("Moon", "steam_appid.txt", text="620")
        self.steam[620] = steam(620, "Moon 2")
        self.wiki["Moon 2"] = ("Moon II", "{{Infobox game/row/developer|Wiki Dev}} {{Infobox game/row/taxonomy/genres|RPG, Action}} {{Infobox game/row/date|Windows|March 1, 2009}}")
        found = self.find("m2-final", "Moon")
        self.assertEqual(found["known"], {"title": "Moon 2", "at": "Steam"})
        self.assertEqual(found["facts"], {"developer": "Wiki Dev", "publisher": "Pub", "year": "2009", "genres": "RPG, Action", "summary": "Fun & games"})
        self.assertEqual(found["sources"], {"developer": "PCGamingWiki", "publisher": "Steam", "year": "PCGamingWiki", "genres": "PCGamingWiki", "summary": "Steam"})
        self.assertEqual([c["exact"] for c in found["covers"]], [True])

    def test_a_number_that_a_store_does_not_know(self):
        self.write("Moon", "steam_appid.txt", text="620")
        found = self.find("Moon", "Moon")
        self.assertEqual((found["known"], found["failed"], found["covers"]), (None, [], []))

    def test_without_internet_the_file_still_gives_the_title(self):
        self.info("11", "Moon")
        self.down = ("http",)
        found = self.find("folder", "Moon")
        self.assertEqual((found["known"], found["covers"], found["facts"]), ({"title": "Moon", "at": "GOG"}, [], {}))
        self.assertEqual(found["failed"], ["Steam", "GOG", "Wikipedia", "PCGamingWiki"])

    def test_only_the_title_counts_when_the_files_are_not_named(self):
        self.info("11", "Moon")
        found = self.find("Sun")
        self.assertIsNone(found["known"])
        self.assertFalse([a for a, _ in self.asked if "api.gog.com" in a])

    def test_titles_that_are_written_differently(self):
        self.search = [620]
        for title, name, same in (("Moon 2", "Moon II", True), ("Moon II", "Moon 2", True), ("Moon VII", "MOON 7™", True), ("Moon & Sun", "The Moon and Sun", True), ("Moon", "Moon Edition", True),
                                  ("Moon 2", "Moon III", False), ("Moon", "Moon 2", False), ("Moon", "Moon Deluxe", False)):
            with self.subTest(title, name=name):
                self.steam[620] = steam(620, name)
                found = self.find(title)
                self.assertEqual(([c["exact"] for c in found["covers"]], "summary" in found["facts"]), ([same], same))

    def test_a_game_without_a_cover_still_has_facts(self):
        self.search, self.steam[620] = [620], steam(620, "Moon", picture=None)
        found = self.find("Moon")
        self.assertEqual((found["covers"], found["facts"]["developer"]), ([], "Dev, Two"))

    def test_a_dlc_with_the_same_title_gives_no_facts(self):
        self.search, self.steam[620] = [620], steam(620, "Moon", kind=4)
        self.assertEqual(self.find("Moon")["facts"], {})

    def test_strange_answers_fill_in_nothing_strange(self):
        self.info("11", "Moon")
        for page in ({}, [], {"_embedded": {}}, self.page(title=5), self.page(developers=[{"name": 5}]), self.page(publisher="x")):
            with self.subTest(page):
                self.gog["11"] = page
                found = self.find("Moon", "Moon")
                self.assertEqual((found["facts"], found["failed"]), ({}, [] if page and "_embedded" in page and page["_embedded"].get("product", {}).get("title") == 5 else ["GOG"]))
        self.search, self.steam[620] = [620], {**steam(620, "Moon"), "release": {"steam_release_date": 10**30}}
        self.assertNotIn("year", self.find("Moon")["facts"])
