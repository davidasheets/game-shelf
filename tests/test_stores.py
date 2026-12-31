import contextlib
import ctypes
import json
import msvcrt
import os
import sqlite3
import struct
import time
from ctypes import wintypes

import app
import store_epic
import store_gog
import store_steam
import stores
import system

from . import Case, made_up
from .made_up import FRIEND, ME


def game_info(name, kind="game", **more):
    return {"common": {"name": name, "type": kind, **more.pop("common", {})}, **more}


class Steam(Case):
    def read(self, apps, packages, known=(), **more):
        root = made_up.steam(self, apps, packages, **more)
        self.replace(system, "steam_folder", lambda: root)
        return {g["id"].partition(":")[2]: g for g in store_steam.read(frozenset(known))}

    def test_a_game_and_its_details(self):
        game = self.read(
            {10: game_info("Invented Quest", common={
                "genres": {"0": 3, "1": 9999}, "category": {"category_38": 1, "category_2": 1, "category_29": 1, "other": 1},
                "store_tags": {"10": 21, "2": 1716, "0": 122, "3": 99999999}, "associations": {"0": {"type": "developer", "name": "Nobody"}, "1": {"type": "publisher", "name": "No One"}},
                "steam_release_date": 1000000000, "review_percentage": 91, "review_score": 8, "metacritic_score": 77})},
            {1: ([10], {})}, played={"10": {"Playtime": 95, "LastPlayed": 1700000000}})["10"]
        wanted = {"title": "Invented Quest", "genres": ["RPG"], "tags": ["RPG", "Roguelike", "Adventure"],
                  "features": ["Single-player", "Multiplayer", "Online multiplayer", "Co-op", "Online co-op"], "developer": "Nobody", "publisher": "No One", "year": 2001, "reviews": 91,
                  "critics": 77, "minutes": 95, "lastPlayed": 1700000000, "installed": False, "gone": False, "sharedBy": None, "path": None}
        self.assertEqual({k: game[k] for k in wanted}, wanted)

    def series(self, *games):
        """games: (title, franchise names, publisher). Returns the series of each."""
        apps = {n: game_info(title, common={"associations": {str(i): {"type": kind, "name": name} for i, (kind, name) in enumerate(
            [("publisher", publisher), *(("franchise", f) for f in franchises)])}}) for n, (title, franchises, publisher) in enumerate(games, 10)}
        found = self.read(apps, {1: (list(apps), {})})
        return [found[str(n)]["series"] for n in apps]

    def test_series(self):
        self.assertEqual(self.series(("Moon 2", ["Moon"], "A"), ("Moon Tactics", ["Moon", "Space &amp; Time Series"], "B"), ("Alone", [], "C")), [["Moon"], ["Moon", "Space & Time"], []])

    def test_makers_and_labels_are_no_series(self):
        self.assertEqual(self.series(("Moon", ["Tiny Maker", " EA Play ", "Moon"], "Tiny Maker"), ("Star", ["Tiny Maker Digital", "Nice Indies", "More from Someone"], "B"), ("Sun", ["\u2060", ""], "C")), [["Moon"], [], []])

    def test_a_series_named_like_its_maker_stays_when_the_games_are_too(self):
        self.assertEqual(self.series(("Moon", ["Moon"], "Moon"), ("The Crew 2", ["The Crew Games"], "B")), [["Moon"], ["The Crew"]])

    def test_one_series_written_two_ways(self):
        self.assertEqual(self.series(("XCOM 1", ["XCOM"], "A"), ("X-COM 2", ["X-COM"], "A"), ("XCOM 3", ["XCOM"], "A")), [["XCOM"]] * 3)

    def test_only_games_are_listed(self):
        apps = {10: game_info("Game"), 11: game_info("Film", "video"), 12: game_info("Demo", "demo"), 13: game_info("Extra", "dlc", common={"parent": "10"})}
        self.assertEqual(set(self.read(apps, {1: ([10, 11, 12, 13], {})})), {"10"})

    def test_an_installed_game(self):
        game = self.read({10: game_info("Game")}, {1: ([10], {})}, installed=[(10, {"LastUpdated": 1700000000, "SizeOnDisk": 12345})])["10"]
        self.assertTrue(game["installed"])
        self.assertEqual((os.path.basename(game["path"]), game["size"], game["updatedAt"]), ("app10", 12345, 1700000000))

    def test_a_game_still_downloading_is_not_installed(self):
        game = self.read({10: game_info("Game")}, {1: ([10], {})}, installed=[(10, {"StateFlags": 1026, "BytesToDownload": 900, "BytesDownloaded": 300})])["10"]
        self.assertFalse(game["installed"])
        self.assertEqual(stores.install_state(game), {"got": 300, "total": 900})

    def test_free_weekends_end_but_free_giveaways_stay(self):
        past, apps = int(time.time()) - 1000, {10: game_info("Weekend"), 11: game_info("Giveaway"), 12: game_info("Still on")}
        packages = {1: ([10], {"expirytime": past}), 2: ([11], {"expirytime": past, "freepromotion": 1}), 3: ([12], {"expirytime": past + 5000})}
        self.assertEqual(set(self.read(apps, packages)), {"11", "12"})

    def test_a_game_steam_dropped_is_marked_gone(self):
        found = self.read({10: game_info("Here"), 11: game_info("Was here")}, {1: ([10], {})}, known={"11"})
        self.assertEqual({k: g["gone"] for k, g in found.items()}, {"10": False, "11": True})

    def test_add_ons_belong_to_their_game(self):
        apps = {10: game_info("Game", extended={"listofdlc": "13,14"}), 13: game_info("Owned extra", "dlc", common={"parent": "10"}), 14: game_info("Other", "dlc")}
        self.assertEqual(self.read(apps, {1: ([10, 13], {})})["10"]["dlc"], {"owned": [{"name": "Owned extra", "id": "13"}], "total": 2, "missing": ["14"]})

    def test_family_games_say_who_shares_them(self):
        found = self.read({10: game_info("Mine"), 11: game_info("Theirs"), 12: game_info("Both")}, {1: ([10], {}), 2: ([11], {}), 3: ([12], {}), 4: ([12], {})},
                          owners=[(1, ME), (2, FRIEND), (3, ME), (4, FRIEND)], family={ME: "Me", FRIEND: "Friend"})
        self.assertEqual({k: g["sharedBy"] for k, g in found.items()}, {"10": None, "11": "Friend", "12": None})
        self.assertEqual(store_steam.sharing["problem"], "")

    def test_the_bought_date_is_the_first_day_it_was_yours(self):
        apps = {n: game_info(f"Game {n}") for n in (10, 11, 12, 13, 14)}
        packages = {1: ([10, 11], {}), 2: ([11], {}), 3: ([12], {}), 4: ([13], {}), 5: ([13], {}), 6: ([14], {})}
        owners = [(1, ME, 1500000000), (2, ME, 1400000000), (3, FRIEND, 1300000000), (4, FRIEND, 1200000000), (5, ME, 1600000000), (6, ME, 0)]
        found = self.read(apps, packages, owners=owners, family={ME: "Me", FRIEND: "Friend"})
        self.assertEqual({k: g["added"] for k, g in found.items()}, {"10": 1500000000, "11": 1400000000, "12": None, "13": 1600000000, "14": None})

    def test_a_package_licensed_twice_counts_from_the_first_time(self):
        for times in ((1500000000, 1400000000), (1400000000, 1500000000), (0, 1400000000)):
            store_steam.licenses.clear()
            self.assertEqual(self.read({10: game_info("Game")}, {1: ([10], {})}, owners=[(1, ME, t) for t in times])["10"]["added"], 1400000000)

    def test_without_a_license_file_there_is_no_bought_date(self):
        self.assertIsNone(self.read({10: game_info("Game")}, {1: ([10], {})})["10"]["added"])

    def test_a_missing_or_changed_license_file_only_matters_in_a_family(self):
        apps, packages = {10: game_info("Game")}, {1: ([10], {})}
        for family, damaged, problem in (({}, False, ""), ({ME: "Me", FRIEND: "Friend"}, False, "missing"), ({ME: "Me", FRIEND: "Friend"}, True, "changed")):
            if damaged:
                self.write("Steam", "userdata", str(ME), "config", "licensecache", text=b"not a license file")
            self.assertEqual(self.read(apps, packages, family=family)["10"]["sharedBy"], None)
            self.assertEqual(store_steam.sharing["problem"], problem)

    def test_the_scrambling_is_the_one_steam_uses(self):  # recorded when it read a real file correctly
        self.assertEqual(store_steam.unscramble(bytes(12), 1001).hex(), "25235c6e583a756f7b65316a")
        self.assertEqual(store_steam.unscramble(bytes(12), 2**31 - 5).hex(), "5756463547512235652f6633")

    def test_a_new_file_format_is_reported(self):
        self.read({10: game_info("Game")}, {1: ([10], {})})
        self.write("Steam", "appcache", "packageinfo.vdf", text=b"\x99\x99\x99\x99" + bytes(20))
        with self.assertRaisesRegex(stores.StoreError, "needs an update"):
            store_steam.read()

    def test_no_steam_is_not_an_error_to_show(self):
        self.replace(system, "steam_folder", lambda: None)
        with self.assertRaises(stores.StoreMissing):
            store_steam.read()

    def test_download_size_counts_only_what_would_be_installed(self):
        def depot(size, more=None, **config):
            return {"config": config, "manifests": {"public": {"size": str(size)}}, **(more or {})}
        depots = {"1": depot(100), "2": depot(10, oslist="linux"), "3": depot(20, language="french"), "4": depot(40, {"dlcappid": "13"}),
                  "5": depot(80, {"dlcappid": "14"}), "6": depot(7, osarch="32"), "branches": {}}
        self.assertEqual(store_steam.download_size({"depots": depots}, {10, 13}), 140)

    def test_collections(self):
        root = made_up.steam(self, {}, {})
        self.replace(system, "steam_folder", lambda: root)
        self.write("Steam", "userdata", str(ME), "config", "cloudstorage", "cloud-storage-namespace-1.json", text="""[
            ["user-collections.a", {"value": "{\\"name\\": \\"Best\\", \\"added\\": [10, 11]}"}],
            ["user-collections.b", {"value": "{\\"name\\": \\"Old\\", \\"added\\": [12]}", "is_deleted": true}],
            ["user-collections.hidden", {"value": "{\\"id\\": \\"hidden\\", \\"name\\": \\"Hidden\\", \\"added\\": [13]}"}],
            ["something-else", {"value": "{}"}]]""")
        self.assertEqual(store_steam.collections({})[0], {"Best": ["steam:10", "steam:11"]})
        self.assertEqual(store_steam.own_notes(), {"hidden": ["steam:13"], "scores": {}})

    def test_no_collections(self):
        for root in (None, made_up.steam(self, {}, {})):
            self.replace(system, "steam_folder", lambda root=root: root)
            self.assertEqual((store_steam.collections({}), store_steam.own_notes()), (({}, []), {"hidden": [], "scores": {}}))


