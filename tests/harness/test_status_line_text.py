"""Boundary parsing and deterministic child fallback text for live status lines."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field

from atlas.harness.status_lines import (
    StatusUpdate,
    build_status_input,
    parse_status_line,
    synthesize_children_fallback,
)
from atlas.store import sessions, tasks
from atlas.store.db import connect


def _begin(
    database: sqlite3.Connection,
    *,
    session_id: str = "chat-1",
    instruction: str = "Check Acme's renewal date",
    trigger: str = "chat",
    parent_id: str | None = None,
    description: str = "",
    subagent_type: str | None = None,
    now: float = 10.0,
) -> tasks.Task:
    if sessions.find_session(database, session_id) is None:
        sessions.create_session(database, session_id, source="chat", model="gpt-5", now=now)
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", instruction), now=now
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=instruction,
        trigger=trigger,
        toolset="chat",
        owner="engine-1",
        now=now,
        parent_id=parent_id,
        description=description,
        subagent_type=subagent_type,
    )


def test_parse_status_line_accepts_and_normalizes_valid_outputs() -> None:
    assert parse_status_line('{"status": "is checking Acme\'s renewal thread"}') == (
        "is checking Acme's renewal thread"
    )
    assert parse_status_line('```json\n{"status": "Checking Acme\'s renewal."}\n```') == (
        "is checking Acme's renewal"
    )
    assert parse_status_line('{"status": "Atlas is reviewing Q3 invoices..."}') == (
        "is reviewing Q3 invoices"
    )
    assert parse_status_line('{"status": "  Is   drafting the memo!  "}') == (
        "is drafting the memo"
    )


def test_parse_status_line_rejects_generic_filler_tools_long_and_malformed() -> None:
    assert parse_status_line("") is None
    assert parse_status_line('{"status": ""}') is None
    assert parse_status_line('{"status": "is"}') is None
    assert parse_status_line('{"status": "is working on it"}') is None
    assert parse_status_line('{"status": "is getting it done"}') is None
    assert parse_status_line('{"status": "is running background tasks"}') is None
    assert parse_status_line('{"status": "is thinking"}') is None
    assert parse_status_line('{"status": "is thinking it through"}') is None
    assert parse_status_line('{"status": "is running WebSearch for Acme"}') is None
    assert parse_status_line('{"status": "is asking a subagent about Acme"}') is None
    assert parse_status_line('{"status": "is reading the LLM wiki"}') is None
    assert parse_status_line('{"status": "is checking the notepad"}') is None
    assert parse_status_line('{"status": "is " + "x" * 70}') is None
    assert parse_status_line(json.dumps({"status": "is " + "a" * 65})) is None
    assert (
        parse_status_line('{"status": "is one two three four five six seven eight nine ten"}')
        is None
    )
    assert parse_status_line('{"status": "Hello there"}') is None


def test_synthesize_children_fallback_prefers_live_step_then_description_then_subagents() -> None:
    with closing(connect()) as db:
        root = _begin(db, session_id="s1", instruction="Research Acme and Globex")
        c1 = _begin(
            db,
            session_id="c1",
            trigger="job",
            parent_id=root.id,
            description="Check Acme pricing",
        )
        c2 = _begin(
            db,
            session_id="c2",
            trigger="job",
            parent_id=root.id,
            description="Reviewing Globex deck",
        )

        assert (
            synthesize_children_fallback([c1, c2], {c1.id: "Checking your calendar"})
            == "is checking your calendar"
        )
        assert synthesize_children_fallback([c2], {}) == "is reviewing Globex deck"
        assert synthesize_children_fallback([c1], {}) == "is working on Check Acme pricing"
        c_tool = _begin(
            db,
            session_id="c3",
            trigger="job",
            parent_id=root.id,
            description="Run WebSearch",
        )
        assert synthesize_children_fallback([c_tool], {}) == "is coordinating background work"
        assert synthesize_children_fallback([], {}) == "is coordinating background work"


@dataclass(frozen=True)
class _StubCall:
    doing: str = ""


@dataclass(frozen=True)
class _StubChild:
    description: str = ""
    latest_doing: str = ""


@dataclass
class _StubState:
    prompt: str
    phase: str = "parent_running"
    parent_calls: dict[str, _StubCall] = field(default_factory=dict[str, _StubCall])
    children: dict[str, _StubChild] = field(default_factory=dict[str, _StubChild])
    follow_ups: list[str] = field(default_factory=list[str])
    recent_completed: list[str] = field(default_factory=list[str])
    latest_thought: str = ""
    published: StatusUpdate = field(default_factory=lambda: StatusUpdate(None, False))


def test_build_status_input_preserves_follow_up_on_long_prompts() -> None:
    long_prompt = "Audit Acme contract " + ("clause " * 120)
    built = build_status_input(_StubState(prompt=long_prompt, follow_ups=["Also check Globex"]))
    assert "User follow-up: Also check Globex" in built
