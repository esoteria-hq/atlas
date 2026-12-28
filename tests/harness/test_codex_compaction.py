"""Codex compaction cap, turn/start length-refusal overflow recovery, and stale note pruning."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from atlas.harness.compression import Compressor
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.harness.request_size import input_tokens
from atlas.store.db import connect
from atlas.store.sessions import (
    Message,
    StoredNote,
    ToolCall,
    active_history,
    add_message,
    add_note,
    create_session,
)

NOW = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)


class _NoCallTransport:
    model = "deepseek-flash"

    def __init__(self, usable: int = 900_000) -> None:
        self._usable = usable
        self.calls: list[ModelRequest] = []

    def usable_tokens(self, _answer: int, _reasoning: int) -> int:
        return self._usable

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.calls.append(request)
        raise AssertionError("try_prune should not call the model")


@pytest.fixture
def database(isolated_home: Path) -> Iterator[sqlite3.Connection]:
    del isolated_home
    with closing(connect()) as opened:
        yield opened


def _request_for(connection: sqlite3.Connection, session_id: str) -> ModelRequest:
    history = [stored.message for stored in active_history(connection, session_id)]
    return ModelRequest(
        "You are Atlas.",
        history,
        "high",
        16_000,
        cache_scope=session_id,
        runs_own=True,
    )


def test_try_prune_strips_stale_stored_notes_and_duplicate_skill_loads_keeping_tail(
    database: sqlite3.Connection,
) -> None:
    session_id = "prune-notes-and-skills"
    create_session(database, session_id, source="chat", model="deepseek-flash", now=NOW.timestamp())
    skill_body = '{"name": "about-atlas", "body": "' + ("instructions " * 800) + '"}'
    stale_note = StoredNote(
        evidence="## Session context\n" + ("old task note detail\n" * 600),
        trusted="Current time: old\n" + ("old guidance\n" * 200),
    )
    fresh_note = StoredNote(
        evidence="## Session context\nLatest fresh task state.",
        trusted="Current time: now",
    )

    older_ids: list[int] = []
    for n in range(4):
        user_id = add_message(database, session_id, Message("user", f"Turn {n}"), now=n * 3)
        add_note(database, user_id, stale_note, now=n * 3)
        call_id = f"skill_call_{n}"
        asst_id = add_message(
            database,
            session_id,
            Message(
                "assistant", "", tool_calls=[ToolCall(call_id, "Skill", '{"name":"about-atlas"}')]
            ),
            now=n * 3 + 1,
        )
        tool_id = add_message(
            database,
            session_id,
            Message("tool", skill_body, tool_call_id=call_id, tool_name="Skill"),
            now=n * 3 + 2,
        )
        older_ids.extend([user_id, asst_id, tool_id])

    tail_user_id = add_message(database, session_id, Message("user", "Latest question"), now=100)
    add_note(database, tail_user_id, fresh_note, now=100)
    tail_asst_id = add_message(
        database,
        session_id,
        Message(
            "assistant",
            "",
            tool_calls=[ToolCall("skill_call_tail", "Skill", '{"name":"about-atlas"}')],
        ),
        now=101,
    )
    tail_tool_id = add_message(
        database,
        session_id,
        Message("tool", skill_body, tool_call_id="skill_call_tail", tool_name="Skill"),
        now=102,
    )
    del tail_asst_id

    before_request = _request_for(database, session_id)
    before_tokens = input_tokens(before_request)
    transport = _NoCallTransport()
    compressor = Compressor(
        database,
        cast(OpenAITransport, transport),
        threshold_tokens=before_tokens - 10,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "prompt",
    )

    plan = compressor.plan(session_id, request=before_request)
    assert plan is not None
    assert compressor.try_prune(session_id, plan) is True
    assert transport.calls == []

    after_history = {stored.id: stored.message for stored in active_history(database, session_id)}
    for old_id in older_ids:
        assert after_history[old_id].notes == ()
    assert after_history[tail_user_id].notes == (fresh_note,)

    for n in range(4):
        old_tool = after_history[older_ids[n * 3 + 2]]
        assert old_tool.api_content == "Same output as the later call skill_call_tail."
    assert after_history[tail_tool_id].api_content is None
    assert after_history[tail_tool_id].content == skill_body

    after_tokens = input_tokens(_request_for(database, session_id))
    assert after_tokens < before_tokens // 2


def test_try_prune_strips_stale_stored_notes_even_without_tool_outputs(
    database: sqlite3.Connection,
) -> None:
    session_id = "prune-notes-only"
    create_session(database, session_id, source="chat", model="deepseek-flash", now=NOW.timestamp())
    stale_note = StoredNote(
        evidence="## Task note\n" + ("historical note line\n" * 800),
        trusted="Trusted guidance\n" + ("guidance line\n" * 200),
    )
    fresh_note = StoredNote(evidence="Fresh tail evidence", trusted="Fresh tail trusted")

    older_user_ids: list[int] = []
    for n in range(5):
        uid = add_message(database, session_id, Message("user", f"Hello {n}"), now=n * 2)
        add_note(database, uid, stale_note, now=n * 2)
        older_user_ids.append(uid)
        add_message(database, session_id, Message("assistant", f"Reply {n}"), now=n * 2 + 1)

    tail_uid = add_message(database, session_id, Message("user", "Current turn"), now=100)
    add_note(database, tail_uid, fresh_note, now=100)

    before_request = _request_for(database, session_id)
    before_tokens = input_tokens(before_request)
    compressor = Compressor(
        database,
        cast(OpenAITransport, _NoCallTransport()),
        threshold_tokens=before_tokens - 10,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "prompt",
    )

    plan = compressor.plan(session_id, request=before_request)
    assert plan is not None
    assert compressor.try_prune(session_id, plan) is True

    after_history = {stored.id: stored.message for stored in active_history(database, session_id)}
    for uid in older_user_ids:
        assert after_history[uid].notes == ()
    assert after_history[tail_uid].notes == (fresh_note,)
    assert input_tokens(_request_for(database, session_id)) < before_tokens // 2


def test_compressor_plan_respects_explicit_cap_without_changing_default_threshold(
    database: sqlite3.Connection,
) -> None:
    session_id = "cap-vs-default"
    create_session(database, session_id, source="chat", model="deepseek-flash", now=NOW.timestamp())
    for n in range(6):
        add_message(database, session_id, Message("user", f"Turn {n} " + "a" * 4_000), now=n * 2)
        add_message(
            database, session_id, Message("assistant", f"Reply {n} " + "b" * 4_000), now=n * 2 + 1
        )
    add_message(database, session_id, Message("user", "Latest"), now=100)

    req = _request_for(database, session_id)
    estimated = input_tokens(req)
    assert estimated < 600_000
    compressor = Compressor(
        database,
        cast(OpenAITransport, _NoCallTransport(usable=900_000)),
        threshold_tokens=600_000,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "prompt",
    )

    # Without an explicit cap, API-mode DeepSeek (600K threshold) does not trigger.
    assert compressor.plan(session_id, request=req) is None
    assert compressor.plan_early(session_id, request=req) is None

    # With an explicit cap at/below estimated tokens, plan triggers with limit == cap.
    capped_plan = compressor.plan(session_id, request=req, cap=estimated - 10)
    assert capped_plan is not None
    assert capped_plan.limit == estimated - 10

    # Early compaction also honors the explicit cap (70% .. 100%).
    early_cap = int(estimated / 0.8)
    early_plan = compressor.plan_early(session_id, request=req, cap=early_cap)
    assert early_plan is not None
    assert early_plan.limit == early_cap


def test_is_input_length_error_matches_length_refusals_only() -> None:
    from atlas.harness.codex_app_server import CodexBroke
    from atlas.harness.codex_compaction import is_input_length_error

    assert is_input_length_error(
        CodexBroke(
            "Codex refused turn/start: Input exceeds the maximum length of 1048576 characters."
        )
    )
    assert is_input_length_error(CodexBroke("Codex refused turn/start: input_too_large"))
    assert is_input_length_error(CodexBroke("Codex refused turn/start: context_length_exceeded"))
    assert not is_input_length_error(CodexBroke("Codex subprocess exited unexpectedly"))
    assert not is_input_length_error(CodexBroke("Codex refused turn/start: rate limit exceeded"))


def test_first_message_chars_counts_base64_pictures_and_wire_framing() -> None:
    import json

    from atlas.harness import codex_compaction, codex_wire
    from atlas.harness.claude_history import first_message

    measure = codex_compaction._first_message_chars  # pyright: ignore[reportPrivateUsage] - direct unit check of Codex wire char accounting
    payload = "A" * 50_000
    items: list[dict[str, object]] = [
        {
            "type": "message",
            "role": "user",
            "content": [
                {"type": "input_text", "text": "See attached screenshot."},
                {"type": "input_image", "image_url": f"data:image/png;base64,{payload}"},
            ],
        }
    ]
    opening = codex_wire.opening()
    expected = len(
        json.dumps(codex_wire.turn_inputs(first_message(items, opening)), ensure_ascii=False)
    )
    measured = measure(items, opening)
    assert measured > len(payload)
    assert measured == expected
