"""Tests for cache-layout, relay passthrough, prefix-reuse compaction, and frozen-tools GC fixes."""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.api.model_relay import _MESSAGES_PASSED
from atlas.harness.compression import CompressionPlan, Compressor
from atlas.harness.messages_transport import messages_request
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.store.db import connect
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
)
from atlas.store.reactions import addressed
from atlas.store.sessions import (
    DisplayMetadata,
    Message,
    StoredMessage,
    add_message,
    create_session,
)
from atlas.store.sessions import ToolCall as StoredCall

pytestmark = pytest.mark.anyio


def test_model_relay_passes_messages_cache_control_and_output_config() -> None:
    assert "cache_control" in _MESSAGES_PASSED
    assert "output_config" in _MESSAGES_PASSED


def test_openrouter_messages_request_marks_explicit_history_breakpoint() -> None:
    body: dict[str, Any] = {
        "model": "claude-sonnet-5-5",
        "max_output_tokens": 1024,
        "instructions": "You are Atlas.",
        "input": [
            {"type": "message", "role": "user", "content": "Hello"},
            {"type": "message", "role": "assistant", "content": "Hi"},
            {"type": "message", "role": "user", "content": "Check my inbox"},
        ],
    }

    direct = messages_request(body, effort="medium", summaries=False)
    routed = messages_request(body, effort="medium", summaries=False, openrouter=True)
    explicit = messages_request(
        body, effort="medium", summaries=False, explicit_history_breakpoint=True
    )

    assert "cache_control" not in direct["messages"][-1]["content"][-1]
    assert routed["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert explicit["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert "provider" not in explicit


def test_freeze_tools_drops_unreferenced_replaced_hash(isolated_home: Path) -> None:
    with closing(connect()) as db:
        create_session(db, "s-gc", source="chat", model="gpt-6-luna", now=1.0)
        freeze_tools(db, "s-gc", [{"type": "function", "name": "Read", "parameters": {}}])
        first_count = db.execute("SELECT count(*) FROM frozen_texts").fetchone()[0]
        assert first_count == 1
        freeze_tools(db, "s-gc", [{"type": "function", "name": "WriteFile", "parameters": {}}])
        second_count = db.execute("SELECT count(*) FROM frozen_texts").fetchone()[0]
        assert second_count == 1


class _CapturingTransport(OpenAITransport):
    def __init__(self) -> None:
        super().__init__(None, model="gpt-6-luna", profile="dana")
        self.captured: list[ModelRequest] = []

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.captured.append(request)
        return ModelReply(self.model, "## Active task\nCheck inbox.")


async def test_prefix_reuse_compaction_matches_live_chat_prefix(isolated_home: Path) -> None:
    tools = [
        {
            "type": "function",
            "name": "SendToUser",
            "description": "Reply to the user.",
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "type": "function",
            "name": "Skill",
            "description": "Load a skill.",
            "parameters": {"type": "object", "properties": {}},
        },
    ]
    catalog = [
        *tools,
        {
            "type": "function",
            "name": "ListCanvases",
            "description": "List saved canvases.",
            "parameters": {"type": "object", "properties": {}},
        },
    ]
    with closing(connect()) as db:
        create_session(db, "s-chat", source="chat", model="gpt-6-luna", now=1.0)
        freeze_system_prompt(db, "s-chat", "You are Atlas.")
        freeze_tools(db, "s-chat", tools)
        freeze_tool_catalog(db, "s-chat", catalog)

        m1 = add_message(db, "s-chat", Message("user", "Check canvases"), now=2.0)
        m2 = add_message(
            db,
            "s-chat",
            Message("assistant", "", tool_calls=[StoredCall("c1", "Skill", '{"name":"x"}')]),
            now=3.0,
        )
        m3 = add_message(
            db,
            "s-chat",
            Message(
                "tool",
                '{"name": "x", "disclosed_tools": ["ListCanvases"]}',
                tool_call_id="c1",
                tool_name="Skill",
                display_metadata=DisplayMetadata(ok=True),
            ),
            now=4.0,
        )
        stored = [
            StoredMessage(m1, Message("user", "Check canvases")),
            StoredMessage(
                m2,
                Message("assistant", "", tool_calls=[StoredCall("c1", "Skill", '{"name":"x"}')]),
            ),
            StoredMessage(
                m3,
                Message(
                    "tool",
                    '{"name": "x", "disclosed_tools": ["ListCanvases"]}',
                    tool_call_id="c1",
                    tool_name="Skill",
                    display_metadata=DisplayMetadata(ok=True),
                ),
            ),
        ]
        plan = CompressionPlan(
            previous_summary=None,
            compacted=stored,
            revision=None,
            trigger="early",
            input_tokens=50_000,
            limit=40_000,
        )
        transport = _CapturingTransport()
        compressor = Compressor(
            db,
            transport,
            threshold_tokens=40_000,
            effort="low",
            clock=lambda: datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
            rebuild_prompt=lambda _: "You are Atlas.",
        )

        await compressor._summarize_reusing_prefix("s-chat", plan)

    assert len(transport.captured) == 1
    sent = transport.captured[0]
    assert sent.history[0].api_content == addressed(m1, "Check canvases")
    assert any(
        note.trusted.startswith("[DISCLOSED TOOLS]") for msg in sent.history for note in msg.notes
    )
