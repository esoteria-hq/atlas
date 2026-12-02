"""When a card's money check runs again: only on a real change to what it is about, and only while
the card is still followed (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md). The
authored-card, source-change and direction triggers live in the migrations; an Open item's real
change re-checks the card of the work that opened it here."""

import sqlite3

from atlas.store import execution_cards, tasks
from atlas.store.db import transaction

# A `financial_cards` row a change may queue again (the `financial_followed` view): not stopped,
# ignored or blocked, not a status card, not an approval card once decided or set aside, not an
# Atlas card the user dismissed or Atlas withdrew (`card_liveness`'s group `kept`, which the view
# spells out itself). Never resets a blocked card's attempts.
FOLLOWED = "card_key IN (SELECT card_key FROM financial_followed)"


def for_task(database: sqlite3.Connection, task_id: str) -> None:
    """The cards of this task's work check their money again: its Atlas card, and the approval
    cards its session prepared. The caller says the change is real (an Open item's facts
    changed, it closed or it reopened); a check's own notes and retries are not."""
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
