"""Tests for Atlas Code loop recovery: truncated-response auto-continuation, automatic
CodeAdvisor loop-breaker escalation, and pre-compaction transcript JSONL archiving."""

import json
import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from atlas.harness import code_run
from atlas.harness.code_advisor import LOOP_ADVISOR_ESCALATION_NOTE
from atlas.harness.compression import Compressor, PreparedCompaction
from atlas.harness.control import RunControl
from atlas.harness.events import MessageComplete
from atlas.harness.loop import RunContext, run_turns
from atlas.harness.loop_guards import REFUSED_STEP
from atlas.harness.model_errors import ModelError
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport, StreamPart
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import (
    DisplayMetadata,
    Message,
    StoredMessage,
    ToolCall,
    active_history,
    add_message,
    create_session,
)
from atlas.tools.registry import ServiceContext, ToolContext
from atlas.tools.tool_context import RunContext as ToolRunContext
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def _setup_code_session(
    connection: sqlite3.Connection,
    session_id: str,
    workspace: Path,
    *,
    advisor_model: str | None = None,
    device_id: str | None = None,
) -> code_sessions.CodeSession:
    create_session(
        connection,
        session_id,
        source="chat",
        model="gpt-6-luna",
        now=NOW.timestamp(),
        surface="code",
    )
    return code_sessions.upsert(
        connection,
        code_sessions.CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            device_id=device_id,
            advisor_model=advisor_model,
            updated_at=NOW.timestamp(),
        ),
    )


def _make_run_context(
    connection: sqlite3.Connection,
    transport: OpenAITransport,
    session_id: str,
    *,
    kind: str = "code",
    ask_advisor: Callable[..., Any] | None = None,
) -> RunContext:
    compressor = Compressor(
        connection,
        transport,
        threshold_tokens=100_000,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "system prompt",
    )
    msg_id = add_message(connection, session_id, Message("user", "test"), now=NOW.timestamp())
    task = tasks.begin(
        connection,
        session_id=session_id,
        message_id=msg_id,
        instruction="test",
        trigger="chat",
        toolset="code" if kind == "code" else "chat",
        owner="test-worker",
        now=NOW.timestamp(),
    )
    tool_context = ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=connection,
        run_state=ToolRunContext(task=task),
        services=ServiceContext(ask_advisor=ask_advisor),
    )
    return RunContext(
        connection=connection,
        transport=transport,
        session_id=session_id,
        instructions="system prompt",
        tools=[],
        effort="high",
        clock=lambda: NOW,
        zone=None,
        tool_context=tool_context,
        control=RunControl(),
        compressor=compressor,
    )


class _ScriptedTransport:
    """Minimal transport yielding scripted `ModelReply` objects (including `truncated=True`)."""

    def __init__(self, replies: list[ModelReply]) -> None:
        self.model = "gpt-6-luna"
        self.reports_events = False
        self._replies = list(replies)
        self.requests: list[ModelRequest] = []

    def uses_background_model(self) -> bool:
        return False

    def uses_subagent_model(self) -> bool:
        return False

    def usable_tokens(self, _answer_tokens: int, _headroom: int) -> int:
        return 100_000

    async def stream(
        self, request: ModelRequest, *, heard: object = None
    ) -> AsyncIterator[StreamPart]:
        del heard
        self.requests.append(request)
        yield self._replies.pop(0)


