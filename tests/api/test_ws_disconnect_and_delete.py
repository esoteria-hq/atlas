"""Disconnecting Google and deleting what Atlas read from that account, or keeping it."""

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.integrations import google_event_bindings
from atlas.integrations.google_event_bindings import Binding
from atlas.store import connection_forget
from atlas.store.connections import find_connection
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft

READ_FROM_IT = (
    "proactive_observations",
    "app_items",
    "discovery_accounts",
    "discovery_account_identities",
    "discovery_threads",
    "discovery_batches",
    "discovery_findings",
    "knowledge_sources",
    "task_source_origins",
    "source_observation_watermarks",
    "review_source_guards",
    "open_item_coverage",
    "thread_touches",
    "rolodex_threads_read",
    "last_looked",
    "meetings",
    "briefs",
    "source_account_reviews",
    "google_callback_receipts",
)
PRIYAS_ROUTE, SAMS_ROUTE = "a" * 32, "b" * 32


def _seed(connection_id: str, account_key: str, route: str) -> None:
    """One row of everything Atlas keeps from reading the connection's account."""
    observation, meeting = f"obs-{connection_id}", f"meeting-{connection_id}"
    rows: list[tuple[str, dict[str, object]]] = [
        (
            "proactive_observations",
            {
                "id": observation,
                "source": "mail.changed",
                "connection_id": connection_id,
                "resource": "inbox",
                "version": "1",
                "occurred_at": 1.0,
                "received_at": 1.0,
                "context_json": '{"subject": "Renewal terms"}',
            },
        ),
        (
            "app_items",
            {
                "observation_id": observation,
                "app": "gmail",
                "title": "Renewal terms",
                "state": "open",
                "people_json": "[]",
                "link": "https://mail.google.com/x",
            },
        ),
        (
            "discovery_accounts",
            {"connection_id": connection_id, "provider": "google", "account_key": account_key},
        ),
        (
            "discovery_account_identities",
            {"connection_id": connection_id, "provider": "google", "account_key": account_key},
        ),
        (
            "discovery_threads",
            {"connection_id": connection_id, "thread_id": "t1", "received": 1.0},
        ),
        (
            "discovery_batches",
            {"observation_id": observation, "connection_id": connection_id, "threads_json": "[]"},
        ),
        (
            "discovery_findings",
            {
                "identity": f"finding-{connection_id}",
                "connection_id": connection_id,
                "thread_id": "t1",
                "message_id": "m1",
                "kind": "request",
                "quote": "Can you send the renewal terms?",
                "published_at": 1.0,
                "message_key": "m1",
            },
        ),
        (
            "knowledge_sources",
            {
                "id": f"source-{connection_id}",
                "session_id": "s1",
                "root_id": "r1",
                "provider": "google",
                "account": account_key,
                "connection_id": connection_id,
                "resource": "m1",
                "kind": "email",
                "author": "dana@acme.com",
                "observed_at": 1.0,
                "revision": "1",
                "content": "The renewal terms are attached.",
            },
        ),
        (
            "task_source_origins",
            {
                "task_id": "task1",
                "source": "mail.changed",
                "connection_id": connection_id,
                "resource": "inbox",
                "sequence": 1,
            },
        ),
        (
            "review_source_guards",
            {
                "card_id": "card1",
                "source": "mail.changed",
                "connection_id": connection_id,
                "resource": "inbox",
            },
        ),
        (
            "open_item_coverage",
            {
                "item_id": "item1",
                "source": "mail.changed",
                "connection_id": connection_id,
                "resource": "inbox",
                "problem": "",
                "since": 1.0,
                "checked_at": 1.0,
            },
        ),
        ("thread_touches", {"task_id": "task1", "connection_id": connection_id, "thread": "t1"}),
        (
            "rolodex_threads_read",
            {"task_id": "task1", "connection_id": connection_id, "thread_id": "t1"},
        ),
        (
            "last_looked",
            {
                "connection_id": connection_id,
                "product": "mail",
                "looked_by": "round",
                "looked_at": 1.0,
            },
        ),
        (
            "meetings",
            {
                "id": meeting,
                "connection_id": connection_id,
                "calendar_id": "primary",
                "event_id": "e1",
                "snapshot": '{"title": "Renewal call"}',
                "account": f"google:{account_key}",
            },
        ),
        (
            "briefs",
            {
                "id": f"brief-{connection_id}",
                "kind": "pre",
                "occurrence": meeting,
                "meeting_id": meeting,
            },
        ),
        (
            "source_account_reviews",
            {"provider": "google", "account_key": account_key, "grants": "[]", "covered_at": 1.0},
        ),
        ("google_callback_receipts", {"route": route, "delivery_id": "d1", "received_at": 1.0}),
    ]
    with closing(connect()) as database:
        database.execute("PRAGMA foreign_keys=OFF")
        for table, values in rows:
            _insert(database, table, values)


def _insert(database: sqlite3.Connection, table: str, values: dict[str, object]) -> None:
    """`values`, with any other column that must hold something given a stand-in."""
    filled = dict(values)
    for _, name, kind, not_null, default, _ in database.execute(f'PRAGMA table_info("{table}")'):
        if name in filled or not not_null or default is not None:
            continue
        filled[name] = 0 if kind.upper() in {"INTEGER", "REAL"} else f"{table}-{name}"
    names = ", ".join(filled)
    marks = ", ".join("?" for _ in filled)
    database.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(filled.values()))


