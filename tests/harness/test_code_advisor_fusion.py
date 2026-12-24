"""Tests for benchmark-grade `CodeAdvisor` Fusion Pairing: cross-family auto pairing, full
transcript + live git diff forwarding, `max` default effort + overrides, model/effort/phase
badges, PR #829 3-phase prompt activation, and `advisor_effort` RPC persistence."""

from __future__ import annotations

import json
import subprocess
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from atlas import config
from atlas.harness import code_advisor
from atlas.harness.code_advisor import (
    ADVISOR_INSTRUCTIONS,
    AdvisorRuntime,
    ask_code_advisor,
)
from atlas.harness.code_advisor_pairing import (
    FusionCandidate,
    effective_writer_model,
    model_family,
    pick_fusion_candidate,
    resolve_advisor_target,
    suggest_fusion_advisor,
)
from atlas.harness.code_prompt import CodePromptInput, build_code_prompt
from atlas.harness.code_step_detail import extract_code_detail
from atlas.harness.openai_transport import ModelReply, OpenAITransport
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, model_keys
from atlas.store.code_sessions import AUTO_ADVISOR_MODEL, DEFAULT_ADVISOR_EFFORT, CodeSession
from atlas.store.db import connect
from atlas.store.sessions import (
    DisplayMetadata,
    Message,
    add_message,
    create_session,
)
from atlas.store.sessions import ToolCall as StoredToolCall
from atlas.tools import code_advisor as code_advisor_tool
from atlas.tools.registry import code_checkpoints as code_checkpoints_mod
from atlas.tools.tool_context import (
    CodeAdvisorReply,
    ServiceContext,
    ToolContext,
)
from tests.fakes.fake_openai import FakeOpenAI

NOW = datetime(2026, 12, 20, 16, 0, tzinfo=UTC)
pytestmark = pytest.mark.anyio


