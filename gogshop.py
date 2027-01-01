"""For games on GOG's wishlist: GOG's own prices, their pages, and Steam's number for the same game.

GOG gives its prices and pages to anyone and is sent only the games' numbers. Steam's numbers come from the PCGamingWiki list on this PC (saves.py).
"""
import re
import urllib.error
import urllib.parse
import urllib.request

import datafiles
import logs
import region
import reviews
import saves
import web

PRICES = "https://api.gog.com/products/prices?countryCode=US&currency=USD&ids="
LOCAL = "https://api.gog.com/products/prices?countryCode={}&ids="  # in each currency GOG takes there
SEARCH = "https://catalog.gog.com/v1/catalog?"
PRODUCTS = "https://api.gog.com/products?ids="
AT_ONCE = 50


class GogError(Exception):
    """What went wrong, in words for the user."""


def amount(text, currency="USD"):
    """'1499 USD' as 14.99. GOG counts every currency in hundredths, also yen."""
    found = re.fullmatch(r"(\d{1,12}) " + currency, text) if isinstance(text, str) else None
    return int(found[1]) / 100 if found else None


def prices(numbers):
    """{GOG's number: (price, usual price)} in the US, without the games GOG has no price for."""
    return {n: costs["USD"] for n, costs in every_price(PRICES, numbers).items() if "USD" in costs}


def local_prices(numbers, country):
    """The same as a price of region.py, in the currency of that country if GOG takes it, or else in euros or US dollars."""
    try:
        found = every_price(LOCAL.format(country), numbers)
    except NoSuchCountry:
        found = every_price(PRICES, numbers)
    out = {}
    for n, costs in found.items():
        code = next(iter(sorted(costs, key=lambda c: ({"EUR": 1, "USD": 2}.get(c, 0), c))))  # the list isn't in an order that says it
        price, usual = costs[code]
        out[n] = region.tagged(price, price if usual is None else usual, code)
    return out


class NoSuchCountry(GogError):
    pass


def every_price(address, numbers):
    """{GOG's number: {currency: (price, usual price)}}"""
    found = {}
    for at in range(0, len(numbers), AT_ONCE):
        url = address + urllib.parse.quote(",".join(numbers[at:at + AT_ONCE]))
        try:
            with web.urlopen(urllib.request.Request(url, headers={"User-Agent": "game-shelf"}), timeout=20) as reply:
                items = datafiles.parsed(reply.read(5_000_000))["_embedded"]["items"]
            for inside in (i["_embedded"] for i in items):
                for p in inside["prices"]:
                    code = p["currency"]["code"]
                    now = amount(p.get("finalPrice"), code) if region.is_currency(code) else None
                    if now is not None:
                        found.setdefault(str(inside["product"]["id"]), {})[code] = now, amount(p.get("basePrice"), code)
        except urllib.error.HTTPError as e:
            if e.code == 400 and address != PRICES:
                raise NoSuchCountry("GOG has no prices for that country.") from e
            raise GogError(f"GOG's prices couldn't be read (error {e.code}). Try again later.") from e
        except OSError as e:
            raise GogError("Couldn't reach GOG for its prices. Check your internet connection and try again.") from e
        except (ValueError, LookupError, TypeError, AttributeError) as e:
            logs.problem()
            raise GogError("GOG's prices weren't understood. The way it gives them may have changed.") from e
    return found


def pages(numbers):
    """{GOG's number: the address of its page}, as far as GOG says. Without them the buttons search for the title instead."""
    found = {}
    try:
        for at in range(0, len(numbers), AT_ONCE):
            url = PRODUCTS + urllib.parse.quote(",".join(numbers[at:at + AT_ONCE]))
            with web.urlopen(urllib.request.Request(url, headers={"User-Agent": "game-shelf"}), timeout=20) as reply:
                for p in datafiles.parsed(reply.read(5_000_000)):
                    if isinstance(p.get("slug"), str) and re.fullmatch(r"\w+", p["slug"], re.A):
                        found[str(p["id"])] = "https://www.gog.com/en/game/" + p["slug"]
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as e:
        logs.note(f"GOG's pages couldn't be read: {type(e).__name__}")
    return found


def search(text, country):
    """Games GOG finds for a title: [{"number", "title", "page", "thumb"}]. GOG also gives ones that only look a little like it, so every word must be in the name."""
    query = {"limit": 20, "query": "like:" + text, "productType": "in:game,pack", "countryCode": country, "locale": "en-US"}
    words, found = re.findall(r"\w+", text.casefold()), []
    try:
        with web.urlopen(urllib.request.Request(SEARCH + urllib.parse.urlencode(query), headers={"User-Agent": "game-shelf"}), timeout=20) as reply:
            products = datafiles.parsed(reply.read(5_000_000))["products"]
        for p in products:
            number, title, slug, picture = str(p["id"]), p["title"].strip(), p.get("slug"), p.get("coverHorizontal")
            if re.fullmatch(r"\d{1,12}", number, re.A) and title and all(w in title.casefold() for w in words):
                found.append({"number": number, "title": title[:200],
                              "page": "https://www.gog.com/en/game/" + slug if isinstance(slug, str) and re.fullmatch(r"\w+", slug, re.A) else "",
                              "thumb": picture[:-4] + "_196.jpg" if isinstance(picture, str) and re.fullmatch(r"https://[\w.-]+\.gog-statics\.com/\w+\.(png|jpg)", picture, re.A) else ""})
    except urllib.error.HTTPError as e:
        raise GogError(f"GOG couldn't search (error {e.code}). Try again later.") from e
    except OSError as e:
        raise GogError("Couldn't reach GOG. Check your internet connection and try again.") from e
    except (ValueError, LookupError, TypeError, AttributeError) as e:
        logs.problem()
        raise GogError("GOG's answer wasn't understood. It may have changed.") from e
    return found


def gog_numbers(games):
    """{Steam's number: GOG's} for [(Steam's number, title)], as sure as steam_numbers."""
    found = {}
    for number, title in games:
        page = saves.page_for({"store": "steam", "_link": number, "title": title})
        if page and saves.title_key(page) == saves.title_key(title) != "":
            own = {i[4:] for i in saves.table["games"][page].get("ids", []) if i.startswith("gog:")}
            if len(own) == 1:
                found[number] = own.pop()
    return found


def steam_numbers(games):
    """{GOG's number: Steam's} for [(GOG's number, title)], where the list is sure.

    The list puts add-ons and special editions under the game they belong to, which has another price, so the names must be the same.
    """
    listed, found = reviews.numbers(), {}
    for number, title in games:
        for by_id in (True, False):
            page = saves.page_for({"store": "gog", "_link": number, "title": title}, by_store_id=by_id)
            if page and saves.title_key(page) == saves.title_key(title) != "":
                own = [i[6:] for i in saves.table["games"][page].get("ids", []) if i.startswith("steam:")] or [str(n) for n in listed.get(page, [])]
                if len(set(own)) == 1:
                    found[number] = own[0]
                break
    return found
