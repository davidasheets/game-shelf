"""Battle.net: which games are on the account and on this PC, and giving it commands."""
import json
import os
import threading
import time

import app
import store_battlenet as battlenet
import stores
import system

from . import Case, made_up
from .test_app import AppCase

PAID, FREE = {"title": "Invented Quest", "license": [40, 41]}, {"title": "Free Arena", "free": True}


def titles(games):
    return sorted(g["title"] for g in games)


class Library(Case):
    def read(self, games, known=(), **more):
        made_up.battlenet(self, games, **more)
        return battlenet.read(frozenset(known))

    def test_a_license_gives_its_game(self):
        game, = self.read({"Quest": PAID, "Other": {"title": "Other", "license": 50}}, licenses=[7, 41], played={"quest": 1700000000})
        self.assertEqual((game["id"], game["title"], game["genres"], game["installed"]), ("battlenet:Quest", "Invented Quest", ["Action", "RPG"], False))
        self.assertEqual((game["lastPlayed"], game["minutes"], game["_keep"], game["_uids"]), (1700000000, 0, True, ["quest"]))
        self.assertTrue(game["_cover"].endswith("artQuest"))

    def test_an_installed_game(self):
        game, = self.read({"Quest": PAID}, licenses=[40], installed={"quest": {"size": 5747611241}})
        self.assertEqual((game["installed"], game["size"], game["path"]), (True, 5747611241, os.path.join(self.folder, "Games", "quest")))
        self.assertFalse(stores.uninstalled(game))
        self.assertEqual(stores.install_state(game), {"done": True})

    def test_when_it_was_updated(self):
        made_up.battlenet(self, {"Quest": PAID, "Other": {"title": "Other", "license": 50}}, licenses=[40, 50], installed={"quest": {}, "strange": {}})
        self.assertEqual({g["title"]: g["updatedAt"] for g in battlenet.read()}, {"Invented Quest": None, "Other": None, "strange": None})
        for uid, when in (("quest", 1700000000), ("strange", 1600000000)):
            os.utime(self.write("Games", uid, ".build.info"), (when, when))
        self.assertEqual({g["title"]: g["updatedAt"] for g in battlenet.read()}, {"Invented Quest": 1700000000, "Other": None, "strange": 1600000000})

    def test_a_game_that_is_still_arriving_is_not_installed(self):
        game, = self.read({"Quest": PAID}, licenses=[40], installed={"quest": {"done": False}})
        self.assertEqual((game["installed"], game["path"]), (False, None))

    def test_an_install_without_its_folder_does_not_count(self):
        made_up.battlenet(self, {"Quest": PAID}, licenses=[40], installed={"quest": {}})
        os.rmdir(os.path.join(self.folder, "Games", "quest"))
        self.assertFalse(battlenet.read()[0]["installed"])

    def test_a_free_game_is_listed_only_while_installed(self):
        self.assertEqual(self.read({"Arena": FREE, "Quest": PAID}, licenses=[40], programs=["Arena"])[0]["title"], "Invented Quest")
        both = {g["title"]: g["_keep"] for g in self.read({"Arena": FREE, "Quest": PAID}, licenses=[40], programs=["Arena"], installed={"arena": {}})}
        self.assertEqual(both, {"Invented Quest": True, "Free Arena": False})

    def test_a_game_account_counts_for_a_game_that_is_not_free(self):
        old = {"title": "Older Game"}
        self.assertEqual(titles(self.read({"Old": old}, programs=["Old"])), ["Older Game"])
        for programs in ([], ["Old unbound"], ["Old hidden"], ["Else"]):
            self.assertEqual(self.read({"Old": old}, known=["x"], programs=programs), [], programs)
        self.assertEqual(self.read({"Hub": {**old, "program": "Shared"}}, known=["x"], programs=["Shared", "Hub"]), [])  # an account several games use

    def test_the_first_starcraft_counts_though_it_is_free_now(self):
        self.assertEqual(titles(self.read({"S1": {"title": "Star", "free": True}}, programs=["S1"])), ["Star"])

    def test_an_expansion_means_the_game_is_there(self):
        rules = [{"actions": [{"add_product": {"product_id": {"id": "QuestX1", "type": "retail"}}}], "match": {"license_id": 60}}]
        self.assertEqual(titles(self.read({"Quest": {"title": "Quest", "rules": rules, "variants": {"QuestX1": {}}}}, licenses=[60])), ["Quest"])

    def test_what_everyone_gets_is_not_owned(self):
        def gives(kind="retail", tag=None, **match):
            return {"title": "x", "rules": [{"actions": [{"add_product": {"product_id": {"id": "Quest", "type": kind}}}, *([{"add_tag": {"name": tag}}] if tag else [])], **match}]}
        for name, details in {"no condition": gives(), "always": gives(match=True), "test version": gives("ptr", match={"license_id": 1}),
                              "trial": gives(tag="trial", match={"license_id": 1}), "only a region": gives(match={"account_region": "US"}),
                              "only without a license": gives(match={"not": {"license_id": 9}})}.items():
            with self.subTest(name):
                self.assertEqual(self.read({"Quest": details}, known=["x"], licenses=[1]), [])
        nested = {"title": "x", "rules": [{"match": {"license_id": 1}, "actions": [{"run_first_rule": gives()["rules"]}]}]}
        self.assertEqual(len(self.read({"Quest": nested}, licenses=[1])), 1)
        self.assertEqual(len(self.read({"Quest": gives(match={"all_of": [{"license_id": 1}, {"account_region": "US"}]})}, licenses=[1])), 1)

    def test_conditions(self):
        yes, no, unknown = {"license_id": 1}, {"license_id": [2, 3]}, {"flag": "x"}
        for match, want in (({"any_of": [no, yes]}, True), ({"any_of": [no, unknown]}, None), ({"any_of": [no]}, False), ({"all_of": [yes, no, unknown]}, False),
                            ({"all_of": [yes, unknown]}, None), ({"all_of": [yes]}, True), ({"none_of": [no]}, True), ({"none_of": [yes, unknown]}, False),
                            ({"not": yes}, False), ({"not": unknown}, None), ({"igr": True}, False), ({"game_account": {"program_id": "P"}}, True), ({**yes, **no}, False)):
            self.assertIs(battlenet.fits(match, {1}, {"P"}), want, match)

    def test_code_names_and_test_versions_are_left_out(self):
        self.assertEqual(self.read({"Secret": {"title": "Secret", "license": 1, "picture": False}}, known=["x"], licenses=[1]), [])
        part = made_up.battlenet_part("Quest", "Quest", uids=["quest"])
        part["products"].insert(0, {"id": "Secret", "base": {**part["products"][0]["base"], "key_art": "x#NONE"}})
        self.assertEqual(list(battlenet.products_in(part, {})), ["Quest"])
        game, = self.read({"Quest": PAID}, licenses=[40], installed={"quest_ptr": {}})
        self.assertFalse(game["installed"])

    def test_games_that_share_a_part_get_their_own_installs(self):
        part = made_up.battlenet_part("World", "World", uids=["world", "world_classic", "world_classic_era"])
        part["products"].append({"id": "WorldC", "base": {**part["products"][0]["base"], "default_product_type": "world_classic"}})
        found = battlenet.products_in(part, {})
        self.assertEqual({n: p["uids"] for n, p in found.items()}, {"World": ["world"], "WorldC": ["world_classic", "world_classic_era"]})

    def test_the_newest_copy_of_a_part_counts(self):
        made_up.battlenet(self, {"Quest": PAID}, licenses=[40])
        old = self.write("bn", "Cache", "zz", "older", text=json.dumps(made_up.battlenet_part("Quest", "Old name", 40)))
        os.utime(old, (1000, 1000))
        self.write("bn", "Cache", "zz", "broken", text="{")
        self.assertEqual(titles(battlenet.read()), ["Invented Quest"])

    def test_a_second_listing_without_a_program_does_not_replace_the_game(self):
        made_up.battlenet(self, {"Quest": PAID}, licenses=[40])
        for name, when in (("aaa", 1000), ("zzz", time.time() + 100)):
            extra = made_up.battlenet_part("Quest", "For China", part=name)
            extra["products"][0]["base"]["program_id"] = None
            path = self.write("bn", "Cache", name, name, text=json.dumps(extra))
            os.utime(path, (when, when))
        self.assertEqual(titles(battlenet.read()), ["Invented Quest"])

    def test_an_installed_game_missing_from_the_catalog_is_listed_by_its_folder(self):
        game, = self.read({}, installed={"mystery": {}})
        self.assertEqual((game["id"], game["title"], game["installed"], game["_keep"]), ("battlenet:mystery", "mystery", True, False))

    def test_only_the_last_sign_in_counts(self):
        made_up.battlenet(self, {"Quest": PAID, "Other": {"title": "Other", "license": 50}})
        self.write("bn", "Logs", "battle.net-3.log", text=made_up.battlenet_log([40]) + made_up.battlenet_log([50]))
        self.assertEqual(titles(battlenet.read()), ["Other"])

    def test_not_signed_in_yet(self):
        with self.assertRaisesRegex(stores.StoreError, "sign in"):
            self.read({"Quest": PAID}, signed_in=False)

    def test_a_changed_list_of_installs_is_reported(self):
        made_up.battlenet(self, {"Quest": PAID}, licenses=[40])
        self.write("bn", "Agent", "product.db", text=b"\xff\xff\xff")
        with self.assertRaisesRegex(stores.StoreError, "needs an update"):
            battlenet.read()

    def test_nothing_about_the_account_is_kept(self):
        made_up.battlenet(self, {"Quest": PAID}, licenses=[40])
        self.write("bn", "Logs", "battle.net-3.log", text="battleTag=Somebody#1234 mail=me@example.com\n" + made_up.battlenet_log([40]))
        kept = json.dumps([battlenet.read(), stores.account("battlenet")])
        self.assertNotRegex(kept, "Somebody|example.com")
        self.assertEqual(stores.account("battlenet"), ("", "Account found"))