class Details(Case):
    def test_stray_characters_do_not_make_a_second_publisher_or_genre(self):
        game = stores.make_game("steam", "1", " Quest\0\n", developer="\ufeffAble", publisher="Deep Silver \t", genres=["Indie", " Indie", "", " "])
        self.assertEqual((game["title"], game["developer"], game["publisher"], game["genres"]), ("Quest", "Able", "Deep Silver", ["Indie"]))
        self.assertEqual(stores.make_game("steam", "1", "x", developer=None)["developer"], "")


class Spelling(Case):
    def spelled(self, *names, genres=()):
        games = [stores.make_game("steam", str(i), "x", developer=d, publisher=p, genres=genres[i:i + 1]) for i, (d, p) in enumerate(names)]
        stores.one_spelling(games)
        return [(g["developer"], g["publisher"]) for g in games]

    def test_capitals_and_spaces_do_not_make_another_name(self):
        self.assertEqual(self.spelled(("SEGA", ""), ("Sega", ""), ("SEGA", "")), [("SEGA", "")] * 3)
        self.assertEqual(self.spelled(("Ubi Soft", ""), ("Ubisoft", ""), ("Ubisoft", "")), [("Ubisoft", "")] * 3)

    def test_a_company_is_written_the_same_as_developer_and_publisher(self):
        self.assertEqual(self.spelled(("EXOR", "Exor"), ("EXOR", "Other"), ("Me", "Exor"), ("You", "Exor")),
                         [("Exor", "Exor"), ("Exor", "Other"), ("Me", "Exor"), ("You", "Exor")])

    def test_a_tie_is_always_settled_the_same_way(self):
        for names in (("ATLUS", "Atlus", "atlus"), ("atlus", "ATLUS", "Atlus")):
            self.assertEqual({d for d, _ in self.spelled(*((n, "") for n in names))}, {"Atlus"})

    def test_a_stray_space_saved_earlier_is_not_the_one_chosen(self):
        games = [{"developer": "Able ", "publisher": "", "genres": []}] * 2 + [{"developer": "ABLE", "publisher": "", "genres": []}]
        stores.one_spelling(games)
        self.assertEqual({g["developer"] for g in games}, {"Able"})

    def test_other_differences_still_count(self):
        names = [("Deep Silver", ""), ("Deep Silver Inc.", ""), ("Deep-Silver", ""), ("", "")]
        self.assertEqual(self.spelled(*names), names)

    def test_genres_are_not_listed_twice(self):
        games = [stores.make_game("steam", str(i), "x", genres=g) for i, g in enumerate((["City Builder", "CityBuilder"], ["City Builder"], []))]
        stores.one_spelling(games)
        self.assertEqual([g["genres"] for g in games], [["City Builder"], ["City Builder"], []])


