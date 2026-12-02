"""A draft waiting for the user's yes, made by a piece of work, in tests: the reply a card's work
prepared, with the work waiting on it as a Wake-up's does."""

import sqlite3
from contextlib import closing
from datetime import datetime

from atlas.store import action_reviews, approvals, open_items, tasks
from atlas.store.db import connect
from tests.api.document_records import work


def a_draft_by(
    database: sqlite3.Connection, task: tasks.Task, to: str, subject: str, body: str, now: float
) -> str:
    """An email reply `task` drafted to `to`, waiting for the user's yes, the task waiting on it:
    the draft's id. The caller commits."""
    database.execute(
        "UPDATE tasks SET status='waiting',wait_reason='approval' WHERE id=?", (task.id,)
    )
    draft = approvals.create_card(
        database,
        session_id=task.session_id,
        tool_call_id=f"draft-{task.id}",
        connection_id="google-1",
        account="me@example.com",
        kind="email.send",
        payload={
            "to": [to],
            "cc": [],
            "bcc": [],
            "attachments": [],
            "subject": subject,
            "body": body,
        },
        summary=f"Email to {to}: {subject}",
        now=now,
    )
    action_reviews.bind(database, draft.id, task)
    return draft.id


def a_card_with_a_draft(at: datetime, *, item: str | None = None) -> tuple[str, str, str]:
    """A ready-to-approve card of Atlas's own work shown at `at`, on its own Open item (or
    `item`), its work waiting on a reply to Olivia offering a time: (card, draft, item)."""
    task = work("job", "Olivia's diligence call", at)
    now = at.timestamp()
    with closing(connect()) as database:
        if item is None:
            item = open_items.add(
                database,
                {
                    "goal_key": f"olivia-call-{task.id}",
                    "text": "Book the diligence call with Olivia",
                    "done_when": "A call time is confirmed",
                    "waiting_on": "user",
                    "check_at": None,
                },
                evidence="Olivia asked to move the call.",
                task_id="",
                now=now,
            ).id
        # A Wake-up's own tools, so the work runs on if the user's word wakes it.
        database.execute("UPDATE tasks SET toolset='proactive' WHERE id=?", (task.id,))
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id) VALUES(?,NULL,'Reply to Olivia with times',"
            "?,'check','o',1,?,?)",
            (task.id, now, now, item),
        )
        draft = a_draft_by(
            database,
            task,
            "olivia@tessellate.example",
            "Re: Moving Thursday's diligence call?",
            "Hi Olivia,\n\nCould we do today at 16:00 UTC?",
            now,
        )
        database.commit()
    return task.id, draft, item
