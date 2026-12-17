"""Tests for bounded post-turn memory extractor respecting forget.py and PCI scrubbing."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas.forgotten_topics import topic_of
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.harness.turn_memory import (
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