def _init_git_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=root, check=True)
    (root / "AGENTS.md").write_text("Always verify edge cases with pytest.\n", encoding="utf-8")
    (root / "math_ops.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)


def test_model_family_and_cross_family_fusion_picking() -> None:
    assert model_family("claude-opus-5-5") == "claude"
    assert model_family("anthropic/claude-opus-5.5") == "claude"
    assert model_family("gpt-6-luna") == "openai"
    assert model_family("gemini-4-carbon") == "gemini"
    assert model_family("deepseek-flash") == "deepseek"
    assert model_family("kimi-k3.1-pro") == "kimi"

    candidates = (
        FusionCandidate("claude-opus-5-5", "claude", "secret:ANTHROPIC_API_KEY"),
        FusionCandidate("gpt-6-luna", "openai", "secret:OPENAI_API_KEY"),
        FusionCandidate("gemini-3.1-pro", "gemini", "secret:GEMINI_API_KEY"),
    )

    for_gemini = pick_fusion_candidate("gemini-4-carbon", candidates)
    assert for_gemini.model == "claude-opus-5-5"
    assert for_gemini.cross_family is True

    for_openai = pick_fusion_candidate("gpt-6-luna", candidates)
    assert for_openai.model == "claude-opus-5-5"
    assert for_openai.cross_family is True

    for_claude = pick_fusion_candidate("claude-sonnet-5-5", candidates)
    assert for_claude.model == "gpt-6-luna"
    assert for_claude.cross_family is True

    single = (FusionCandidate("deepseek-flash", "deepseek", "profile_default"),)
    same_family = pick_fusion_candidate("deepseek-flash", single)
    assert same_family.model == "deepseek-flash"
    assert same_family.cross_family is False


def test_suggest_and_resolve_advisor_target_with_secrets() -> None:
    secrets = {"ANTHROPIC_API_KEY": "sk-ant-test", "OPENAI_API_KEY": "sk-openai-test"}
    with closing(connect()) as connection:
        suggested = suggest_fusion_advisor(
            connection,
            writer_model="gpt-6-luna",
            secret_lookup=lambda key: secrets.get(key, ""),
        )
        assert suggested.model == "claude-opus-5-5"
        assert suggested.cross_family is True

        auto_resolved = resolve_advisor_target(
            connection,
            AUTO_ADVISOR_MODEL,
            writer_model="claude-opus-5-5",
            secret_lookup=lambda key: secrets.get(key, ""),
        )
        assert auto_resolved.model == "gpt-6-luna"
        assert auto_resolved.cross_family is True
        assert auto_resolved.auto_selected is True

        explicit = resolve_advisor_target(
            connection,
            "kimi-k3.1-pro",
            writer_model="gpt-6-luna",
            secret_lookup=lambda key: secrets.get(key, ""),
        )
        assert explicit.model == "kimi-k3.1-pro"
        assert explicit.cross_family is True
        assert explicit.auto_selected is False

        off = resolve_advisor_target(connection, None, writer_model="gpt-6-luna")
        assert off.model is None


def test_workspace_diff_snapshot_captures_tracked_and_untracked_changes(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "math_ops.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8"
    )
    (repo / "new_test.py").write_text("def test_add():\n    assert True\n", encoding="utf-8")

    snap = code_checkpoints_mod.workspace_diff_snapshot(repo)
    assert snap is not None
    assert snap.branch == "main"
    assert "math_ops.py" in snap.status_short
    assert "-    return a - b" in snap.diff
    assert "+    return a + b" in snap.diff
    assert "new_test.py" in snap.diff
    assert "def test_add():" in snap.diff


def _seed_large_transcript(connection: object, session_id: str) -> None:
    import sqlite3
    from typing import cast

    db = cast(sqlite3.Connection, connection)
    add_message(
        db,
        session_id,
        Message("user", "Fix subtraction bug in math_ops.py and preserve style."),
        now=NOW.timestamp(),
    )
    for idx in range(5):
        add_message(
            db,
            session_id,
            Message(
                "assistant",
                f"Step {idx}: inspecting module",
                tool_calls=[StoredToolCall(f"c-{idx}", "CodeRead", '{"path":"math_ops.py"}')],
            ),
            now=NOW.timestamp() + idx + 1,
        )
        add_message(
            db,
            session_id,
            Message(
                "tool",
                f"marker-{idx} " + ("x" * 8_000),
                tool_call_id=f"c-{idx}",
                tool_name="CodeRead",
                display_metadata=DisplayMetadata(ok=True),
            ),
            now=NOW.timestamp() + idx + 2,
        )


async def test_ask_code_advisor_forwards_full_transcript_live_diff_and_max_effort(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "math_ops.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8"
    )
    fake_openai.reply("Verified: `math_ops.py` diff fixes subtraction to addition cleanly.")

    with closing(connect()) as connection:
        create_session(
            connection,
            "fusion-1",
            source="chat",
            model="gpt-6-luna",
            now=NOW.timestamp(),
            surface="code",
        )
        code_sessions.upsert(
            connection,
            CodeSession(
                session_id="fusion-1",
                workspace_root=str(repo),
                branch="main",
                repo="acme/repo",
                approval_mode="auto",
                advisor_model="gpt-5.6-luna",
                updated_at=NOW.timestamp(),
            ),
        )
        _seed_large_transcript(connection, "fusion-1")
        primary = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        reviewer = OpenAITransport(
            fake_openai.client(),
            model="gpt-5.6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        runtime = AdvisorRuntime(
            connection,
            lambda model_name: reviewer if model_name == "gpt-5.6-luna" else primary,
            primary,
            lambda: NOW,
        )
        reply = await ask_code_advisor(
            runtime,
            "fusion-1",
            "Verify the fix before I deliver.",
            context_note="pytest passed (1/1).",
            phase="verify",
        )

    assert isinstance(reply, CodeAdvisorReply)
    assert reply.model == "gpt-5.6-luna"
    assert reply.effort == DEFAULT_ADVISOR_EFFORT
    assert reply.phase == "verify"
    assert "Verified" in reply.guidance

    req = fake_openai.requests[0]
    assert req["model"] == "gpt-5.6-luna"
    assert req["instructions"] == ADVISOR_INSTRUCTIONS
    # OpenAI Responses API maps `max` -> `xhigh`.
    assert req["reasoning"]["effort"] == "xhigh"
    assert "tools" not in req
    # Prefix-stable 3-message structure: [prefix_user, ack_assistant, live_diff_query_user].
    assert len(req["input"]) == 3
    prefix_text = json.dumps(req["input"][0])
    query_text = json.dumps(req["input"][2])
    assert "Always verify edge cases with pytest." in prefix_text
    assert "marker-0" in prefix_text and "marker-4" in prefix_text
    assert len(prefix_text) > 40_000
    assert "`verify`" in query_text
    assert "-    return a - b" in query_text
    assert "+    return a + b" in query_text
    assert "pytest passed (1/1)." in query_text


async def test_code_advisor_tool_emits_model_effort_phase_for_detail_badge() -> None:
    async def fake_port(
        question: str, *, context_note: str = "", phase: str | None = None
    ) -> CodeAdvisorReply:
        assert "race condition" in question
        assert phase == "plan"
        return CodeAdvisorReply(
            guidance="Serialize refreshes behind an asyncio.Lock.",
            model="claude-opus-5-5",
            effort="max",
            phase="plan",
            cross_family=True,
        )

    with closing(connect()) as connection:
        ctx = ToolContext(
            session_id="s-badge",
            memory=MemoryStore(),
            database=connection,
            services=ServiceContext(ask_advisor=fake_port),
        )
        raw = await code_advisor_tool.code_advisor(
            {"question": "Check token refresh race condition.", "phase": "plan"},
            ctx,
        )
    parsed = json.loads(raw)
    assert parsed["model"] == "claude-opus-5-5"
    assert parsed["effort"] == "max"
    assert parsed["phase"] == "plan"
    assert parsed["cross_family"] is True

    detail = extract_code_detail("CodeAdvisor", raw)
    assert detail == {
        "kind": "advisor",
        "output": "Serialize refreshes behind an asyncio.Lock.",
        "advisor_model": "claude-opus-5-5",
        "advisor_effort": "max",
        "advisor_phase": "plan",
    }


def test_code_prompt_activates_three_phase_protocol_only_when_reviewer_is_enabled(
    tmp_path: Path,
) -> None:
    active_session = CodeSession(
        session_id="s-on",
        workspace_root=str(tmp_path),
        advisor_model=AUTO_ADVISOR_MODEL,
    )
    off_session = CodeSession(
        session_id="s-off",
        workspace_root=str(tmp_path),
        advisor_model=None,
    )

    active_prompt = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=None,
            tool_names=("CodeRead", "CodeEdit", "CodeAdvisor"),
            code_session=active_session,
        )
    )
    off_prompt = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=None,
            tool_names=("CodeRead", "CodeEdit", "CodeAdvisor"),
            code_session=off_session,
        )
    )

    assert "phase='plan'" in active_prompt
    assert "phase='verify'" in active_prompt
    assert "tie-breaker" in active_prompt
    assert "live working-tree `git diff`" in active_prompt
    assert "tie-breaker" not in off_prompt


