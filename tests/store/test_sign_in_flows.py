"""Pending OAuth sign-in flows persisted by SHA-256 of state, consumed once before expiry."""

import sqlite3

from atlas.store.sign_in_flows import (
    SignInFlow,
    consume_flow,
    digest_of,
    prune_expired_flows,
    save_flow,
)


def _sample(started_at: float = 1000.0, expires_at: float = 4600.0) -> SignInFlow:
    return SignInFlow(
        provider="google",
        verifier="pkce-verifier-secret",
        redirect_uri="http://127.0.0.1:8700/oauth/callback",
        started_at=started_at,
        expires_at=expires_at,
        at="https://acme.example.com",
        settings={"region": "eu", "organization": "42"},
        admin_link="ab" * 32,
    )


def test_save_and_consume_returns_flow_once_and_stores_only_state_hash(
    database: sqlite3.Connection,
) -> None:
    state = "v1.rowan." + "a" * 64
    flow = _sample()
    save_flow(database, state, flow)

    row = database.execute("SELECT state_sha256 FROM sign_in_flows").fetchone()
    assert row == (digest_of(state),)
    assert row[0] != state

    consumed = consume_flow(database, state, now=4600.0)
    assert consumed == flow
    assert consume_flow(database, state, now=4600.0) is None


def test_consume_returns_none_and_deletes_row_when_expired(database: sqlite3.Connection) -> None:
    state = "v1.rowan." + "b" * 64
    save_flow(database, state, _sample(started_at=1000.0, expires_at=4600.0))

    assert consume_flow(database, state, now=4600.1) is None
    assert database.execute("SELECT COUNT(*) FROM sign_in_flows").fetchone() == (0,)


def test_consume_returns_none_for_unknown_state(database: sqlite3.Connection) -> None:
    assert consume_flow(database, "v1.rowan." + "c" * 64, now=1000.0) is None


def test_prune_expired_flows_removes_only_expired_rows(database: sqlite3.Connection) -> None:
    save_flow(database, "state-expired", _sample(started_at=100.0, expires_at=500.0))
    save_flow(database, "state-exact", _sample(started_at=100.0, expires_at=600.0))
    save_flow(database, "state-live", _sample(started_at=100.0, expires_at=900.0))

    removed = prune_expired_flows(database, now=600.0)

    assert removed == 1
    assert consume_flow(database, "state-expired", now=600.0) is None
    assert consume_flow(database, "state-exact", now=600.0) is not None
    assert consume_flow(database, "state-live", now=600.0) is not None