class SteamFormats(Case):
    def test_text_with_quotes_and_backslashes(self):
        tree = {"a": {"path": r"D:\Games\The \"Best\"", "empty": "", "inner": {"x": "1"}}}
        self.assertEqual(store_steam.parse_text_vdf(made_up.text_vdf(tree)), tree)

    def test_binary(self):
        tree = {"name": "Größe", "number": -5, "big": 2**40, "inner": {"x": 1, "empty": {}}}
        self.assertEqual(store_steam.parse_binary_vdf(made_up.binary_vdf(tree), 0)[0], tree)

    def test_an_unknown_field_type_is_an_error(self):
        with self.assertRaises(ValueError):
            store_steam.parse_binary_vdf(b"\x63name\0" + struct.pack("<I", 1) + b"\x08", 0)


class Epic(Case):
    GAME = {"categories": [{"path": "games"}], "developer": "Nobody"}

    def setup_epic(self, *args, **more):
        root = made_up.epic(self, *args, **more)
        self.replace(system, "epic_folder", lambda: root)

    def test_games_without_add_ons_engine_items_and_unowned(self):
        self.setup_epic([
            ("One", "Invented One", {**self.GAME, "dlcItemList": [{"id": "item-Extra"}, {"id": "item-More"}]}, {"acquisitionDate": "2024-01-02T03:04:05Z"}),
            ("Extra", "Extra", {**self.GAME, "title": "Extra level", "mainGameItem": {"id": "item-One"}}, {}),
            ("Engine", "Rock models", {"categories": [{"path": "assets"}]}, {}), ("No", "Not owned", self.GAME, {"owned": False})])
        games = store_epic.read()
        self.assertEqual([g["title"] for g in games], ["Invented One"])
        self.assertEqual((games[0]["minutes"], games[0]["developer"], games[0]["added"]), (120, "Nobody", 1704164645))
        self.assertEqual(games[0]["dlc"], {"owned": [{"name": "Extra level", "id": "item-Extra"}], "total": 2, "missing": ["item-More"]})
        self.assertEqual(games[0]["_link"], "ns:item-One:One")

    def test_genres_and_features(self):
        self.setup_epic([("One", "Invented One", self.GAME, {"tags": [
            {"groupName": "genre", "name": "RPG"}, {"groupName": "feature", "name": "Competitive"}, {"groupName": "feature", "name": "Single Player"},
            {"groupName": "feature", "name": "Something new"}, {"groupName": "subscription", "name": "VR"}]})])
        game = store_epic.read()[0]
        self.assertEqual((game["genres"], game["features"], game["tags"]), (["RPG"], ["Single-player", "Multiplayer", "PvP"], []))

    def test_the_cover_epic_has_here(self):
        def item(md5):
            return {**self.GAME, "keyImages": [{"type": "DieselGameBoxTall", "url": "https://example.com/a", "md5": md5}]}
        self.setup_epic([("One", "One", item("ABC1"), {}), ("Two", "Two", item("abc2"), {}), ("Three", "Three", item(5), {}), ("Four", "Four", self.GAME, {})])
        self.assertEqual([g["_cover"] for g in store_epic.read()], [None] * 4)  # without the folder
        cover = self.write("Epic", "images", "abc1.jpg", text="x")
        self.write("Epic", "images", "abc25.jpg", text="x")
        found = {g["title"]: g["_cover"] for g in store_epic.read()}
        self.assertEqual((os.path.normcase(found.pop("One")), found), (os.path.normcase(cover), {"Two": None, "Three": None, "Four": None}))

    def test_a_cloud_save_folder_counts_as_a_feature(self):
        folder = {"CloudSaveFolder": {"type": "STRING", "value": "{AppData}/One"}}
        self.setup_epic([("One", "One", {**self.GAME, "customAttributes": folder}, {"tags": [{"groupName": "feature", "name": "VR"}]}),
                         ("Two", "Two", {**self.GAME, "customAttributes": {"CloudSaveFolder": {"value": ""}, "CloudSaveFolder_MAC": {"value": "x"}}}, {}),
                         ("Three", "Three", {**self.GAME, "customAttributes": None}, {})])
        self.assertEqual({g["title"]: g["features"] for g in store_epic.read()}, {"One": ["Cloud saves", "VR"], "Two": [], "Three": []})

    def test_last_played(self):
        self.setup_epic([("One", "One", self.GAME, {}), ("Two", "Two", self.GAME, {}), ("Three", "Three", self.GAME, {})])
        when = "2024-01-02T03:04:05.786819700+00:00"
        self.write("Epic", "last-played.json", text=json.dumps({"abc123": {"ns:item-One:One": when, "Three": when}, "other": {"ns:item-Two:Two": when}}))
        self.assertEqual({g["title"]: g["lastPlayed"] for g in store_epic.read()}, {"One": 1704164645, "Two": None, "Three": 1704164645})
        for strange in ("{", "[]", '{"abc123": 5}', '{"other": {}}', '{"abc123": {"ns:item-One:One": 5}}'):
            with self.subTest(strange):
                self.write("Epic", "last-played.json", text=strange)
                self.assertEqual([g["lastPlayed"] for g in store_epic.read()], [None] * 3)

    def test_installs_follow_the_newest_line_of_the_journal(self):
        there, line = self.write("One", "game.txt"), {"installationId": "i1", "artifactId": "One", "complete": True}
        folder = os.path.dirname(there)
        first, update = {**line, "dir": folder, "writtenAt": "2024-01-01T00:00:00Z"}, {**line, "dir": folder, "writtenAt": "2024-02-01T00:00:00Z"}
        two = {"installationId": "i2", "artifactId": "Two", "complete": False, "dir": folder}
        self.setup_epic([("One", "One", self.GAME, {}), ("Two", "Two", self.GAME, {})], [first, update, two])
        one, other = store_epic.read()
        self.assertEqual((one["installed"], one["installedAt"], one["updatedAt"]), (True, 1704067200, 1706745600))
        self.assertFalse(other["installed"])
        self.assertEqual((stores.install_state(one), stores.install_state(other)), ({"done": True}, {"path": folder}))

    def test_collections_keep_their_names_when_epic_deletes_the_list(self):
        self.setup_epic([("One", "One", self.GAME, {})], collections={"c1": ("Cozy", ["One"])})
        names = {}
        self.assertEqual(store_epic.collections(names), ({"Cozy": ["epic:One"]}, []))
        os.remove(os.path.join(self.folder, "Epic", "cache", "prod", "account", "abc123", "collections-cache.json"))
        self.assertEqual(store_epic.collections(names)[0], {"Cozy": ["epic:One"]})
        os.remove(os.path.join(self.folder, "Epic", "cache", "prod", "account", "abc123", "collection-items-c1.json"))
        found, notes = store_epic.collections(names)
        self.assertEqual(found, {})
        self.assertIn("Cozy", notes[0])

    def test_not_signed_in_yet(self):
        root = os.path.join(self.folder, "Empty")
        os.mkdir(root)
        self.replace(system, "epic_folder", lambda: root)
        with self.assertRaisesRegex(stores.StoreError, "sign in"):
            store_epic.read()


