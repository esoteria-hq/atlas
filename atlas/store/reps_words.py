"""The user's own words and marks kept beside Atlas's work, which Forget everything forgets with
their chats and memory."""

import sqlite3

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Sessions, Step

_ASKED_FROM_A_PAGE = ("calendar.offer", "calendar.send_link")


def asked_from_a_page(database: sqlite3.Connection) -> list[str]:
    """The hidden sessions holding the drafts the user asked for from a page, with their offer
    when there is one."""
    marks = ", ".join("?" for _ in _ASKED_FROM_A_PAGE)
    rows = database.execute(
        f"SELECT DISTINCT session_id FROM approvals WHERE tool_call_id IN ({marks})",
        _ASKED_FROM_A_PAGE,
    ).fetchall()
    return [str(row[0]) for row in rows]


def forget(database: sqlite3.Connection) -> None:
    with transaction(database):
        database.execute("DELETE FROM write_up_verdicts")
        database.execute("DELETE FROM brief_notes")
        database.execute("DELETE FROM card_worth WHERE said_by = 'rep'")
        database.execute("DELETE FROM card_deal_changes")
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
