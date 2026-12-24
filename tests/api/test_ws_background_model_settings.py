"""WebSocket RPC settings and data-recipient reporting for the dedicated background model slot."""

import base64
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.api import data_recipients
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness import own_model
from atlas.store import model_keys, vault
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_model_providers import FakeProviders
from tests.fakes.fake_model_server import FakeModelServer, Served

NOW = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
ANTHROPIC_KEY = "sk-ant-api03-the-users-own-key"
DEEPSEEK_KEY = "sk-the-users-deepseek-key"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={ANTHROPIC_KEY, DEEPSEEK_KEY})
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


@pytest.fixture
def local_server() -> Iterator[FakeModelServer]:
    fake = FakeModelServer({"qwen3:8b": Served(window=131_072)})
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def test_background_inherit_effort_saves_and_resets_without_vault_seal(rpc: Rpc) -> None:
    initial = rpc.call("model_key.get", {})
    assert initial["background"] == {"mode": "inherit", "effort": "medium", "saved_at": None}

    saved = rpc.call("model_key.save_background", {"mode": "inherit", "effort": "low"})
    assert saved["background"]["mode"] == "inherit"
    assert saved["background"]["effort"] == "low"
    assert saved["background"]["saved_at"] is not None

    with closing(connect()) as db:
        assert vault.holds_sealed(db) is False

    removed = rpc.call("model_key.remove_background", {})
    assert removed["background"] == {"mode": "inherit", "effort": "medium", "saved_at": None}


def test_claude_subscription_background_saves_validates_models_and_resets(rpc: Rpc) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=NOW.timestamp())

    saved = rpc.call(
        "model_key.save_background",
        {"mode": "subscription", "model": "claude-haiku-5-5"},
    )
    assert saved["background"]["mode"] == "subscription"
    assert saved["background"]["subscription"] == "claude"
    assert saved["background"]["model"] == "claude-haiku-5-5"
    assert saved["background"]["effort"] == "medium"

    updated = rpc.call(
        "model_key.save_background",
        {
            "mode": "subscription",
            "subscription": "claude",
            "model": "claude-haiku-5-5",
            "effort": "low",
        },
    )
    assert updated["background"]["effort"] == "low"

    with pytest.raises(RpcError) as wrong_model:
        rpc.call(
            "model_key.save_background",
            {"mode": "subscription", "model": "gpt-5.6-luna"},
        )
    assert wrong_model.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as wrong_sub:
        rpc.call(
            "model_key.save_background",
            {"mode": "subscription", "subscription": "chatgpt", "model": "claude-haiku-5-5"},
        )
    assert wrong_sub.value.code == RpcErrorCode.INVALID_PARAMS


def test_subscription_background_rejected_without_active_subscription(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as exc:
        rpc.call(
            "model_key.save_background",
            {"mode": "subscription", "model": "claude-haiku-5-5"},
        )
    assert exc.value.code == RpcErrorCode.INVALID_PARAMS
    assert "Connect a Claude or ChatGPT subscription first" in exc.value.message


def test_provider_background_reuses_primary_key_and_steps_deepseek_default_effort_to_low(
    rpc: Rpc, providers: FakeProviders
) -> None:
    rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": ANTHROPIC_KEY},
    )

    saved = rpc.call(
        "model_key.save_background",
        {
            "mode": "provider",
            "provider": "anthropic",
            "model": "claude-haiku-5-5",
            "key": None,
            "effort": "low",
        },
    )
    assert saved["background"]["mode"] == "provider"
    assert saved["background"]["provider"] == "anthropic"
    assert saved["background"]["model"] == "claude-haiku-5-5"
    assert saved["background"]["effort"] == "low"
    assert ANTHROPIC_KEY not in str(saved)

    deepseek = rpc.call(
        "model_key.save_background",
        {
            "provider": "deepseek",
            "model": "deepseek-flash",
            "key": DEEPSEEK_KEY,
        },
    )
    assert deepseek["background"]["mode"] == "provider"
    assert deepseek["background"]["provider"] == "deepseek"
    assert deepseek["background"]["effort"] == "low"
    recipients = {each["name"]: each for each in deepseek["recipients"]}
    assert recipients["deepseek"]["gets"] == data_recipients.BACKGROUND


def test_keyless_local_model_server_background_saves_with_null_key(
    rpc: Rpc, local_server: FakeModelServer
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=NOW.timestamp())

    saved = rpc.call(
        "model_key.save_background",
        {
            "mode": "provider",
            "provider": "model-server",
            "model": "qwen3:8b",
            "address": "http://127.0.0.1:11434",
        },
    )
    assert saved["background"]["mode"] == "provider"
    assert saved["background"]["provider"] == "model-server"
    assert saved["background"]["address"] == "http://127.0.0.1:11434/v1"
    assert saved["background"]["effort"] == "medium"
