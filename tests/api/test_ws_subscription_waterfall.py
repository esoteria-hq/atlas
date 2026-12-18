"""WebSocket RPCs for the subscription fallback waterfall: connecting primary + backup,
swapping, disconnecting individually, and explicit paid API-key fallback consent."""

from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import SecretStr

from atlas.harness import claude_subscription, claude_turns, codex_app_server, codex_subscription
from atlas.store import model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.fakes import fake_claude, fake_codex
from tests.fakes.fake_claude import FakeClaude
from tests.fakes.fake_codex import FakeCodex


@pytest.fixture
def subscription_fakes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[tuple[FakeClaude, FakeCodex]]:
    claude_bin = fake_claude.claude_program(tmp_path)
    codex_bin = fake_codex.codex_program(tmp_path)
    monkeypatch.setattr(claude_subscription, "users_claude", lambda: claude_bin)
    monkeypatch.setattr(codex_subscription, "users_codex", lambda: codex_bin)
    claude = FakeClaude()
    codex = FakeCodex()
    claude.answer("ok")
    claude_turns.use_client(claude.connect)
    codex_app_server.use_server(codex.start)
    try:
        yield claude, codex
    finally:
        claude_turns.use_client(None)
        codex_app_server.use_server(None)


def test_connect_backup_swap_and_disconnect_individual_subscriptions(
    rpc: Rpc, subscription_fakes: tuple[FakeClaude, FakeCodex]
) -> None:
    _claude, _codex = subscription_fakes

    view = rpc.call(
        "model_key.use_subscription",
        {"request_key": "k1", "name": "claude", "model": "claude-opus-5-5"},
    )
    assert view["subscription"]["name"] == "claude"
    assert view["waterfall"]["backup"] is None

    view = rpc.call(
        "model_key.use_subscription",
        {"request_key": "k2", "name": "chatgpt", "model": "gpt-6.2-sol", "role": "backup"},
    )
    assert view["subscription"]["name"] == "claude"
    assert view["waterfall"]["backup"]["name"] == "chatgpt"
    assert view["waterfall"]["backup"]["model"] == "gpt-6.2-sol"
    recipient_names = {r["name"] for r in view["recipients"]}
    assert {"anthropic", "openai"}.issubset(recipient_names)

    swapped = rpc.call("model_key.swap_subscriptions", {"request_key": "k3"})
    assert swapped["subscription"]["name"] == "chatgpt"
    assert swapped["waterfall"]["backup"]["name"] == "claude"

    after_leave_backup = rpc.call(
        "model_key.leave_subscription", {"request_key": "k4", "name": "claude"}
    )
    assert after_leave_backup["subscription"]["name"] == "chatgpt"
    assert after_leave_backup["waterfall"]["backup"] is None


def test_approve_and_revoke_paid_fallback_requires_working_saved_key(
    rpc: Rpc, subscription_fakes: tuple[FakeClaude, FakeCodex]
) -> None:
    _claude, _codex = subscription_fakes
    now = 1_800_000_000.0
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=now)

    with pytest.raises(RpcError):
        rpc.call("model_key.approve_paid_fallback", {"request_key": "k1"})

    with closing(connect()) as db:
        model_keys.save(
            db,
            "openai",
            "gpt-6-luna",
            SecretStr("sk-proj-reallylongopenaikey12345"),
            now=now,
            keep_subscription=True,
        )
        waterfall_store.record_cooldown(
            db, "claude", now=now, resets_at=now + 900_000_000.0, reason="rate_limit"
        )

    before = rpc.call("model_key.get", {})
    assert before["waterfall"]["paid_fallback"] is None
    assert before["waterfall"]["limited_until"] is not None

    approved = rpc.call("model_key.approve_paid_fallback", {"request_key": "k2"})
    assert approved["waterfall"]["paid_fallback"] is not None
    assert approved["waterfall"]["paid_fallback"]["provider"] == "openai"
    assert approved["waterfall"]["paid_fallback"]["model"] == "gpt-6-luna"

    revoked = rpc.call("model_key.revoke_paid_fallback", {"request_key": "k3"})
    assert revoked["waterfall"]["paid_fallback"] is None
