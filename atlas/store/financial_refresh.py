"""When a card's money check runs again: only on a real change while the card is still followed
(docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md)."""

import sqlite3

from atlas.store import execution_cards, tasks
from atlas.store.db import transaction

FOLLOWED = "card_key IN (SELECT card_key FROM financial_followed)"


def for_task(database: sqlite3.Connection, task_id: str) -> None:
    """The cards of this task's work check their money again; the caller vouches the change is
    real (an Open item's facts changed, it closed or it reopened)."""
    owner = execution_cards.owning_card(database, task_id)
    source = tasks.find(database, task_id)
    with transaction(database):
        database.execute(
            "UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,"
            "attempts=0,retry_at=0 WHERE ((kind='execution' AND card_id=?) OR "
            "(kind='approval' AND card_id IN (SELECT id FROM approvals WHERE session_id=?))) "
            f"AND {FOLLOWED}",
            (owner or task_id, source.session_id if source else ""),
        )