class Remembered(AppCase):
    """Battle.net may delete its logs and catalog, and then it isn't known what's on the account."""

    def setUp(self):
        super().setUp()
        app.games.clear()
        made_up.battlenet(self, {"Quest": PAID, "Arena": FREE}, licenses=[40], installed={"arena": {}, "quest": {}})
        app.read_stores()

    def listed(self):
        app.read_stores()
        return {g["title"]: (g["gone"], g["installed"]) for g in app.games.values()}

    def test_games_stay_when_the_log_or_catalog_is_gone(self):
        os.remove(os.path.join(self.folder, "bn", "Logs", "battle.net-1.log"))
        self.assertEqual(self.listed()["Invented Quest"], (False, True))
        made_up.battlenet(self, {}, licenses=[40])
        os.remove(os.path.join(self.folder, "bn", "Cache", "aa", "bb", "partQuest"))
        self.assertEqual(self.listed()["Invented Quest"], (False, False))

    def test_a_game_no_longer_on_the_account_is_marked(self):
        made_up.battlenet(self, {"Quest": PAID}, licenses=[1])
        self.assertEqual(self.listed(), {"Invented Quest": (True, False)})
        os.remove(os.path.join(self.folder, "bn", "Logs", "battle.net-1.log"))
        self.assertEqual(self.listed(), {"Invented Quest": (True, False)})  # not knowing doesn't bring it back

    def test_uninstalling_keeps_a_bought_game_and_drops_a_free_one(self):
        made_up.battlenet(self, {"Quest": PAID, "Arena": FREE}, licenses=[40])
        self.assertEqual(self.listed(), {"Invented Quest": (False, False)})


