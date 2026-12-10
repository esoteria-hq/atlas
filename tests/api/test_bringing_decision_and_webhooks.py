"""Settings › What Atlas brings you: Decision model filter and self-hosted webhook routing RPCs,
including Vault-sealed relay token storage (`write_private`)."""

from __future__ import annotations

import json

import pytest

from atlas import config, paths
from atlas.integrations import webhook_config
from tests.api.rpc import Rpc, RpcError

INVALID_PARAMS = -32602


def test_bringing_read_and_set_decision_updates_config_and_effective_provider(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    page = rpc.call("bringing.read")
    assert page["decision"] == {
        "provider": "auto",
        "effective": "llm",
        "typesafe_configured": False,
        "llm_checks": 0,
    }

    after_off = rpc.call("bringing.set_decision", {"provider": "off"})
    assert after_off["decision"] == {
        "provider": "off",
        "effective": "off",
        "typesafe_configured": False,
        "llm_checks": 0,
    }
    assert config.decision_model().provider == "off"

    after_llm = rpc.call("bringing.set_decision", {"provider": "llm"})
    assert after_llm["decision"]["provider"] == "llm"
    assert after_llm["decision"]["effective"] == "llm"
    assert config.decision_model().provider == "llm"


def test_bringing_set_webhooks_seals_relay_token_and_validates_urls(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_PUBLIC_URL", raising=False)
    monkeypatch.delenv("ATLAS_WEBHOOK_RELAY_URL", raising=False)
    monkeypatch.delenv("ATLAS_WEBHOOK_RELAY_TOKEN", raising=False)

    initial = rpc.call("bringing.read")
    assert initial["webhooks"] == {
        "hosted": False,
        "mode": "auto",
        "effective": "off",
        "public_url": None,
        "relay_url": None,
        "relay_token_set": False,
        "relay_connected": False,
        "restart_needed": False,
    }

    # Invalid URLs are refused without modifying config.
    with pytest.raises(RpcError) as bad_pub:
        rpc.call(
            "bringing.set_webhooks",
            {"mode": "direct", "public_url": "http://insecure.example.com"},
        )
    assert bad_pub.value.code == INVALID_PARAMS

    with pytest.raises(RpcError) as bad_relay:
        rpc.call(
            "bringing.set_webhooks",
            {"mode": "relay", "relay_url": "https://not-a-ws.example.com"},
        )
    assert bad_relay.value.code == INVALID_PARAMS

    # Saving relay settings seals the token in credentials/ and never writes it to config.yaml.
    secret_token = "relay-super-secret-token-42"
    saved = rpc.call(
        "bringing.set_webhooks",
        {
            "mode": "relay",
            "relay_url": "wss://relay.example.com/ws/relay",
            "relay_token": secret_token,
        },
    )
    assert saved["webhooks"]["mode"] == "relay"
    assert saved["webhooks"]["effective"] == "relay"
    assert saved["webhooks"]["relay_url"] == "wss://relay.example.com/ws/relay"
    assert saved["webhooks"]["relay_token_set"] is True
    assert saved["webhooks"]["restart_needed"] is True
    assert secret_token not in json.dumps(saved)

    config_text = paths.config_file().read_text()
    assert secret_token not in config_text

    token_file = paths.credentials_dir() / webhook_config.RELAY_TOKEN_FILE
    assert token_file.is_file()
    raw_sealed = json.loads(token_file.read_text())
    assert raw_sealed.get("v") == 1 and isinstance(raw_sealed.get("sealed"), str)
    assert secret_token not in token_file.read_text()

    loaded = webhook_config.load()
    assert loaded.mode == "relay"
    assert loaded.relay_url == "wss://relay.example.com/ws/relay"
    assert loaded.relay_token == secret_token

    # Re-saving without relay_token preserves the sealed token; clear_relay_token removes it.
    kept = rpc.call(
        "bringing.set_webhooks",
        {
            "mode": "direct",
            "public_url": "https://hooks.example.com",
            "relay_url": "wss://relay.example.com/ws/relay",
        },
    )
    assert kept["webhooks"]["mode"] == "direct"
    assert kept["webhooks"]["public_url"] == "https://hooks.example.com"
    assert kept["webhooks"]["relay_token_set"] is True
    assert webhook_config.load().relay_token == secret_token

    cleared = rpc.call(
        "bringing.set_webhooks",
        {
            "mode": "off",
            "public_url": None,
            "relay_url": None,
            "clear_relay_token": True,
        },
    )
    assert cleared["webhooks"]["mode"] == "off"
    assert cleared["webhooks"]["relay_token_set"] is False
    assert not token_file.exists()
    assert webhook_config.load().relay_token is None