class Gog(Case):
    def setup_gog(self, *args, account=("77", "me"), **more):
        root = made_up.gog(self, *args, **more)
        self.replace(system, "gog_folder", lambda: root)
        self.replace(system, "gog_account", lambda: account)

    def test_games_without_add_ons_hidden_ones_and_other_stores(self):
        self.setup_gog([
            (1, {"title": {"title": "Invented Realm"}, "meta": {"genres": ["Role-playing (RPG)"], "developers": ["Nobody"], "releaseDate": 1000000000,
                                                                "criticsScore": 80.4}, "dlcs": {"dlcs": ["gog_2", "gog_9"]}}, {"minutes": 30}),
            (2, {"title": {"title": "Extra"}}, {"dlc": 1}), (3, {}, {"hidden": True}), ("steam_10", {}, {}), (4, {}, {})])
        games = {g["id"]: g for g in store_gog.read()}
        self.assertEqual(set(games), {"gog:1", "gog:4"})
        one = games["gog:1"]
        self.assertEqual((one["title"], one["genres"], one["developer"], one["year"], one["critics"], one["minutes"]),
                         ("Invented Realm", ["RPG"], "Nobody", 2001, 80, 30))
        self.assertEqual(one["dlc"], {"owned": [{"name": "Extra", "id": "gog_2"}], "total": 2, "missing": ["gog_9"]})
        self.assertEqual(games["gog:4"]["title"], "GOG game 4")

    def test_only_the_account_signed_in_now_counts(self):
        games = [(1, {}, {}), (2, {}, {"user": "88"})]
        self.setup_gog(games)
        self.assertEqual([g["id"] for g in store_gog.read()], ["gog:1"])
        self.replace(system, "gog_account", lambda: ("", ""))  # unknown: better too much than nothing
        self.assertEqual(len(store_gog.read()), 2)

    def test_installed_needs_the_folder_to_be_there(self):
        folder = os.path.dirname(self.write("Realm", "x"))
        self.setup_gog([(1, {}, {}), (2, {}, {})], installed=[(1, folder, "2024-01-01 00:00:00"), (2, os.path.join(self.folder, "gone"), None)])
        games = {g["id"]: g for g in store_gog.read()}
        self.assertEqual((games["gog:1"]["installed"], games["gog:1"]["installedAt"]), (True, 1704067200))
        self.assertEqual((games["gog:2"]["installed"], games["gog:2"]["path"]), (False, None))

    def test_tags(self):
        self.setup_gog([(1, {}, {})], tags=[(1, "Someday")])
        self.assertEqual(store_gog.collections({})[0], {"Someday": ["gog:1"]})

    def test_hidden_games_and_ratings(self):
        stars = {1: 5, 2: 3.5, 3: 1, 4: None, 5: 0, 6: "5", 7: 9, 8: True}
        self.setup_gog([(n, {"myRating": {"myRating": v}}, {}) for n, v in stars.items()] + [("epic_One", {"myRating": {"myRating": 4}}, {})], unseen=(2, 4))
        self.assertEqual(store_gog.own_notes(), {"hidden": ["gog:2", "gog:4"], "scores": {"gog:1": 10, "gog:2": 7, "gog:3": 2, "epic:One": 8}})

    def test_no_galaxy_has_no_notes(self):
        self.replace(system, "gog_folder", lambda: os.path.join(self.folder, "none"))
        self.assertEqual(store_gog.own_notes(), {"hidden": [], "scores": {}})

    def test_a_changed_database_is_reported(self):
        self.write("Galaxy", "storage", "galaxy-2.0.db", text=b"SQLite? no")
        self.replace(system, "gog_folder", lambda: os.path.join(self.folder, "Galaxy"))
        self.replace(system, "gog_account", lambda: ("", ""))
        with self.assertRaisesRegex(stores.StoreError, "couldn't be read"):
            store_gog.read()


