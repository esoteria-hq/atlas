"""This computer's passkey as the engine keeps it: one public key per Device, registered once, and
the one-time challenges a purchase's Approve is signed over, each taken at most once and never
after it ran out."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import passkeys
from atlas.store.approvals import create_card
from atlas.store.db import connect

MAC = "device-mac"
KEY = b"0Y0\x13\x06\x07*\x86H\xce=\x02\x01public-key-bytes"


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        database.commit()
        yield database


def a_card(database: sqlite3.Connection) -> str:
    return create_card(
        database,
        session_id="s1",
        tool_call_id="call-1",
        connection_id=None,
        account="Ramp",
        kind="finance.buy",
        payload={},
        summary="Buy a ticket",
        now=1.0,
    ).id


def test_a_device_with_no_passkey_has_none() -> None:
    with closing(connect()) as database:
        assert passkeys.passkey_of(database, MAC) is None


def test_a_registered_passkey_is_read_back_for_its_device(database: sqlite3.Connection) -> None:
    passkeys.register(database, MAC, KEY, "es256", now=5.0)

    assert passkeys.passkey_of(database, MAC) == passkeys.Passkey(MAC, KEY, "es256", 5.0)
    assert passkeys.passkey_of(database, "device-other") is None


def test_a_device_registers_its_passkey_once(database: sqlite3.Connection) -> None:
    passkeys.register(database, MAC, KEY, "es256", now=5.0)

    with pytest.raises(passkeys.AlreadyRegistered):
        passkeys.register(database, MAC, b"another key", "es256", now=6.0)
    assert passkeys.passkey_of(database, MAC) == passkeys.Passkey(MAC, KEY, "es256", 5.0)


def test_a_challenge_is_taken_once(database: sqlite3.Connection) -> None:
    card_id = a_card(database)
    issued = passkeys.issue(
        database, device_id=MAC, card_id=card_id, challenge=b"signed words", now=10.0, lasts=300
    )

    taken = passkeys.take(database, issued.id, now=20.0)

    assert taken == passkeys.Challenge(issued.id, MAC, card_id, b"signed words", 310.0)
    assert passkeys.take(database, issued.id, now=21.0) is None


def test_a_challenge_that_ran_out_is_never_taken(database: sqlite3.Connection) -> None:
    issued = passkeys.issue(
        database, device_id=MAC, card_id=a_card(database), challenge=b"w", now=10.0, lasts=300
    )

    assert passkeys.take(database, issued.id, now=310.0) is None


def test_an_unknown_challenge_is_never_taken(database: sqlite3.Connection) -> None:
    assert passkeys.take(database, "no-such-challenge", now=1.0) is None
