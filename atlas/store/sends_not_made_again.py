"""The sends Atlas's own work made again and didn't send (`approvals.send_repeats`), each kept on
the send it repeated once per run, so What Atlas did says that send wasn't sent again
(`trail_cards`)."""

import sqlite3


def keep(database: sqlite3.Connection, card_id: str, task_id: str | None, *, now: float) -> None:
    """In the caller's transaction: the run of `task_id` made again the send of the card
    `card_id` at `now`, and it wasn't sent; a run already kept on it adds nothing."""
    database.execute(
        "INSERT OR IGNORE INTO sends_not_made_again(card_id,task_id,at) VALUES(?,?,?)",
        (card_id, task_id, now),
    )


# How many runs made each card's send again: a column of `trail_cards`' read of a card `a`.
TIMES = "(SELECT COUNT(*) FROM sends_not_made_again r WHERE r.card_id = a.id)"
