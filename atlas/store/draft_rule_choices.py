"""A draft card's Allow these recipients, chosen with the user's Send: the rule that Send carried
and what became of it ("on_send" until the send settles, then "added", "not_sent" or
"not_saved"). Only the send's outcome moves it on, once."""

import sqlite3
from typing import Literal

from atlas.store.db import transaction

type RuleOutcome = Literal["on_send", "added", "not_sent", "not_saved"]


def choose(database: sqlite3.Connection, card_id: str, rule: str, *, now: float) -> None:
    """The user's Send on `card_id` carries `rule`, to be settled once the send does."""
    with transaction(database):
        database.execute(
            "INSERT INTO draft_rule_choices(card_id, rule, outcome, chosen_at)"
            " VALUES(?, ?, 'on_send', ?)"
            " ON CONFLICT(card_id) DO UPDATE SET rule = excluded.rule, outcome = 'on_send',"
            " chosen_at = excluded.chosen_at",
            (card_id, rule, now),
        )


def on_send(database: sqlite3.Connection, card_id: str) -> str | None:
    """The rule `card_id`'s Send carries while it still waits on the send's outcome; else None."""
    row = database.execute(
        "SELECT rule FROM draft_rule_choices WHERE card_id = ? AND outcome = 'on_send'",
        (card_id,),
    ).fetchone()
    return None if row is None else str(row[0])


def outcome(database: sqlite3.Connection, card_id: str) -> RuleOutcome | None:
    """What became of the rule `card_id`'s Send carried; None when it carried none."""
    row = database.execute(
        "SELECT outcome FROM draft_rule_choices WHERE card_id = ?", (card_id,)
    ).fetchone()
    return None if row is None else row[0]


def settle(database: sqlite3.Connection, card_id: str, ended: RuleOutcome) -> bool:
    """Record what became of the rule, once: False when it was already settled."""
    with transaction(database):
        changed = database.execute(
            "UPDATE draft_rule_choices SET outcome = ? WHERE card_id = ? AND outcome = 'on_send'",
            (ended, card_id),
        ).rowcount
    return changed > 0