def test_external_harness_fusion_pairing_across_subscriptions() -> None:
    with closing(connect()) as connection:
        config.save_line("model", "chatgpt-subscription")
        assert effective_writer_model(connection, None, harness="claude_code") == "claude-opus-5-5"
        assert effective_writer_model(connection, None, harness="codex") == "gpt-6-luna"
        assert (
            effective_writer_model(connection, None, harness="antigravity") == "gemini-4-hydrogen"
        )

        claude_code_advisor = suggest_fusion_advisor(
            connection, harness="claude_code", secret_lookup=lambda _: ""
        )
        assert claude_code_advisor.model == "gpt-6-luna"
        assert claude_code_advisor.family == "openai"
        assert claude_code_advisor.cross_family is True
        assert claude_code_advisor.source == "subscription:chatgpt"

        antigravity_advisor = suggest_fusion_advisor(
            connection, harness="antigravity", secret_lookup=lambda _: ""
        )
        assert antigravity_advisor.model == "gpt-6-luna"
        assert antigravity_advisor.family == "openai"
        assert antigravity_advisor.cross_family is True
        assert antigravity_advisor.source == "subscription:chatgpt"

        config.save_line("model", "claude-subscription")
        codex_advisor = suggest_fusion_advisor(
            connection, harness="codex", secret_lookup=lambda _: ""
        )
        assert codex_advisor.model == "claude-opus-5-5"
        assert codex_advisor.family == "claude"
        assert codex_advisor.cross_family is True
        assert codex_advisor.source == "subscription:claude"

        resolved_codex = resolve_advisor_target(
            connection, AUTO_ADVISOR_MODEL, harness="codex", secret_lookup=lambda _: ""
        )
        assert resolved_codex.model == "claude-opus-5-5"
        assert resolved_codex.cross_family is True


