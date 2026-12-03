"""Secrets for the cloud computer's commands (`store.cloud_secrets`): sealed with the Vault's key,
listed by name only, replaced and deleted by name, refused when a name is reserved or too much is
held, and masked wherever Atlas shows text once known."""

import base64
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from atlas.store import cloud_secrets
from atlas.store.cloud_secrets import SecretRefused
from atlas.store.db import connect
from atlas.store.vault import sealing_key
from atlas.text_security import redact

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
NOW = 1_800_000_000.0
STRIPE = SecretStr("sk_test_fake0reallylongvalue")


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_a_saved_secret_is_sealed_listed_by_name_and_given_to_commands(
    database: sqlite3.Connection,
) -> None:
    cloud_secrets.save(database, "STRIPE_API_KEY", STRIPE, now=NOW)

    assert [(each.name, each.updated_at) for each in cloud_secrets.listing(database)] == [
        ("STRIPE_API_KEY", NOW)
    ]
    assert cloud_secrets.environment(database) == {"STRIPE_API_KEY": STRIPE.get_secret_value()}
    stored = database.execute("SELECT sealed FROM cloud_secrets").fetchone()[0]
    assert STRIPE.get_secret_value().encode() not in bytes(stored)


def test_a_secret_saved_before_the_length_and_nul_rules_is_left_out_of_commands(
    database: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    """The cloud computer refuses a whole command whose secrets break its rules, so one saved
    before the engine refused them (short, or holding a NUL) is left out, by name in the log."""
    cloud_secrets.save(database, "STRIPE_API_KEY", STRIPE, now=NOW)
    key = sealing_key(database)
    for name, value in (("PIN", "1234"), ("ODD_TOKEN", "abc\0defghijk"), ("BIG", "é" * 16385)):
        database.execute(
            "INSERT INTO cloud_secrets (name, sealed, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (name, _sealed_as_before(key, name, value), NOW, NOW),
        )
    database.commit()

    assert cloud_secrets.environment(database) == {"STRIPE_API_KEY": STRIPE.get_secret_value()}
    assert all(name in caplog.text for name in ("PIN", "ODD_TOKEN", "BIG"))
    assert "1234" not in caplog.text


def _sealed_as_before(key: bytes, name: str, value: str) -> bytes:
    """A value sealed as `cloud_secrets` seals one, whatever the rules for saving it then were."""
    nonce = bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), f"cloud-secret:{name}".encode())


def test_a_secret_is_replaced_by_name_and_deleted(database: sqlite3.Connection) -> None:
    cloud_secrets.save(database, "OPENAI_API_KEY", SecretStr("sk-first-value-0001"), now=NOW)
    cloud_secrets.save(database, "OPENAI_API_KEY", SecretStr("sk-second-value-002"), now=NOW + 5)

    [listed] = cloud_secrets.listing(database)
    assert (listed.created_at, listed.updated_at) == (NOW, NOW + 5)
    assert cloud_secrets.environment(database) == {"OPENAI_API_KEY": "sk-second-value-002"}

    assert cloud_secrets.delete(database, "OPENAI_API_KEY") is True
    assert cloud_secrets.environment(database) == {}
    assert cloud_secrets.delete(database, "OPENAI_API_KEY") is False


@pytest.mark.parametrize(
    "name", ["PATH", "HOME", "LD_PRELOAD", "XDG_CONFIG_HOME", "ATLAS_SECRET_NAMES", "1KEY", "A-B"]
)
def test_a_name_the_runtime_uses_or_no_variable_can_have_is_refused(
    database: sqlite3.Connection, name: str
) -> None:
    with pytest.raises(SecretRefused):
        cloud_secrets.save(database, name, SecretStr("some-long-value-123"), now=NOW)
    assert cloud_secrets.listing(database) == []


def test_too_much_held_is_refused(database: sqlite3.Connection) -> None:
    with pytest.raises(SecretRefused):
        cloud_secrets.save(database, "BIG", SecretStr("x" * (32 * 1024 + 1)), now=NOW)
    for index, kib in enumerate((32, 32, 30)):
        cloud_secrets.save(database, f"PART_{index}", SecretStr("y" * kib * 1024), now=NOW)
    with pytest.raises(SecretRefused):
        cloud_secrets.save(database, "PART_3", SecretStr("y" * 4 * 1024), now=NOW)
    assert len(cloud_secrets.listing(database)) == 3


def test_a_known_secret_is_masked_in_what_atlas_shows(database: sqlite3.Connection) -> None:
    value = "ghp_a1b2c3d4e5f6g7h8i9j0secretvalue"
    cloud_secrets.save(database, "GITHUB_TOKEN", SecretStr(value), now=NOW)

    shown = redact(f"export GITHUB_TOKEN done; echo printed {value} here")

    assert value not in shown
    assert "printed" in shown


@pytest.mark.parametrize("value", ["1234567", "short"])
def test_a_value_too_short_to_mask_is_refused(database: sqlite3.Connection, value: str) -> None:
    with pytest.raises(SecretRefused, match="at least 8 characters"):
        cloud_secrets.save(database, "PIN", SecretStr(value), now=NOW)
    assert cloud_secrets.listing(database) == []


def test_a_value_holding_a_nul_is_refused(database: sqlite3.Connection) -> None:
    with pytest.raises(SecretRefused, match="NUL"):
        cloud_secrets.save(database, "TOKEN", SecretStr("abcd\0efgh-long"), now=NOW)
    assert cloud_secrets.listing(database) == []


def test_secrets_are_limited_by_utf8_bytes(database: sqlite3.Connection) -> None:
    with pytest.raises(SecretRefused, match="32 KiB"):
        cloud_secrets.save(database, "BIG", SecretStr("é" * 16385), now=NOW)
    for index in range(2):
        cloud_secrets.save(database, f"PART_{index}", SecretStr("é" * 16384), now=NOW)
    with pytest.raises(SecretRefused, match="96 KiB"):
        cloud_secrets.save(database, "LAST", SecretStr("é" * 16384), now=NOW)
