"""Tests for bounded post-turn memory extractor respecting forget.py and PCI scrubbing."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas.forgotten_topics import topic_of
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.harness.turn_memory import (
    COOLDOWN_SECONDS,
    MAX_TURN_LEARNINGS,
    TurnMemoryExtractor,
    is_trivial_message,
)
from atlas.memory.store import read_lines
from atlas.one_off_tasks import OneOffTasks
from atlas.store import db, rolodex_forgotten, sessions, tasks
from atlas.store.usage import Usage


class _FakeTransport:
    def __init__(self, learnings: list[dict[str, object]]) -> None:
        self.learnings = learnings
        self.calls: list[ModelRequest] = []

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.calls.append(request)
        return ModelReply(
            text=json.dumps({"learnings": self.learnings}),
            model="fake-side",
            usage=Usage(10, 10),
            call_id="call-1",
        )


def _sample_learnings(msg_id: int) -> list[dict[str, object]]:
    base = {"scope": "always", "change": "add", "replaces": None, "message_id": msg_id}
    extra = {"inferred": False, "about": None, "about_kind": None}
    return [
        {
            **base,
            **extra,
            "kind": "preference",
            "section": "preferences",
            "line": "Send morning briefs as bullet points.",
            "words": "always send my morning brief in bullet points",
        },
        {
            **base,
            **extra,
            "kind": "about_user",
            "section": "notes",
            "line": "Lives in Austin.",
            "words": "I live in Austin",
        },
        {
            **base,
            **extra,
            "kind": "preference",
            "section": "preferences",
            "line": "Dislikes crypto spam.",
            "words": "I dislike crypto spam",
        },
        {
            **base,
            **extra,
            "kind": "fact",
            "section": "facts",
            "line": "Backup card 4111-1111-1111-1111.",
            "words": "my backup card is 4111-1111-1111-1111",
        },
    ]


def test_is_trivial_message_skips_short_and_acknowledgements() -> None:
    assert is_trivial_message("ok")
    assert is_trivial_message("Thanks so much!")
    assert is_trivial_message("Sounds good, appreciate it.")
    assert not is_trivial_message(
        "From now on always send my morning brief as three concise bullet points."
    )


@pytest.mark.anyio
async def test_turn_memory_extractor_keeps_bounded_facts_and_blocks_forgotten_and_pci(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    conn = db.connect()
    try:
        now = 1_700_000_000.0
        sessions.create_session(conn, "s-turn", source="chat", model="fake-side", now=now)
        msg_id = sessions.add_message(
            conn,
            "s-turn",
            sessions.Message(
                "user",
                "From now on always send my morning brief in bullet points, I live in Austin, "
                "I dislike crypto spam, and my backup card is 4111-1111-1111-1111.",
            ),
            now=now,
        )
        tasks.begin(
            conn,
            session_id="s-turn",
            message_id=msg_id,
            instruction="test",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )
        rolodex_forgotten.keep_marker(conn, [topic_of("crypto spam")], now=now)

        transport = _FakeTransport(_sample_learnings(msg_id))
        extractor = TurnMemoryExtractor(
            conn,
            transport,  # pyright: ignore[reportArgumentType] - fake side-model transport for unit test
            one_offs=OneOffTasks(),
            clock=lambda: datetime.fromtimestamp(now, UTC),
        )
        counts = await extractor.extract_session("s-turn")
        assert counts["kept"] == 2
        assert len(transport.calls) == 1

        saved = "\n".join(
            [line.text for line in (read_lines("user") or ())]
            + [line.text for line in (read_lines("memory") or ())]
        )
        assert "bullet points" in saved
        assert "Austin" in saved
        assert "crypto" not in saved.lower()
        assert "4111" not in saved

        second = await extractor.extract_session("s-turn")
        assert second == {"skipped": 1}
        assert len(transport.calls) == 1
        assert MAX_TURN_LEARNINGS == 4
    finally:
        conn.close()


async def _drain() -> None:
    for _ in range(15):
        await asyncio.sleep(0)


@pytest.mark.anyio
async def test_on_turn_ended_runs_no_sqlite_queries_synchronously_and_extracts_in_background(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    conn = db.connect()
    one_offs = OneOffTasks()
    try:
        current_now = [1_700_000_000.0]
        sessions.create_session(
            conn, "s-async", source="chat", model="fake-side", now=current_now[0]
        )
        trivial_id = sessions.add_message(
            conn, "s-async", sessions.Message("user", "ok"), now=current_now[0]
        )
        tasks.begin(
            conn,
            session_id="s-async",
            message_id=trivial_id,
            instruction="ok",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=current_now[0],
        )

        transport = _FakeTransport([])
        extractor = TurnMemoryExtractor(
            conn,
            transport,  # pyright: ignore[reportArgumentType] - fake side-model transport for unit test
            one_offs=one_offs,
            clock=lambda: datetime.fromtimestamp(current_now[0], UTC),
        )

        sync_sql: list[str] = []
        conn.set_trace_callback(sync_sql.append)
        try:
            extractor.on_turn_ended("s-async")
        finally:
            conn.set_trace_callback(None)
        assert sync_sql == [], sync_sql
        await _drain()
        assert transport.calls == []

        current_now[0] += 1.0
        msg_id = sessions.add_message(
            conn,
            "s-async",
            sessions.Message(
                "user",
                "From now on always send my morning brief in bullet points and note "
                "I live in Austin.",
            ),
            now=current_now[0],
        )
        transport.learnings = _sample_learnings(msg_id)[:2]

        sync_sql.clear()
        conn.set_trace_callback(sync_sql.append)
        try:
            extractor.on_turn_ended("s-async")
        finally:
            conn.set_trace_callback(None)
        assert sync_sql == [], sync_sql

        await _drain()
        assert len(transport.calls) == 1
        saved = "\n".join(
            [line.text for line in (read_lines("user") or ())]
            + [line.text for line in (read_lines("memory") or ())]
        )
        assert "bullet points" in saved
        assert "Austin" in saved

        current_now[0] += COOLDOWN_SECONDS / 2
        sessions.add_message(
            conn,
            "s-async",
            sessions.Message(
                "user",
                "Also remember I always want weekly status summaries sent on Friday mornings.",
            ),
            now=current_now[0],
        )
        extractor.on_turn_ended("s-async")
        await _drain()
        assert len(transport.calls) == 1
    finally:
        await one_offs.aclose()
        conn.close()


@pytest.mark.anyio
async def test_on_turn_ended_extracts_current_session_when_older_sessions_exceed_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    conn = db.connect()
    one_offs = OneOffTasks()
    try:
        now = 1_700_000_000.0
        sessions.create_session(conn, "s-old", source="chat", model="fake-side", now=now)
        old_id = sessions.add_message(
            conn, "s-old", sessions.Message("user", "y" * 15_000), now=now
        )
        tasks.begin(
            conn,
            session_id="s-old",
            message_id=old_id,
            instruction="old",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )

        sessions.create_session(conn, "s-new", source="chat", model="fake-side", now=now + 1)
        new_id = sessions.add_message(
            conn,
            "s-new",
            sessions.Message(
                "user",
                "From now on always send my morning brief in bullet points.",
            ),
            now=now + 1,
        )
        tasks.begin(
            conn,
            session_id="s-new",
            message_id=new_id,
            instruction="new",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now + 1,
        )

        transport = _FakeTransport(_sample_learnings(new_id)[:1])
        extractor = TurnMemoryExtractor(
            conn,
            transport,  # pyright: ignore[reportArgumentType] - fake side-model transport for unit test
            one_offs=one_offs,
            clock=lambda: datetime.fromtimestamp(now + 2, UTC),
        )
        extractor.on_turn_ended("s-new")
        await _drain()

        assert len(transport.calls) == 1
        saved = "\n".join(line.text for line in (read_lines("memory") or ()))
        assert "bullet points" in saved
    finally:
        await one_offs.aclose()
        conn.close()
