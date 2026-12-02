"""The rep's own words and marks kept beside Atlas's work, which Forget everything forgets with
their chats and memory (`api.rep_handlers.forget`): their verdicts and notes on write-ups, their
notes on their briefs, their own figures on cards, the drafts they asked for from a page with
their note to guests (Find a time's "Offer these times", a meeting's "Send the link"), and which
What Atlas did rows they read.

Kept: routines and what the user did with suggested ones (settings, like a routine's switch or
which meetings get a brief), and meetings and their write-ups. The Rolodex, the files handed in
for it and what Atlas learned elsewhere are forgotten by their own stores (`api.rep_handlers`)."""

import sqlite3

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Sessions, Step

# The tool call of a card the engine drafts from the rep's own ask on a page, with their note
# (atlas/api/calendar_offers.py), each in a hidden session of its own.
_ASKED_FROM_A_PAGE = ("calendar.offer", "calendar.send_link")


def asked_from_a_page(database: sqlite3.Connection) -> list[str]:
    """The hidden sessions holding the drafts the rep asked for from a page (an offer of times, a
    meeting's link), with their offer when there is one."""
    marks = ", ".join("?" for _ in _ASKED_FROM_A_PAGE)
    rows = database.execute(
        f"SELECT DISTINCT session_id FROM approvals WHERE tool_call_id IN ({marks})",
        _ASKED_FROM_A_PAGE,
    ).fetchall()
    return [str(row[0]) for row in rows]


def forget(database: sqlite3.Connection) -> None:
    """Forget the user's verdicts on write-ups, their notes on their briefs, their own figures on
    cards (Atlas's stands again), the figures of cards already gone, and which Trail rows they
    read."""
    with transaction(database):
        database.execute("DELETE FROM write_up_verdicts")
        database.execute("DELETE FROM brief_notes")
        database.execute("DELETE FROM card_worth WHERE said_by = 'rep'")
        database.execute("DELETE FROM card_worth WHERE card_id NOT IN (SELECT id FROM approvals)")
        database.execute("DELETE FROM trail_seen")


FORGETTING = (
    Sessions("drafts asked for from a page", asked_from_a_page),
    Step(
        "the user's words beside Atlas's work",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget(forgetting.database),
    ),
)