class GogInstalling(Case):
    def reserve(self, *parts, size, written):
        """A file that has its full size already, but only this much in it."""
        path = self.write(*parts, text="")
        with open(path, "r+b") as f:
            f.seek(size)
            self.assertTrue(ctypes.windll.kernel32.SetEndOfFile(wintypes.HANDLE(msvcrt.get_osfhandle(f.fileno()))))
            f.seek(0)
            f.write(b"x" * written)
        self.assertEqual(os.path.getsize(path), size)
        return path

    def test_only_what_was_written_counts(self):
        self.assertEqual(system.bytes_written(self.reserve("a", size=5_000_000, written=200_000)), 200_000)
        self.assertEqual(system.bytes_written(self.reserve("b", size=5_000_000, written=0)), 0)
        self.assertEqual(system.bytes_written(self.reserve("c", size=90_000, written=90_000)), 90_000)
        self.assertEqual(system.bytes_written(os.path.join(self.folder, "gone")), 0)

    def test_files_that_galaxy_only_reserved_dont_count(self):
        folder = os.path.dirname(self.write("Game", "done.bin", text="x" * 100_000))
        self.reserve("Game", "deep", "half.bin.download", size=600_000, written=200_000)
        self.reserve("Game", "waiting.bin.download", size=300_000, written=0)
        self.replace(store_gog, "install_state", lambda game, number: {"path": folder})
        self.replace(store_gog, "install_size", lambda game, number: 1_000_000)
        app.arriving.clear()
        self.addCleanup(app.arriving.clear)
        self.assertEqual(app.installs([stores.make_game("gog", "7", "x")]), {"ids": [], "progress": {"gog:7": [300_000, 1_000_000]}})

    def test_other_stores_count_whole_files(self):
        folder = os.path.dirname(self.reserve("Game", "x.download", size=300_000, written=0))
        self.replace(store_epic, "install_state", lambda game, number: {"path": folder})
        self.replace(store_epic, "install_size", lambda game, number: 400_000)
        app.arriving.clear()
        self.addCleanup(app.arriving.clear)
        self.assertEqual(app.installs([stores.make_game("epic", "7", "x")])["progress"], {"epic:7": [300_000, 400_000]})


