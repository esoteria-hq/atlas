"""Atlas Code harness mode: lean coding prompt, direct streaming, mid-turn model switch,
read-only CodeAdvisor, step budget, empty-response retry, LoopGuard escalation, and atomic
compaction."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import code_run
from atlas.harness.agent import Agent
from atlas.harness.budget import Budget
from atlas.harness.code_advisor import (
    ADVISOR_INSTRUCTIONS,
    LOOP_ADVISOR_ESCALATION_NOTE,
    AdvisorRuntime,
    ask_code_advisor,
)
from atlas.harness.code_prompt import (
    MAX_INSTRUCTION_FILE_BYTES,
    CodePromptInput,
    build_code_prompt,
)
from atlas.harness.compression import TAIL_CEILING_TOKENS, Compressor
from atlas.harness.events import MessageComplete, MessageDelta, Thinking
from atlas.harness.openai_transport import OpenAITransport
from atlas.harness.prompt import build_system_prompt
from atlas.store import code_sessions
from atlas.store.db import connect
from atlas.store.run_kind import kind_of
from atlas.store.sessions import (
    DisplayMetadata,
    Message,
    active_history,
    add_message,
    create_session,
)
from atlas.store.sessions import ToolCall as StoredToolCall
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall, prompt_sent

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


def _model_config(name: str = "gpt-6-luna") -> LanguageModelConfig:
    return LanguageModelConfig(
        model=name,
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


def _setup_code_session(
    connection: sqlite3.Connection,
    session_id: str,
    workspace: Path,
    *,
    model: str = "gpt-6-luna",
    branch: str = "feat/code-harness",
    repo: str = "acme/atlas",
    approval_mode: code_sessions.CodeApprovalMode = "auto",
    advisor_model: str | None = None,
    model_override: str | None = None,
    step_budget: int = 90,
) -> code_sessions.CodeSession:
    create_session(
        connection,
        session_id,
        source="chat",
        model=model,
        now=NOW.timestamp(),
        surface="code",
    )
    return code_sessions.upsert(
        connection,
        code_sessions.CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            branch=branch,
            repo=repo,
            approval_mode=approval_mode,
            advisor_model=advisor_model,
            model_override=model_override,
            step_budget=step_budget,
            updated_at=NOW.timestamp(),
        ),
    )


def test_code_surface_builds_lean_coding_prompt_with_workspace_and_agents_md(
    tmp_path: Path,
) -> None:
    (tmp_path / "AGENTS.md").write_text("Always run pytest before finishing.\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("X" * (MAX_INSTRUCTION_FILE_BYTES + 200), encoding="utf-8")
    session = code_sessions.CodeSession(
        session_id="code-prompt-1",
        workspace_root=str(tmp_path),
        branch="feat/harness",
        repo="acme/widget",
        approval_mode="ask",
        advisor_model="gpt-5.6-luna",
    )

    prompt = build_system_prompt(
        kind=kind_of("code"),
        trigger="chat",
        surface="code",
        model="gpt-6-luna",
        started_at=NOW,
        zone=ZoneInfo("UTC"),
        tool_names=("CodeRead", "CodeEdit", "CodeShell", "CodeAdvisor"),
        code_session=session,
        git_status=" M atlas/harness/loop.py",
    )

    assert "# Atlas Code" in prompt
    assert str(tmp_path) in prompt
    assert "feat/harness" in prompt
    assert "acme/widget" in prompt
    assert "M atlas/harness/loop.py" in prompt
    assert "Always run pytest before finishing." in prompt
    assert "[truncated at 16 KiB]" in prompt
    assert "<line>:<hash>" in prompt
    assert "# Advisor pairing" in prompt
    assert "Planner:" in prompt and "Working advisor:" in prompt and "Final Verifier:" in prompt
    assert "SendToUser" not in prompt
    assert "Rolodex" not in prompt

    without_advisor = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=ZoneInfo("UTC"),
            tool_names=("CodeRead", "CodeEdit"),
            code_session=code_sessions.CodeSession(
                session_id="code-plan",
                workspace_root=str(tmp_path),
                approval_mode="plan",
            ),
        )
    )
    assert "# Advisor pairing" not in without_advisor
    assert "read-only planning mode" in without_advisor


async def test_code_run_streams_message_deltas_and_thinking_directly(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    (tmp_path / "AGENTS.md").write_text("Keep diffs small.", encoding="utf-8")
    fake_openai.reply(
        Reasoning("enc-code-1", summary=("**Inspecting**\n\nChecking code path.",)),
        "Patched ",
        "`atlas/harness/loop.py`.",
    )
    with closing(connect()) as connection:
        _setup_code_session(connection, "code-stream-1", tmp_path)
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-stream-1",
            "Explain the change",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        assert not run.quiet
        events = [event async for event in run.events]
        await agent.aclose()

    deltas = [event.text for event in events if isinstance(event, MessageDelta)]
    thoughts = [event.text for event in events if isinstance(event, Thinking)]
    complete = [event for event in events if isinstance(event, MessageComplete)]

    assert "".join(deltas) == "Patched `atlas/harness/loop.py`."
    assert any("Checking code path." in text for text in thoughts)
    assert len(complete) == 1 and complete[0].status == "complete"
    assert complete[0].text == "Patched `atlas/harness/loop.py`."

    sent_req = fake_openai.requests[0]
    assert sent_req["reasoning"]["summary"] == "auto"
    assert "Keep diffs small." in prompt_sent(sent_req)
    assert "SendToUser" not in prompt_sent(sent_req)


async def test_mid_turn_model_switching_routes_turn_2_to_override_on_same_history(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.reply("Turn 1 answer from primary.")
    fake_openai.reply("Turn 2 answer from switched model.")
    with closing(connect()) as connection:
        _setup_code_session(connection, "code-switch-1", tmp_path, model="gpt-6-luna")
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="dev",
            clock=lambda: NOW,
        )
        run1 = agent.run(
            "code-switch-1",
            "First turn question",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        async for _ in run1.events:
            pass

        assert code_sessions.set_model_override(
            connection, "code-switch-1", "gpt-5.6-luna", now=NOW.timestamp() + 10
        )

        run2 = agent.run(
            "code-switch-1",
            "Second turn question",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        async for _ in run2.events:
            pass
        await agent.aclose()

    assert len(fake_openai.requests) == 2
    assert fake_openai.requests[0]["model"] == "gpt-6-luna"
    assert fake_openai.requests[1]["model"] == "gpt-5.6-luna"
    turn2_payload = json.dumps(fake_openai.requests[1]["input"])
    assert "First turn question" in turn2_payload
    assert "Turn 1 answer from primary." in turn2_payload
    assert "Second turn question" in turn2_payload


async def test_ask_code_advisor_sends_transcript_digest_readonly_to_advisor_model(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.reply("Use an atomic boundary guard so tool calls stay paired with results.")
    with closing(connect()) as connection:
        _setup_code_session(
            connection,
            "code-advisor-1",
            tmp_path,
            model="gpt-6-luna",
            advisor_model="gpt-5.6-luna",
        )
        add_message(
            connection,
            "code-advisor-1",
            Message("user", "Fix compaction bug in compression.py"),
            now=NOW.timestamp(),
        )
        add_message(
            connection,
            "code-advisor-1",
            Message(
                "assistant",
                "Inspecting compression.py",
                tool_calls=[StoredToolCall("call-1", "CodeRead", '{"path":"compression.py"}')],
            ),
            now=NOW.timestamp() + 1,
        )
        add_message(
            connection,
            "code-advisor-1",
            Message(
                "tool",
                '{"error":"AssertionError on split"}',
                tool_call_id="call-1",
                tool_name="CodeRead",
                display_metadata=DisplayMetadata(ok=False),
            ),
            now=NOW.timestamp() + 2,
        )

        primary = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        transports: dict[str, OpenAITransport] = {"gpt-6-luna": primary}

        def transport_for(model_name: str) -> OpenAITransport:
            if model_name not in transports:
                transports[model_name] = OpenAITransport(
                    fake_openai.client(),
                    model=model_name,
                    profile="dev",
                    database=connection,
                    clock=lambda: NOW,
                )
            return transports[model_name]

        runtime = AdvisorRuntime(connection, transport_for, primary, lambda: NOW)
        advice = await ask_code_advisor(
            runtime,
            "code-advisor-1",
            "How should I guard compaction boundaries?",
            context_note="Fails when an interleaved user turn appears.",
        )

    assert "atomic boundary guard" in advice.guidance
    assert advice.model == "gpt-5.6-luna"
    assert advice.effort == "max"
    assert len(fake_openai.requests) == 1
    req = fake_openai.requests[0]
    assert req["model"] == "gpt-5.6-luna"
    assert req["instructions"] == ADVISOR_INSTRUCTIONS
    assert "tools" not in req
    body_text = json.dumps(req["input"])
    assert "Fix compaction bug in compression.py" in body_text
    assert "CodeRead" in body_text
    assert "AssertionError on split" in body_text
    assert "Fails when an interleaved user turn appears." in body_text


async def test_ask_code_advisor_handles_unavailable_model_and_errors_cleanly(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.fail(500)
    with closing(connect()) as connection:
        _setup_code_session(
            connection,
            "code-advisor-err",
            tmp_path,
            model="gpt-6-luna",
            advisor_model="unknown-nonexistent-model",
        )
        primary = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )

        def fail_lookup(model_name: str) -> OpenAITransport:
            raise ValueError(f"Unknown model {model_name}")

        runtime = AdvisorRuntime(connection, fail_lookup, primary, lambda: NOW)
        missing_msg = await ask_code_advisor(
            runtime,
            "code-advisor-err",
            "Should I refactor this?",
        )
        assert "unknown-nonexistent-model" in missing_msg.guidance

        code_sessions.set_advisor_model(
            connection, "code-advisor-err", None, now=NOW.timestamp() + 1
        )
        api_err_msg = await ask_code_advisor(
            runtime,
            "code-advisor-err",
            "Should I refactor this?",
        )
        assert "unavailable" in api_err_msg.guidance.lower()


async def test_step_budget_warning_and_clean_no_tools_wrapup(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    target = tmp_path / "sample.py"
    target.write_text("value = 1\n", encoding="utf-8")

    b = Budget(max_iterations=15, spent=4)
    assert b.remaining == 11 and b.code_warning() is None
    b.spend()
    assert b.remaining == 10
    warning = b.code_warning()
    assert warning is not None and "5 of 15" in warning and "10 remaining" in warning

    fake_openai.reply(ToolCall("CodeRead", {"path": "sample.py", "start_line": 1, "limit": 10}))
    fake_openai.reply(ToolCall("CodeGlob", {"pattern": "*.py"}))
    fake_openai.reply(ToolCall("CodeGrep", {"pattern": "value"}))
    fake_openai.reply("Summary: inspected sample.py and verified value = 1.")

    with closing(connect()) as connection:
        _setup_code_session(connection, "code-budget-1", tmp_path, step_budget=3)
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-budget-1",
            "Inspect the workspace",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        events = [event async for event in run.events]
        await agent.aclose()

    assert len(fake_openai.requests) == 4
    second_input = json.dumps(fake_openai.requests[1]["input"])
    assert "Step budget: 1 of 3 steps used (2 remaining)" in second_input
    third_input = json.dumps(fake_openai.requests[2]["input"])
    assert third_input.count("Step budget:") == 1
    wrapup_req = fake_openai.requests[3]
    assert wrapup_req["tool_choice"] == "none"
    assert "reached the step budget" in json.dumps(wrapup_req["input"]).lower()

    complete = [event for event in events if isinstance(event, MessageComplete)]
    deltas = "".join(event.text for event in events if isinstance(event, MessageDelta))
    assert len(complete) == 1
    assert complete[0].status == "complete"
    assert complete[0].text == "Summary: inspected sample.py and verified value = 1."
    assert deltas == complete[0].text


async def test_empty_response_corrective_retry_in_code_mode(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.reply("")
    fake_openai.reply("Completed verification; all tests pass.")

    with closing(connect()) as connection:
        _setup_code_session(connection, "code-empty-1", tmp_path)
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-empty-1",
            "Verify the repository",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        events = [event async for event in run.events]
        await agent.aclose()

    assert len(fake_openai.requests) == 2
    assert "empty response" in json.dumps(fake_openai.requests[1]["input"]).lower()
    complete = [event for event in events if isinstance(event, MessageComplete)]
    assert len(complete) == 1
    assert complete[0].status == "complete"
    assert complete[0].text == "Completed verification; all tests pass."


async def test_empty_response_retry_only_nudges_once(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.reply("")
    fake_openai.reply("")

    with closing(connect()) as connection:
        _setup_code_session(connection, "code-empty-2", tmp_path)
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-empty-2",
            "Verify again",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        events = [event async for event in run.events]
        await agent.aclose()

    assert len(fake_openai.requests) == 2
    complete = [event for event in events if isinstance(event, MessageComplete)]
    assert len(complete) == 1 and complete[0].status == "complete"


async def test_agent_wires_code_advisor_port_end_to_end(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.reply(
        ToolCall(
            "CodeAdvisor",
            {"question": "Any edge cases in atomic compaction?"},
        )
    )
    fake_openai.reply("Watch out for interleaved user messages between tool call and tool result.")
    fake_openai.reply("Good catch — I added a guard for interleaved user messages.")

    with closing(connect()) as connection:
        _setup_code_session(
            connection,
            "code-advisor-e2e",
            tmp_path,
            model="gpt-6-luna",
            advisor_model="gpt-5.6-luna",
        )
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-advisor-e2e",
            "Review my compaction plan",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        events = [event async for event in run.events]
        await agent.aclose()

    complete = [event for event in events if isinstance(event, MessageComplete)]
    assert len(complete) == 1 and complete[0].status == "complete"
    assert len(fake_openai.requests) == 3
    advisor_req = fake_openai.requests[1]
    assert advisor_req["model"] == "gpt-5.6-luna"
    assert advisor_req["instructions"] == ADVISOR_INSTRUCTIONS
    assert "tools" not in advisor_req
    assert "interleaved user messages" in json.dumps(fake_openai.requests[2]["input"])


async def test_loop_guard_appends_code_advisor_escalation_note(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    same_call = ToolCall("CodeRead", {"path": "notes.txt", "start_line": 1, "limit": 5})
    fake_openai.reply(same_call)
    fake_openai.reply(same_call)
    fake_openai.reply(same_call)
    fake_openai.reply("Stopped repeating and ready to consult CodeAdvisor.")

    with closing(connect()) as connection:
        _setup_code_session(connection, "code-loop-1", tmp_path, advisor_model="gpt-5.6-luna")
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-loop-1",
            "Read notes.txt",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        events = [event async for event in run.events]
        await agent.aclose()

    complete = [event for event in events if isinstance(event, MessageComplete)]
    assert len(complete) == 1 and complete[0].status == "complete"
    assert len(fake_openai.requests) == 4
    fourth_input = json.dumps(fake_openai.requests[3]["input"])
    assert LOOP_ADVISOR_ESCALATION_NOTE in fourth_input


def test_atomic_compaction_never_splits_tool_calls_from_results(
    fake_openai: FakeOpenAI,
) -> None:
    huge = "x" * ((TAIL_CEILING_TOKENS + 5_000) * 4)

    scenarios: list[tuple[str, list[Message]]] = [
        (
            "compact-mid-batch",
            [
                Message("user", "Start work"),
                Message("assistant", "Initial note"),
                Message(
                    "assistant",
                    "Reading two files",
                    tool_calls=[
                        StoredToolCall("c1", "CodeRead", '{"path":"a.py"}'),
                        StoredToolCall("c2", "CodeRead", '{"path":"b.py"}'),
                    ],
                ),
                Message("tool", "a" * 80_000, tool_call_id="c1", tool_name="CodeRead"),
                Message("tool", huge, tool_call_id="c2", tool_name="CodeRead"),
            ],
        ),
        (
            "compact-interleaved-user",
            [
                Message("user", "Initial request"),
                Message("assistant", "Old turn"),
                Message(
                    "assistant",
                    "Running command",
                    tool_calls=[StoredToolCall("c-interleaved", "CodeShell", '{"command":"ls"}')],
                ),
                Message("user", "Steering update before result"),
                Message("tool", huge, tool_call_id="c-interleaved", tool_name="CodeShell"),
            ],
        ),
    ]

    with closing(connect()) as connection:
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
            rebuild_prompt=lambda _sid: "prompt",
        )
        for session_id, messages in scenarios:
            create_session(
                connection, session_id, source="chat", model="gpt-6-luna", now=NOW.timestamp()
            )
            ids = [
                add_message(connection, session_id, msg, now=NOW.timestamp() + idx)
                for idx, msg in enumerate(messages)
            ]
            plan = compressor.plan(session_id, overflowed=True)
            assert plan is not None
            compacted_ids = {item.id for item in plan.compacted}
            assert compacted_ids == {ids[0], ids[1]}
            history = active_history(connection, session_id)
            tail = [item for item in history if item.id not in compacted_ids]
            assert [item.id for item in tail] == ids[2:]
            assert tail[0].message.role != "tool"
            compacted_calls = {
                call.call_id
                for item in plan.compacted
                if item.message.role == "assistant"
                for call in item.message.tool_calls
            }
            tail_tool_ids = {
                item.message.tool_call_id for item in tail if item.message.role == "tool"
            }
            assert compacted_calls.isdisjoint(tail_tool_ids)


async def test_effort_override_applies_to_top_level_only(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()

    with closing(connect()) as connection:
        _setup_code_session(connection, "s-effort", workspace, model="gpt-6-luna")
        assert code_run.effort_override_for(connection, "s-effort", None, "high") == "high"
        assert code_run.effort_override_for(connection, "missing", None, "high") == "high"

        updated = code_sessions.upsert(
            connection,
            code_sessions.CodeSession(
                session_id="s-effort",
                workspace_root=str(workspace),
                effort_override="low",
                updated_at=NOW.timestamp() + 1,
            ),
        )
        assert updated.effort_override == "low"
        loaded = code_sessions.get(connection, "s-effort")
        assert loaded is not None and loaded.effort_override == "low"

        assert code_run.effort_override_for(connection, "s-effort", None, "high") == "low"
        assert code_run.effort_override_for(connection, "s-effort", "research", "high") == "high"

        fake_openai.reply("Done with low effort.")
        agent = Agent(
            connection,
            fake_openai.client(),
            profile="dev",
            language_model=_model_config("gpt-6-luna"),
            clock=lambda: NOW,
        )
        run = agent.run(
            "s-effort",
            "Say hi",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        events = [event async for event in run.events]
        await agent.aclose()

    assert any(isinstance(event, MessageComplete) for event in events)
    assert fake_openai.requests[-1]["reasoning"]["effort"] == "low"
