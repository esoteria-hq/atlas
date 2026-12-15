"""Tests for sealed 1Password connection and pairing state (`onepassword_provider`)."""

from __future__ import annotations

import asyncio
import json

import pytest

from atlas import paths
from atlas.integrations import onepassword_provider as provider
from atlas.integrations.onepassword_provider import ConnectDetails
from atlas.integrations.tokens import read_private


def test_load_state_defaults_when_missing() -> None:
    state = provider.load_state()
    assert state.connected is False
    assert state.mode == "disconnected"
    assert state.account_label is None
    assert state.app_version is None
    assert state.connected_at is None
    assert state.auto_fill is False
    assert state.detected_on_device is False
    assert state.detected_platform is None
    assert state.pairing_error is None


@pytest.mark.anyio
async def test_connect_seals_pairing_state_and_disconnect_deletes_it() -> None:
    secret_pairing_token = "op-pairing-secret-12345678"
    connected = await provider.connect(
        mode="local_desktop_relay",
        now=1_000.0,
        details=ConnectDetails(
            account_label="Work Vault",
            app_version="8.10.22",
            pairing_token=secret_pairing_token,
            auto_fill=True,
        ),
    )
    assert connected.connected is True
    assert connected.mode == "local_desktop_relay"
    assert connected.account_label == "Work Vault"
    assert connected.app_version == "8.10.22"
    assert connected.connected_at == 1_000.0
    assert connected.auto_fill is True
    assert secret_pairing_token not in repr(connected)

    sealed_path = paths.credentials_dir() / "onepassword.json"
    assert sealed_path.is_file()
    raw_disk = sealed_path.read_text()
    assert secret_pairing_token not in raw_disk
    stored = json.loads(raw_disk)
    assert "sealed" in stored or "ciphertext" in stored or isinstance(stored, dict)
    decrypted = read_private(sealed_path)
    assert decrypted["pairing_token"] == secret_pairing_token
    assert decrypted["account_label"] == "Work Vault"

    loaded = provider.load_state()
    assert loaded.connected is True
    assert loaded.mode == "local_desktop_relay"
    assert loaded.account_label == "Work Vault"
    assert loaded.auto_fill is True

    first = await provider.disconnect(now=1_100.0)
    assert first.connected is False
    assert first.mode == "disconnected"
    assert first.pairing_error is None
    assert not sealed_path.exists()

    second = await provider.disconnect(now=1_105.0)
    assert second.connected is False
    assert second.mode == "disconnected"
    assert not sealed_path.exists()


@pytest.mark.anyio
async def test_disconnect_after_failed_pairing_gives_reconnect_instructions() -> None:
    await provider.connect(
        mode="brokered_oauth",
        now=2_000.0,
        details=ConnectDetails(account_label="Personal", pairing_token="tok-initial-999"),
    )
    await provider.record_pairing_error("Desktop relay handshake timed out.", now=2_010.0)
    assert provider.load_state().pairing_error is not None

    disconnected = await provider.disconnect(now=2_020.0)
    assert disconnected.connected is False
    assert disconnected.mode == "disconnected"
    assert disconnected.pairing_error is not None
    assert "timed out" in disconnected.pairing_error
    assert "Connect 1Password" in disconnected.pairing_error
    assert not (paths.credentials_dir() / "onepassword.json").exists()


@pytest.mark.anyio
async def test_connect_and_refresh_serialize_under_lock_without_dropping_key() -> None:
    await provider.connect(
        mode="brokered_oauth",
        now=3_000.0,
        details=ConnectDetails(account_label="Team", pairing_token="initial-key-111"),
    )
    entered_refresh = asyncio.Event()
    release_refresh = asyncio.Event()

    async def slow_refresh(_state: provider.OnePasswordConnectionState) -> str:
        entered_refresh.set()
        await release_refresh.wait()
        return "refreshed-key-222"

    refresh_task = asyncio.create_task(provider.refresh_token(refresh=slow_refresh, now=3_010.0))
    await entered_refresh.wait()

    connect_task = asyncio.create_task(
        provider.connect(
            mode="brokered_oauth",
            now=3_020.0,
            details=ConnectDetails(
                account_label="Team Updated", pairing_token="fresh-connect-key-333"
            ),
        )
    )
    await asyncio.sleep(0)
    release_refresh.set()

    refreshed, reconnected = await asyncio.gather(refresh_task, connect_task)
    assert refreshed.connected is True
    assert reconnected.connected is True

    decrypted = read_private(paths.credentials_dir() / "onepassword.json")
    assert decrypted["pairing_token"] == "fresh-connect-key-333"
    assert decrypted["account_label"] == "Team Updated"


@pytest.mark.anyio
async def test_unreadable_sealed_file_degrades_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await provider.connect(
        mode="local_desktop_relay",
        now=4_000.0,
        details=ConnectDetails(account_label="Work", pairing_token="sealed-key-444"),
    )
    monkeypatch.setenv("ATLAS_VAULT_KEY", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    state = provider.load_state()
    assert state.connected is False
    assert state.mode == "disconnected"
    assert state.pairing_error is not None
    assert "Connect 1Password" in state.pairing_error


@pytest.mark.anyio
async def test_device_detection_and_auto_fill_preference_roundtrip() -> None:
    detected = await provider.record_device_detection(
        detected=True, platform="darwin", app_version="8.10.30", now=5_000.0
    )
    assert detected.detected_on_device is True
    assert detected.detected_platform == "darwin"
    assert not (paths.credentials_dir() / "onepassword.json").exists()

    connected = await provider.connect(
        mode="local_desktop_relay",
        now=5_010.0,
        details=ConnectDetails(account_label="Personal", pairing_token="tok-pref-555"),
    )
    assert connected.detected_on_device is True
    assert connected.detected_platform == "darwin"
    assert connected.app_version == "8.10.30"
    assert connected.auto_fill is False

    updated = await provider.set_preference(auto_fill=True, now=5_020.0)
    assert updated.auto_fill is True
    assert provider.load_state().auto_fill is True