class Installing(Case):
    """Which games each store says it hasn't finished installing."""

    def test_steam(self):
        root = made_up.steam(self, {}, {}, installed=[(10, {"StateFlags": 1026}), (11, {}), (12, {"StateFlags": 1030})])  # 1030: an update
        self.replace(system, "steam_folder", lambda: root)
        self.assertEqual(store_steam.installing(), {"10"})

    def test_gog(self):
        made_up.gog(self, [(1, {}, {}), (2, {}, {})], installed=[(1, "x", "2024-01-01 00:00:00")])
        self.replace(system, "gog_folder", lambda: os.path.join(self.folder, "Galaxy"))
        with contextlib.closing(sqlite3.connect(os.path.join(self.folder, "Galaxy", "storage", "galaxy-2.0.db"))) as db, db:
            db.executemany("INSERT INTO BaseModificationTargets VALUES (?, 'x')", [(1,), (2,)])  # 1 is being updated
        self.assertEqual(store_gog.installing(), {"2"})

    def test_epic(self):
        line = {"dir": self.folder, "writtenAt": "2024-01-01T00:00:00Z"}
        root = made_up.epic(self, [("One", "One", {}, {})], [{**line, "installationId": "i1", "artifactId": "One", "complete": False}, {**line, "installationId": "i1", "artifactId": "One", "complete": True},
                                                            {**line, "installationId": "i2", "artifactId": "Two", "complete": False}, {"installationId": "i3", "artifactId": "Gone", "complete": False}])
        self.replace(system, "epic_folder", lambda: root)
        self.assertEqual(store_epic.installing(), {"Two"})

    def test_games_are_matched_with_what_their_store_calls_them(self):
        def broken():
            raise OSError
        for store, busy in ((store_steam, lambda: {"1"}), (store_gog, broken), (store_epic, lambda: {"1"}), (stores.store_battlenet, lambda: {"quest_beta"})):
            self.replace(store, "installing", busy)
        listed = [stores.make_game(*at, "x") for at in (("steam", "1"), ("steam", "2"), ("gog", "1"), ("epic", "2"))] + [stores.make_game("battlenet", "Quest", "x", _uids=["quest", "quest_beta"])]
        self.assertEqual(sorted(g["id"] for g in stores.installing(listed)), ["battlenet:Quest", "steam:1"])


