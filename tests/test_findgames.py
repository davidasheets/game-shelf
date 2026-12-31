"""Looking in a folder for games to add as custom games."""
import os
import subprocess
from unittest import mock

import custom
import findgames
import stores
import system

from . import Case


class Finding(Case):
    def setUp(self):
        super().setUp()
        self.replace(system, "about_program", lambda path: ("", ""))
        self.games = []

    def program(self, *path):
        return self.write(*path, text=b"MZ")

    def known(self, *path, title="Known", store="gog"):
        game = stores.make_game(store, str(len(self.games)), title, installed=True, path=os.path.join(self.folder, *path))
        self.games.append(game)
        return game

    def mine(self, program, folder):
        self.known(folder, store="custom")["custom"] = {"program": program, "folder": os.path.join(self.folder, folder)}

    def scan(self, *path):
        return findgames.scan(os.path.join(self.folder, *path), self.games)

    def found(self, *path):
        return {os.path.relpath(g["folder"], self.folder): [os.path.relpath(p, self.folder) for p in g["programs"]] for g in self.scan(*path)["games"]}

    def test_store_games_and_launchers_are_left_out(self):
        self.program("Moon", "moon.exe")
        self.program("GOG", "Sun", "sun.exe")
        self.program("GOG", "Star", "star.exe")  # beside a game from GOG, but not one itself
        self.program("Comet", "comet.exe")
        self.known("GOG", "Sun")
        self.known("Comet", store="battlenet")
        self.program("Steam", "steam.exe")
        self.program("Steam", "steamapps", "common", "Pear", "pear.exe")
        self.program("Library", "steamapps", "common", "Fig", "fig.exe")
        self.program("GOG Galaxy", "GalaxyClient.exe")
        self.program("Epic", "Launcher", "Portal", "Binaries", "Win64", "EpicGamesLauncher.exe")
        self.program("Epic", "Launcher", "Engine", "Binaries", "Win64", "other.exe")
        self.assertEqual(self.found(), {"Moon": [r"Moon\moon.exe"], r"GOG\Star": [r"GOG\Star\star.exe"]})
        self.assertEqual((self.scan()["known"], self.scan()["all"]), (2, True))

    def test_the_letters_of_a_known_folder_may_be_other_ones(self):
        self.program("Moon", "moon.exe")
        self.known("MOON", "")
        self.assertEqual(self.found(), {})

    def test_a_store_game_that_is_not_installed_does_not_hide_anything(self):
        self.program("Moon", "moon.exe")
        self.known("Moon")["installed"] = False
        self.assertEqual(list(self.found()), ["Moon"])

    def test_programs_that_sit_deeper(self):
        self.program("Sun", "Binaries", "Win64", "sun.exe")
        self.program("Maker", "Star", "star.exe")
        self.program("a", "b", "c", "d", "e", "f", "far.exe")
        self.assertEqual(self.found(), {"Sun": [r"Sun\Binaries\Win64\sun.exe"], r"Maker\Star": [r"Maker\Star\star.exe"]})

    def test_the_likeliest_program_comes_first_and_helpers_are_no_game(self):
        for name in ("aaa.exe", "moon.exe", "moon-setup.exe", "unins000.exe"):
            self.program("Moon", name)
        self.program("Tools", "setup.exe")
        self.program("Moon", "_CommonRedist", "vcredist.exe")
        found = self.found()
        self.assertEqual((list(found), found["Moon"][0]), (["Moon"], r"Moon\moon.exe"))
        self.assertNotIn(r"Moon\unins000.exe", found["Moon"])

    def test_a_very_short_name_is_no_sign_of_the_game(self):
        self.program("Harbor Tale", "play.exe")
        self.program("Harbor Tale", "tests", "a.exe")  # "a" is in the folder's name too
        self.assertEqual(self.found()["Harbor Tale"][0], r"Harbor Tale\play.exe")

    def test_programs_by_themselves(self):
        first, _ = self.program("Small", "first.exe"), self.program("Small", "second.exe")
        found = self.scan("Small")["games"]
        self.assertEqual([(g["title"], os.path.basename(g["programs"][0]), g["loose"]) for g in found], [("Small", "first.exe", True), ("Small", "second.exe", True)])
        self.mine(first, "Small")  # adding one doesn't hide the other
        self.assertEqual([os.path.basename(g["programs"][0]) for g in self.scan("Small")["games"]], ["second.exe"])

    def test_custom_games_are_left_out(self):
        self.mine(self.program("Moon", "bin", "moon.exe"), "Moon")
        self.mine(self.program("Sun", "game", "sun.exe"), os.path.join("Sun", "game"))
        self.program("Star", "star.exe")
        self.assertEqual(list(self.found()), ["Star"])

    def test_links_to_folders(self):
        self.program("Moon", "moon.exe")
        self.program("Other", "Sun", "sun.exe")
        self.known("Other", "Sun")
        for link, to in (("Games/Again", ""), ("Games/Moon", "Moon"), ("Games/Moon 2", "Moon"), ("Games/Sun", "Other/Sun")):
            path = os.path.join(self.folder, *link.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            subprocess.run(["cmd", "/c", "mklink", "/J", path, os.path.normpath(os.path.join(self.folder, to))], check=True, capture_output=True)
        self.assertEqual(list(self.found("Games")), [r"Games\Moon"])

    def test_it_stops_when_there_is_too_much(self):
        for n in range(4):
            self.program(f"Game {n}", "play.exe")
        with mock.patch.object(findgames, "MOST", 2):
            found = self.scan()
        self.assertEqual((len(found["games"]), found["all"]), (2, False))
        with mock.patch.object(findgames, "LONGEST", -1):
            self.assertEqual((self.scan()["games"], self.scan()["all"]), ([], False))

    def test_folders_that_cannot_be_looked_through(self):
        self.program("Moon", "Data", "moon.exe")
        self.known("Moon", title="Moon")
        for path, why in (("", "Choose the folder"), ("Games", "Use the full path"), (os.path.join(self.folder, "Gone"), "no folder at that path"),
                          (os.path.join(self.folder, "Moon"), "the folder of Moon"), (os.path.join(self.folder, "Moon", "Data"), "the folder of Moon")):
            with self.subTest(path), self.assertRaisesRegex(custom.CustomError, why):
                findgames.scan(path, self.games)

    def test_a_folder_that_windows_does_not_open(self):
        self.program("Moon", "moon.exe")
        self.program("Sun", "sun.exe")
        real = os.scandir
        with mock.patch.object(os, "scandir", lambda path: real(path) if not str(path).endswith("Sun") else self.fail_to_open()):
            self.assertEqual(list(self.found()), ["Moon"])

    def fail_to_open(self):
        raise PermissionError("no")
