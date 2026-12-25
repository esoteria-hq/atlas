"""Tests for deterministic coding-aware auto-compaction in Atlas Code sessions."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from atlas.harness import code_compaction
from atlas.harness.compression import Compressor
from atlas.harness.compression_text import CODE_SUMMARY_RETENTION, SUMMARIZER_INSTRUCTIONS
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.store import code_sessions, task_todos, tasks
from atlas.store.db import connect
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.frozen_prompts import freeze_system_prompt
from atlas.store.sessions import (
    Message,
    StoredMessage,
    ToolCall,
    active_history,
    add_message,
    create_session,
    model_task_context,
)

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)


class _FakeTransport:
    model = "gpt-6-luna"

    def __init__(self, reply_text: str = "## Active task\nShip auth fix.") -> None:
        self.reply_text = reply_text
        self.requests: list[ModelRequest] = []

    def usable_tokens(self, _answer: int, _reasoning: int) -> int:
        return 1_000_000

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        return ModelReply(self.model, self.reply_text)


@pytest.fixture
def connection(isolated_home: Path) -> Iterator[sqlite3.Connection]:
    del isolated_home
    with closing(connect()) as opened:
        yield opened


def _setup_code_session(
    connection: sqlite3.Connection,
    session_id: str,
    workspace: Path,
    *,
    branch: str = "feat/auth",
    approval_mode: code_sessions.CodeApprovalMode = "ask",
) -> None:
    create_session(
        connection,
        session_id,
        source="chat",
        model="gpt-6-luna",
        now=NOW.timestamp(),
        surface="code",
    )
    freeze_system_prompt(connection, session_id, "frozen code prompt")
    code_sessions.upsert(
        connection,
        code_sessions.CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            branch=branch,
            approval_mode=approval_mode,
            updated_at=NOW.timestamp(),
        ),
    )


def test_non_code_session_produces_no_coding_state(connection: sqlite3.Connection) -> None:
    create_session(connection, "s-chat", source="chat", model="gpt-6-luna", now=NOW.timestamp())
    msg = StoredMessage(1, Message("user", "Draft an email to Alice."))
    assert code_compaction.build_coding_state(connection, "s-chat", [msg]) == ""
    assert code_compaction.prompt_context(connection, "s-chat", [msg]) == ""


def _sample_compacted_span() -> list[StoredMessage]:
    return [
        StoredMessage(1, Message("user", "Fix token refresh bug.")),
        StoredMessage(
            2,
            Message(
                "assistant",
                "Inspecting auth.",
                tool_calls=[
                    ToolCall("r1", "CodeRead", json.dumps({"path": "atlas/auth.py"})),
                    ToolCall("e1", "CodeEdit", json.dumps({"path": "atlas/auth.py"})),
                    ToolCall("w1", "CodeWrite", json.dumps({"path": "tests/test_auth.py"})),
                    ToolCall("e2", "CodeEdit", json.dumps({"path": "atlas/auth.py"})),
                    ToolCall(
                        "s1", "CodeShell", json.dumps({"command": "pytest tests/test_auth.py"})
                    ),
                    ToolCall(
                        "s2", "CodeShell", json.dumps({"command": "ruff check atlas/auth.py"})
                    ),
                ],
            ),
        ),
        StoredMessage(
            3,
            Message(
                "tool",
                json.dumps({"exit_code": 1, "output": "1 failed"}),
                tool_call_id="s1",
                tool_name="CodeShell",
            ),
        ),
        StoredMessage(
            4,
            Message(
                "tool",
                json.dumps({"exit_code": 0, "output": "All checks passed"}),
                tool_call_id="s2",
                tool_name="CodeShell",
            ),
        ),
        StoredMessage(
            5,
            Message(
                "user",
                "Actually keep the legacy fallback path untouched.",
                display_metadata=DisplayMetadata(interrupted=True),
            ),
        ),
    ]


def test_coding_state_captures_workspace_todos_files_shells_and_corrections(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _setup_code_session(connection, "s-code", workspace)
    msg_id = add_message(
        connection, "s-code", Message("user", "Fix token refresh bug."), now=NOW.timestamp()
    )
    task = tasks.begin(
        connection,
        session_id="s-code",
        message_id=msg_id,
        instruction="Fix token refresh bug.",
        trigger="chat",
        toolset="code",
        owner="owner-1",
        now=NOW.timestamp(),
    )
    items = [
        {"id": "1", "text": "Update refresh handler", "status": "completed", "note": ""},
        {"id": "2", "text": "Add regression test", "status": "in_progress", "note": ""},
        {"id": "3", "text": "Run check changed", "status": "pending", "note": ""},
    ]
    connection.execute(
        "INSERT INTO task_todos (task_id,revision,items_json,updated_at) VALUES (?,?,?,?)",
        (task.id, 1, json.dumps(items), NOW.timestamp()),
    )
    connection.commit()

    token = model_task_context.set(task.id)
    try:
        state = code_compaction.build_coding_state(
            connection,
            "s-code",
            _sample_compacted_span(),
            code_compaction.CompactionContext(
                instruction="Fix token refresh bug.",
                rep_directions=("Fix token refresh bug.", "Use UTC timestamps only."),
            ),
        )
    finally:
        model_task_context.reset(token)

    assert state.startswith(code_compaction.CODING_STATE_OPEN)
    assert state.endswith(code_compaction.CODING_STATE_CLOSE)
    assert len(state) <= code_compaction.MAX_SNAPSHOT_CHARS
    assert f"workspace={workspace}" in state
    assert "branch=feat/auth" in state
    assert "mode=ask" in state
    assert "Active task: Fix token refresh bug." in state
    assert "[in_progress] Add regression test" in state
    assert "[pending] Run check changed" in state
    assert "(1 completed)" in state
    assert state.count("`atlas/auth.py`") == 2
    assert "`tests/test_auth.py`" in state
    assert "`pytest tests/test_auth.py` -> FAIL (exit 1)" in state
    assert "`ruff check atlas/auth.py` -> PASS (exit 0)" in state
    assert "Actually keep the legacy fallback path untouched." in state
    assert "Use UTC timestamps only." in state
    assert task_todos.page(connection, task.id).total == 3


def test_coding_state_redacts_secrets_and_enforces_size_cap(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _setup_code_session(connection, "s-bound", workspace)
    secret = "sk-proj-AbCdEf1234567890GhIjKlMnOpQr"
    calls = [
        ToolCall(
            f"e{i}", "CodeEdit", json.dumps({"path": f"src/module_{i:02d}_" + "a" * 80 + ".py"})
        )
        for i in range(30)
    ]
    calls.append(
        ToolCall("sh1", "CodeShell", json.dumps({"command": f"OPENAI_API_KEY={secret} pytest -q"}))
    )
    compacted = [
        StoredMessage(1, Message("user", "Refactor modules.")),
        StoredMessage(2, Message("assistant", "Editing.", tool_calls=calls)),
        StoredMessage(
            3,
            Message(
                "tool",
                json.dumps({"timed_out": True, "output": ""}),
                tool_call_id="sh1",
                tool_name="CodeShell",
            ),
        ),
        StoredMessage(
            4,
            Message(
                "user",
                f"Never log token {secret} in tests " + "x" * 300,
                display_metadata=DisplayMetadata(out_of_band=True),
            ),
        ),
    ]

    state = code_compaction.build_coding_state(connection, "s-bound", compacted)

    assert secret not in state
    assert state.startswith(code_compaction.CODING_STATE_OPEN)
    assert state.endswith(code_compaction.CODING_STATE_CLOSE)
    assert len(state) <= code_compaction.MAX_SNAPSHOT_CHARS


def test_coding_state_carries_forward_across_multiple_compactions(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _setup_code_session(connection, "s-multi", workspace)

    first_span = [
        StoredMessage(1, Message("user", "Build feature X.")),
        StoredMessage(
            2,
            Message(
                "assistant",
                "Step 1",
                tool_calls=[
                    ToolCall("e1", "CodeEdit", json.dumps({"path": "atlas/first.py"})),
                    ToolCall(
                        "s1", "CodeShell", json.dumps({"command": "pytest tests/test_first.py"})
                    ),
                ],
            ),
        ),
        StoredMessage(
            3,
            Message(
                "tool",
                json.dumps({"exit_code": 0}),
                tool_call_id="s1",
                tool_name="CodeShell",
            ),
        ),
        StoredMessage(4, Message("user", "Do not touch legacy_api.py.")),
    ]
    first_state = code_compaction.build_coding_state(
        connection,
        "s-multi",
        first_span,
        code_compaction.CompactionContext(instruction="Build feature X."),
    )
    prev_summary = StoredMessage(
        10, Message("user", f"## Summary\nDone step 1.\n\n{first_state}", summary=True)
    )

    second_span = [
        StoredMessage(
            11,
            Message(
                "assistant",
                "Step 2",
                tool_calls=[ToolCall("e2", "CodeWrite", json.dumps({"path": "atlas/second.py"}))],
            ),
        ),
    ]
    second_state = code_compaction.build_coding_state(
        connection,
        "s-multi",
        second_span,
        code_compaction.CompactionContext(
            previous_summary=prev_summary,
            instruction="Build feature X.",
        ),
    )

    assert "`atlas/first.py`" in second_state
    assert "`atlas/second.py`" in second_state
    assert "`pytest tests/test_first.py` -> PASS (exit 0)" in second_state
    assert "Do not touch legacy_api.py." in second_state
    assert second_state.count(code_compaction.CODING_STATE_OPEN) == 1


async def test_compressor_injects_coding_instructions_and_appends_footer_without_extra_llm_calls(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _setup_code_session(connection, "s-comp", workspace)
    add_message(connection, "s-comp", Message("user", "Implement parser fix."), now=NOW.timestamp())
    add_message(
        connection,
        "s-comp",
        Message(
            "assistant",
            "Editing parser.",
            tool_calls=[
                ToolCall("e1", "CodeEdit", json.dumps({"path": "atlas/parser.py"})),
                ToolCall("s1", "CodeShell", json.dumps({"command": "pytest tests/test_parser.py"})),
            ],
        ),
        now=NOW.timestamp() + 1,
    )
    add_message(
        connection,
        "s-comp",
        Message(
            "tool",
            json.dumps({"exit_code": 0}),
            tool_call_id="s1",
            tool_name="CodeShell",
        ),
        now=NOW.timestamp() + 2,
    )
    add_message(
        connection,
        "s-comp",
        Message("user", "Keep going with edge cases."),
        now=NOW.timestamp() + 3,
    )

    transport = _FakeTransport(
        "## Active task\nImplement parser fix.\n\n"
        "<coding_session_state>\nstale echo\n</coding_session_state>"
    )
    compressor = Compressor(
        connection,
        cast(OpenAITransport, transport),
        threshold_tokens=1_000,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "rebuilt prompt",
    )
    plan = compressor.plan("s-comp", overflowed=True)
    assert plan is not None

    prepared = await compressor.prepare("s-comp", plan, reuse_prefix=False)
    assert prepared is not None
    assert len(transport.requests) == 1
    assert CODE_SUMMARY_RETENTION in transport.requests[0].instructions
    assert SUMMARIZER_INSTRUCTIONS in transport.requests[0].instructions
    assert code_compaction.CODING_STATE_OPEN in transport.requests[0].history[0].content

    applied = compressor.apply_prepared("s-comp", prepared)
    assert applied is not None
    assert len(transport.requests) == 1

    history = active_history(connection, "s-comp")
    summary_msg = history[0].message
    assert summary_msg.summary is True
    assert summary_msg.content.count(code_compaction.CODING_STATE_OPEN) == 1
    assert "stale echo" not in summary_msg.content
    assert "`atlas/parser.py`" in summary_msg.content
    assert "`pytest tests/test_parser.py` -> PASS (exit 0)" in summary_msg.content
    assert ".atlas-code/transcripts/segment-001.jsonl" in summary_msg.content
    assert summary_msg.api_content is not None
    assert code_compaction.CODING_STATE_OPEN in summary_msg.api_content