class Launching(Case):
    def test_links(self):
        steam, epic, gog = (stores.make_game(s, "5", "x", _link=link) for s, link in (("steam", "5"), ("epic", "ns:item:App"), ("gog", "5")))
        self.assertEqual(store_steam.link(steam, "uninstall"), "steam://uninstall/5")
        self.assertEqual(store_epic.link(epic, "install"), "com.epicgames.launcher://apps/ns:item:App?action=install")
        self.assertEqual(store_gog.link(gog, "install"), "goggalaxy://installationScreen/5")
        for action in ("view", "uninstall"):
            self.assertEqual(store_gog.link(gog, action), "goggalaxy://openGameView/gog_5")

    def test_an_unplugged_drive_does_not_look_like_an_uninstall(self):
        self.replace(system, "drive_ready", lambda path: False)
        self.assertFalse(stores.uninstalled(stores.make_game("gog", "5", "x", path=os.path.join(self.folder, "gone"))))

    def test_steam_uninstall_is_noticed(self):
        root = made_up.steam(self, {}, {}, installed=[(5, {})])
        self.replace(system, "steam_folder", lambda: root)
        game = stores.make_game("steam", "5", "x", path=os.path.join(root, "steamapps", "common", "app5"))
        self.assertFalse(stores.uninstalled(game))
        os.remove(os.path.join(root, "steamapps", "appmanifest_5.acf"))
        self.assertTrue(stores.uninstalled(game))
