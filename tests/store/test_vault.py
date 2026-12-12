"""The Vault's sealing (`store.vault`): an entry it can't open is set apart, and a wrong key
refuses every save."""

import base64
import secrets
import shutil
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import SecretStr

from atlas import paths
from atlas.store import cloud_secrets, model_keys, vault
from atlas.store.db import connect
from atlas.text_security import redact
from atlas.vault_entries import ContactDetails, LoginDetails
from tests.suite_fixtures import forget_credential_values

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
OTHER_KEY = base64.urlsafe_b64encode(bytes(range(32, 64))).decode()
NOW = 1_800_000_000.0
HOME = ContactDetails(label="Home", addresses=["12 Lake Road, Pune 411001"])
WORK = ContactDetails(label="Work", phones=["+91 98200 12345"])
ACME = LoginDetails(
    sites=["https://acme.com"], username="dana@acme.com", password=SecretStr("correct-horse-9")
)


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _spoil(database: sqlite3.Connection, entry_id: str, sealed: bytes) -> None:
    database.execute("UPDATE vault_entries SET sealed=? WHERE id=?", (sealed, entry_id))


@pytest.mark.parametrize("sealed", [b"short", b"\x00" * 64])
def test_an_entry_that_wont_open_is_unreadable_and_the_rest_keep_working(
    database: sqlite3.Connection, sealed: bytes
) -> None:
    home = vault.save_contact(database, HOME, now=NOW)
    spoiled = vault.save_contact(database, WORK, now=NOW + 1)
    acme = vault.save_login(database, ACME, now=NOW + 2)
    _spoil(database, spoiled.id, sealed)

    assert [entry.id for entry in vault.entries(database)] == [home.id, acme.id]
    assert [(each.id, each.kind) for each in vault.unreadable(database)] == [
        (spoiled.id, "contact")
    ]
    assert vault.login(database, acme.id).password.get_secret_value() == "correct-horse-9"
    assert vault.saved_details(database) == [*HOME.details(), "correct-horse-9"]
    with pytest.raises(vault.NoSuchEntry):
        vault.change_contact(database, spoiled.id, HOME, now=NOW + 3)
    vault.save_contact(database, HOME, now=NOW + 4)

    vault.delete(database, spoiled.id)
    assert vault.unreadable(database) == []


