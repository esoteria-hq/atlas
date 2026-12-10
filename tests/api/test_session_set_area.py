"""The user can move any stored chat session to a different work area (or clear it) via
`session.set_area`; their choice supersedes automatic placement and reaches the next turn's Task
note."""

from __future__ import annotations

import json
import time
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.harness import task_context
from atlas.store import chat_areas, db, sessions, tasks, work_area_rules
from tests.api.rpc import Rpc

pytestmark = pytest.mark.usefixtures("streaming_chat")


def _seed_chat(session_id: str) -> tasks.Task:
    now = time.time()
    with closing(db.connect()) as database:
        sessions.create_session(database, session_id, source="chat", model="gpt-5", now=now)
        msg_id = sessions.add_message(
            database, session_id, sessions.Message("user", "Review our numbers"), now=now
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=msg_id,
            instruction="Review our numbers",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )
        database.commit()
        return task


def _listed_area(rpc: Rpc, session_id: str) -> object:
    listed = rpc.call("session.list", {})["sessions"]
    return next(s for s in listed if s["id"] == session_id)["area"]


def test_session_set_area_reclassifies_overrides_atlas_and_clears(rpc: Rpc) -> None:
    task = _seed_chat("chat-move")
    with closing(db.connect()) as database:
        chat_areas.place(database, "chat-move", "sales")

    assert _listed_area(rpc, "chat-move") == "sales"

    # Move from Atlas-placed Sales to user-chosen Finance.
    res = rpc.call("session.set_area", {"session_id": "chat-move", "area": "finance"})
    assert res == {"area": "finance"}
    assert _listed_area(rpc, "chat-move") == "finance"

    # Automatic tool classification must not overwrite the user's choice.
    with closing(db.connect()) as database:
        work_area_rules.tool_used(
            database, "chat-move", "RunAppAction", {"app": "hubspot", "action": "deals_list"}
        )
        assert chat_areas.placement(database, "chat-move") == ("finance", "user")
        note = task_context.instructions(
            database, task, now=datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
        )
    _, body = note.split(task_context.TASK_CONTEXT_MARKER, 1)
    state = json.loads(next(line for line in body.splitlines() if line.startswith("{")))
    assert state["work_area"]["area"] == "finance"
    assert state["work_area"]["chosen_by"] == "user"

    # Clearing area sets it back to None.
    cleared = rpc.call("session.set_area", {"session_id": "chat-move", "area": None})
    assert cleared == {"area": None}
    assert _listed_area(rpc, "chat-move") is None
