"""Atlas Code's live step detail: a shell command's output streamed while it runs, each step's
structured outcome live and in session.history alike, the model's whole thinking, the words its
steps show, and the four-minute cap on a command."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.api.contracts.code_tools import CODE_SHELL_MAX_SECONDS
from atlas.api.contracts.events import CodeTaskDetail
from atlas.api.contracts.stored_sessions import HistoryToolStep
from atlas.api.history import history_messages
from atlas.api.inflight_reply import STEP_OUTPUT_CHARS, THOUGHTS_KEPT, InflightReply
from atlas.api.live_sessions import LiveSessions
from atlas.api.run_payloads import payload
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import tool_call
from atlas.harness.agent import Agent, Run
from atlas.harness.code_step_detail import OUTPUT_CHARS, extract_code_detail
from atlas.harness.control import RunControl
from atlas.harness.events import (
    MessageComplete,
    RunEvent,
    Thinking,
    ToolComplete,
    ToolOutputDelta,
    ToolStart,
)
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, sessions
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers
from atlas.tools import code_shell_tools
from atlas.tools.code_local_shell import ShellRunOptions, run_shell
from atlas.tools.code_shell_tools import code_shell
from atlas.tools.registry import ToolContext, ToolOutcome
from atlas.tools.step_words import step_words
from atlas.tools.tool_context import RunContext
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 18, 10, 30, tzinfo=UTC)


def _model_config() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="gpt-6-luna",
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="high",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )


def _bind(connection: Any, session_id: str, workspace: Path) -> None:
    sessions.create_session(
        connection,
        session_id,
        source="chat",
        model="gpt-6-luna",
        now=NOW.timestamp(),
        surface="code",
    )
    code_sessions.upsert(
        connection,
        code_sessions.CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            approval_mode="auto",
            advisor_model="gpt-5.6-luna",
            updated_at=NOW.timestamp(),
        ),
    )


# -- Structured outcomes -------------------------------------------------------------------------


def test_edit_write_shell_advisor_read_and_search_outcomes_read_as_code_step_detail() -> None:
    edit = {"path": "a.py", "diff": "-x\n+y", "added": 1, "removed": 1, "strategy": "hashline"}
    assert extract_code_detail("CodeEdit", json.dumps(edit)) == {
        "kind": "edit",
        "path": "a.py",
        "diff": "-x\n+y",
        "added": 1,
        "removed": 1,
    }
    write = {"path": "b.py", "diff": "+z", "added": 1, "removed": 0, "created": True}
    assert extract_code_detail("CodeWrite", json.dumps(write)) == {"kind": "write", **write}
    shell = {
        "job_id": None,
        "running": False,
        "exit_code": 2,
        "output": "boom\n",
        "timed_out": False,
        "truncated": False,
        "sandboxed": False,
        "spilled_path": None,
        "safety": "read_only",
        "untrusted": "from others",
        "atlas_note": "a guardrail's note",
    }
    assert extract_code_detail("CodeShell", json.dumps(shell)) == {
        "kind": "shell",
        "exit_code": 2,
        "running": False,
        "timed_out": False,
        "sandboxed": False,
        "output": "boom\n",
    }
    advice = {"guidance": "Check the off-by-one.", "message": "Consulted the reviewer advisor."}
    assert extract_code_detail("CodeAdvisor", json.dumps(advice)) == {
        "kind": "advisor",
        "output": "Check the off-by-one.",
    }
    read = {"path": "a.py", "content": "1:ab|x", "total_lines": 1, "start_line": 1}
    assert extract_code_detail("CodeRead", json.dumps(read)) == {"kind": "read", "path": "a.py"}
    grep: dict[str, Any] = {
        "matches": [],
        "total_matches": 7,
        "truncated": False,
        "spilled_path": "/tmp/s",
    }
    assert extract_code_detail("CodeGrep", json.dumps(grep)) == {
        "kind": "search",
        "match_count": 7,
        "spilled_path": "/tmp/s",
    }
    glob = {"files": ["a.py"], "total_files": 1, "truncated": False}
    assert extract_code_detail("CodeGlob", json.dumps(glob)) == {"kind": "search", "match_count": 1}


def test_errors_other_tools_and_unparseable_results_have_no_detail() -> None:
    error = json.dumps({"error": "Session is in plan mode", "code": "plan_mode"})
    assert extract_code_detail("CodeShell", error) is None
    assert extract_code_detail("CodeEdit", error) is None
    assert extract_code_detail("CodeAdvisor", error) is None
    assert extract_code_detail("CodeShell", "not json\n\n[Atlas note: x]") is None
    assert extract_code_detail("CodeShell", json.dumps(["a"])) is None
    assert extract_code_detail("WebSearch", json.dumps({"path": "a.py"})) is None
    # Each kind carries only its own fields, and the ones its variant requires.
    assert extract_code_detail("CodeEdit", json.dumps({"diff": "+x"})) is None
    assert extract_code_detail("CodeRead", json.dumps({"content": "x"})) is None
    assert extract_code_detail("CodeGrep", json.dumps({"matches": []})) is None
    edited = extract_code_detail("CodeEdit", json.dumps({"path": "a.py", "created": True}))
    assert edited == {"kind": "edit", "path": "a.py"}


def test_isolated_worktree_task_detail_validates_and_plain_task_has_no_detail() -> None:
    task = {
        "description": "Audit API retries",
        "worktree_path": "/tmp/atlas-wt-1",
        "worktree_branch": "atlas/subagent-retries",
        "worktree_changed": True,
        "worktree_cleaned": False,
        "worktree_summary": "Updated retry backoff in client.py",
        "extra_ignored": "ignored",
    }
    extracted = extract_code_detail("Task", json.dumps(task))
    assert extracted == {
        "kind": "task",
        "description": "Audit API retries",
        "worktree_path": "/tmp/atlas-wt-1",
        "worktree_branch": "atlas/subagent-retries",
        "worktree_changed": True,
        "worktree_cleaned": False,
        "worktree_summary": "Updated retry backoff in client.py",
    }
    validated = CodeTaskDetail.model_validate(extracted)
    assert validated.kind == "task"
    assert validated.description == "Audit API retries"
    assert validated.worktree_path == "/tmp/atlas-wt-1"
    assert validated.worktree_branch == "atlas/subagent-retries"
    assert validated.worktree_changed is True
    assert validated.worktree_cleaned is False
    assert validated.worktree_summary == "Updated retry backoff in client.py"

    complete = payload(ToolComplete("call-wt", "Task", True, "Done.", detail=extracted))
    assert complete.model_dump()["detail"] == validated.model_dump()

    assert (
        extract_code_detail("Task", json.dumps({"description": "Plain task", "output": "ok"}))
        is None
    )
    assert extract_code_detail("Task", json.dumps({"worktree_path": ""})) is None
    assert extract_code_detail("Task", json.dumps({"error": "failed"})) is None


def test_a_long_command_output_keeps_its_end() -> None:
    output = "x" * OUTPUT_CHARS + "THE END"
    detail = extract_code_detail("CodeShell", json.dumps({"exit_code": 0, "output": output}))
    assert detail is not None
    assert len(detail["output"]) == OUTPUT_CHARS
    assert detail["output"].endswith("THE END")
    assert detail["output"].startswith("…")


# -- Streaming a command's output ---------------------------------------------------------------


async def test_a_foreground_command_streams_its_output_as_it_prints(tmp_path: Path) -> None:
    printed: list[str] = []
    result = await run_shell(
        tmp_path,
        "printf 'one\\n'; sleep 0.2; printf 'two\\n'; printf 'é' >&2",
        ShellRunOptions(seconds=10, on_output=printed.append),
    )
    assert result["exit_code"] == 0
    assert result["output"] == "one\ntwo\né"
    assert "".join(printed) == "one\ntwo\né"
    assert len(printed) >= 2


async def test_a_timed_out_command_is_killed_and_keeps_what_it_printed(tmp_path: Path) -> None:
    printed: list[str] = []
    result = await run_shell(
        tmp_path,
        "printf 'started\\n'; sleep 30",
        ShellRunOptions(seconds=1, on_output=printed.append),
    )
    assert result["timed_out"] is True
    assert result["output"] == "started\n"
    assert printed == ["started\n"]


async def test_code_shell_streams_through_emit_output(tmp_path: Path) -> None:
    printed: list[str] = []
    with closing(connect()) as connection:
        _bind(connection, "s-shell", tmp_path)
        context = ToolContext(
            session_id="s-shell",
            memory=MemoryStore(),
            database=connection,
            run_state=RunContext(emit_output=printed.append),
        )
        raw = await code_shell({"command": "echo hello"}, context)
    assert json.loads(raw)["output"] == "hello\n"
    assert printed == ["hello\n"]


async def test_run_call_reports_printed_pieces_before_the_outcome(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def printing(_name: str, _arguments: str, context: ToolContext, **_: Any) -> ToolOutcome:
        emit = context.run_state.emit_output
        assert emit is not None
        emit("a" * (tool_call.OUTPUT_PIECE_CHARS + 10))
        emit("b")
        await asyncio.sleep(0)
        emit("c" * tool_call.OUTPUT_STREAMED_CHARS)
        emit("never shown")
        return ToolOutcome("{}", True, "Ran.")

    monkeypatch.setattr(tool_call, "dispatch", printing)
    with closing(connect()) as connection:
        context = ToolContext(
            session_id="s",
            memory=MemoryStore(),
            database=connection,
            run_state=RunContext(tool_call_id="call-1"),
        )
        told = [event async for event in tool_call.run_call("X", "{}", context, offered=())]

    assert isinstance(told[-1], ToolOutcome)
    pieces = [event for event in told if isinstance(event, ToolOutputDelta)]
    assert all(piece.call_id == "call-1" for piece in pieces)
    assert all(len(piece.chunk) <= tool_call.OUTPUT_PIECE_CHARS for piece in pieces)
    # Pieces not yet reported join up, to at most a piece's length.
    assert pieces[0].chunk == "a" * tool_call.OUTPUT_PIECE_CHARS
    assert pieces[1].chunk.startswith("a" * 10 + "bc")
    streamed = "".join(piece.chunk for piece in pieces)
    assert streamed.endswith(tool_call.OUTPUT_CUT)
    assert "never shown" not in streamed
    assert len(streamed) == tool_call.OUTPUT_STREAMED_CHARS + len(tool_call.OUTPUT_CUT)


# -- Live session, in-flight reply and history --------------------------------------------------


async def test_a_code_run_streams_output_detail_and_thinking_live_and_in_history(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    (tmp_path / "notes.txt").write_text("alpha\nbeta\n", encoding="utf-8")
    fake_openai.reply(
        Reasoning("enc-1", summary=("**Looking around**\n\nReading notes.txt first.",)),
        ToolCall("CodeShell", {"command": "cat notes.txt"}),
    )
    fake_openai.reply(ToolCall("CodeWrite", {"path": "new.txt", "content": "gamma\n"}))
    fake_openai.reply(ToolCall("CodeGrep", {"pattern": "beta"}))
    fake_openai.reply(ToolCall("CodeAdvisor", {"question": "Anything missed?"}))
    fake_openai.reply("Looks complete.")
    fake_openai.reply("Done: wrote new.txt.")

    with closing(connect()) as connection:
        _bind(connection, "code-live", tmp_path)
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config(),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-live", "Look at notes", trigger="chat", toolset="code", surface="code"
        )
        events = [event async for event in run.events]
        await agent.aclose()
        history = history_messages(sessions.display_history(connection, "code-live"))

        live_sessions = LiveSessions(numbers=StoredEventNumbers(connection))
        live = live_sessions.open("code-live")
        live.start_run("Look at notes", Run(1, _replayed(events), RunControl(), quiet=False))
        await live.wait_run()
        published = live.events_since(0) or []

    delta = next(event for event in events if isinstance(event, ToolOutputDelta))
    assert delta.chunk == "alpha\nbeta\n"
    assert delta.at == NOW.timestamp()
    details = {e.name: e.detail for e in events if isinstance(e, ToolComplete)}
    assert details["CodeShell"] is not None
    assert details["CodeShell"]["exit_code"] == 0
    assert details["CodeWrite"] is not None
    assert details["CodeWrite"]["created"] is True
    assert details["CodeGrep"] == {"kind": "search", "match_count": 1}
    assert details["CodeAdvisor"] == {
        "kind": "advisor",
        "output": "Looks complete.",
        "advisor_model": "gpt-5.6-luna",
        "advisor_effort": "max",
    }

    output_frames = [frame for frame in published if frame.type == "tool.output_delta"]
    assert [frame.payload["chunk"] for frame in output_frames] == ["alpha\nbeta\n"]
    completes = {f.payload["name"]: f.payload for f in published if f.type == "tool.complete"}
    thoughts = [frame.payload for frame in published if frame.type == "reasoning.thought"]
    assert thoughts[0]["text"] == "Looking around"
    assert thoughts[0]["detail"] == "**Looking around**\n\nReading notes.txt first."

    steps = {
        part.name: part
        for message in history
        for part in message.parts
        if isinstance(part, HistoryToolStep)
    }
    for name in ("CodeShell", "CodeWrite", "CodeGrep", "CodeAdvisor"):
        stored = steps[name].detail
        assert stored is not None
        assert stored.model_dump(mode="json") == completes[name]["detail"]


async def _replayed(events: list[RunEvent]) -> AsyncIterator[RunEvent]:
    for event in events:
        yield event


async def test_inflight_keeps_step_output_detail_and_thoughts() -> None:
    gate = asyncio.Event()
    reached = asyncio.Event()

    async def events() -> AsyncIterator[RunEvent]:
        yield Thinking("**Planning**\n\nRun the tests.", at=1.0)
        yield ToolStart("call-1", "CodeShell", {"command": "pytest -q"}, at=2.0)
        yield ToolOutputDelta("call-1", "collected 3 items\n", at=3.0)
        yield ToolOutputDelta("call-1", "...\n", at=4.0)
        reached.set()
        await gate.wait()
        detail = {"kind": "shell", "exit_code": 0, "output": "collected 3 items\n...\n"}
        yield ToolComplete("call-1", "CodeShell", True, "Ran.", at=5.0, detail=detail)
        yield MessageComplete("complete", "Tests pass.")

    with closing(connect()) as connection:
        sessions.create_session(connection, "code-inflight", source="chat", model="m", now=1.0)
        live = LiveSessions(numbers=StoredEventNumbers(connection)).open("code-inflight")
        live.start_run("run tests", Run(1, events(), RunControl(), quiet=False))
        await reached.wait()
        running = live.inflight
        gate.set()
        await live.wait_run()

    assert running is not None
    assert [thought.detail for thought in running.thoughts] == ["**Planning**\n\nRun the tests."]
    step = running.parts[0]
    assert isinstance(step, HistoryToolStep)
    assert step.output == "collected 3 items\n...\n"
    assert step.doing == "Running `pytest -q`"
    assert step.detail is None


def test_inflight_bounds_step_output_and_thoughts_and_finishes_with_detail() -> None:
    reply = InflightReply("go")
    for index in range(THOUGHTS_KEPT + 5):
        reply.add(Thinking(f"**Thought {index}**"))
    reply.add(ToolStart("call-1", "CodeShell", {"command": "make"}))
    reply.add(ToolOutputDelta("call-1", "x" * STEP_OUTPUT_CHARS))
    reply.add(ToolOutputDelta("call-1", "tail"))
    reply.add(ToolComplete("call-1", "CodeShell", True, "Ran.", detail={"kind": "shell"}))

    assert len(reply.thoughts) == THOUGHTS_KEPT
    assert reply.thoughts[-1].text == f"Thought {THOUGHTS_KEPT + 4}"
    step = reply.parts[0]
    assert isinstance(step, HistoryToolStep)
    assert len(step.output) == STEP_OUTPUT_CHARS
    assert step.output.endswith("tail")
    assert step.detail is not None
    assert step.detail.kind == "shell"


async def test_a_quiet_chat_never_shows_step_output() -> None:
    async def events() -> AsyncIterator[RunEvent]:
        yield Thinking("**Checking**")
        yield ToolStart("call-1", "CodeShell", {"command": "ls"})
        yield ToolOutputDelta("call-1", "a.txt\n")
        yield ToolComplete("call-1", "CodeShell", True, "Ran.", detail={"kind": "shell"})
        yield MessageComplete("complete", "")

    with closing(connect()) as connection:
        sessions.create_session(connection, "chat-quiet", source="chat", model="m", now=1.0)
        live = LiveSessions(numbers=StoredEventNumbers(connection)).open("chat-quiet")
        live.start_run("hi", Run(1, events(), RunControl(), quiet=True))
        await live.wait_run()
        published = live.events_since(0) or []

    shown = {frame.type for frame in published}
    assert "tool.output_delta" not in shown
    assert "tool.complete" not in shown
    assert "reasoning.thought" not in shown


def test_thinking_and_output_payloads() -> None:
    thought = payload(Thinking("**Reading the diff**\n\nThen run tests.", at=3.0))
    assert thought.model_dump() == {
        "text": "Reading the diff",
        "at": 3.0,
        "detail": "**Reading the diff**\n\nThen run tests.",
    }
    piece = payload(ToolOutputDelta("call-9", "ok\n", "stderr", at=4.0))
    assert piece.model_dump() == {
        "tool_call_id": "call-9",
        "chunk": "ok\n",
        "stream": "stderr",
        "at": 4.0,
    }
    complete = payload(ToolComplete("c", "CodeShell", True, "Ran.", detail={"kind": "nope"}))
    assert "detail" not in complete.model_dump()


# -- Step words and the cap ---------------------------------------------------------------------


def test_code_steps_say_what_they_touch() -> None:
    cases = {
        ("CodeRead", "src/app.py"): ("Reading src/app.py", "Read src/app.py"),
        ("CodeEdit", "src/app.py"): ("Editing src/app.py", "Edited src/app.py"),
        ("CodeWrite", "src/new.py"): ("Writing src/new.py", "Wrote src/new.py"),
    }
    for (name, path), (doing, did) in cases.items():
        words = step_words(name, {"path": path})
        assert (words.doing, words.did) == (doing, did)
    assert step_words("CodeGrep", {"pattern": "TODO"}).doing == "Searching the workspace for “TODO”"
    assert step_words("CodeGlob", {"pattern": "**/*.py"}).did == "Found files matching **/*.py"
    assert step_words("CodeShell", {"command": "uv run pytest"}).did == "Ran `uv run pytest`"
    assert step_words("CodeShell", {"job_id": "job-1"}).doing == "Checking a running command"
    assert step_words("CodeTerminateJob", {"job_id": "job-1"}).did == "Stopped a running command"
    assert step_words("CodeAdvisor", {"question": "?"}).doing == "Asking the reviewer for advice"
    long = step_words("CodeShell", {"command": "x" * 200}).doing
    assert long.endswith("…`") and len(long) < 80


def test_shell_calls_wait_at_most_four_minutes() -> None:
    assert CODE_SHELL_MAX_SECONDS == 240
    cap = code_shell_tools._MAX_SHELL_SECONDS  # pyright: ignore[reportPrivateUsage] - the tool's own cap
    assert cap == CODE_SHELL_MAX_SECONDS
    schema = code_shell_tools.CodeShellToolParams.model_json_schema()
    assert schema["properties"]["seconds"]["anyOf"][0]["maximum"] == 240