def test_a_key_that_doesnt_open_the_vault_refuses_saves_and_says_so(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = vault.save_contact(database, HOME, now=NOW)
    monkeypatch.setenv("ATLAS_VAULT_KEY", OTHER_KEY)

    assert vault.available() is False
    with pytest.raises(vault.VaultUnavailable, match="Your Vault"):
        vault.save_contact(database, WORK, now=NOW + 1)
    with pytest.raises(vault.VaultUnavailable):
        vault.save_login(database, ACME, now=NOW + 1)
    with pytest.raises(vault.VaultUnavailable):
        vault.entries(database)
    assert vault.saved_details(database) is None

    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    assert vault.available() is True
    assert [entry.id for entry in vault.entries(database)] == [home.id]


def test_an_empty_vault_takes_a_new_key(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = vault.save_contact(database, HOME, now=NOW)
    vault.delete(database, home.id)
    monkeypatch.setenv("ATLAS_VAULT_KEY", OTHER_KEY)

    assert vault.available() is True
    assert vault.saved_details(database) == []
    work = vault.save_contact(database, WORK, now=NOW + 1)
    assert [entry.id for entry in vault.entries(database)] == [work.id]


def test_two_connections_opening_a_new_vault_at_once_both_take_the_first_ones_key(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = secrets.token_hex
    other_first: list[bytes] = []

    def other_connection_makes_its_key_first(size: int) -> str:
        if not other_first:
            other_first.append(b"")
            with closing(connect()) as other:
                other_first[0] = vault.sealing_key(other)
        return made(size)

    monkeypatch.setattr(vault.secrets, "token_hex", other_connection_makes_its_key_first)

    assert vault.sealing_key(database) == other_first[0]
    with closing(connect()) as later:
        assert vault.sealing_key(later) == other_first[0]


def _opens_with(monkeypatch: pytest.MonkeyPatch, key: str) -> bool:
    monkeypatch.setenv("ATLAS_VAULT_KEY", key)
    return vault.available()


def test_only_a_key_that_opens_the_vault_leaves_its_entries_readable(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _opens_with(monkeypatch, OTHER_KEY) is True
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    vault.save_contact(database, HOME, now=NOW)

    assert _opens_with(monkeypatch, KEY) is True
    assert _opens_with(monkeypatch, OTHER_KEY) is False
    assert _opens_with(monkeypatch, "not a key") is False


def test_a_saved_secret_alone_keeps_the_vaults_key(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    cloud_secrets.save(database, "STRIPE_KEY", SecretStr("sk_test_1"), now=NOW)

    assert _opens_with(monkeypatch, KEY) is True
    assert _opens_with(monkeypatch, OTHER_KEY) is False


def test_a_claude_sign_in_token_alone_keeps_the_vaults_key(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_keys.choose_subscription(database, "claude", now=NOW)

    assert _opens_with(monkeypatch, OTHER_KEY) is True, "nothing is sealed without a token"
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    model_keys.choose_subscription(
        database, "claude", SecretStr("sk-ant-oat01-a-setup-token"), now=NOW
    )

    assert _opens_with(monkeypatch, KEY) is True
    assert _opens_with(monkeypatch, OTHER_KEY) is False


def test_whether_the_vault_is_available_is_answered_while_the_engine_holds_the_write_lock(
    database: sqlite3.Connection,
) -> None:
    database.execute("BEGIN IMMEDIATE")
    started = time.monotonic()

    assert vault.available() is True
    assert time.monotonic() - started < 1
    database.execute("ROLLBACK")


def test_without_a_key_an_empty_vault_holds_no_details(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_VAULT_KEY")

    assert vault.available() is False
    assert vault.saved_details(database) == []


def test_an_entry_copied_into_another_profiles_vault_doesnt_open_there(
    database: sqlite3.Connection,
    migrated_database: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    acme = vault.save_login(database, ACME, now=NOW)
    row = database.execute(
        "SELECT id,kind,sealed,created_at,updated_at FROM vault_entries"
    ).fetchone()

    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "other-profile"))
    paths.atlas_home().mkdir()
    shutil.copyfile(migrated_database, paths.database())
    with closing(connect()) as other:
        vault.save_contact(other, HOME, now=NOW)
        other.execute(
            "INSERT INTO vault_entries (id,kind,sealed,created_at,updated_at) VALUES (?,?,?,?,?)",
            row,
        )

        assert [each.id for each in vault.unreadable(other)] == [acme.id]
        with pytest.raises(vault.NoSuchEntry):
            vault.login(other, acme.id)
        assert [entry.details for entry in vault.entries(other)] == [HOME]


def test_a_typed_password_waits_beside_the_saved_one_for_its_own_chat(
    database: sqlite3.Connection,
) -> None:
    saved = vault.save_login(database, ACME, now=NOW)
    vault.hold_new_password(
        database, saved.id, SecretStr("typo-horse-9"), session_id="chat-a", now=NOW
    )

    assert vault.login(database, saved.id).password.get_secret_value() == "correct-horse-9"
    with pytest.raises(vault.NoNewPassword):
        vault.new_password_worked(database, saved.id, session_id="chat-b", now=NOW)
    assert vault.new_passwords_held_in(database, "chat-a", now=NOW) == [saved.id]

    vault.new_password_worked(database, saved.id, session_id="chat-a", now=NOW + 1)

    assert vault.login(database, saved.id).password.get_secret_value() == "typo-horse-9"
    assert vault.new_passwords_held_in(database, "chat-a", now=NOW + 1) == []


def test_editing_a_login_in_settings_drops_a_password_still_waiting(
    database: sqlite3.Connection,
) -> None:
    saved = vault.save_login(database, ACME, now=NOW)
    vault.hold_new_password(
        database, saved.id, SecretStr("typo-horse-9"), session_id="chat-a", now=NOW
    )
    edited = ACME.model_copy(update={"password": SecretStr("set-in-settings-1")})
    vault.change_login(database, saved.id, edited, now=NOW + 1)

    with pytest.raises(vault.NoNewPassword):
        vault.new_password_worked(database, saved.id, session_id="chat-a", now=NOW + 2)
    assert vault.login(database, saved.id).password.get_secret_value() == "set-in-settings-1"


def test_a_typed_password_left_a_day_is_never_used(database: sqlite3.Connection) -> None:
    saved = vault.save_login(database, ACME, now=NOW)
    vault.hold_new_password(
        database, saved.id, SecretStr("typo-horse-9"), session_id="chat-a", now=NOW
    )

    with pytest.raises(vault.NoNewPassword):
        vault.new_password_worked(database, saved.id, session_id="chat-a", now=NOW + 86_401)
    assert vault.login(database, saved.id).password.get_secret_value() == "correct-horse-9"


def _read_back(password: str) -> str:
    return redact(f"Welcome back! Your password {password} was changed.")


def test_a_password_the_vault_saves_holds_or_opens_is_blanked_from_what_atlas_reads(
    database: sqlite3.Connection,
) -> None:
    saved = vault.save_login(database, ACME, now=NOW)
    vault.hold_new_password(
        database, saved.id, SecretStr("typo-horse-9"), session_id="chat-a", now=NOW
    )

    assert _read_back("correct-horse-9") == "Welcome back! Your password [REDACTED] was changed."
    assert _read_back("typo-horse-9") == "Welcome back! Your password [REDACTED] was changed."
    forget_credential_values()
    vault.login(database, saved.id)
    assert "correct-horse-9" not in _read_back("correct-horse-9")


def test_every_saved_password_is_blanked_from_the_engines_start(
    database: sqlite3.Connection,
) -> None:
    vault.save_login(database, ACME, now=NOW)
    vault.save_contact(database, HOME, now=NOW)
    forget_credential_values()

    vault.mask_saved_passwords(database)

    assert "correct-horse-9" not in _read_back("correct-horse-9")


def test_an_engine_without_its_vault_starts_with_nothing_to_blank(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_VAULT_KEY")

    vault.mask_saved_passwords(database)

    assert (
        _read_back("correct-horse-9") == "Welcome back! Your password correct-horse-9 was changed."
    )


def test_a_self_hosted_vault_with_no_key_says_how_to_set_one_up_never_to_wait_on_esoteria(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_VAULT_KEY")

    with pytest.raises(vault.VaultUnavailable) as missing:
        vault.save_contact(database, HOME, now=NOW)

    assert "install command again" in str(missing.value)
    assert "Esoteria" not in str(missing.value)


def test_a_self_hosted_vault_its_key_cant_open_says_so_never_to_wait_on_esoteria(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault.save_contact(database, HOME, now=NOW)
    monkeypatch.setenv("ATLAS_VAULT_KEY", OTHER_KEY)

    with pytest.raises(vault.VaultUnavailable) as refused:
        vault.entries(database)

    assert "isn't the one your details were saved" in str(refused.value)
    assert "Esoteria" not in str(refused.value)


def test_vault_available_probe_logs_nothing_when_key_is_missing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    with caplog.at_level("WARNING", logger="atlas.store.vault"):
        assert vault.available() is False
    assert caplog.records == []
