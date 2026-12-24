"""Tests for `code_session.models` RPC and model catalog discovery across connected subscriptions,
saved keys, configured API keys, and session-scoped Fusion advisor suggestions."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from pydantic import SecretStr

from atlas.api.code_models import list_code_models
from atlas.store import code_sessions, model_keys, subscription_waterfall
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.store.sessions import create_session
from tests.api.rpc import Rpc

NOW = datetime(2026, 12, 20, 20, 30, tzinfo=UTC)


def test_list_code_models_combines_dual_subscriptions_saved_keys_and_env_keys(
    tmp_path: Path,
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(
            db, "chatgpt", sign_in="program", model="gpt-5.4", now=NOW.timestamp()
        )
        subscription_waterfall.save_backup(
            db,
            subscription_waterfall.SubscriptionSpec(
                name="claude", sign_in="program", model="claude-opus-5-5"
            ),
            now=NOW.timestamp() + 1,
        )
        model_keys.save(
            db,
            "deepseek",
            "deepseek-v4-pro",
            SecretStr("sk-deepseek-test-1234567890"),
            now=NOW.timestamp() + 2,
            keep_subscription=True,
        )

        secrets = {"GEMINI_API_KEY": "test-gemini-key"}
        result = list_code_models(db, secret_lookup=lambda key: secrets.get(key, ""))

        assert result.default_model == "gpt-5.4"
        assert result.default_label == "GPT-5.4"
        assert result.default_source_label == "ChatGPT plan"
        assert result.suggested_advisor_model == "claude-opus-5-5"

        by_id = {m.id: m for m in result.models}
        assert by_id["gpt-5.4"].source == "subscription_chatgpt"
        assert by_id["gpt-5.4"].source_label == "ChatGPT plan"
        assert by_id["gpt-5.4"].is_default is True

        assert by_id["claude-opus-5-5"].source == "subscription_claude"
        assert by_id["claude-opus-5-5"].source_label == "Claude plan"
        assert by_id["claude-opus-5-5"].family == "claude"

        assert by_id["deepseek-v4-pro"].source == "saved_key"
        assert by_id["deepseek-v4-pro"].source_label == "DeepSeek key"

        assert by_id["gemini-4-hydrogen"].source == "api_key"
        assert by_id["gemini-4-hydrogen"].source_label == "Gemini API"

        # Session-scoped override flips the suggested Fusion advisor cross-family!
        create_session(
            db, "code-s1", source="chat", model="gpt-5.4", now=NOW.timestamp(), surface="code"
        )
        code_sessions.upsert(
            db,
            CodeSession(
                session_id="code-s1",
                workspace_root=str(tmp_path),
                branch="main",
                repo="acme/app",
                approval_mode="ask",
                model_override="claude-opus-5-5",
                updated_at=NOW.timestamp(),
            ),
        )
        scoped = list_code_models(
            db, session_id="code-s1", secret_lookup=lambda key: secrets.get(key, "")
        )
        assert scoped.suggested_advisor_model == "gpt-5.4"


def test_ws_code_session_models_rpc(rpc: Rpc) -> None:
    def _secret(key: str) -> str:
        return "sk-test" if key in {"ANTHROPIC_API_KEY", "OPENAI_API_KEY"} else ""

    with patch("atlas.api.code_models.config.secret", side_effect=_secret):
        res = rpc.call("code_session.models", {})
    assert res["default_model"]
    ids = {item["id"] for item in res["models"]}
    assert "claude-opus-5-5" in ids
    assert "gpt-6-luna" in ids
    assert res["suggested_advisor_model"]


def test_a_vendors_program_is_offered_only_its_own_models(tmp_path: Path) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", model="claude-opus-5-5", now=1.0)
        backup = subscription_waterfall.SubscriptionSpec(name="chatgpt", model="gpt-5.4")
        subscription_waterfall.save_backup(db, backup, now=2.0)
        create_session(db, "c", source="chat", model="m", now=1.0, surface="code")
        code_sessions.upsert(db, CodeSession("c", str(tmp_path), harness="codex"))

        offered = list_code_models(db, session_id="c", secret_lookup=lambda _: "")

    assert offered.default_label == "Codex's own" and offered.default_model == ""
    assert offered.suggested_advisor_model == "claude-opus-5-5"
    assert "gpt-5.4" in {each.id for each in offered.models}
    assert not [each.id for each in offered.models if each.family == "claude"]


def test_list_code_models_external_harnesses_suggest_cross_family_subscriptions(
    tmp_path: Path,
) -> None:
    from atlas import config

    config.save_line("model", "chatgpt-subscription")
    with closing(connect()) as db:
        create_session(db, "cc", source="chat", model="m", now=1.0, surface="code")
        code_sessions.upsert(db, CodeSession("cc", str(tmp_path), harness="claude_code"))
        claude_code_models = list_code_models(db, session_id="cc", secret_lookup=lambda _: "")
        assert claude_code_models.suggested_advisor_model == "gpt-6-luna"

        create_session(db, "ag", source="chat", model="m", now=1.0, surface="code")
        code_sessions.upsert(db, CodeSession("ag", str(tmp_path), harness="antigravity"))
        agy_models = list_code_models(db, session_id="ag", secret_lookup=lambda _: "")
        assert agy_models.suggested_advisor_model == "gpt-6-luna"

    config.save_line("model", "claude-subscription")
    with closing(connect()) as db:
        create_session(db, "cx", source="chat", model="m", now=1.0, surface="code")
        code_sessions.upsert(db, CodeSession("cx", str(tmp_path), harness="codex"))
        codex_models = list_code_models(db, session_id="cx", secret_lookup=lambda _: "")
        assert codex_models.suggested_advisor_model == "claude-opus-5-5"


def test_code_session_get_suggests_harness_aware_fusion_advisor(rpc: Rpc, tmp_path: Path) -> None:
    from atlas import config

    config.save_line("model", "chatgpt-subscription")
    with (
        patch("atlas.harness.code_advisor_pairing.config.secret", return_value=""),
        patch(
            "atlas.api.code_session_handlers.workspace_identity",
            return_value=type("W", (), {"root": str(tmp_path), "branch": "main", "repo": "r"})(),
        ),
    ):
        created = rpc.call(
            "code_session.create",
            {"workspace_root": str(tmp_path), "harness": "claude_code"},
        )
    assert created["session"]["suggested_advisor_model"] == "gpt-6-luna"


def test_list_code_models_surfaces_config_subscription_and_cooldown_state() -> None:
    from atlas import config

    config.save_line("model", "claude-subscription")
    reset = NOW.timestamp() + 600.0
    with closing(connect()) as db:
        subscription_waterfall.record_cooldown(
            db, "claude", now=NOW.timestamp(), resets_at=reset, reason="rate_limit"
        )
        result = list_code_models(db, now=NOW.timestamp(), secret_lookup=lambda _: "")

    by_id = {m.id: m for m in result.models}
    assert by_id["claude-opus-5-5"].source == "subscription_claude"
    assert by_id["claude-opus-5-5"].source_label == "Claude plan (cooling down)"
    claude_cap = next(c for c in result.subscriptions if c.name == "claude")
    assert claude_cap.role == "primary"
    assert claude_cap.native_harness is True
    assert claude_cap.external_harness == "claude_code"
    assert claude_cap.cooling_down is True
    assert claude_cap.resets_at == reset


def test_list_code_models_surfaces_gemini_antigravity_capabilities(tmp_path: Path) -> None:
    agy = tmp_path / "agy"
    agy.write_text("#!/bin/sh\n", encoding="utf-8")
    agy.chmod(0o755)

    def _find(cmd: str) -> Path | None:
        return agy if cmd == "agy" else None

    with (
        patch("atlas.config_coding_agents.find_code_harness_binary", side_effect=_find),
        closing(connect()) as db,
    ):
        native = list_code_models(db, now=NOW.timestamp(), secret_lookup=lambda _: "")
        gemini_native = next(c for c in native.subscriptions if c.name == "gemini")
        assert gemini_native.role == "program"
        assert gemini_native.cli_available is True
        assert gemini_native.native_harness is False
        assert gemini_native.external_harness == "antigravity"
        assert all(m.source != "subscription_gemini" for m in native.models)

        create_session(db, "agy-s", source="chat", model="m", now=1.0, surface="code")
        code_sessions.upsert(db, CodeSession("agy-s", str(tmp_path), harness="antigravity"))
        ext = list_code_models(
            db, session_id="agy-s", now=NOW.timestamp(), secret_lookup=lambda _: ""
        )

    assert ext.default_label == "Antigravity's own"
    assert ext.default_source_label == "Gemini plan (Antigravity)"
    assert any(
        m.family == "gemini"
        and m.source == "subscription_gemini"
        and m.source_label == "Gemini plan (Antigravity)"
        for m in ext.models
    )
    assert any(
        c.name == "gemini" and c.external_harness == "antigravity" for c in ext.subscriptions
    )
