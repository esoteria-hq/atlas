"""Byte-for-byte equivalence and O(1) SQL query counts for `open_items_file` bulk rendering."""

import hashlib
import sqlite3
import uuid
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime

from atlas import config
from atlas.store import (
    approvals,
    card_moments,
    open_item_health,
    open_item_notes,
    open_items,
    open_items_file,
    published_files,
    runs,
    saved_drafts,
    tasks,
)
from atlas.store.db import connect, transaction
from atlas.store.sessions import Message, add_message, create_session
from atlas.store.usage import Usage

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=UTC).timestamp()


@contextmanager
def traced_sql(database: sqlite3.Connection) -> Generator[list[str], None, None]:
    seen: list[str] = []
    database.set_trace_callback(seen.append)
    try:
        yield seen
    finally:
        database.set_trace_callback(None)


def _seed_item_artifacts(
    database: sqlite3.Connection, item_id: str, task: tasks.Task, index: int, at: float
) -> None:
    content = f"doc-{index}".encode()
    published_files.publish(
        database,
        task_id=task.id,
        session_id=task.session_id,
        name=f"file-{index}.md",
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=at + 3,
    )
    saved_drafts.keep(
        database,
        session_id=task.session_id,
        account="user@example.com",
        recipients=[f"p{index}@example.com"],
        subject=f"Draft {index}",
        now=at + 4,
    )
    open_item_health.replace_steps(
        database,
        item_id,
        [{"title": "Draft reply", "status": "done"}, {"title": "Confirm", "status": "open"}],
        now=at + 5,
    )
    for attempt_idx in range(4):
        open_item_health.record_attempt(
            database,
            item_id,
            summary=f"Attempt {attempt_idx}",
            outcome="no_progress",
            now=at + 6 + attempt_idx,
        )


def _seed_item_state(
    database: sqlite3.Connection,
    item: open_items.Item,
    task: tasks.Task,
    index: int,
    at: float,
    *,
    closed: bool,
) -> None:
    if not closed and index % 2 == 0:
        with transaction(database):
            database.execute(
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
                "origin_id,visible,communication,shown_at,open_item_id) "
                "VALUES(?,NULL,?,?,'event','obs',1,'Status',?,?)",
                (task.id, f"Card {index}", at, at, item.id),
            )
        if index % 4 == 0:
            card_moments.keep(database, task.id, NOW + 3600, "before the call")
        approvals.create_card(
            database,
            session_id=task.session_id,
            tool_call_id=f"tc-{uuid.uuid4().hex[:8]}",
            connection_id="c1",
            account="user@example.com",
            kind="email.send",
            payload={"to": ["a@example.com"], "subject": "Hi", "body": "Body"},
            summary="Email",
            now=at + 2,
        )
        with transaction(database):
            database.execute("UPDATE tasks SET status='waiting' WHERE id=?", (task.id,))
        return
    run = runs.begin(
        database,
        session_id=task.session_id,
        task_id=task.id,
        trigger=task.trigger,
        toolset=task.toolset,
        surface=None,
        prompt_version=None,
        model="gpt",
        now=at,
    )
    runs.end(database, run.id, ending="answered", detail=None, usage=Usage(), now=at + 5)
    runs.concluded(database, run.id, "quiet", "")
    with transaction(database):
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (task.id,))


def _seed_item(database: sqlite3.Connection, index: int, *, closed: bool) -> open_items.Item:
    at = NOW - 3600 + index * 10
    sid = f"oi-sess-{index}"
    create_session(database, sid, source="event", model="gpt", now=at)
    msg = add_message(database, sid, Message("user", f"Check item {index}"), now=at)
    task = tasks.begin(
        database,
        session_id=sid,
        message_id=msg,
        instruction=f"Task {index}",
        trigger="event",
        toolset="wake_up",
        owner="atlas",
        now=at,
    )
    item = open_items.add(
        database,
        {
            "goal_key": f"goal-{index}",
            "text": f"Outcome {index}",
            "done_when": "Confirmed",
            "waiting_on": "them",
            "people": [f"Person {index}"],
            "check_at": NOW + 7200,
            "check_reason": "Follow up soon",
            "deadline": NOW - 600 if index % 5 == 0 else NOW + 86400,
        },
        evidence="Email thread",
        task_id=task.id,
        now=at,
    )
    if index % 2 == 0:
        open_item_notes.asked(database, item.id, f"q-{index}", f"Approve {index}?", at + 1)
        open_item_notes.told(database, item.id, f"c-{index}", f"Update {index}", at + 2)
    if index % 3 == 0:
        _seed_item_artifacts(database, item.id, task, index, at)
    _seed_item_state(database, item, task, index, at, closed=closed)
    if closed:
        open_items.change(
            database,
            item.id,
            item.revision,
            {},
            evidence="Done",
            task_id=task.id,
            now=at + 20,
            resolution="fulfilled",
        )
    return item


def test_open_items_file_render_matches_block_of_byte_for_byte_and_uses_constant_queries() -> None:
    config.save_rep_timezone("UTC")
    with closing(connect()) as database:
        items: list[open_items.Item] = []
        for idx in range(6):
            items.append(_seed_item(database, idx, closed=idx >= 3))
        with traced_sql(database) as small_render_sql:
            open_items_file.render(database, now=NOW)
        with traced_sql(database) as small_stored_sql:
            open_items_file.stored(database)

        for idx in range(6, 30):
            items.append(_seed_item(database, idx, closed=idx >= 15))
        with traced_sql(database) as many_render_sql:
            document = open_items_file.render(database, now=NOW)
        with traced_sql(database) as many_stored_sql:
            open_items_file.stored(database)

        assert len(many_render_sql) == len(small_render_sql)
        assert len(many_stored_sql) == len(small_stored_sql)
        assert len(many_render_sql) <= 20
        assert len(many_stored_sql) <= 20

        open_blocks = [
            block
            for item in items
            if (found := open_items.get(database, item.id)) is not None
            and found.status == "open"
            and (block := open_items_file.block_of(database, item.id, now=NOW)) is not None
        ]
        closed_blocks = [
            block
            for item in items
            if (found := open_items.get(database, item.id)) is not None
            and found.status != "open"
            and (block := open_items_file.block_of(database, item.id, now=NOW)) is not None
        ]
        header = "<!-- Times are in UTC. -->\n"
        assert document.open_text == "# Open items\n" + header + "".join(
            "\n" + b for b in open_blocks
        )
        assert document.closed_text == "# Closed items\n" + header + "".join(
            "\n" + b for b in closed_blocks
        )
