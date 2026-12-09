"""The Task note tells the model which work area the chat belongs to when one is set."""

from __future__ import annotations

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import cast

from atlas.harness import task_context
from atlas.store import chat_areas, db, sessions, tasks


def _parse_task_state(note: str) -> dict[str, object]:
    marker = task_context.TASK_CONTEXT_MARKER
    _, body = note.split(marker, 1)
    json_line = next(line for line in body.splitlines() if line.startswith("{"))
    parsed: object = json.loads(json_line)
    assert isinstance(parsed, dict)
    return cast(dict[str, object], parsed)


def _make_task(session_id: str, *, parent_id: str | None = None) -> tasks.Task:
    now = 1_791_558_000.0
    with closing(db.connect()) as database:
        sessions.create_session(database, session_id, source="chat", model="gpt-5", now=now)
        msg_id = sessions.add_message(
            database, session_id, sessions.Message("user", "What needs my attention?"), now=now
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=msg_id,
            instruction="What needs my attention?",
            trigger="chat",
            toolset="chat",
            owner="test",
            parent_id=parent_id,
            now=now,
        )
        database.commit()
        return task


def test_task_note_includes_user_chosen_work_area() -> None:
    task = _make_task("chat-finance")
    with closing(db.connect()) as database:
        chat_areas.started_from(database, "chat-finance", area="finance", starter=None)
        note = task_context.instructions(
            database, task, now=datetime(2026, 12, 9, 14, 0, tzinfo=UTC)
        )
    state = _parse_task_state(note)
    assert state["work_area"] == {
        "area": "finance",
        "label": "Finance",
        "focus": "Cash forecast, spend tracking, invoices, and books.",
        "chosen_by": "user",
    }


def test_task_note_includes_atlas_placed_work_area_and_subagent_inherits_root() -> None:
    root = _make_task("chat-sales")
    sub = _make_task("sub-sales", parent_id=root.id)
    with closing(db.connect()) as database:
        chat_areas.place(database, "chat-sales", "sales")
        note = task_context.instructions(
            database, sub, now=datetime(2026, 12, 9, 14, 0, tzinfo=UTC)
        )
    state = _parse_task_state(note)
    assert state["work_area"] == {
        "area": "sales",
        "label": "Sales",
        "focus": "Deals, outreach, prospecting, and buyer follow-ups.",
        "chosen_by": "atlas",
    }


def test_task_note_omits_work_area_when_chat_is_untagged() -> None:
    task = _make_task("chat-home")
    with closing(db.connect()) as database:
        note = task_context.instructions(
            database, task, now=datetime(2026, 12, 9, 14, 0, tzinfo=UTC)
        )
    state = _parse_task_state(note)
    assert "work_area" not in state
