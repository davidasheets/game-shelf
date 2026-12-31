"""Paths the user enters, what is found in game folders, and what the release build packs."""
import ast
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

import app
import custom
import loaders

from . import HOME, Case

sys.path.insert(0, os.path.join(HOME, "standalone"))  # build.py uses what's beside it


class Paths(Case):
    def test_loaders_need_a_full_path_to_a_program(self):
        good = self.write("loader.exe")
        self.assertEqual(loaders.check(f' "{good}" ', " -x "), {"path": good, "args": "-x"})
        for path in ("", "loader.exe", self.write("notes.txt"), os.path.join(self.folder, "missing.exe"), good + "\nx", os.path.join(self.folder, "a" * 1001 + ".exe")):
            with self.assertRaises(loaders.LoaderError):
                loaders.check(path, "")
        with self.assertRaises(loaders.LoaderError):
            loaders.check(good, "-x\n-y")

    def test_likely_loaders_come_first_and_installers_are_left_out(self):
        for name in ("game.exe", "skse64_loader.exe", "unins000.exe", "readme.txt", os.path.join("a", "b", "c", "d", "deep.exe")):
            self.write("Game", *name.split(os.sep))
        self.assertEqual([c["name"] for c in loaders.choices(os.path.join(self.folder, "Game"))], ["skse64_loader.exe", "game.exe"])

    def test_the_game_is_picked_from_its_folder(self):
        for name in ("setup.exe", "helper.exe", "Invented Quest.exe"):
            self.write("Invented-Quest", name, text="x" * 10)
        found = custom.inspect(os.path.join(self.folder, "Invented-Quest"))
        self.assertEqual((os.path.basename(found["program"]), found["title"]), ("Invented Quest.exe", "Invented Quest"))


def build_script():
    spec = importlib.util.spec_from_file_location("build_script", os.path.join(HOME, "standalone", "build.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Build(unittest.TestCase):
    def test_the_exe_gets_the_version_that_about_shows(self):
        self.assertEqual(build_script().app_version(), app.VERSION)

    def test_a_test_build_says_so_and_a_release_does_not(self):
        script, said = build_script(), {"rev-parse": "abc1234", "status": " M app.py"}
        with mock.patch.object(script.subprocess, "run", lambda command, **_: mock.Mock(returncode=0, stdout=said[command[3]] + "\n")):
            self.assertEqual(script.about_build(True), {})
            built = script.about_build(False)
            self.assertEqual((built["commit"], built["changed"], built["built"] > 1.7e9), ("abc1234", True, True))
            said["status"] = ""
            self.assertFalse(script.about_build(False)["changed"])
        with mock.patch.object(script.subprocess, "run", side_effect=FileNotFoundError):  # no Git
            built = script.about_build(False)
        self.assertEqual((built["commit"], built["changed"]), ("", False))

    def test_about_reads_what_the_build_said(self):
        unknown = {"commit": "", "changed": False, "built": 0}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(app, "HERE", folder):
            self.assertEqual(app.build_info(), {"code": True})
            for text, wanted in (("{}", None), ('{"commit": "abc1234", "changed": true, "built": 5}', {"commit": "abc1234", "changed": True, "built": 5}),
                                 ("", unknown), ("[]", unknown), ("{", unknown), ('{"commit": 5, "changed": "x", "built": null}', unknown)):
                with self.subTest(text), open(os.path.join(folder, "build.txt"), "w", encoding="utf-8") as f:
                    f.write(text)
                    f.flush()
                    self.assertEqual(app.build_info(), wanted)

    def test_every_module_the_program_uses_is_packed(self):
        packed, todo, needed = set(build_script().FILES), ["app.py"], set()
        while todo:
            name = todo.pop()
            needed.add(name)
            with open(os.path.join(HOME, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            used = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
            todo += [m + ".py" for m in used if m + ".py" not in needed and os.path.exists(os.path.join(HOME, m + ".py"))]
        self.assertEqual(needed - packed, set())
        self.assertFalse([name for name in packed if not os.path.exists(os.path.join(HOME, name))])


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class Windows(Case):
    def test_paths(self):
        import windows
        self.assertTrue(windows.is_full_path(r"\\server\share\a.exe") and windows.is_full_path(r"D:\a.exe"))
        self.assertFalse(windows.is_full_path(r"\a.exe") or windows.is_full_path("D:a.exe"))
        self.assertTrue(windows.is_on_drive("d:/a"))
        self.assertFalse(windows.is_on_drive(r"\\server\share"))
        self.assertTrue(windows.drive_ready(self.folder))

    def test_what_a_program_says_about_itself(self):
        import windows
        self.assertIn("Microsoft", windows.about_program(os.path.expandvars(r"%WINDIR%\System32\cmd.exe"))[1])
        self.assertEqual(windows.about_program(self.write("empty.exe")), ("", ""))

    def test_links_need_a_program_that_is_still_there(self):
        import windows
        here, commands = self.write("launcher.exe"), {}
        self.replace(windows, "reg_value", lambda root, key, name: commands.get(key) if name == "" else "" if key in ("steam", "odd") else None)
        for command, usable in ((f'"{here}" -- "%1"', True), (f'"{here}x" -- "%1"', False)):
            commands["steam\\shell\\open\\command"] = command
            self.assertEqual(windows.can_open("steam://open/main"), usable)
        self.assertFalse(windows.can_open("unknown://x"))
        self.assertTrue(windows.can_open("odd://x"))  # nothing to go by, so let Windows try

    def test_a_declined_permission_is_told_apart(self):
        import windows
        for code, kind in ((1223, windows.Declined), (5, PermissionError)):
            def fail(*args):
                raise OSError(None, "no", None, code)
            self.replace(os, "startfile", fail)
            with self.assertRaises(kind):
                windows.start_program("x.exe", "")
