"""What the user can choose in the Settings window. Kept in data/settings.json, which only has what differs from the usual."""

import region
import stores
import updates

# {name: its texts, and its choices as [how it's saved, what it's called]}. The first choice is the usual one.
# One with "tick" is a checkbox: that's the choice it stands for when it's ticked, and the other one is the usual.
# The page gets all of this. The saved names must never change.
SETTINGS = {
    "messages": {
        "name": "Keep messages on screen for",
        "about": "The short ones at the bottom of the window, such as when a game has been installed.",
        "choices": [["5", "5 seconds"], ["10", "10 seconds"], ["stay", "Until I close them"]]},
    "installs": {
        "name": "Look for new installs",
        "about": "For installs you start in a store instead of here. One shows up once its progress moves. Installs you start here always show.",
        "choices": [["5", "Every 5 seconds"], ["15", "Every 15 seconds"], ["60", "Every minute"], ["refresh", "Only on refresh"]]},
    "games": {
        "name": "Refresh my games",
        "about": "Reads the stores' lists on this PC again, for games you bought, installed or removed, and your playtime. The Refresh button always works.",
        "choices": [["back", "When I come back to Game-Shelf"], ["300", "Every 5 minutes, and when I come back"],
                    ["900", "Every 15 minutes, and when I come back"], ["refresh", "Only when I press Refresh"]]},
    "unsoldDlc": {
        "name": "Ignore DLC that isn't for sale",
        "about": "Leaves it out of the numbers and lists of DLC, unless you own it. Only for Steam and GOG, once their DLC has been looked up under \"Get online information\".",
        "choices": [["show", "Off"], ["ignore", "On"]], "tick": "ignore"},
    "saveList": {
        "name": "Update the list of save folders",
        "about": "Downloads PCGamingWiki's list from GitHub, which says where games keep their saves. Nothing about you or your games is sent.",
        "choices": [["weekly", "Once a week"], ["asked", "Only from Get online information"]]},
    "updates": {
        "name": "Look for a new version of Game-Shelf",
        "about": "Asks GitHub for the latest version, and sends nothing about you or your games. You're always asked before anything is downloaded.",
        "choices": [["start", "When Game-Shelf starts"], ["asked", "Only when Check for updates is clicked"]]},
    # Only shown outside the US, where the wishlist has the prices of Steam and GOG. In the US it always asks CheapShark.
    "cheapshark": {
        "name": "Also get CheapShark's deals for the wishlist",
        "about": "CheapShark covers more shops, but only has US prices, so all its deals are in US dollars. Game-Shelf just collects and shows them, and doesn't "
                 "compare them with your local prices. Check each deal yourself: whether the shop sells to your country, what it costs there, and whether the "
                 "key works there. A switch at the top of the wishlist goes between the two. CheapShark is sent the games on your wishlist when prices are checked.",
        "choices": [["off", "Off"], ["on", "On"]], "tick": "on"},
}
PREFERRED = "preferredStore"  # kept with them: the store marked under Stores and accounts, such as gog
COUNTRY = "country"  # kept with them: whose prices are shown, such as DE. See region.py
SKIPPED = "skippedVersion"  # kept with them: the new version the user doesn't want to be asked about, such as 1.3.0


class SettingsError(Exception):
    """What went wrong, in words for the user."""


def offered(name, value):
    if name == SKIPPED:
        return updates.numbers(value) is not None
    if name == PREFERRED:
        return isinstance(value, str) and value in stores.LABELS
    if name == COUNTRY:
        return isinstance(value, str) and value in region.COUNTRIES
    return isinstance(name, str) and name in SETTINGS and value in [v for v, _ in SETTINGS[name]["choices"]]


def from_file(found):
    """{name: choice}, without anything that isn't offered."""
    return {name: value for name, value in found.items() if offered(name, value)}


def changed(now, name, value):
    if not offered(name, value):
        raise SettingsError("That setting can't be changed.")
    return {**now, name: value}
