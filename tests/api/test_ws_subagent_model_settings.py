"""WebSocket RPC settings and data-recipient reporting for the dedicated subagent model slot."""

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


def test_claude_subscription_subagent_saves_appears_in_get_and_rejects_non_claude_models(
    rpc: Rpc,
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=NOW.timestamp())

    saved = rpc.call(
        "model_key.save_subagent",
        {"mode": "subscription", "model": "claude-haiku-5-5"},
    )
    assert saved["subagent"] is not None
    assert saved["subagent"]["mode"] == "subscription"
    assert saved["subagent"]["subscription"] == "claude"
    assert saved["subagent"]["provider"] is None
    assert saved["subagent"]["model"] == "claude-haiku-5-5"
    assert saved["subagent"]["refused"] is None
    assert saved["subagent"]["address"] is None
    assert saved["subagent"]["notes"] == []
    assert saved["subagent"]["effort"] == "low"

    fetched = rpc.call("model_key.get", {})
    assert fetched["subagent"] == saved["subagent"]

    updated = rpc.call(
        "model_key.save_subagent",
        {
            "mode": "subscription",
            "subscription": "claude",
            "model": "claude-haiku-5-5",
            "effort": "medium",
        },
    )
    assert updated["subagent"]["effort"] == "medium"

    with pytest.raises(RpcError) as wrong_model:
        rpc.call(
            "model_key.save_subagent",
            {"mode": "subscription", "model": "gpt-5.6-luna"},
        )
    assert wrong_model.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as wrong_sub:
        rpc.call(
            "model_key.save_subagent",
            {"mode": "subscription", "subscription": "chatgpt", "model": "claude-haiku-5-5"},
        )
    assert wrong_sub.value.code == RpcErrorCode.INVALID_PARAMS


def test_chatgpt_subscription_subagent_saves_openai_models_and_rejects_claude_models(
    rpc: Rpc,
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "chatgpt", now=NOW.timestamp())

    saved = rpc.call(
        "model_key.save_subagent",
        {"mode": "subscription", "model": "gpt-5.6-luna"},
    )
    assert saved["subagent"]["mode"] == "subscription"
    assert saved["subagent"]["subscription"] == "chatgpt"
    assert saved["subagent"]["provider"] is None
    assert saved["subagent"]["model"] == "gpt-5.6-luna"
    assert saved["subagent"]["effort"] == "low"

    with pytest.raises(RpcError) as wrong_model:
        rpc.call(
            "model_key.save_subagent",
            {"mode": "subscription", "model": "claude-haiku-5-5"},
        )
    assert wrong_model.value.code == RpcErrorCode.INVALID_PARAMS


def test_subscription_mode_rejected_without_active_subscription(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as exc:
        rpc.call(
            "model_key.save_subagent",
            {"mode": "subscription", "model": "claude-haiku-5-5"},
        )
    assert exc.value.code == RpcErrorCode.INVALID_PARAMS
    assert "Connect a Claude or ChatGPT subscription first" in exc.value.message
    assert rpc.call("model_key.get", {})["subagent"] is None


def test_provider_mode_requires_provider_name(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as exc:
        rpc.call(
            "model_key.save_subagent",
            {"mode": "provider", "model": "deepseek-flash"},
        )
    assert exc.value.code == RpcErrorCode.INVALID_PARAMS
    assert "Choose a provider for subagents." in exc.value.message


def test_provider_subagent_reuses_primary_key_without_repasting_and_seals_in_vault(
    rpc: Rpc, providers: FakeProviders
) -> None:
    rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": ANTHROPIC_KEY},
    )

    saved = rpc.call(
        "model_key.save_subagent",
        {
            "mode": "provider",
            "provider": "anthropic",
            "model": "claude-haiku-5-5",
            "key": None,
            "effort": "low",
        },
    )
    assert saved["subagent"]["mode"] == "provider"
    assert saved["subagent"]["subscription"] is None
    assert saved["subagent"]["provider"] == "anthropic"
    assert saved["subagent"]["model"] == "claude-haiku-5-5"
    assert saved["subagent"]["effort"] == "low"
    assert ANTHROPIC_KEY not in str(saved)

    rpc.call("model_key.remove", {})
    with closing(connect()) as db:
        assert model_keys.saved(db) is None
        assert vault.holds_sealed(db) is True

    updated = rpc.call(
        "model_key.save_subagent",
        {
            "mode": "provider",
            "provider": "anthropic",
            "model": "claude-sonnet-5-5",
            "key": None,
            "effort": "high",
        },
    )
    assert updated["subagent"]["model"] == "claude-sonnet-5-5"
    assert updated["subagent"]["effort"] == "high"
    assert ANTHROPIC_KEY not in str(updated)


def test_provider_subagent_on_claude_subscription_reports_recipient_and_removes_cleanly(
    rpc: Rpc, providers: FakeProviders
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=NOW.timestamp())

    saved = rpc.call(
        "model_key.save_subagent",
        {
            "mode": "provider",
            "provider": "deepseek",
            "model": "deepseek-flash",
            "key": DEEPSEEK_KEY,
        },
    )
    assert saved["use"] == "claude-subscription"
    assert saved["subagent"]["mode"] == "provider"
    assert saved["subagent"]["provider"] == "deepseek"
    assert saved["subagent"]["model"] == "deepseek-flash"
    assert DEEPSEEK_KEY not in str(saved)

    recipients = {each["name"]: each for each in saved["recipients"]}
    assert recipients["deepseek"] == {
        "name": "deepseek",
        "shown": "DeepSeek",
        "gets": data_recipients.HELPERS,
        "runs_atlas": False,
    }

    with closing(connect()) as db:
        model_keys.refused_subagent(
            db, "unauthorized", now=NOW.timestamp() + 10, saved_at=saved["subagent"]["saved_at"]
        )
    refused_view = rpc.call("model_key.get", {})
    assert refused_view["subagent"]["refused"] is not None
    assert "deepseek" not in {each["name"] for each in refused_view["recipients"]}

    removed = rpc.call("model_key.remove_subagent", {})
    assert removed["subagent"] is None
    assert removed["use"] == "claude-subscription"
    assert "deepseek" not in {each["name"] for each in removed["recipients"]}


def test_local_model_server_subagent_on_claude_subscription_reports_notes_and_recipient(
    rpc: Rpc, local_server: FakeModelServer
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=NOW.timestamp())

    saved = rpc.call(
        "model_key.save_subagent",
        {
            "mode": "provider",
            "provider": "model-server",
            "model": "qwen3:8b",
            "address": "http://127.0.0.1:11434",
        },
    )
    assert saved["use"] == "claude-subscription"
    assert saved["subagent"]["mode"] == "provider"
    assert saved["subagent"]["provider"] == "model-server"
    assert saved["subagent"]["model"] == "qwen3:8b"
    assert saved["subagent"]["address"] == "http://127.0.0.1:11434/v1"
    assert saved["subagent"]["notes"] == [
        "qwen3:8b can't take pictures, so Atlas can't look at web pages or pictures you send it."
    ]
    recipients = {each["name"]: each for each in saved["recipients"]}
    assert recipients["model-server"] == {
        "name": "model-server",
        "shown": "Your model server",
        "gets": data_recipients.HELPERS,
        "runs_atlas": False,
    }

    removed = rpc.call("model_key.remove_subagent", {})
    assert removed["subagent"] is None
    assert "model-server" not in {each["name"] for each in removed["recipients"]}
