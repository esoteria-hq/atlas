"""The one-time look over the Open items carried into OPEN_ITEMS.md: it happens once a profile, and
one card lists what it closed, each still in CLOSED_ITEMS.md."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from atlas import paths
from atlas.store import execution_cards, open_items, open_items_cleanup
from atlas.store.db import connect
from tests.api.document_records import work

AT = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
NOW = AT.timestamp()


def item(database: sqlite3.Connection, goal: str, text: str) -> open_items.Item:
    return open_items.add(
        database,
        {
            "goal_key": goal,
            "text": text,
            "done_when": "Done",
            "waiting_on": "user",
            "check_at": None,
        },
        evidence="From before the move.",
        task_id="",
        now=NOW,
    )


def test_the_look_reads_every_open_item_and_happens_once() -> None:
    with closing(connect()) as database:
        item(database, "spf", "Verify Google Workspace SPF for esoteria.ai")
        assert open_items_cleanup.due(database)
        assert "Verify Google Workspace SPF for esoteria.ai" in open_items_cleanup.instruction(
            database
        )
        open_items_cleanup.started(database, None, NOW)
        assert not open_items_cleanup.due(database)


def test_one_card_lists_what_the_look_closed() -> None:
    run = work("chat", "Open items, cleaned up", AT)
    with closing(connect()) as database:
        kept = item(database, "kush", "Kush's intro call")
        stale = item(database, "ci", "ci run 40384229239 on a67f703 failed")
        open_items.change(
            database,
            stale.id,
            1,
            {},
            evidence="A single CI run.",
            task_id=run.id,
            now=NOW,
            resolution="dropped",
        )
        open_items_cleanup.started(database, run.id, NOW)
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (run.id,))
        database.commit()
        card = open_items_cleanup.report(database, NOW + 60)
        assert card is not None
        found = execution_cards.find(database, card)
        assert found is not None and found.title == "1 Open item closed in the move"
        assert "ci run 40384229239" in (found.communication or "")
        assert kept.text not in (found.communication or "")
        assert open_items_cleanup.report(database, NOW + 120) is None
    assert stale.id in paths.closed_items_file().read_text()