def _counts(connection_id: str, account_key: str, route: str) -> dict[str, int]:
    """How many rows each place holds of what Atlas read from the connection's account."""
    by_connection = "connection_id = ?"
    where = {
        "app_items": "observation_id IN (SELECT id FROM proactive_observations"
        " WHERE connection_id = ?)",
        "meetings": "connection_id = ?",
        "briefs": "meeting_id = 'meeting-' || ?",
        "source_account_reviews": "account_key = ?",
        "google_callback_receipts": "route = ?",
    }
    keys = {"source_account_reviews": account_key, "google_callback_receipts": route}
    with closing(connect()) as database:
        return {
            table: database.execute(
                f"SELECT count(*) FROM {table} WHERE {where.get(table, by_connection)}",
                (keys.get(table, connection_id),),
            ).fetchone()[0]
            for table in READ_FROM_IT
        }


def _bind(connection_id: str, route: str) -> None:
    google_event_bindings.save(route, Binding(connection_id, "calendar", ("primary",), 1))


def test_disconnect_and_delete_takes_everything_atlas_read_from_that_account_alone(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    priya = connect_google(rpc, browser, fake_google, "priya@acme.com")
    sam = connect_google(rpc, browser, fake_google, "sam@acme.com")
    _bind(priya, PRIYAS_ROUTE)
    _bind(sam, SAMS_ROUTE)
    _seed(priya, "priya@acme.com", PRIYAS_ROUTE)
    _seed(sam, "sam@acme.com", SAMS_ROUTE)
    sams_before = _counts(sam, "sam@acme.com", SAMS_ROUTE)

    assert rpc.call("connection.remove", {"connection_id": priya, "forget": True}) == {}

    assert _counts(priya, "priya@acme.com", PRIYAS_ROUTE) == dict.fromkeys(READ_FROM_IT, 0)
    assert _counts(sam, "sam@acme.com", SAMS_ROUTE) == sams_before == dict.fromkeys(READ_FROM_IT, 1)
    assert [c["id"] for c in rpc.call("connection.list")["connections"]] == [sam]


def test_disconnect_and_keep_leaves_what_atlas_read(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    priya = connect_google(rpc, browser, fake_google, "priya@acme.com")
    _bind(priya, PRIYAS_ROUTE)
    _seed(priya, "priya@acme.com", PRIYAS_ROUTE)
    before = _counts(priya, "priya@acme.com", PRIYAS_ROUTE)

    rpc.call("connection.remove", {"connection_id": priya})

    assert before == dict.fromkeys(READ_FROM_IT, 1)

    assert _counts(priya, "priya@acme.com", PRIYAS_ROUTE) == before
    assert rpc.call("connection.list")["connections"] == []


def test_deleting_goes_ahead_when_google_refuses_to_sign_atlas_out(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, caplog: pytest.LogCaptureFixture
) -> None:
    priya = connect_google(rpc, browser, fake_google, "priya@acme.com")
    _bind(priya, PRIYAS_ROUTE)
    _seed(priya, "priya@acme.com", PRIYAS_ROUTE)
    fake_google.answer("POST", "oauth2.googleapis.com", "/revoke", {"error": "x"}, status=503)

    rpc.call("connection.remove", {"connection_id": priya, "forget": True})

    assert fake_google.revoked
    assert "sign Atlas out" in caplog.text or "signing out" in caplog.text
    assert _counts(priya, "priya@acme.com", PRIYAS_ROUTE) == dict.fromkeys(READ_FROM_IT, 0)
    assert rpc.call("connection.list")["connections"] == []


def test_a_delete_stopped_before_the_connection_went_ends_the_same_when_pressed_again(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    priya = connect_google(rpc, browser, fake_google, "priya@acme.com")
    _bind(priya, PRIYAS_ROUTE)
    _seed(priya, "priya@acme.com", PRIYAS_ROUTE)
    with closing(connect()) as database:
        connection = find_connection(database, priya)
        assert connection is not None
        connection_forget.forget(database, connection, [PRIYAS_ROUTE])

    assert rpc.call("connection.remove", {"connection_id": priya, "forget": True}) == {}

    assert _counts(priya, "priya@acme.com", PRIYAS_ROUTE) == dict.fromkeys(READ_FROM_IT, 0)
    assert rpc.call("connection.list")["connections"] == []


def test_a_meeting_atlas_recorded_stays_with_its_recording(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    priya = connect_google(rpc, browser, fake_google, "priya@acme.com")
    _seed(priya, "priya@acme.com", PRIYAS_ROUTE)
    with closing(connect()) as database:
        database.execute("PRAGMA foreign_keys=OFF")
        _insert(
            database,
            "recordings",
            {"id": "rec1", "meeting_id": f"meeting-{priya}", "state": "ready"},
        )

    rpc.call("connection.remove", {"connection_id": priya, "forget": True})

    with closing(connect()) as database:
        kept = database.execute("SELECT id FROM meetings").fetchall()
    assert kept == [(f"meeting-{priya}",)]


def test_deleting_what_it_read_is_refused_for_an_app_other_than_google(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    outlook = connect_microsoft(rpc, browser, fake_microsoft, "priya@acme.com")

    with pytest.raises(RpcError) as refused:
        rpc.call("connection.remove", {"connection_id": outlook, "forget": True})

    assert refused.value.message == "Only Google's disconnect deletes what Atlas read."
    assert [c["id"] for c in rpc.call("connection.list")["connections"]] == [outlook]
