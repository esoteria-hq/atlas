"""Backup subscription, per-subscription cooldowns, and time-bounded paid API key fallback
(`store.subscription_waterfall`)."""

import base64
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest
from pydantic import SecretStr

from atlas.store import model_keys, subscription_waterfall, vault
from atlas.store.db import connect
from atlas.store.model_keys import KeyRefused
from atlas.store.subscription_waterfall import SubscriptionSpec

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
NOW = 1_800_000_000.0
TOKEN = SecretStr("sk-ant-oat01-reallylongclaudesetuptokenvalue")


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_backup_subscription_requires_a_different_primary_and_seals_claude_token(
    database: sqlite3.Connection,
) -> None:
    with pytest.raises(KeyRefused):
        subscription_waterfall.save_backup(database, SubscriptionSpec("chatgpt"), now=NOW)

    model_keys.choose_subscription(
        database, "chatgpt", version="0.172.0", model="gpt-6.2-sol", now=NOW
    )

    with pytest.raises(KeyRefused):
        subscription_waterfall.save_backup(database, SubscriptionSpec("chatgpt"), now=NOW)

    saved = subscription_waterfall.save_backup(
        database,
        SubscriptionSpec("claude", token=TOKEN, model="claude-opus-5-5"),
        now=NOW + 1,
    )
    assert saved.name == "claude"
    assert saved.sign_in == "token"
    assert saved.model == "claude-opus-5-5"
    assert subscription_waterfall.backup(database) == saved
    assert subscription_waterfall.subscription_for(database, "chatgpt") == model_keys.subscription(
        database
    )
    assert subscription_waterfall.subscription_for(database, "claude") == saved

    opened = subscription_waterfall.token_for(database, "claude")
    assert opened is not None and opened.get_secret_value() == TOKEN.get_secret_value()
    assert vault.holds_sealed(database) is True


def test_swap_subscriptions_preserves_sealed_token_version_and_model(
    database: sqlite3.Connection,
) -> None:
    model_keys.choose_subscription(
        database, "claude", token=TOKEN, model="claude-opus-5-5", now=NOW
    )
    subscription_waterfall.save_backup(
        database,
        SubscriptionSpec("chatgpt", sign_in="atlas", version="0.172.0", model="gpt-6.2-sol"),
        now=NOW + 1,
    )

    swapped = subscription_waterfall.swap(database, now=NOW + 10)
    assert swapped is not None
    primary, backup = swapped
    assert primary.name == "chatgpt"
    assert primary.sign_in == "atlas"
    assert primary.version == "0.172.0"
    assert primary.model == "gpt-6.2-sol"
    assert backup.name == "claude"
    assert backup.sign_in == "token"
    assert backup.model == "claude-opus-5-5"
    opened = subscription_waterfall.token_for(database, "claude")
    assert opened is not None and opened.get_secret_value() == TOKEN.get_secret_value()


def test_leaving_primary_promotes_backup_and_leaving_backup_keeps_primary(
    database: sqlite3.Connection,
) -> None:
    model_keys.choose_subscription(database, "claude", model="claude-opus-5-5", now=NOW)
    subscription_waterfall.save_backup(
        database,
        SubscriptionSpec("chatgpt", version="0.172.0", model="gpt-6.2-sol"),
        now=NOW + 1,
    )

    assert model_keys.leave_subscription(database, name="chatgpt") is True
    kept = model_keys.subscription(database)
    assert kept is not None and kept.name == "claude"
    assert subscription_waterfall.backup(database) is None

    subscription_waterfall.save_backup(
        database,
        SubscriptionSpec("chatgpt", version="0.172.0", model="gpt-6.2-sol"),
        now=NOW + 2,
    )
    assert model_keys.leave_subscription(database, name="claude") is True
    promoted = model_keys.subscription(database)
    assert promoted is not None and promoted.name == "chatgpt"
    assert promoted.model == "gpt-6.2-sol"
    assert subscription_waterfall.backup(database) is None


def test_cooldown_tracks_per_subscription_and_auto_expires_at_reset(
    database: sqlite3.Connection,
) -> None:
    subscription_waterfall.record_cooldown(
        database, "claude", now=NOW, resets_at=NOW + 300, reason="rate_limit"
    )
    cd = subscription_waterfall.active_cooldown(database, "claude", now=NOW + 100)
    assert cd is not None
    assert cd.resets_at == NOW + 300
    assert subscription_waterfall.active_cooldown(database, "chatgpt", now=NOW + 100) is None

    assert subscription_waterfall.active_cooldown(database, "claude", now=NOW + 300) is None

    subscription_waterfall.record_cooldown(
        database, "chatgpt", now=NOW, resets_at=None, reason="usageLimitExceeded"
    )
    assert subscription_waterfall.active_cooldown(database, "chatgpt", now=NOW + 60) is not None
    assert (
        subscription_waterfall.active_cooldown(
            database, "chatgpt", now=NOW + subscription_waterfall.DEFAULT_COOLDOWN_SECONDS
        )
        is None
    )


def test_paid_fallback_is_off_by_default_and_auto_expires_at_until(
    database: sqlite3.Connection,
) -> None:
    assert subscription_waterfall.active_paid_fallback(database, now=NOW) is None

    approved = subscription_waterfall.approve_paid_fallback(database, now=NOW, until_at=NOW + 600)
    assert approved.until_at == NOW + 600
    assert subscription_waterfall.active_paid_fallback(database, now=NOW + 100) == approved
    assert subscription_waterfall.active_paid_fallback(database, now=NOW + 600) is None

    subscription_waterfall.approve_paid_fallback(database, now=NOW, until_at=NOW + 600)
    subscription_waterfall.clear_paid_fallback(database)
    assert subscription_waterfall.active_paid_fallback(database, now=NOW + 10) is None
