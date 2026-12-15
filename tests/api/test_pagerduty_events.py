"""HTTP route tests for PagerDuty Webhooks v3 instant incident push intake."""

import hashlib
import hmac
import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from atlas.api import pagerduty_events
from atlas.integrations import pagerduty_webhooks
from atlas.store import notices, observations, passed_over, routines
from atlas.store.db import connect
from tests.fakes.clock import MovableClock

ROUTE = "b" * 32
SECRET_OLD = "o" * 32
SECRET_NEW = "n" * 32


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 12, 15, 17, 0, tzinfo=UTC))


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def client(database: sqlite3.Connection, clock: MovableClock) -> Iterator[TestClient]:
    app = FastAPI()
    pagerduty_events.add_routes(app, database, clock)
    with TestClient(app) as test_client:
        yield test_client


def _save_routine(
    database: sqlite3.Connection,
    clock: MovableClock,
    *,
    enabled: bool = True,
    name: str = "Incident Triage",
) -> routines.Routine:
    return routines.save(
        database,
        routine_id=None,
        name=name,
        instruction="Triage triggered PagerDuty incidents.",
        schedule=None,
        timezone="UTC",
        enabled=enabled,
        next_at=None,
        now=clock().timestamp(),
        trigger_json=json.dumps({"kind": "event", "source": "pagerduty.incident"}),
    )


def _event_body(
    *,
    event_id: str = "01EVT1",
    event_type: str = "incident.triggered",
    incident_id: str = "PINC100",
    title: str = "Checkout 5xx spike",
) -> bytes:
    payload: dict[str, Any] = {
        "event": {
            "id": event_id,
            "event_type": event_type,
            "occurred_at": "2026-12-15T17:00:00.000Z",
            "data": {
                "id": incident_id,
                "number": 100,
                "title": title,
                "status": "triggered",
                "urgency": "high",
                "service": {"id": "PSVC1", "summary": "Checkout API"},
                "html_url": f"https://acme.pagerduty.com/incidents/{incident_id}",
            },
        }
    }
    return json.dumps(payload).encode("utf-8")


def _sig(secret: str, raw: bytes) -> str:
    return "v1=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()


def test_signed_incident_records_observation_and_deduplicates_replays(
    client: TestClient, database: sqlite3.Connection, clock: MovableClock
) -> None:
    routine = _save_routine(database, clock, enabled=True)
    pagerduty_webhooks.save(
        ROUTE,
        pagerduty_webhooks.Binding(routine.id, generation=1, secrets=(SECRET_OLD, SECRET_NEW)),
    )
    raw = _event_body(event_id="01EVT_LIVE", incident_id="PINC42")
    multi_sig = f"v1={'0' * 64},{_sig(SECRET_NEW, raw)}"

    first = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=raw,
        headers={"X-PagerDuty-Signature": multi_sig},
    )
    assert first.status_code == 202
    assert first.json() == {"accepted": True, "duplicate": False}

    rows = database.execute(
        "SELECT source, resource, version, context_json FROM proactive_observations"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "pagerduty.incident"
    assert rows[0][1] == "PINC42"
    assert rows[0][2] == f"{ROUTE}:1:01EVT_LIVE"
    context = json.loads(rows[0][3])
    assert context["routine_id"] == routine.id
    assert context["event_kind"] == "incident.triggered"
    assert context["event"]["incident_number"] == 100
    assert context["event"]["service_name"] == "Checkout API"
    assert notices.last_taken(database).get("webhook") == clock().timestamp()

    obs = observations.last_kept(database, "pagerduty.incident", "", "PINC42")
    assert obs is not None and pagerduty_events.current(database, obs) is True

    replay = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, raw)},
    )
    assert replay.status_code == 202
    assert replay.json() == {"accepted": True, "duplicate": True}
    count = database.execute("SELECT count(*) FROM proactive_observations").fetchone()[0]
    assert count == 1

    pagerduty_webhooks.save(
        ROUTE,
        pagerduty_webhooks.Binding(routine.id, generation=2, secrets=(SECRET_NEW,)),
    )
    assert pagerduty_events.current(database, obs) is False
    rotated = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_NEW, raw)},
    )
    assert rotated.status_code == 202
    assert rotated.json() == {"accepted": True, "duplicate": False}
    count_after = database.execute("SELECT count(*) FROM proactive_observations").fetchone()[0]
    assert count_after == 2


def test_invalid_or_missing_signature_is_rejected_with_401(
    client: TestClient, database: sqlite3.Connection, clock: MovableClock
) -> None:
    routine = _save_routine(database, clock, enabled=True)
    pagerduty_webhooks.save(
        ROUTE,
        pagerduty_webhooks.Binding(routine.id, generation=1, secrets=(SECRET_OLD,)),
    )
    raw = _event_body(event_id="01EVT_BAD_SIG")

    missing = client.post(f"/events/pagerduty/{ROUTE}", content=raw)
    wrong = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_NEW, raw)},
    )
    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert database.execute("SELECT count(*) FROM proactive_observations").fetchone()[0] == 0
    refused = notices.rejected(database, providers=("webhook",))
    assert len(refused) == 2
    assert all(item.status == 401 for item in refused)


