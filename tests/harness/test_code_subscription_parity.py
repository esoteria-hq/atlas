"""Tests for Atlas Code subscription harness parity and Dual-Subscription Fusion ($0 API cost)."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from unittest.mock import AsyncMock, patch

import pytest

from atlas import config
from atlas.harness import code_advisor, code_run
from atlas.harness import subscription_turn_common as sub_common
from atlas.harness.call_so_far import SoFar
from atlas.harness.code_advisor import AdvisorRuntime, ask_code_advisor
from atlas.harness.code_advisor_pairing import (
    effective_writer_model,
    resolve_advisor_target,
    suggest_fusion_advisor,
)
from atlas.harness.compression import Compressor
from atlas.harness.control import RunControl
from atlas.harness.loop import RunContext
from atlas.harness.loop_guards import REFUSED_STEP
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, model_keys, subscription_waterfall, tasks
from atlas.store.code_sessions import AUTO_ADVISOR_MODEL, CodeSession
from atlas.store.db import connect
from atlas.store.sessions import DisplayMetadata, Message, ToolCall, add_message, create_session
from atlas.store.usage import Usage
from atlas.tools.tool_context import (
    CodeAdvisorReply,
    ServiceContext,
    ToolContext,
)
from atlas.tools.tool_context import RunContext as ToolRunContext
from tests.fakes.fake_openai import FakeOpenAI

NOW = datetime(2026, 12, 20, 20, 0, tzinfo=UTC)
pytestmark = pytest.mark.anyio


def _make_run_context(
    connection: Any,
    workspace: Path,
    *,
    kind: Literal["code", "chat"] = "code",
    max_iterations: int | None = 90,
    iterations_spent: int = 0,
    advisor_callback: Any = None,
) -> RunContext:
    session_id = f"sub-{kind}-{iterations_spent}"
    create_session(
        connection,
        session_id,
        source="chat",
        model="gpt-5.4",
        now=NOW.timestamp(),
        surface="code" if kind == "code" else "chat",
    )
    msg_id = add_message(connection, session_id, Message("user", "Fix tests"), now=NOW.timestamp())
    task = tasks.begin(
        connection,
        session_id=session_id,
        message_id=msg_id,
        instruction="Fix tests",
        trigger="chat",
        toolset=kind,
        owner="owner",
        now=NOW.timestamp(),
    )
    for _ in range(iterations_spent):
        tasks.advance_iteration(connection, task)
    if kind == "code":
        code_sessions.upsert(
            connection,
            CodeSession(
                session_id=session_id,
                workspace_root=str(workspace),
                branch="main",
                repo="acme/app",
                approval_mode="auto",
                advisor_model=AUTO_ADVISOR_MODEL,
                updated_at=NOW.timestamp(),
            ),
        )
    tool_ctx = ToolContext(
        database=connection,
        memory=MemoryStore(),
        session_id=session_id,
        clock=lambda: NOW,
        run_state=ToolRunContext(task=task),
        services=ServiceContext(ask_advisor=advisor_callback),
    )
    profile = config.language_model()
    transport = OpenAITransport(FakeOpenAI().client(), model=profile.model, profile="dana")
    return RunContext(
        connection=connection,
        transport=transport,
        session_id=session_id,
        instructions="Base",
        tools=[],
        effort="high",
        clock=lambda: NOW,
        zone=None,
        tool_context=tool_ctx,
        control=RunControl(),
        compressor=Compressor(
            connection,
            transport,
            threshold_tokens=200_000,
            effort="high",
            clock=lambda: NOW,
            rebuild_prompt=lambda _sid: "Base",
        ),
        max_iterations=max_iterations,
    )


def test_steps_left_honors_code_max_iterations_and_codex_opening(tmp_path: Path) -> None:
    with closing(connect()) as connection:
        code_ctx = _make_run_context(
            connection, tmp_path, kind="code", max_iterations=90, iterations_spent=12
        )
        assert sub_common.steps_left(code_ctx) == 78
        assert "CodeScript" in sub_common.codex_opening(code_ctx)
        assert "Call one tool at a time" not in sub_common.codex_opening(code_ctx)

        chat_ctx = _make_run_context(connection, tmp_path, kind="chat", max_iterations=None)
        assert "Batch independent read tool calls in parallel" in sub_common.codex_opening(chat_ctx)
        assert "Call one tool at a time" not in sub_common.codex_opening(chat_ctx)


async def test_subscription_code_budget_warning_and_advisor_loop_breaker(tmp_path: Path) -> None:
    advisor_calls: list[str] = []

    async def _fake_advisor(
        question: str, *, context_note: str = "", phase: Any = None
    ) -> CodeAdvisorReply:
        advisor_calls.append(f"{phase}:{question}:{context_note}")
        return CodeAdvisorReply(
            guidance="Inspect math_ops.py directly instead of repeating Shell.",
            model="claude-opus-5-5",
            effort="max",
            phase=phase,
        )

    with closing(connect()) as connection:
        run = _make_run_context(
            connection,
            tmp_path,
            kind="code",
            max_iterations=90,
            iterations_spent=80,
            advisor_callback=_fake_advisor,
        )
        state = sub_common.SubscriptionCodeState()
        call = ToolCall("c1", "Shell", '{"command": "pytest"}')

        # 1) Entering final 10 steps attaches step-budget warning once.
        await sub_common.after_subscription_code_step(run, call, state)
        assert state.budget_warned is True
        annotated = sub_common.consume_code_note("ok", state)
        assert "[Atlas note]" in annotated
        assert "10 remaining" in annotated
        # Consumed once; second call leaves text untouched.
        assert sub_common.consume_code_note("ok2", state) == "ok2"

        # 2) Loop guardrails refusal trips automatic escalation to CodeAdvisor once.
        tripped_call = ToolCall("c2", "Shell", '{"command": "pytest"}')
        add_message(
            connection,
            run.session_id,
            Message(
                "tool",
                '{"error": "Repeated identical Shell command with no progress."}',
                tool_call_id="c2",
                tool_name="Shell",
                display_metadata=DisplayMetadata(ok=False, summary=REFUSED_STEP),
            ),
            now=NOW.timestamp() + 1,
        )
        await sub_common.after_subscription_code_step(run, tripped_call, state)

        assert state.advisor_escalated is True
        assert len(advisor_calls) == 1
        assert advisor_calls[0].startswith("working:")
        note = sub_common.consume_code_note("shell failed", state)
        assert "[Atlas note]" in note
        assert "Inspect math_ops.py directly" in note

        # A subsequent loop-guard refusal does NOT escalate a second time in the same turn.
        tripped_again = ToolCall("c3", "Shell", '{"command": "pytest"}')
        add_message(
            connection,
            run.session_id,
            Message(
                "tool",
                '{"error": "Still repeating."}',
                tool_call_id="c3",
                tool_name="Shell",
                display_metadata=DisplayMetadata(ok=False, summary=REFUSED_STEP),
            ),
            now=NOW.timestamp() + 2,
        )
        await sub_common.after_subscription_code_step(run, tripped_again, state)
        assert len(advisor_calls) == 1


async def test_subscription_empty_code_turn_retries_once(tmp_path: Path) -> None:
    with closing(connect()) as connection:
        run = _make_run_context(connection, tmp_path, kind="code", max_iterations=90)
        state = sub_common.SubscriptionCodeState()

        # First empty turn with no tool calls triggers single corrective retry.
        assert sub_common.should_redirect_on_finish(run, "   ", state) is True
        assert state.empty_nudged is True
        assert state.empty_retry is not None

        redirect = await sub_common.prepare_redirect(
            run,
            frozenset(),
            lambda: ModelRequest("Base", [], "high", 1024, cache_scope="test", runs_own=True),
            sub_common.RedirectInput(SoFar("gpt-5.4"), Usage(), state),
        )
        assert redirect.follow_up is not None
        assert redirect.follow_up[0] == code_run.EMPTY_RESPONSE_NUDGE
        assert state.empty_retry is None

        # Second empty turn does NOT loop forever.
        assert sub_common.should_redirect_on_finish(run, "", state) is False

        # Chat runs never trigger the code empty-response nudge.
        chat_run = _make_run_context(connection, tmp_path, kind="chat", max_iterations=None)
        chat_state = sub_common.SubscriptionCodeState()
        assert sub_common.should_redirect_on_finish(chat_run, "", chat_state) is False


async def test_dual_subscription_fusion_pairs_and_routes_at_zero_api_cost(tmp_path: Path) -> None:
    with closing(connect()) as connection:
        # User has ChatGPT/Codex primary subscription AND Claude backup subscription (no API keys).
        model_keys.choose_subscription(
            connection, "chatgpt", sign_in="program", model="gpt-5.4", now=NOW.timestamp()
        )
        subscription_waterfall.save_backup(
            connection,
            subscription_waterfall.SubscriptionSpec(
                name="claude", sign_in="program", model="claude-opus-5-5"
            ),
            now=NOW.timestamp(),
        )

        # Effective writer resolves to ChatGPT/Codex subscription model when override is unset.
        assert effective_writer_model(connection, None) == "gpt-5.4"

        # Auto-Fusion pairs Claude backup subscription as cross-family critic!
        suggested = suggest_fusion_advisor(connection, secret_lookup=lambda _: "")
        assert suggested.model == "claude-opus-5-5"
        assert suggested.family == "claude"
        assert suggested.cross_family is True
        assert suggested.source == "subscription:claude"

        resolved = resolve_advisor_target(
            connection, AUTO_ADVISOR_MODEL, secret_lookup=lambda _: ""
        )
        assert resolved.model == "claude-opus-5-5"
        assert resolved.source == "subscription:claude"

        # Prove `ask_code_advisor` executes via `claude_subscription.once` with the critic model.
        create_session(
            connection,
            "dual-1",
            source="chat",
            model="gpt-5.4",
            now=NOW.timestamp(),
            surface="code",
        )
        code_sessions.upsert(
            connection,
            CodeSession(
                session_id="dual-1",
                workspace_root=str(tmp_path),
                branch="main",
                repo="acme/app",
                approval_mode="auto",
                advisor_model=AUTO_ADVISOR_MODEL,
                updated_at=NOW.timestamp(),
            ),
        )
        fake_api = FakeOpenAI()
        profile = config.language_model()
        fallback = OpenAITransport(fake_api.client(), model=profile.model, profile="dana")
        runtime = AdvisorRuntime(
            connection=connection,
            transport_for=lambda _model: fallback,
            fallback_transport=fallback,
            clock=lambda: NOW,
        )
        mock_claude_once = AsyncMock(
            return_value=ModelReply("claude-opus-5-5", "Check edge case when divisor is 0.")
        )
        with (
            patch.object(code_advisor.claude_subscription, "once", mock_claude_once),
            patch("atlas.harness.code_advisor_pairing.config.secret", return_value=""),
        ):
            reply = await ask_code_advisor(
                runtime,
                "dual-1",
                "Review my plan before editing.",
                phase="plan",
            )

        assert reply.model == "claude-opus-5-5"
        assert reply.effort == "max"
        assert "divisor is 0" in reply.guidance
        mock_claude_once.assert_awaited_once()
        assert mock_claude_once.await_args is not None
        assert mock_claude_once.await_args.kwargs["model_override"] == "claude-opus-5-5"
        sent_request = mock_claude_once.await_args.args[0]
        assert isinstance(sent_request, ModelRequest)
        assert sent_request.effort == "max"
        assert len(fake_api.requests) == 0


async def test_dual_subscription_fusion_claude_primary_codex_backup_and_fallback(
    tmp_path: Path,
) -> None:
    with closing(connect()) as connection:
        # User has Claude primary subscription AND ChatGPT/Codex backup subscription.
        model_keys.choose_subscription(
            connection, "claude", sign_in="program", model="claude-opus-5-5", now=NOW.timestamp()
        )
        subscription_waterfall.save_backup(
            connection,
            subscription_waterfall.SubscriptionSpec(
                name="chatgpt", sign_in="program", model="gpt-5.4"
            ),
            now=NOW.timestamp(),
        )

        suggested = suggest_fusion_advisor(connection, secret_lookup=lambda _: "")
        assert suggested.model == "gpt-5.4"
        assert suggested.family == "openai"
        assert suggested.cross_family is True
        assert suggested.source == "subscription:chatgpt"

        create_session(
            connection,
            "dual-2",
            source="chat",
            model="claude-opus-5-5",
            now=NOW.timestamp(),
            surface="code",
        )
        code_sessions.upsert(
            connection,
            CodeSession(
                session_id="dual-2",
                workspace_root=str(tmp_path),
                branch="main",
                repo="acme/app",
                approval_mode="auto",
                advisor_model=AUTO_ADVISOR_MODEL,
                updated_at=NOW.timestamp(),
            ),
        )
        fake_api = FakeOpenAI()
        fake_api.reply("Fallback API critique.")
        profile = config.language_model()
        fallback = OpenAITransport(fake_api.client(), model=profile.model, profile="dana")
        runtime = AdvisorRuntime(
            connection=connection,
            transport_for=lambda _model: fallback,
            fallback_transport=fallback,
            clock=lambda: NOW,
        )

        # First: Codex subscription succeeds directly.
        mock_codex_once = AsyncMock(return_value=ModelReply("gpt-5.4", "Codex review passed."))
        with (
            patch.object(code_advisor.codex_subscription, "once", mock_codex_once),
            patch("atlas.harness.code_advisor_pairing.config.secret", return_value=""),
        ):
            reply = await ask_code_advisor(runtime, "dual-2", "Review diff.", phase="verify")
        assert reply.model == "gpt-5.4"
        assert "Codex review passed." in reply.guidance
        assert mock_codex_once.await_args is not None
        assert mock_codex_once.await_args.kwargs["model_override"] == "gpt-5.4"

        # Second: Codex subscription returns None -> gracefully falls back to fallback_transport.
        with (
            patch.object(code_advisor.codex_subscription, "once", AsyncMock(return_value=None)),
            patch("atlas.harness.code_advisor_pairing.config.secret", return_value=""),
        ):
            fallback_reply = await ask_code_advisor(
                runtime, "dual-2", "Review diff again.", phase="verify"
            )
        assert "Fallback API critique." in fallback_reply.guidance
        assert len(fake_api.requests) == 1
