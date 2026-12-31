"""What the launchers, or anything else, may have left in the registry. It's made up here, so this PC's own is neither read nor changed."""
import json
import os
import random
import winreg

import app
import online
import store_gog
import stores
import system
import windows

from .test_app import AppCase

STEAM = (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath")
EPIC = (winreg.HKEY_CURRENT_USER, r"Software\Epic Games\EpicGamesLauncher", "AppDataPath")
BATTLENET = (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Battle.net", "InstallLocation")
UBISOFT = (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Ubisoft\Launcher", "InstallDir")
GALAXY = (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\GOG.com\GalaxyClient\paths", "client")
USER, USERNAME = ((winreg.HKEY_CURRENT_USER, r"Software\GOG.com\Galaxy\settings", name) for name in ("userId", "username"))
LISTED = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
FOLDERS = {"steam": STEAM, "epic": EPIC, "battlenet": BATTLENET}

# Every kind of value the registry can hold, and texts that aren't a folder.
WRONG = [None, 0, 5, 2 ** 64 - 1, b"", b"C:\\Steam", b"\xff\xfe\x00", [], ["C:\\Steam"], ["", ""], "", " ", "\0", "\0C:\\Steam", '"', '""', "Steam", ".", "..", "\\", "/", "C:", "C:Steam", "\\Steam", "C:\\",
         "%", "%PATH%", "%NOTHING_LIKE_THIS%\\Steam", "Z:\\Not\\There", "\\\\.\\NUL", "\\\\?\\", "NUL", "C:\\NUL", "C:\\a|b<c>?*", "C:\\\ud800", "\udfff", "C:\\" + "x" * 40_000, "C:\\" + "a\\" * 9000,
         "https://example.com/", "file:///C:/Steam", "C:\\Steam\nD:\\Steam", "C:\\\u202e\u200b", "\ufeffC:\\Steam", "{}", "../../..", OSError("damaged"), PermissionError("not allowed")]


class Registry(AppCase):
    def setUp(self):
        super().setUp()
        self.values = {}
        for name in ("steam_folder", "epic_folder", "battlenet_folder", "gog_account", "uninstall_commands", "can_open", "start_gog", "save_places"):
            self.replace(system, name, getattr(windows, name))
        self.replace(windows, "winreg", self)  # this stands in for the registry
        self.replace(app, "start_sizing", lambda: None)

    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, HKEY_CLASSES_ROOT = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CLASSES_ROOT

    def OpenKey(self, root, key):
        if "\0" in key:
            raise ValueError("embedded null character")
        if not any((r, k[:len(key)]) == (root, key) for r, k, _ in self.values):
            raise FileNotFoundError(2, "There's no such key")
        case = self

        class Key:
            place = root, key

            def __enter__(self):
                return self

            def __exit__(self, *error):
                case.closed = True
        return Key()

    def QueryValueEx(self, key, name):
        if (*key.place, name) not in self.values:
            raise FileNotFoundError(2, "There's no such value")
        value = self.values[(*key.place, name)]
        if isinstance(value, Exception):
            raise value
        return value, 1

    def names(self, key):
        start = key.place[1] + "\\"
        return list(dict.fromkeys(k[len(start):].partition("\\")[0] for r, k, _ in self.values if r == key.place[0] and k.startswith(start)))

    def QueryInfoKey(self, key):
        return len(self.names(key)) + getattr(self, "removed", 0), 0, 0

    def EnumKey(self, key, n):
        if n >= len(self.names(key)):
            raise OSError(259, "No more data")
        return self.names(key)[n]

    def launcher(self, store):
        """A folder with what the store is recognized by."""
        self.write(store, stores.MARKS[store])
        return os.path.join(self.folder, store)

    def refreshed(self):
        """Read the stores, and return what the page is sent. It has to be something that can be sent and saved."""
        app.read_stores()
        app.note_accounts()
        sent = json.dumps(app.snapshot(), ensure_ascii=False).encode("utf-8")
        for store in stores.ALL:
            stores.find_root(store), stores.account(store)
        return json.loads(sent)

    def test_a_wrong_folder_means_the_launcher_is_not_found(self):
        for store, where in FOLDERS.items():
            for wrong in WRONG:
                with self.subTest(store=store, wrong=repr(wrong)[:60]):
                    self.values = {where: wrong}
                    self.assertIsNone(stores.find_root(store))
                    sent = self.refreshed()
                    self.assertIn(store, sent["missing"])
                    if not (store == "epic" and wrong == "C:\\"):  # that's a folder, so there it asks to sign in to Epic first
                        self.assertNotIn(store, sent["errors"])
                    self.assertEqual({g["title"] for g in sent["games"]}, {"Apple", "Banana", "Cherry"})  # those known before stay

    def test_one_wrong_folder_does_not_keep_the_others_from_being_read(self):
        self.replace(stores, "READERS", {"steam": stores.READERS["steam"], "epic": lambda known: [stores.make_game("epic", "77", "Found")]})
        for wrong in WRONG:
            with self.subTest(wrong=repr(wrong)[:60]):
                app.games.pop("epic:77", None)
                self.values = {STEAM: wrong}
                self.assertIn("Found", [g["title"] for g in self.refreshed()["games"]])

    def test_a_good_folder_is_found_however_it_is_written(self):
        for store, where in FOLDERS.items():
            place = self.launcher(store)
            os.environ["GAME_SHELF_TEST_PLACE"] = self.folder
            self.addCleanup(os.environ.pop, "GAME_SHELF_TEST_PLACE", None)
            for written in (place, place + "\\", place.replace("\\", "/"), place.upper(), f'"{place}"', f"  {place} ", place + "\0", place + "\0rest", f"%GAME_SHELF_TEST_PLACE%\\{store}", "\\\\?\\" + place):
                with self.subTest(store=store, written=written):
                    self.values = {where: written}
                    self.assertTrue(stores.find_root(store))
                    self.assertNotIn(store, app.snapshot()["missing"])

    def test_a_file_in_place_of_the_folder(self):
        for store, where in FOLDERS.items():
            self.values = {where: self.write(store + ".txt", text="x")}
            self.assertIsNone(stores.find_root(store))

    def test_the_account_of_gog(self):
        for value, number in ((5, "5"), ("5", "5"), (" 5\0", "5"), (0, ""), (None, ""), (b"5", ""), (["5"], ""), ("\ud800", ""), (OSError("x"), "")):
            with self.subTest(value=value):
                self.values = {USER: value, USERNAME: value if not isinstance(value, int) else "Me"}
                self.assertEqual(system.gog_account()[0], number)
                self.assertIsInstance(system.gog_account()[1], str)
                json.dumps(system.gog_account(), ensure_ascii=False).encode("utf-8")

    def test_starting_a_game_with_a_wrong_folder_for_galaxy(self):
        begun = []
        self.replace(windows.subprocess, "Popen", lambda *args, **more: begun.append(more["cwd"]))
        for wrong in WRONG:
            with self.subTest(wrong=repr(wrong)[:60]):
                self.values = {GALAXY: wrong}
                with self.assertRaisesRegex(stores.StoreError, "couldn't be found"):
                    store_gog.play({"_link": "5", "path": "C:\\Game"})
        self.assertEqual(begun, [])
        self.write("galaxy", "GalaxyClient.exe")
        self.values = {GALAXY: os.path.join(self.folder, "galaxy")}
        store_gog.play({"_link": "5", "path": "C:\\Game"})
        self.assertEqual(begun, [os.path.join(self.folder, "galaxy")])

    def test_links_with_a_wrong_command(self):
        for wrong in WRONG:
            with self.subTest(wrong=repr(wrong)[:60]):
                self.values = {(winreg.HKEY_CLASSES_ROOT, "steam", "URL Protocol"): wrong, (winreg.HKEY_CLASSES_ROOT, r"steam\shell\open\command", ""): wrong}
                self.assertIsInstance(system.can_open("steam://open/main"), bool)
        self.values = {(winreg.HKEY_CLASSES_ROOT, "steam", "URL Protocol"): "", (winreg.HKEY_CLASSES_ROOT, r"steam\shell\open\command", ""): '"Z:\\Gone\\steam.exe" "%1"'}
        self.assertFalse(system.can_open("steam://open/main"))

    def test_a_link_that_windows_cannot_open_is_explained(self):
        def broken(address):
            raise OSError(1155, "No application is associated")
        self.values = {(winreg.HKEY_CLASSES_ROOT, "steam", "URL Protocol"): ""}
        self.replace(system, "open_address", broken)
        with self.assertRaisesRegex(stores.StoreError, "couldn't open Steam"):
            stores.open_launcher("steam")

    def test_the_list_of_installed_programs(self):
        good = '"C:\\Blizzard Uninstaller.exe" --uid=x'
        self.values = {(winreg.HKEY_LOCAL_MACHINE, f"{LISTED}\\Wrong {n}", "UninstallString"): wrong for n, wrong in enumerate(WRONG)}
        self.values[(winreg.HKEY_LOCAL_MACHINE, LISTED + "\\a\0b", "UninstallString")] = "hidden"
        self.values[(winreg.HKEY_LOCAL_MACHINE, LISTED + "\\Empty", "Other")] = 5
        self.values[(winreg.HKEY_LOCAL_MACHINE, LISTED + "\\Good", "UninstallString")] = good
        self.removed = 3  # programs that were removed after they were counted
        found = system.uninstall_commands()
        self.assertIn(good, found)
        self.assertTrue(all(isinstance(command, str) and command for command in found))

    def test_a_wrong_folder_for_ubisoft_gives_the_usual_one(self):
        self.values = {}
        usual = system.save_places()["<ubisoft>"]
        for wrong in WRONG:
            with self.subTest(wrong=repr(wrong)[:60]):
                self.values = {UBISOFT: wrong}
                self.assertTrue((place := system.save_places()["<ubisoft>"]) == usual or windows.is_full_path(place))

    def test_random_values(self):
        """Any kind of value in all of these places at once. The numbers are the same each time."""
        rng, places = random.Random("registry"), [STEAM, EPIC, BATTLENET, UBISOFT, GALAXY, USER, USERNAME]
        self.launcher("steam")
        good = os.path.join(self.folder, "steam")

        def value():
            kind = rng.randrange(6)
            if kind == 0:
                return rng.choice(WRONG)
            if kind == 1:
                return rng.getrandbits(64)
            if kind == 2:
                return rng.randbytes(rng.randrange(40))
            if kind == 3:
                return ["".join(chr(rng.randrange(1, 0x10000)) for _ in range(5)) for _ in range(rng.randrange(4))]
            text = list(good if kind == 4 else "".join(chr(rng.randrange(0x10000)) for _ in range(rng.randrange(60))))
            for _ in range(rng.randrange(4)):
                text.insert(rng.randrange(len(text) + 1), chr(rng.choice((0, 10, 34, 37, 47, 58, 92, 0xd800, 0x202e, rng.randrange(0x10000)))))
            return "".join(text)
        for n in range(300):
            self.values = {place: value() for place in places}
            with self.subTest(n=n, values=repr(self.values)[:300]):
                self.refreshed()
                system.save_places(), system.uninstall_commands(), system.can_open("steam://x")
                online.about(app.listed_games())
