"""What the user notes about a game: hidden or not, how far they got, and their own score. Kept in data/my-details.json."""

# {how it's saved: what it's called}, in the order the page lists them. The saved names must never change.
PROGRESS = {"new": "Not started", "playing": "Playing", "hold": "On hold", "done": "Finished", "dropped": "Abandoned"}
TOP_SCORE = 10


class DetailsError(Exception):
    """What went wrong, in words for the user."""


def is_score(value):
    return type(value) is int and 1 <= value <= TOP_SCORE


def cleaned(note):
    """Only the parts of a game's note that say something."""
    out = {}
    if note.get("hidden") is True:
        out["hidden"] = True
    if isinstance(note.get("progress"), str) and note["progress"] in PROGRESS:
        out["progress"] = note["progress"]
    if is_score(note.get("score")):
        out["score"] = note["score"]
    return out


def from_file(found):
    """{game id: its note}, without anything that isn't one."""
    notes = {i: cleaned(note) for i, note in found.items() if isinstance(note, dict)}
    return {i: note for i, note in notes.items() if note}


def changed(notes, ids, wanted):
    """All notes, with "hidden", "progress" or "score" set for these games. An empty progress or score takes it away."""
    change = {k: wanted[k] for k in ("hidden", "progress", "score") if k in wanted}
    if not change:
        raise DetailsError("There's nothing to change.")
    if "hidden" in change and not isinstance(change["hidden"], bool):
        raise DetailsError("A game is either hidden or not.")
    if change.get("progress") and (not isinstance(change["progress"], str) or change["progress"] not in PROGRESS):
        raise DetailsError("That isn't a status Game-Shelf knows.")
    if change.get("score") and not is_score(change["score"]):
        raise DetailsError(f"Give a whole number from 1 to {TOP_SCORE}.")
    now = dict(notes)
    for i in ids:
        note = cleaned({**now.pop(i, {}), **change})
        if note:
            now[i] = note
    return now
