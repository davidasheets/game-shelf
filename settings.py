"""What the user can choose in the Settings window. Kept in data/settings.json, which only has what differs from the usual."""

# {name: its texts, and its choices as [how it's saved, what it's called]}. The first choice is the usual one.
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
}


class SettingsError(Exception):
    """What went wrong, in words for the user."""


def offered(name, value):
    return isinstance(name, str) and name in SETTINGS and value in [v for v, _ in SETTINGS[name]["choices"]]


def from_file(found):
    """{name: choice}, without anything that isn't offered."""
    return {name: value for name, value in found.items() if offered(name, value)}


def changed(now, name, value):
    if not offered(name, value):
        raise SettingsError("That setting can't be changed.")
    return {**now, name: value}