def test_retry_truncated_response_nudges_once_for_code_runs_only(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    with closing(connect()) as connection:
        _setup_code_session(connection, "s-trunc", workspace)
        transport = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        code_ctx = _make_run_context(connection, transport, "s-trunc", kind="code")
        chat_ctx = _make_run_context(connection, transport, "s-trunc", kind="chat")

        truncated = ModelReply("gpt-6-luna", "Partial output...", truncated=True)
        normal = ModelReply("gpt-6-luna", "Done.", truncated=False)
        with_tools = ModelReply(
            "gpt-6-luna",
            "",
            tool_calls=[ToolCall("c1", "CodeRead", '{"path":"a.py"}')],
            truncated=True,
        )

        # Normal chat runs do not auto-continue via code_run.
        assert not code_run.retry_truncated_response(chat_ctx, truncated, skip=False)
        assert chat_ctx.empty_retry == ""

        # Non-truncated or tool-calling replies do not trigger continuation.
        assert not code_run.retry_truncated_response(code_ctx, normal, skip=False)
        assert not code_run.retry_truncated_response(code_ctx, with_tools, skip=False)

        # Truncated non-tool reply on a Code run sets the continuation nudge.
        assert code_run.retry_truncated_response(code_ctx, truncated, skip=False)
        assert code_ctx.empty_retry == code_run.TRUNCATED_RESPONSE_NUDGE

        # After 1 retry (`skip=True`), it does not nudge again.
        code_ctx.empty_retry = ""
        assert not code_run.retry_truncated_response(code_ctx, truncated, skip=True)
        assert code_ctx.empty_retry == ""


async def test_loop_auto_continues_once_when_code_reply_is_truncated(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    with closing(connect()) as connection:
        _setup_code_session(connection, "s-loop-trunc", workspace)
        add_message(
            connection,
            "s-loop-trunc",
            Message("user", "Write the complete migration."),
            now=NOW.timestamp(),
        )
        scripted = _ScriptedTransport(
            [
                ModelReply("gpt-6-luna", "Part 1...", truncated=True),
                ModelReply("gpt-6-luna", "Part 2 complete.", truncated=True),
            ]
        )
        run = _make_run_context(
            connection, cast(OpenAITransport, scripted), "s-loop-trunc", kind="code"
        )
        events = [event async for event in run_turns(run)]

    # Exactly two calls: initial truncated reply + 1 auto-continuation, then stops.
    assert len(scripted.requests) == 2
    second_messages = scripted.requests[1].history
    assert any(
        code_run.TRUNCATED_RESPONSE_NUDGE in (msg.api_content or msg.content)
        or any(code_run.TRUNCATED_RESPONSE_NUDGE in note.trusted for note in msg.notes)
        for msg in second_messages
    )
    completed = [event for event in events if isinstance(event, MessageComplete)]
    assert len(completed) == 1
    assert completed[0].text == "Part 2 complete."


async def test_maybe_escalate_to_advisor_injects_diagnosis_and_handles_edge_cases(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    asked: list[tuple[str, str]] = []

    async def fake_advisor(
        question: str, *, context_note: str = "", phase: str | None = None
    ) -> str:
        assert phase == "working"
        asked.append((question, context_note))
        return "Try inspecting the failing import path before editing again."

    async def failing_advisor(
        _question: str, *, context_note: str = "", phase: str | None = None
    ) -> str:
        del context_note, phase
        raise RuntimeError("advisor backend unreachable")

    with closing(connect()) as connection:
        _setup_code_session(connection, "s-adv", workspace, advisor_model="gpt-5.4")
        _setup_code_session(connection, "s-no-adv", workspace, advisor_model=None)
        transport = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )

        # Configured advisor_model + bound ask_advisor -> invokes advisor and injects reminder.
        run = _make_run_context(connection, transport, "s-adv", ask_advisor=fake_advisor)
        escalated = await code_run.maybe_escalate_to_advisor(
            run,
            tripped_tool="CodeEdit",
            reason="same failure 3 times",
            already_escalated=False,
        )
        assert escalated is True
        assert len(asked) == 1
        assert "CodeEdit" in asked[0][0]
        assert "[Automatic CodeAdvisor loop-breaker diagnosis]" in run.reminder
        assert "Try inspecting the failing import path before editing again." in run.reminder

        # Second escalation in same stretch is skipped.
        assert not await code_run.maybe_escalate_to_advisor(
            run, tripped_tool="CodeEdit", reason="again", already_escalated=True
        )
        assert len(asked) == 1

        # Unconfigured advisor_model on session -> skipped gracefully.
        run_no_model = _make_run_context(
            connection, transport, "s-no-adv", ask_advisor=fake_advisor
        )
        assert not await code_run.maybe_escalate_to_advisor(
            run_no_model, tripped_tool="CodeShell", reason="loop", already_escalated=False
        )
        assert run_no_model.reminder == ""

        # Missing ask_advisor binding -> skipped gracefully.
        run_no_port = _make_run_context(connection, transport, "s-adv", ask_advisor=None)
        assert not await code_run.maybe_escalate_to_advisor(
            run_no_port, tripped_tool="CodeShell", reason="loop", already_escalated=False
        )

        # Advisor exception -> caught cleanly, returns False without raising.
        run_failing = _make_run_context(connection, transport, "s-adv", ask_advisor=failing_advisor)
        assert not await code_run.maybe_escalate_to_advisor(
            run_failing, tripped_tool="CodeShell", reason="loop", already_escalated=False
        )
        assert run_failing.reminder == ""


async def test_maybe_escalate_round_detects_loop_guard_refusal_and_notes(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    calls: list[str] = []

    async def fake_advisor(
        question: str, *, context_note: str = "", phase: str | None = None
    ) -> str:
        del context_note, phase
        calls.append(question)
        return "Run pytest on a single module to isolate the failure."

    with closing(connect()) as connection:
        _setup_code_session(connection, "s-round", workspace, advisor_model="gpt-5.4")
        add_message(
            connection,
            "s-round",
            Message(
                "tool",
                json.dumps({"error": "Blocked CodeShell: failed 3 times"}),
                tool_call_id="call-1",
                tool_name="CodeShell",
                display_metadata=DisplayMetadata(ok=False, summary=REFUSED_STEP),
            ),
            now=NOW.timestamp(),
        )
        transport = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        run = _make_run_context(connection, transport, "s-round", ask_advisor=fake_advisor)
        reply = ModelReply(
            "gpt-6-luna",
            "",
            tool_calls=[ToolCall("call-1", "CodeShell", '{"command":"pytest"}')],
        )
        assert await code_run.maybe_escalate_round(run, reply, already_escalated=False)
        assert len(calls) == 1
        assert "CodeShell" in calls[0]
        assert "Run pytest on a single module" in run.reminder

        # Also verify detection of an atlas_note warning on a tool result.
        add_message(
            connection,
            "s-round",
            Message(
                "tool",
                f"same output\n\n[Atlas note: CodeRead returned same result 2 times. "
                f"{LOOP_ADVISOR_ESCALATION_NOTE}]",
                tool_call_id="call-2",
                tool_name="CodeRead",
                display_metadata=DisplayMetadata(ok=True, summary="Read file"),
            ),
            now=NOW.timestamp() + 1,
        )
        reply2 = ModelReply(
            "gpt-6-luna",
            "",
            tool_calls=[ToolCall("call-2", "CodeRead", '{"path":"x.py"}')],
        )
        run.reminder = ""
        assert await code_run.maybe_escalate_round(run, reply2, already_escalated=False)
        assert len(calls) == 2
        assert "CodeRead" in calls[1]


def test_archive_compacted_segment_writes_sequential_jsonl_and_skips_remote_or_non_code(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    messages = [
        StoredMessage(1, Message("user", "Inspect auth module")),
        StoredMessage(
            2,
            Message(
                "assistant",
                "Reading auth.py",
                tool_calls=[ToolCall("c1", "CodeRead", '{"path":"auth.py"}')],
            ),
        ),
        StoredMessage(
            3,
            Message("tool", "def login(): pass", tool_call_id="c1", tool_name="CodeRead"),
        ),
    ]

    with closing(connect()) as connection:
        _setup_code_session(connection, "s-local", workspace)
        _setup_code_session(connection, "s-remote", workspace, device_id="dev-laptop-1")
        create_session(connection, "s-chat", source="chat", model="gpt-6-luna", now=NOW.timestamp())

        # First and second archives create sequential segment-001.jsonl and segment-002.jsonl.
        first = code_run.archive_compacted_segment(connection, "s-local", messages)
        second = code_run.archive_compacted_segment(connection, "s-local", messages[:1])
        assert first == ".atlas-code/transcripts/segment-001.jsonl"
        assert second == ".atlas-code/transcripts/segment-002.jsonl"

        lines = (workspace / first).read_text(encoding="utf-8").splitlines()
        assert len(lines) == 3
        parsed = [json.loads(line) for line in lines]
        assert [row["id"] for row in parsed] == [1, 2, 3]
        assert parsed[1]["tool_calls"][0]["name"] == "CodeRead"
        assert parsed[2]["tool_name"] == "CodeRead"

        # Remote Code sessions and normal chat sessions are skipped.
        assert code_run.archive_compacted_segment(connection, "s-remote", messages) is None
        assert code_run.archive_compacted_segment(connection, "s-chat", messages) is None

        # Non-directory workspace_root is skipped gracefully.
        _setup_code_session(connection, "s-missing", tmp_path / "does-not-exist")
        assert code_run.archive_compacted_segment(connection, "s-missing", messages) is None


def test_compressor_apply_prepared_rejects_truncated_and_records_archive_path(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    with closing(connect()) as connection:
        _setup_code_session(connection, "s-compact", workspace)
        add_message(connection, "s-compact", Message("user", "Task 1"), now=NOW.timestamp())
        add_message(
            connection,
            "s-compact",
            Message("assistant", "First step done."),
            now=NOW.timestamp() + 1,
        )
        add_message(
            connection,
            "s-compact",
            Message("user", "Continue with step 2."),
            now=NOW.timestamp() + 2,
        )

        transport = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        compressor = Compressor(
            connection,
            transport,
            threshold_tokens=1_000,
            effort="high",
            clock=lambda: NOW,
            rebuild_prompt=lambda _sid: "rebuilt prompt",
        )
        plan = compressor.plan("s-compact", overflowed=True)
        assert plan is not None

        # Truncated summary reply is rejected and original history is retained without archiving.
        truncated_prepared = PreparedCompaction(
            plan=plan,
            reply=ModelReply("gpt-6-luna", "Half-written summary...", truncated=True),
            boundary="b-trunc",
            started=0.0,
        )
        with pytest.raises(ModelError, match="Compression summary was truncated"):
            compressor.apply_prepared("s-compact", truncated_prepared)
        assert not (workspace / ".atlas-code" / "transcripts").exists()
        assert len(active_history(connection, "s-compact")) == 3

        # Valid summary reply archives dropped messages and appends the archive path note.
        valid_prepared = PreparedCompaction(
            plan=plan,
            reply=ModelReply("gpt-6-luna", "## Summary\nCompleted Task 1 cleanly."),
            boundary="b-ok",
            started=0.0,
        )
        result = compressor.apply_prepared("s-compact", valid_prepared)
        assert result is not None
        archive_file = workspace / ".atlas-code" / "transcripts" / "segment-001.jsonl"
        assert archive_file.is_file()

        history = active_history(connection, "s-compact")
        summary_msg = history[0].message
        assert summary_msg.summary is True
        expected_note = (
            "Full pre-compaction transcript archived at .atlas-code/transcripts/segment-001.jsonl "
            "(inspect with CodeRead if exact earlier output is needed)."
        )
        assert expected_note in summary_msg.content
        assert summary_msg.api_content is not None
        assert expected_note in summary_msg.api_content
