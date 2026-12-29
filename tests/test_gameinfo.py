import json
import time
import urllib.parse

import app
import datafiles
import export
import gameinfo
import reviews
import sizes
import steam_tags
import store_common
import store_epic
import store_steam
import stores

from .test_app import AppCase


def page(features=(), tags=(), **ratings):
    return {"_embedded": {"features": [{"id": f, "name": f} for f in features], "tags": [{"name": t} for t in tags], **ratings}}


def rating(agency, text):
    return {"agency": agency, "rating": text}


ABOUT_DAMSON = {"release": {"steam_release_date": 1598540400}, "basic_info": {"publishers": [{"name": " Plum "}, {"name": "Pear"}]},
                "tags": [{"tagid": 19, "weight": 5}, {"tagid": 21, "weight": 9}, {"tagid": -1, "weight": 7}]}


class Info(AppCase):
    """Steam has 1 and 2, GOG has 3, and Epic has 4, which the reviews lookup matched to Steam's 40."""

    def setUp(self):
        super().setUp()
        self.replace(gameinfo, "table", {"gog": {}, "steam": {}})
        self.replace(gameinfo, "state", {"done": 0, "total": 0, "message": "", "error": ""})
        self.replace(reviews, "table", {"checked": 0, "games": {"epic:4": {"app": 40, "percent": 90, "level": 8}, "gog:3": {"app": 30, "percent": 90, "level": 8}}})
        app.games["epic:4"] = stores.make_game("epic", "4", "Damson")
        self.pages = {"3": page(["single", "coop", "overlay"], ["Dark", " Turn-based ", "FPP", "First-Person"], pegiRating={"ageRating": 12}, uskRating={"ageRating": 16})}
        self.steam = {"US": {"1": rating(1, "t")}, "DE": {"1": rating(4, "16"), "2": rating(17, "12"), "40": rating(4, "0")}}
        self.more = {"40": ABOUT_DAMSON}
        self.asked_gog, self.asked_steam = [], []
        self.replace(sizes, "fetch", self.gog)
        self.replace(reviews, "fetch", self.items)

    def gog(self, url):
        number = url.partition("/games/")[2].partition("?")[0]
        self.asked_gog.append(number)
        found = self.pages.get(number)
        if isinstance(found, Exception):
            raise found
        return found

    def items(self, url):
        query = json.loads(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["input_json"][0])
        country, numbers = query["context"]["country_code"], [str(i["appid"]) for i in query["ids"]]
        self.asked_steam.append((country, numbers))
        found = self.steam[country]
        if isinstance(found, Exception):
            raise found
        return {"response": {"store_items": [{"appid": int(n), "game_rating": found.get(n), **self.more.get(n, {})} for n in numbers]}}

    def look_up(self):
        return gameinfo.look_up(list(app.games.values()))

    def shown(self, field):
        return {g["id"]: g[field] for g in app.snapshot()["games"]}

    def ages(self):
        return {i: r and f'{r["board"]} {r["name"]} {r["age"]}' for i, r in self.shown("ageRating").items()}

    def test_everything_is_filled_in(self):
        self.assertEqual(self.look_up(), ("Age ratings are known for 4 of 4 games, features or tags for 1 of 1 GOG games, and Steam's details for 1 of 1 Epic games.", ""))
        self.assertEqual(self.ages(), {"steam:1": "ESRB Teen 13", "steam:2": "Steam 12+ 12", "gog:3": "PEGI 12+ 12", "epic:4": "USK All ages 0"})
        self.assertEqual((self.shown("features")["gog:3"], self.shown("tags")["gog:3"]), (["Single-player", "Multiplayer", "Co-op"], ["Dark", "Turn-based", "First-Person"]))

    def details(self, game_id="epic:4"):
        return tuple(self.shown(f)[game_id] for f in ("publisher", "year", "tags"))

    def test_an_epic_game_gets_steams_details(self):
        self.assertEqual(self.details(), ("", None, []))
        self.more["30"] = self.more["1"] = ABOUT_DAMSON
        self.pages["3"] = page()  # GOG has no rating for it, so Steam is asked about it too
        self.look_up()
        self.assertEqual(self.details(), ("Plum, Pear", 2020, [steam_tags.NAMES[21], steam_tags.NAMES[19]]))
        self.assertEqual([self.details(i) for i in ("steam:1", "gog:3")], [("", None, [])] * 2)  # their own stores say it
        self.assertNotIn("tags", gameinfo.table["steam"]["1"])

    def test_what_the_store_says_itself_comes_first(self):
        app.games["epic:4"].update(publisher="Own", year=1999)
        self.look_up()
        self.assertEqual(self.details()[:2], ("Own", 1999))

    def test_the_first_release_counts(self):
        self.more["40"] = {"release": {"steam_release_date": 1598540400, "original_release_date": 946684800}}
        self.look_up()
        self.assertEqual(self.details(), ("", 2000, []))

    def test_details_are_fetched_for_ratings_from_before(self):
        now = int(time.time())
        gameinfo.table["steam"] = {n: {"checked": now, "rating": None} for n in ("1", "2", "40")}
        self.look_up()
        self.assertEqual((self.asked_steam[0], self.details()[1]), (("US", ["40"]), 2020))
        self.asked_steam.clear()
        self.look_up()
        self.assertEqual(self.asked_steam, [])

    def test_a_game_steam_says_nothing_about_is_not_asked_again(self):
        self.more["40"], self.steam["DE"] = {}, {}
        self.look_up()
        self.asked_steam.clear()
        self.look_up()
        self.assertEqual((self.asked_steam, self.details()), ([], ("", None, [])))

    def test_only_what_is_needed_is_asked(self):
        self.look_up()
        self.assertEqual((self.asked_gog, self.asked_steam), (["3"], [("US", ["1", "2", "40"]), ("DE", ["2", "40"])]))  # GOG rated 3 itself

    def test_nothing_is_asked_twice_until_half_a_year_has_passed(self):
        self.look_up()
        app.games["steam:5"] = stores.make_game("steam", "5", "Elder")
        self.asked_gog.clear()
        self.asked_steam.clear()
        self.look_up()
        self.assertEqual((self.asked_gog, self.asked_steam), ([], [("US", ["5"]), ("DE", ["5"])]))
        gameinfo.table["gog"]["3"]["checked"] -= gameinfo.KEPT + 1
        self.look_up()
        self.assertEqual(self.asked_gog, ["3"])

    def test_a_gog_game_without_a_rating_gets_steams(self):
        self.pages["3"] = page(["single"])
        self.steam["US"]["30"] = rating(1, "m")
        self.look_up()
        self.assertEqual(self.ages()["gog:3"], "ESRB Mature 17+ 17")

    def test_it_is_kept_for_the_next_start(self):
        self.look_up()
        before = self.ages()
        gameinfo.table.update(gog={}, steam={})
        self.assertEqual(set(self.ages().values()), {None})
        gameinfo.load()
        self.assertEqual(self.ages(), before)
        self.assertEqual(datafiles.FORMATS["game-info.json"], 1)

    def test_a_damaged_file_is_as_good_as_none(self):
        for text in ("{", '{"version": 1, "data": []}', '{"version": 1, "data": {"gog": [], "steam": {"1": 5}}}'):
            with open(gameinfo.FILE, "w", encoding="utf-8") as f:
                f.write(text)
            gameinfo.load()
            self.assertEqual(set(self.ages().values()), {None})

    def test_what_arrived_before_a_problem_is_kept(self):
        self.pages["6"] = sizes.LookupFailed("GOG couldn't be reached.")
        app.games["gog:6"] = stores.make_game("gog", "6", "Fig")
        self.replace(gameinfo, "ThreadPoolExecutor", lambda n: gameinfo_pool())
        message, problem = self.look_up()
        self.assertEqual((problem, list(gameinfo.table["gog"])), ("GOG couldn't be reached.", ["3"]))
        self.assertEqual(self.ages()["steam:1"], "ESRB Teen 13")  # Steam is still asked
        self.assertIn("4 of 5", message)

    def test_a_problem_at_steam_leaves_those_games_for_next_time(self):
        good, self.steam["DE"] = self.steam["DE"], reviews.LookupFailed("Steam couldn't be reached.")
        self.assertEqual(self.look_up()[1], "Steam couldn't be reached.")
        self.assertEqual(gameinfo.table["steam"], {})
        self.steam["DE"] = good
        self.assertEqual(self.look_up()[1], "")
        self.assertEqual(self.ages()["steam:2"], "Steam 12+ 12")

    def test_many_games_go_in_batches(self):
        app.games.update((f"steam:{n}", stores.make_game("steam", str(n), str(n))) for n in range(100, 350))
        self.look_up()
        self.assertEqual([len(n) for country, n in self.asked_steam if country == "US"], [100, 100, 53])

    def test_games_that_are_gone_or_your_own_are_not_asked_about(self):
        app.games["steam:1"]["gone"] = True
        app.games["custom:9"] = stores.make_game("custom", "9", "Homemade")
        self.look_up()
        self.assertNotIn("1", self.asked_steam[0][1])

    def test_strange_answers(self):
        for strange in ({}, {"_embedded": []}, {"_embedded": {"features": [None]}}, [1], None, page(pegiRating={"ageRating": "x"}), page(uskRating={"ageRating": 99})):
            with self.subTest(strange):
                gameinfo.table["gog"].clear()
                self.pages["3"] = strange
                self.assertEqual(gameinfo.ask_gog(["3"]), "")
                self.assertIsNone(gameinfo.table["gog"]["3"]["rating"])
        for strange in (None, {}, rating(1, "rp"), rating(1, None), rating(4, "x"), rating(99, "12"), rating(None, "t")):
            self.assertIsNone(gameinfo.from_steam({"game_rating": strange}))

    def test_american_ratings_are_the_same_from_both_stores(self):
        for age, name in ((6, "Everyone"), (10, "Everyone 10+"), (13, "Teen"), (17, "Mature 17+"), (18, "Adults Only 18+")):
            found = gameinfo.from_gog(page(esrbRating={"ageRating": age}, pegiRating={"ageRating": 3}))["rating"]
            self.assertEqual(found, {"board": "ESRB", "name": name, "age": age})
            self.assertIn(found, [gameinfo.american(code) for code in gameinfo.ESRB])

    def test_export(self):
        self.look_up()
        lines = [line.split(",") for line in export.table(app.snapshot()).splitlines()]
        cherry = dict(zip(lines[0], next(line for line in lines if line[0] == "Cherry")))
        self.assertEqual([cherry[h] for h in ("Features", "Tags", "Age rating", "Age")], ["Single-player; Multiplayer; Co-op", "Dark; Turn-based; First-Person", "PEGI 12+", "12"])

    def test_every_feature_has_a_known_name(self):
        for table in (store_steam.FEATURES, store_epic.FEATURES, gameinfo.GOG_FEATURES):
            self.assertLessEqual({name for names in table.values() for name in names}, set(store_common.FEATURES))
        self.assertLessEqual(set(gameinfo.GOG_TAGS.values()), set(steam_tags.NAMES.values()))
        self.assertTrue(all(type(n) is int and name.strip() == name for n, name in steam_tags.NAMES.items()))


def gameinfo_pool():
    """Asks one at a time, in order."""
    class Pool:
        def __enter__(self):
            return self

        def __exit__(self, *what):
            return False

        def map(self, *args):
            return map(*args)
    return Pool()
