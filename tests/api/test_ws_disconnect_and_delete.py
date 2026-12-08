"""Disconnecting Google and deleting what Atlas read from that account, or keeping it."""

import sqlite3
from collections.abc import Callable
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.api import connections
from atlas.integrations import google_event_bindings
from atlas.integrations.google_event_bindings import Binding
from atlas.store import observations
from atlas.store.db import connect
from atlas.store.observations import Observation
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


# Places that need nothing but the connection's id to hold what Atlas read from it.
KEYED_BY_CONNECTION = (
    "discovery_accounts",
    "discovery_account_identities",
    "discovery_threads",
    "knowledge_sources",
    "task_source_origins",
    "review_source_guards",
    "open_item_coverage",
    "thread_touches",
    "rolodex_threads_read",
)


def _seed(connection_id: str, account_key: str, route: str) -> None:
    """One row of everything Atlas keeps from reading the connection's account."""
    with closing(connect()) as database:
        database.execute("PRAGMA foreign_keys=OFF")
        _noticed(database, connection_id)
        for table in KEYED_BY_CONNECTION:
            _insert(database, table, {"connection_id": connection_id})
        _insert(
            database,
            "last_looked",
            {"connection_id": connection_id, "product": "mail", "looked_by": "round"},
        )
        _met(database, connection_id, account_key)
        _insert(database, "google_callback_receipts", {"route": route})


def _noticed(database: sqlite3.Connection, connection_id: str) -> None:
    """A change Atlas noticed in the mail, its app item, and first discovery's quote from it."""
    observation = f"obs-{connection_id}"
    _insert(
        database,
        "proactive_observations",
        {
            "id": observation,
            "source": "mail.changed",
            "connection_id": connection_id,
            "resource": "inbox",
            "context_json": '{"subject": "Renewal terms"}',
        },
    )
    _insert(database, "app_items", {"observation_id": observation, "title": "Renewal terms"})
    _insert(
        database,
        "discovery_batches",
        {"observation_id": observation, "connection_id": connection_id},
    )
    _insert(
        database,
        "discovery_findings",
        {"connection_id": connection_id, "kind": "request", "quote": "Can you send the terms?"},
    )


def _met(database: sqlite3.Connection, connection_id: str, account_key: str) -> None:
    """A meeting from the account's calendar with its brief, and the account's first look."""
    meeting = f"meeting-{connection_id}"
    _insert(
        database,
        "meetings",
        {"id": meeting, "connection_id": connection_id, "account": f"google:{account_key}"},
    )
    _insert(database, "briefs", {"kind": "pre", "occurrence": meeting, "meeting_id": meeting})
    _insert(database, "source_account_reviews", {"provider": "google", "account_key": account_key})


def _insert(database: sqlite3.Connection, table: str, values: dict[str, object]) -> None:
    """`values`, with any other column that must hold something given a stand-in."""
    filled = dict(values)
    for _, name, kind, not_null, default, _ in database.execute(f'PRAGMA table_info("{table}")'):
        if name in filled or not not_null or default is not None:
            continue
        unique = (
            values.get("connection_id") or values.get("meeting_id") or values.get("account_key")
        )
        filled[name] = 0 if kind.upper() in {"INTEGER", "REAL"} else f"{table}-{name}-{unique}"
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


def _engine_quits(_: str) -> None:
    raise RuntimeError("the engine quit")


def test_a_delete_stopped_before_the_connection_went_ends_the_same_when_pressed_again(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    priya = connect_google(rpc, browser, fake_google, "priya@acme.com")
    _bind(priya, PRIYAS_ROUTE)
    _seed(priya, "priya@acme.com", PRIYAS_ROUTE)
    with monkeypatch.context() as cut:
        cut.setattr(connections, "delete_tokens", _engine_quits)
        with pytest.raises(RpcError):
            rpc.call("connection.remove", {"connection_id": priya, "forget": True})

    assert rpc.call("connection.remove", {"connection_id": priya, "forget": True}) == {}

    assert _counts(priya, "priya@acme.com", PRIYAS_ROUTE) == dict.fromkeys(READ_FROM_IT, 0)
    assert rpc.call("connection.list")["connections"] == []


def test_a_read_still_under_way_when_the_delete_finished_keeps_nothing(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    priya = connect_google(rpc, browser, fake_google, "priya@acme.com")
    rpc.call("connection.remove", {"connection_id": priya, "forget": True})
    late = Observation("mail.changed", priya, "inbox", "v2", 0.0, {"subject": "Renewal"}, "event")
    writes: list[Callable[[sqlite3.Connection], object]] = [
        lambda database: observations.receive(database, late, 0.0),
        lambda database: _noticed(database, priya),
        lambda database: _met(database, priya, "priya@acme.com"),
        lambda database: _insert(
            database,
            "last_looked",
            {"connection_id": priya, "product": "mail", "looked_by": "round"},
        ),
        *(
            lambda database, table=table: _insert(database, table, {"connection_id": priya})
            for table in KEYED_BY_CONNECTION
        ),
    ]

    with closing(connect()) as database:
        database.execute("PRAGMA foreign_keys=OFF")
        for write in writes:
            with pytest.raises(sqlite3.IntegrityError, match="Atlas deleted what it read"):
                write(database)

    left = _counts(priya, "priya@acme.com", PRIYAS_ROUTE)
    assert {table: n for table, n in left.items() if n} == {}


def test_a_delete_cut_short_leaves_the_account_readable_when_connected_again(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    priya = connect_google(rpc, browser, fake_google, "priya@acme.com")
    with monkeypatch.context() as cut:
        cut.setattr(connections, "delete_tokens", _engine_quits)
        with pytest.raises(RpcError):
            rpc.call("connection.remove", {"connection_id": priya, "forget": True})
    again = connect_google(rpc, browser, fake_google, "priya@acme.com")
    mail = Observation("mail.changed", again, "inbox", "v1", 0.0, {"subject": "Renewal"}, "event")

    with closing(connect()) as database:
        observations.receive(database, mail, 0.0)
        _insert(
            database,
            "last_looked",
            {"connection_id": again, "product": "mail", "looked_by": "round"},
        )
        kept = database.execute(
            "SELECT count(*) FROM proactive_observations WHERE connection_id = ?", (again,)
        ).fetchone()[0]
    assert kept == 1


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
