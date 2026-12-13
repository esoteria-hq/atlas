"""The hourly tidy-up in tests: a card on Home over its Open item, and telling the tidy-up's
model call apart."""

from contextlib import closing
from typing import Any

from atlas.store import open_items
from atlas.store.db import connect
from tests.api.document_records import work
from tests.fakes.clock import MovableClock


def a_card_on_its_item(clock: MovableClock) -> tuple[str, str]:
    """A result card on Home about PR #94's review, Atlas's own, on its Open item."""
    task = work("chat", "PR #94 review", clock.now)
    now = clock().timestamp()
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "pr-94",
                "text": "Review PR #94 for Sasha",
                "done_when": "PR #94 is merged or dropped",
                "waiting_on": "them",
                "check_at": None,
                "source_refs": [
                    {"source": "github.pr", "connection_id": "acme-gh", "resource": "pr-94"}
                ],
            },
            evidence="Sasha asked for a review.",
            task_id="",
            now=now,
        )
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (task.id,))
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id,communication) VALUES(?,NULL,"
            "'PR #94 waits on its review',?,'event','o',1,?,?,'The review is still open.')",
            (task.id, now, now, item.id),
        )
        database.commit()
    return task.id, item.id


def tidying(request: dict[str, Any]) -> bool:
    return "hourly tidy-up" in str(request.get("input"))
