"""Indexed query plans and filtering rules for `atlas.store.memory_upkeep`."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Any

from atlas.store import jobs, memory_upkeep, sessions, tasks
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.question_steps import SEND_TO_USER
from atlas.store.run_kind import DISCUSSIONS

_NOW = 1_800_000_000.0


def _plan(database: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[str]:
    return [row[3] for row in database.execute(f"EXPLAIN QUERY PLAN {sql}", params)]


def _traced_sql(database: sqlite3.Connection, call: Callable[[], object]) -> list[str]:
    statements: list[str] = []
    database.set_trace_callback(statements.append)
    try:
        call()
    finally:
        database.set_trace_callback(None)
    return statements


def _seed_session(
    db: sqlite3.Connection,
    session_id: str,
    *,
    source: sessions.Source,
    trigger: str,
    toolset: str,
    first_user_text: str,
) -> int:
    sessions.create_session(db, session_id, source=source, model="gpt-5", now=_NOW)
    msg_id = sessions.add_message(
        db, session_id, sessions.Message("user", first_user_text), now=_NOW
    )
    tasks.begin(
        db,
        session_id=session_id,
        message_id=msg_id,
        instruction=first_user_text,
        trigger=trigger,
        toolset=toolset,
        owner="test",
        now=_NOW,
    )
    return msg_id


def _seed_mixed_sessions(db: sqlite3.Connection) -> tuple[int, int, int, int]:
    already_read = _seed_session(
        db,
        "s-chat",
        source="chat",
        trigger="chat",
        toolset="chat",
        first_user_text="Earlier already read chat message.",
    )
    memory_upkeep.mark_read(db, {"s-chat": already_read}, _NOW)

    chat_compacted = sessions.add_message(
        db, "s-chat", sessions.Message("user", "Compacted preference."), now=_NOW + 1
    )
    db.execute("UPDATE messages SET active = 0, compacted = 1 WHERE id = ?", (chat_compacted,))
    sessions.add_message(
        db,
        "s-chat",
        sessions.Message(
            "user", "Internal prompt", display_metadata=DisplayMetadata(from_atlas=True)
        ),
        now=_NOW + 2,
    )
    sessions.add_message(
        db,
        "s-chat",
        sessions.Message(
            "assistant",
            "",
            tool_calls=(
                sessions.ToolCall(
                    "call-1",
                    SEND_TO_USER,
                    json.dumps({"content": "Noted your compacted preference."}),
                ),
            ),
        ),
        now=_NOW + 3,
    )
    chat_reply = sessions.add_message(
        db,
        "s-chat",
        sessions.Message(
            "tool", json.dumps({"sent": True}), tool_call_id="call-1", tool_name=SEND_TO_USER
        ),
        now=_NOW + 4,
    )

    compose_msg = _seed_session(
        db,
        "s-compose",
        source="compose",
        trigger="compose",
        toolset="compose",
        first_user_text="Draft a short note to Priya.",
    )
    discussion_msg = _seed_session(
        db,
        "s-discuss",
        source="chat",
        trigger="job",
        toolset="discussion",
        first_user_text="Please always keep Acme notes under sales.",
    )
    _seed_session(
        db,
        "s-job",
        source="job",
        trigger="job",
        toolset="routine",
        first_user_text="Background job message.",
    )
    _seed_session(
        db,
        "s-event",
        source="event",
        trigger="event",
        toolset="proactive",
        first_user_text="Background event message.",
    )
    return chat_compacted, chat_reply, compose_msg, discussion_msg


def test_new_messages_batch_uses_indexed_messages_by_session_without_scanning_messages(
    database_in_memory: sqlite3.Connection,
) -> None:
    db = database_in_memory
    chat_compacted, chat_reply, compose_msg, discussion_msg = _seed_mixed_sessions(db)

    batch: list[memory_upkeep.NewMessage] = []
    more = False

    def run() -> None:
        nonlocal batch, more
        batch, more = memory_upkeep.new_messages_batch(
            db, DISCUSSIONS, budget=12_000, reply_chars=12
        )

    statements = _traced_sql(db, run)
    assert len(statements) == 1, statements
    plan = _plan(db, statements[0])
    joined = "\n".join(plan)

    assert "SEARCH m USING INDEX messages_by_session" in joined, plan
    assert "SCAN m" not in joined, plan
    assert more is False
    assert [(m.id, m.session_id, m.by, m.words, m.where) for m in batch] == [
        (chat_compacted, "s-chat", "user", "Compacted preference.", "chat"),
        (chat_reply, "s-chat", "atlas", "Noted your c", "chat"),
        (compose_msg, "s-compose", "user", "Draft a short note to Priya.", "compose"),
        (
            discussion_msg,
            "s-discuss",
            "user",
            "Please always keep Acme notes under sales.",
            "card_discussion",
        ),
    ]


def test_new_session_user_messages_reads_only_requested_session_via_index(
    database_in_memory: sqlite3.Connection,
) -> None:
    db = database_in_memory
    _seed_session(
        db,
        "s-old",
        source="chat",
        trigger="chat",
        toolset="chat",
        first_user_text="x" * 15_000,
    )
    _seed_session(
        db,
        "s-job",
        source="job",
        trigger="job",
        toolset="routine",
        first_user_text="Background job message that should never appear.",
    )

    first_id = _seed_session(
        db,
        "s-target",
        source="chat",
        trigger="chat",
        toolset="chat",
        first_user_text="Already read message.",
    )
    memory_upkeep.mark_read(db, {"s-target": first_id}, _NOW)

    sessions.add_message(
        db,
        "s-target",
        sessions.Message("user", "From Atlas", display_metadata=DisplayMetadata(from_atlas=True)),
        now=_NOW + 1,
    )
    unread_id = sessions.add_message(
        db,
        "s-target",
        sessions.Message("user", "I always prefer concise morning updates."),
        now=_NOW + 2,
    )
    sessions.add_message(
        db, "s-target", sessions.Message("assistant", "Understood, concise updates."), now=_NOW + 3
    )

    found: list[memory_upkeep.NewMessage] = []

    def run() -> None:
        nonlocal found
        found = memory_upkeep.new_session_user_messages(db, "s-target", DISCUSSIONS, budget=12_000)

    statements = _traced_sql(db, run)
    assert len(statements) == 1, statements
    plan = _plan(db, statements[0])
    joined = "\n".join(plan)

    assert "SEARCH m USING INDEX messages_by_session" in joined, plan
    assert "SCAN m" not in joined, plan
    assert [(m.id, m.session_id, m.by, m.words, m.where) for m in found] == [
        (unread_id, "s-target", "user", "I always prefer concise morning updates.", "chat")
    ]
    assert memory_upkeep.new_session_user_messages(db, "s-job", DISCUSSIONS, budget=12_000) == []


def test_checked_at_ignores_running_failed_and_cut_off_runs(
    database_in_memory: sqlite3.Connection,
) -> None:
    db = database_in_memory
    jobs.add_job(db, memory_upkeep.JOB, memory_upkeep.JOB, every_seconds=3600.0, next_run_at=_NOW)
    assert memory_upkeep.checked_at(db) is None

    first = jobs.claim_due_job(db, now=_NOW, leases={memory_upkeep.JOB: 300.0})
    assert first is not None
    assert memory_upkeep.checked_at(db) is None

    assert jobs.record_failure(db, first, now=_NOW + 1, error="model down")
    assert memory_upkeep.checked_at(db) is None

    second_at = _NOW + 10_000.0
    second = jobs.claim_due_job(db, now=second_at, leases={memory_upkeep.JOB: 300.0})
    assert second is not None
    jobs.cut_off_run(db, memory_upkeep.JOB, now=second_at + 1, error="forgotten")
    assert memory_upkeep.checked_at(db) is None

    third_at = second_at + 3600.0
    jobs.run_at(db, memory_upkeep.JOB, third_at)
    third = jobs.claim_due_job(db, now=third_at, leases={memory_upkeep.JOB: 300.0})
    assert third is not None
    assert memory_upkeep.checked_at(db) is None
    assert jobs.record_success(db, third, now=third_at + 5, summary={"read": 1})
    assert memory_upkeep.checked_at(db) == third_at

    fourth_at = third_at + 3600.0
    fourth = jobs.claim_due_job(db, now=fourth_at, leases={memory_upkeep.JOB: 300.0})
    assert fourth is not None
    assert memory_upkeep.checked_at(db) == third_at
    assert jobs.record_failure(db, fourth, now=fourth_at + 1, error="transient")
    assert memory_upkeep.checked_at(db) == third_at