def test_fusion_pairing_deprioritizes_unbacked_profile_default() -> None:
    backed_openai = FusionCandidate("gpt-6-luna", "openai", "subscription:chatgpt")
    unbacked_claude = FusionCandidate("claude-opus-5-5", "claude", "profile_default")
    unbacked_deepseek = FusionCandidate("deepseek-flash", "deepseek", "profile_default")

    for_antigravity = pick_fusion_candidate("gemini-4-hydrogen", (unbacked_claude, backed_openai))
    assert for_antigravity.model == "gpt-6-luna"
    assert for_antigravity.source == "subscription:chatgpt"
    assert for_antigravity.cross_family is True

    same_family_backed = pick_fusion_candidate("gpt-6-luna", (backed_openai, unbacked_deepseek))
    assert same_family_backed.model == "gpt-6-luna"
    assert same_family_backed.source == "subscription:chatgpt"
    assert same_family_backed.cross_family is False

    with closing(connect()) as connection:
        model_keys.choose_subscription(
            connection, "chatgpt", sign_in="program", model=None, now=NOW.timestamp()
        )
        native = suggest_fusion_advisor(connection, harness="atlas", secret_lookup=lambda _: "")
        assert native.model == "gpt-6-luna"
        assert native.source == "subscription:chatgpt"


async def test_ask_code_advisor_uses_external_harness_for_fusion_pairing(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    with closing(connect()) as connection:
        config.save_line("model", "chatgpt-subscription")
        create_session(
            connection,
            "ext-claude-1",
            source="chat",
            model="claude-opus-5-5",
            now=NOW.timestamp(),
            surface="code",
        )
        code_sessions.upsert(
            connection,
            CodeSession(
                session_id="ext-claude-1",
                workspace_root=str(repo),
                branch="main",
                repo="acme/repo",
                approval_mode="auto",
                advisor_model=AUTO_ADVISOR_MODEL,
                harness="claude_code",
                updated_at=NOW.timestamp(),
            ),
        )
        fake_api = FakeOpenAI()
        fallback = OpenAITransport(fake_api.client(), model="deepseek-flash", profile="dev")
        runtime = AdvisorRuntime(
            connection=connection,
            transport_for=lambda _model: fallback,
            fallback_transport=fallback,
            clock=lambda: NOW,
        )
        mock_codex_once = AsyncMock(return_value=ModelReply("gpt-6-luna", "LGTM."))
        with (
            patch.object(code_advisor.codex_subscription, "once", mock_codex_once),
            patch("atlas.harness.code_advisor_pairing.config.secret", return_value=""),
        ):
            reply = await ask_code_advisor(runtime, "ext-claude-1", "Verify diff.", phase="verify")

    assert reply.model == "gpt-6-luna"
    assert reply.cross_family is True
    mock_codex_once.assert_awaited_once()
    assert mock_codex_once.await_args is not None
    assert mock_codex_once.await_args.kwargs["model_override"] == "gpt-6-luna"