class Commands(Case):
    def setUp(self):
        super().setUp()
        self.root = made_up.battlenet(self, {"Quest": PAID}, licenses=[40], installed={"quest": {}})
        self.game, = battlenet.read()
        self.started, self.replies = [], {}
        self.open = True
        self.replace(system, "is_running", lambda name: self.open)
        self.replace(system, "start_program", self.start)
        self.shown, self.window = 0, True
        self.replace(system, "bring_forward_program", self.bring_forward)
        for name, value in (("SIGN_IN_WAIT", .3), ("ANSWER_WAIT", .02)):
            self.replace(battlenet, name, value)
        self.replace(battlenet.time, "sleep", lambda seconds: None)

    def start(self, path, args):
        self.started.append((os.path.basename(path), args))
        line = self.replies.get(len(self.started))
        if line:
            with open(os.path.join(self.folder, "bn", "Logs", "battle.net-1.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def bring_forward(self, name):
        self.shown += self.window
        return self.window

    PLAY = ("Battle.net.exe", '--exec="launch Quest"')
    TAKEN, SIGNED_IN = "LaunchBinary: uid=quest selectedRegion=US", "Logged into Battle.net successfully."

    def test_play_while_battlenet_is_open(self):
        self.replies = {1: self.TAKEN}
        stores.play(self.game)
        self.assertEqual((self.started, self.shown), ([self.PLAY], 0))  # the game comes to the front, not Battle.net

    def test_play_opens_battlenet_first_and_repeats_what_it_ignored(self):
        self.open, self.replies = False, {1: self.SIGNED_IN, 3: self.TAKEN}
        stores.play(self.game)
        self.assertEqual(self.started, [("Battle.net Launcher.exe", ""), self.PLAY, self.PLAY])

    def test_nobody_signs_in(self):
        self.open, self.replies = False, {1: "Connecting"}
        with self.assertRaisesRegex(stores.StoreError, "sign in"):
            stores.play(self.game)
        self.assertEqual((len(self.started), self.shown), (1, 1))
        self.replies = {2: self.SIGNED_IN, 3: self.TAKEN}  # an earlier sign-in in the log didn't count, and trying again works
        stores.play(self.game)

    def test_battlenet_never_takes_it(self):
        self.replies = {1: "LaunchBinary: uid=quest2 selectedRegion=US"}  # another game
        with self.assertRaisesRegex(stores.StoreError, "Invented Quest"):
            stores.play(self.game)
        self.assertEqual((len(self.started), self.shown), (battlenet.TRIES, 1))

    def test_a_game_already_running_is_only_asked_for_once(self):
        path = os.path.join(self.folder, "bn", "Logs", "battle.net-1.log")
        with open(path, "a", encoding="utf-8") as f:
            f.write("Game is running: quest\n")
        stores.play(self.game)
        self.assertEqual(self.started, [self.PLAY])
        with open(path, "a", encoding="utf-8") as f:
            f.write("Game is no longer running: quest\n")
        self.assertFalse(battlenet.running(["quest"]))

    def test_a_second_click_does_nothing(self):
        with battlenet.commanding:
            stores.play(self.game)
        self.assertEqual(self.started, [])

    INSTALL, PAGE = ("Battle.net.exe", "--game=quest --install"), ("Battle.net.exe", '--uri="battlenet://Quest"')
    INSTALLING, OPENED = "[InstallFlow] {Main} Starting InstallFlow. uid=quest region=", "Handling URI: battlenet://Quest/"

    def not_here(self):
        made_up.battlenet(self, {"Quest": PAID}, licenses=[40])
        self.game = {**battlenet.read()[0], "_uids": ["quest_beta", "quest"]}

    def test_the_page_of_a_game(self):
        self.replies = {1: self.OPENED}
        stores.open_game(self.game, "view")
        self.assertEqual((self.started, self.shown), ([self.PAGE], 1))

    def test_install_opens_the_install_window(self):
        self.not_here()
        for line in (self.INSTALLING, "Ignoring the install request; an install flow is already open: uid=quest"):
            self.started, self.shown, self.replies = [], 0, {1: line}
            stores.open_game(self.game, "install")
            self.assertEqual((self.started, self.shown), ([self.INSTALL], 1))

    def test_install_opens_battlenet_first_and_repeats_what_it_ignored(self):
        self.not_here()
        self.open, self.replies = False, {1: self.SIGNED_IN, 3: self.INSTALLING}
        stores.open_game(self.game, "install")
        self.assertEqual(self.started, [("Battle.net Launcher.exe", ""), self.INSTALL, self.INSTALL])

    def test_install_opens_the_page_after_one_try_when_no_window_comes(self):
        self.not_here()
        self.replies = {1: self.INSTALLING.replace("quest", "quest2"), 2: self.OPENED}  # another game's
        stores.open_game(self.game, "install")
        self.assertEqual(self.started, [self.INSTALL, self.PAGE])

    def test_install_opens_the_page_of_a_game_that_is_on_record(self):
        for done in (True, False):
            made_up.battlenet(self, {"Quest": PAID}, licenses=[40], installed={"quest": {"done": done}})
            self.started, self.replies = [], {1: self.OPENED}
            stores.open_game(self.game, "install")
            self.assertEqual(self.started, [self.PAGE], done)

    def test_nobody_signs_in_to_install(self):
        self.not_here()
        self.open, self.replies = False, {1: "Connecting"}
        with self.assertRaisesRegex(stores.StoreError, "sign in"):
            stores.open_game(self.game, "install")
        self.assertEqual(len(self.started), 1)

    def test_only_a_plain_uid_goes_into_a_command(self):
        self.not_here()
        self.game["_uids"], self.replies = ['x" --other="y'], {1: self.OPENED}
        stores.open_game(self.game, "install")
        self.assertEqual(self.started, [self.PAGE])

    def test_a_window_closed_to_its_icon_is_opened_again(self):
        self.window, real = False, self.start

        def start(path, args):
            real(path, args)
            self.window = "Launcher" in path
        self.replace(system, "start_program", start)
        stores.open_launcher("battlenet")
        self.assertEqual((self.started, self.shown), ([("Battle.net Launcher.exe", "")], 1))

    def test_only_a_name_goes_into_a_command(self):
        for action in ("play", "view"):
            with self.assertRaises(stores.StoreError):
                bad = {**self.game, "_link": 'x" --other="y'}
                stores.play(bad) if action == "play" else stores.open_game(bad, action)
        self.assertEqual(self.started, [])

    def test_a_declined_prompt_is_explained(self):
        def decline(path, args):
            raise system.Declined("no")
        self.replace(system, "start_program", decline)
        self.open = False
        with self.assertRaisesRegex(stores.StoreError, "declined"):
            stores.open_launcher("battlenet")

    def test_uninstall_uses_the_command_for_that_game(self):
        tool = self.write("bn", "Agent", "Blizzard Uninstaller.exe")
        commands = ['"C:\\Other\\uninstall.exe" --uid=quest', f'"{tool}" --lang=enUS --uid=quest2 --displayname="Two"',
                    f'"{tool}" --lang=enUS --uid=quest --displayname="Invented Quest"']
        self.replace(system, "uninstall_commands", lambda: commands)
        stores.open_game(self.game, "uninstall")
        self.assertEqual(self.started, [("Blizzard Uninstaller.exe", '--lang=enUS --uid=quest --displayname="Invented Quest"')])
        del commands[2]
        with self.assertRaisesRegex(stores.StoreError, "no uninstaller"):
            stores.open_game(self.game, "uninstall")

    def test_an_uninstall_is_noticed(self):
        made_up.battlenet(self, {"Quest": PAID})  # its folder stays, with saves for example
        self.assertTrue(stores.uninstalled(self.game))


class Progress(Case):
    def state(self, *lines, done=False):
        made_up.battlenet(self, {"Quest": PAID}, licenses=[40], installed={"quest": {"done": done}})
        self.write("bn", "Agent", "Agent.1", "Logs", "AgentUpdate-1.log", text="\n".join(lines))
        return stores.install_state(stores.make_game("battlenet", "Quest", "x", _uids=["quest"]))

    def line(self, part, ago=0, uid="quest"):
        return time.strftime("[I %Y-%m-%d %H:%M:%S.0101] ", time.gmtime(time.time() - ago)) + f"{uid} Update Progress - {part} ({part})"

    def test_the_last_line_says_how_far_it_is(self):
        self.assertEqual(self.state(self.line("0.2000", 2), self.line("0.5060"), self.line("0.9000", uid="quest2")), {"part": 0.506})
        self.assertEqual(self.state(self.line("0.5060"), done=True), {"done": True})

    def test_a_paused_or_cancelled_one_is_not_in_progress(self):
        self.assertIsNone(self.state(self.line("0.5", 300)))
        self.assertIsNone(self.state("nothing yet"))
        self.assertIsNone(stores.install_state(stores.make_game("battlenet", "Old", "x")))

    def test_what_is_moving_now(self):
        self.state(self.line("0.1"), self.line("0.7", uid="other"), self.line("0.2"), self.line("0.9", 300, uid="old"))
        self.assertEqual(stores.store_battlenet.moving(), {"other": 0.7, "quest": 0.2})
        self.assertEqual(stores.store_battlenet.installing(), {"quest", "other"})

    def test_the_page_gets_a_part_of_one(self):
        self.state(self.line("0.25"))
        found = app.installs([stores.make_game("battlenet", "Quest", "x", _uids=["quest"])])
        self.assertEqual(found, {"ids": [], "progress": {"battlenet:Quest": [0.25, 1]}})


class Removing(AppCase):
    def test_a_failed_uninstall_leaves_no_progress(self):
        app.removing.clear()
        gate = threading.Event()

        def slow(path):
            gate.wait(5)
            return 5
        self.replace(app, "folder_size", slow)
        app.start_removing(stores.make_game("battlenet", "Quest", "x", path=self.folder))
        app.removing.pop("battlenet:Quest")
        gate.set()
        time.sleep(.05)
        self.assertEqual(app.removing, {})
