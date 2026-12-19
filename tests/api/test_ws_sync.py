"""Full /ws RPC round-trips and multi-client broadcasts for cross-device sync and notification
dismissal."""

from contextlib import closing
from datetime import timedelta

from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_ws_notifications import stalls
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


def test_sync_rpc_round_trips_for_cursors_pins_and_reconnect_alerts(
    rpc: Rpc, clock: MovableClock
) -> None:
    initial = rpc.call("sync.state")
    assert initial == {
        "seen_baseline": None,
        "seen_cursors": {},
        "pinned_sessions": [],
        "pinned_library": [],
        "reconnect_alert_channel": "none",
        "reconnect_alert_target": None,
    }

    session_a = rpc.call("session.create")["session_id"]
    session_b = rpc.call("session.create")["session_id"]

    t0 = clock().timestamp()
    after_read = rpc.call(
        "sync.mark_read",
        {
            "session_id": session_a,
            "seen_at": t0 + 10.0,
            "last_message_id": "msg-10",
            "baseline": t0,
            "device_id": "mac-pro",
        },
    )
    assert after_read["seen_baseline"] == t0
    assert after_read["seen_cursors"] == {session_a: t0 + 10.0}

    # Older cursor never regresses an already-advanced read cursor or baseline.
    after_older = rpc.call(
        "sync.mark_read",
        {
            "session_id": session_a,
            "seen_at": t0 + 5.0,
            "baseline": t0 - 100.0,
            "device_id": "iphone",
        },
    )
    assert after_older["seen_baseline"] == t0
    assert after_older["seen_cursors"][session_a] == t0 + 10.0

    clock.now += timedelta(seconds=5)
    rpc.call(
        "sync.set_pin",
        {"kind": "session", "item_id": session_a, "pinned": True, "device_id": "mac-pro"},
    )
    clock.now += timedelta(seconds=5)
    rpc.call(
        "sync.set_pin",
        {"kind": "session", "item_id": session_b, "pinned": True, "device_id": "mac-pro"},
    )
    pinned = rpc.call(
        "sync.set_pin",
        {"kind": "library", "item_id": "doc-42", "pinned": True, "device_id": "mac-pro"},
    )
    assert pinned["pinned_sessions"] == [session_b, session_a]
    assert pinned["pinned_library"] == ["doc-42"]

    unpinned = rpc.call(
        "sync.set_pin",
        {"kind": "session", "item_id": session_b, "pinned": False, "device_id": "web"},
    )
    assert unpinned["pinned_sessions"] == [session_a]

    routed = rpc.call(
        "sync.set_reconnect_alerts",
        {"channel": "slack", "target": "#alerts", "device_id": "mac-pro"},
    )
    assert routed["reconnect_alert_channel"] == "slack"
    assert routed["reconnect_alert_target"] == "#alerts"

    snapshot = rpc.call("sync.state")
    assert snapshot == routed


def test_sync_mutations_broadcast_live_to_other_connected_clients(
    client: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    with (
        client.websocket_connect("/ws") as sock_a,
        client.websocket_connect("/ws") as sock_b,
    ):
        rpc_a = Rpc(sock_a)
        rpc_b = Rpc(sock_b)

        # Drain any initial connect profile events on both sockets.
        rpc_a.received()
        rpc_b.received()

        stalls(fake_openai)
        session = rpc_a.call("session.create")["session_id"]
        rpc_a.submit(session, "Find the old Acme conversation")
        rpc_a.received()
        rpc_b.received()

        seen_at = clock().timestamp() + 1.0
        req_id = rpc_a.send(
            "sync.mark_read",
            {
                "session_id": session,
                "seen_at": seen_at,
                "device_id": "mac-a",
                "request_key": "mark-read-1",
            },
        )
        assert "sync.changed" not in rpc_a.before_answer(req_id)

        events_a = [
            e for e in rpc_a.received() if e["type"] in {"sync.changed", "notification.dismissed"}
        ]
        events_b = [
            e for e in rpc_b.received() if e["type"] in {"sync.changed", "notification.dismissed"}
        ]
        assert [e["type"] for e in events_a] == ["sync.changed", "notification.dismissed"]
        assert [e["type"] for e in events_b] == ["sync.changed", "notification.dismissed"]

        sync_event = events_b[0]["payload"]
        assert sync_event["source_device_id"] == "mac-a"
        assert sync_event["state"]["seen_cursors"][session] == seen_at

        dismiss_event = events_b[1]["payload"]
        assert dismiss_event["reason"] == "session_read"
        assert dismiss_event["session_ids"] == [session]
        assert len(dismiss_event["notification_ids"]) == 1

        rpc_a.call(
            "sync.set_pin",
            {
                "kind": "session",
                "item_id": session,
                "pinned": True,
                "device_id": "mac-a",
                "request_key": "pin-1",
            },
        )
        pin_events_b = [e for e in rpc_b.received() if e["type"] == "sync.changed"]
        assert len(pin_events_b) == 1
        assert pin_events_b[0]["payload"]["source_device_id"] == "mac-a"
        assert pin_events_b[0]["payload"]["state"]["pinned_sessions"] == [session]


def test_notification_claim_skips_notices_already_read_on_another_device(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    stalls(fake_openai)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Find the old Acme conversation")

    # Seed a future read cursor directly so the pending notice itself stays undelivered until claim.
    future_seen = clock().timestamp() + 60.0
    with closing(connect()) as db:
        db.execute(
            "INSERT INTO session_seen_cursors (session_id, seen_at, updated_at, updated_by_device) "
            "VALUES (?, ?, ?, ?)",
            (session, future_seen, future_seen, "iphone"),
        )

    claimed = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert claimed == []

    with closing(connect()) as db:
        undelivered = db.execute(
            "SELECT count(*) FROM task_notifications WHERE session_id = ? AND delivered = 0",
            (session,),
        ).fetchone()[0]
    assert undelivered == 0


def test_notification_claim_viewing_broadcasts_dismissal_to_other_devices(
    client: TestClient, fake_openai: FakeOpenAI
) -> None:
    with (
        client.websocket_connect("/ws") as sock_a,
        client.websocket_connect("/ws") as sock_b,
    ):
        rpc_a = Rpc(sock_a)
        rpc_b = Rpc(sock_b)

        stalls(fake_openai)
        session = rpc_a.call("session.create")["session_id"]
        rpc_a.submit(session, "Find the old Acme conversation")
        rpc_a.received()
        rpc_b.received()

        result = rpc_a.call(
            "notification.claim", {"device_id": "mac-a", "viewing_session_id": session}
        )
        assert result["notifications"] == []

        dismissals_b = [e for e in rpc_b.received() if e["type"] == "notification.dismissed"]
        assert len(dismissals_b) == 1
        assert dismissals_b[0]["payload"]["reason"] == "claimed_elsewhere"
        assert dismissals_b[0]["payload"]["session_ids"] == [session]
        assert len(dismissals_b[0]["payload"]["notification_ids"]) == 1