def test_secret_carrying_payload_is_refused_with_400(
    client: TestClient, database: sqlite3.Connection, clock: MovableClock
) -> None:
    routine = _save_routine(database, clock, enabled=True)
    pagerduty_webhooks.save(
        ROUTE,
        pagerduty_webhooks.Binding(routine.id, generation=1, secrets=(SECRET_OLD,)),
    )
    leaked = "ghp_" + ("A1b2C3d4E5" * 3)
    raw = _event_body(event_id="01EVT_SECRET", title=f"Token leaked: {leaked}")

    response = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, raw)},
    )
    assert response.status_code == 400
    assert database.execute("SELECT count(*) FROM proactive_observations").fetchone()[0] == 0
    assert (
        database.execute(
            "SELECT count(*) FROM custom_webhook_receipts WHERE route=?", (ROUTE,)
        ).fetchone()[0]
        == 0
    )


def test_unsupported_event_type_ignored_and_malformed_or_oversized_rejected(
    client: TestClient, database: sqlite3.Connection, clock: MovableClock
) -> None:
    routine = _save_routine(database, clock, enabled=True)
    pagerduty_webhooks.save(
        ROUTE,
        pagerduty_webhooks.Binding(routine.id, generation=1, secrets=(SECRET_OLD,)),
    )

    ignored_raw = _event_body(event_id="01EVT_IGNORED", event_type="service.updated")
    ignored = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=ignored_raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, ignored_raw)},
    )
    assert ignored.status_code == 200
    assert ignored.json() == {"accepted": False, "ignored": True}

    bad_raw = b"{not-json"
    bad = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=bad_raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, bad_raw)},
    )
    assert bad.status_code == 400

    oversized_raw = b" " * (pagerduty_events.MOST_BYTES + 1)
    oversized = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=oversized_raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, oversized_raw)},
    )
    assert oversized.status_code == 413
    assert database.execute("SELECT count(*) FROM proactive_observations").fetchone()[0] == 0


def test_disarmed_vs_armed_routine_controls_observation_vs_passed_over(
    client: TestClient, database: sqlite3.Connection, clock: MovableClock
) -> None:
    routine = _save_routine(database, clock, enabled=False, name="On-Call Triage")
    pagerduty_webhooks.save(
        ROUTE,
        pagerduty_webhooks.Binding(routine.id, generation=1, secrets=(SECRET_OLD,), armed=0),
    )

    disarmed_raw = _event_body(event_id="01EVT_TEST", incident_id="PINC1")
    disarmed = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=disarmed_raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, disarmed_raw)},
    )
    assert disarmed.status_code == 202
    assert disarmed.json() == {"accepted": True, "duplicate": False}
    assert database.execute("SELECT count(*) FROM proactive_observations").fetchone()[0] == 0
    skipped = passed_over.matching(database, item_id="01EVT_TEST")
    assert len(skipped) == 1
    assert skipped[0].item.reason == "disarmed"
    assert skipped[0].item.container == ROUTE

    pagerduty_webhooks.arm(routine.id)
    armed_raw = _event_body(event_id="01EVT_PAUSED", incident_id="PINC2")
    armed = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=armed_raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, armed_raw)},
    )
    assert armed.status_code == 202
    assert armed.json() == {"accepted": True, "duplicate": False}
    assert database.execute("SELECT count(*) FROM proactive_observations").fetchone()[0] == 1


def test_unknown_route_and_deleted_routine_return_404(
    client: TestClient, database: sqlite3.Connection, clock: MovableClock
) -> None:
    unknown_route = "c" * 32
    raw = _event_body(event_id="01EVT_UNKNOWN")
    unknown = client.post(
        f"/events/pagerduty/{unknown_route}",
        content=raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, raw)},
    )
    assert unknown.status_code == 404

    routine = _save_routine(database, clock, enabled=True)
    pagerduty_webhooks.save(
        ROUTE,
        pagerduty_webhooks.Binding(routine.id, generation=1, secrets=(SECRET_OLD,)),
    )
    database.execute("UPDATE routines SET deleted=1 WHERE id=?", (routine.id,))
    database.commit()

    deleted = client.post(
        f"/events/pagerduty/{ROUTE}",
        content=raw,
        headers={"X-PagerDuty-Signature": _sig(SECRET_OLD, raw)},
    )
    assert deleted.status_code == 404
    refused = notices.rejected(database, providers=("webhook",))
    assert len(refused) == 2
    assert all(item.status == 404 for item in refused)
