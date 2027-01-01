"""The wishlists the user keeps in the stores, brought into Game-Shelf's own (deals.py) when they ask for it.

No launcher keeps the wishlist on this PC. Steam and GOG show one to anyone, if the user's privacy settings there allow it, so no
password is needed. Steam wants the account number. GOG's lists have a number of their own, which isn't the one Galaxy knows, so it's
taken from the user's public page, which goes by the user name. Both go to that store alone. Epic shows a wishlist only after signing in.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import datafiles
import deals
import gogshop
import logs
import region
import stores
import web

STEAM = "https://api.steampowered.com/IWishlistService/GetWishlist/v1/?steamid="
NAMES = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?input_json="
PICTURES = "https://shared.fastly.steamstatic.com/store_item_assets/"
GOG_PAGE = "https://www.gog.com/u/{}/wishlist"
GOG = "https://embed.gog.com/public_wishlist/{}/search?hiddenFlag=0&mediaType=0&page={}&sortBy=date_added"
FIRST_STEAM = 76561197960265728  # Steam's long account numbers count from here
AT_ONCE = 50
MOST = 2000  # games of one store
HIDDEN = {
    "steam": "Steam gave no wishlist. Either it's empty, or your profile isn't public. In Steam, open your profile, then Edit Profile, Privacy "
             "Settings, and set My profile and Game details to Public. You can set them back afterwards.",
    "gog": "GOG didn't show your wishlist. On gog.com, open your account's Privacy settings and let everyone see your wishlist. You can set it back afterwards."}


far = {"done": 0, "total": 0}  # how far reading a wishlist is, in requests


class WishlistError(Exception):
    """What went wrong, in words for the user."""


def ask(url, store, read=datafiles.parsed):
    try:
        with web.urlopen(urllib.request.Request(url, headers={"User-Agent": "game-shelf"}), timeout=20) as reply:
            return read(reply.read(20_000_000))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            raise WishlistError(HIDDEN[store]) from e
        raise WishlistError(f"{stores.LABELS[store]} answered with error {e.code}. Try again later.") from e
    except (OSError, ValueError) as e:
        logs.note(f"The {store} wishlist couldn't be read: {type(e).__name__}")  # not the text, which can have the account number
        raise WishlistError(f"{stores.LABELS[store]} couldn't be reached. Check your internet connection and try again.") from e


def picture(address):
    return address if isinstance(address, str) and re.fullmatch(r"https://[^\s\"'<>]+", address) else ""


def page_of(address):
    """The game's own page at GOG."""
    fits = re.fullmatch(r"(?:https://www\.gog\.com)?(/(?:[a-z]{2}/)?game/\w+)", address, re.A) if isinstance(address, str) else None
    return "https://www.gog.com" + fits[1] if fits else ""


def steam(account):
    answer = ask(STEAM + str(int(account) + FIRST_STEAM), "steam")
    items = {str(i["appid"]): i for i in (answer.get("response") or {}).get("items") or [] if type(i.get("appid")) is int}
    if not items:
        raise WishlistError(HIDDEN["steam"])
    numbers, found = list(items)[:MOST], []
    far.update(done=1, total=1 + -(-len(numbers) // AT_ONCE))
    for at in range(0, len(numbers), AT_ONCE):
        wanted = {"ids": [{"appid": int(n)} for n in numbers[at:at + AT_ONCE]], "context": {"language": "english", "country_code": region.country()},
                  "data_request": {"include_assets": True}}
        rows = ask(NAMES + urllib.parse.quote(json.dumps(wanted)), "steam")
        for row in (rows.get("response") or {}).get("store_items") or []:
            number, title, art = str(row.get("appid")), row.get("name"), row.get("assets") or {}
            if number in items and isinstance(title, str) and title.strip():  # some were taken off the store and have no name any more
                small = str(art.get("asset_url_format") or "").replace("${FILENAME}", str(art.get("small_capsule") or ""))
                found.append({"number": number, "title": title.strip()[:200], "thumb": picture(PICTURES + small) if art.get("small_capsule") else "",
                              "added": int(items[number].get("date_added") or 0)})
        far["done"] += 1
    return found, set(items)


def gog(name):
    page = ask(GOG_PAGE.format(urllib.parse.quote(name, safe="")), "gog", lambda raw: raw.decode("utf-8", "replace"))
    account = re.search(r'\bgog-user="(\d{1,25})"', page)  # beside "Wishlisted by"
    if not account:
        raise WishlistError(HIDDEN["gog"])
    found, page, pages = {}, 1, 1
    while page <= pages and len(found) < MOST:
        answer = ask(GOG.format(account[1], page), "gog")
        pages = min(int(answer.get("totalPages") or 1), 40)
        far.update(done=page + 1, total=pages + 2)  # with the user's page before, and the prices after
        for p in answer.get("products") or []:
            number, title, art = str(p.get("id")), p.get("title"), p.get("image")
            if number.isdigit() and isinstance(title, str) and title.strip():
                art = f"https:{art}_196.jpg" if isinstance(art, str) and art.startswith("//") else ""
                found[number] = {"number": number, "title": title.strip()[:200], "thumb": picture(art), "added": 0,
                                 "page": page_of(p.get("url"))}
        page += 1
    for number, steam_number in gogshop.steam_numbers([(g["number"], g["title"]) for g in found.values()]).items():
        found[number]["steam"] = steam_number
    return list(found.values()), set(found)


READ = {"steam": steam, "gog": gog}


def accounts():
    """{store: (what READ wants, or "" without an account; the user's name there)}"""
    (number, name), gog_name = stores.account("steam"), stores.account("gog")[1]
    return {"steam": (number if number.isdigit() else "", name), "gog": (gog_name, gog_name)}


def handle(body):
    if body.get("action") == "stores":
        return {"accounts": {store: {"known": bool(who), "name": name} for store, (who, name) in accounts().items()}}
    if body.get("action") == "bringing":
        return dict(far)
    store = body.get("store")
    if store not in READ:
        raise WishlistError("That store's wishlist can't be read.")
    who = accounts()[store][0]
    if not who:
        raise WishlistError(f"No {stores.LABELS[store]} account was found on this PC. Open it and sign in, then try again.")
    far.update(done=0, total=0)
    try:
        found, listed = READ[store](who)
    except (ValueError, LookupError, TypeError, AttributeError) as e:
        logs.problem()
        raise WishlistError(f"{stores.LABELS[store]}'s answer wasn't understood. It may have changed.") from e
    brought = deals.bring_in(store, found, listed, body.get("again") is True)
    if region.country() != region.USUAL:
        deals.local_prices(missing=True)
    elif store == "gog":
        deals.gog_pages()
        deals.gog_prices()
    return {**brought, **deals.public(deals.view_of(body))}
