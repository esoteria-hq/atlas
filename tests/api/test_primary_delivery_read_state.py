"""End-to-end /ws RPC tests for unified read state and notification settlement across Primary
deliveries (Wake-ups and Briefs)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import timedelta

from fastapi.testclient import TestClient

from atlas.store import db, primary_deliveries, sessions
from atlas.store.db import transaction
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock


def _seed_primary_wakeup(
    database: sqlite3.Connection,
    *,
    primary_id: str,
    primary_session_id: str,
    task_id: str,
    title: str,
    delivered_at: float,
    notification_id: str,
    kind: str = "message",
    notification_delivered: int = 0,
) -> tuple[str, int]:
    bg_session = f"bg-{task_id}"
    with transaction(database):
        sessions.create_session(
            database, bg_session, source="event", model="gpt-5.4", now=delivered_at - 5.0
        )
        bg_msg = sessions.add_message(
            database, bg_session, sessions.Message("user", title), now=delivered_at - 5.0
        )
        database.execute(
            "INSERT INTO tasks(id, session_id, message_id, instruction, trigger, toolset, status,"
            " created_at, updated_at) VALUES(?, ?, ?, ?, 'event', 'wake_up', 'completed', ?, ?)",
            (task_id, bg_session, bg_msg, title, delivered_at - 5.0, delivered_at),
        )
        database.execute(
            "INSERT INTO execution_cards(task_id, routine_id, title, scheduled_at, visible,"
            " origin_kind, origin_id, communication, shown_at, your_move)"
            " VALUES(?, NULL, ?, ?, 1, 'event', ?, 'Summary update.', ?, '')",
            (task_id, title, delivered_at - 5.0, f"obs-{task_id}", delivered_at),
        )
        database.execute(
            "INSERT INTO task_notifications(id, task_id, session_id, kind, heading, created_at,"
            " delivered, unasked, writes_first, settlement_checked)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, 1, 1, 1)",
            (
                notification_id,
                task_id,
                bg_session,
                kind,
                title,
                delivered_at,
                notification_delivered,
            ),
        )
        primary_msg = sessions.add_message(
            database,
            primary_session_id,
            sessions.Message("assistant", f"Update: {title}"),
            now=delivered_at + 1.0,
        )
        primary_deliveries.record(
            database,
            primary_deliveries.PrimaryDelivery(
                task_id=task_id,
                teammate_id=primary_id,
                session_id=primary_session_id,
                message_id=primary_msg,
                delivered_at=delivered_at,
            ),
        )
    return bg_session, primary_msg


def _seed_primary_brief(
    database: sqlite3.Connection,
    *,
    primary_id: str,
    primary_session_id: str,
    brief_id: str,
    task_id: str,
    title: str,
    for_date: str,
    delivered_at: float,
    notification_id: str,
) -> str:
    bg_session = f"bg-{task_id}"
    with transaction(database):
        sessions.create_session(
            database, bg_session, source="job", model="gpt-5.4", now=delivered_at - 5.0
        )
        bg_msg = sessions.add_message(
            database, bg_session, sessions.Message("user", title), now=delivered_at - 5.0
        )
        database.execute(
            "INSERT INTO tasks(id, session_id, message_id, instruction, trigger, toolset, status,"
            " created_at, updated_at) VALUES(?, ?, ?, ?, 'job', 'brief', 'completed', ?, ?)",
            (task_id, bg_session, bg_msg, title, delivered_at - 5.0, delivered_at),
        )
        database.execute(
            "INSERT INTO execution_cards(task_id, routine_id, title, scheduled_at, visible,"
            " origin_kind, origin_id, communication, shown_at, your_move)"
            " VALUES(?, NULL, ?, ?, 1, 'routine', 'brief:morning', '', ?, '')",
            (task_id, title, delivered_at - 5.0, delivered_at),
        )
        database.execute(
            "INSERT INTO briefs(id, kind, title, for_date, created_at, task_id, skill_id,"
            " skill_version, body, read_at, stale, occurrence)"
            " VALUES(?, 'morning', ?, ?, ?, ?, 'morning-brief', '1', 'Rotate credentials.',"
            " NULL, 0, ?)",
            (brief_id, title, for_date, delivered_at, task_id, for_date),
        )
        database.execute(
            "INSERT INTO task_notifications(id, task_id, session_id, kind, heading, created_at,"
            " delivered, unasked, writes_first, settlement_checked)"
            " VALUES(?, ?, ?, 'message', ?, ?, 0, 1, 1, 1)",
            (notification_id, task_id, bg_session, title, delivered_at),
        )
        primary_msg = sessions.add_message(
            database,
            primary_session_id,
            sessions.Message("assistant", f"Morning brief: {title}"),
            now=delivered_at + 1.0,
        )
        primary_deliveries.record(
            database,
            primary_deliveries.PrimaryDelivery(
                task_id=task_id,
                teammate_id=primary_id,
                session_id=primary_session_id,
                message_id=primary_msg,
                delivered_at=delivered_at,
            ),
        )
    return bg_session


def test_reading_primary_settles_proactive_notifications_marks_brief_read_and_dismisses_banners(
    client: TestClient, clock: MovableClock
) -> None:
    with (
        client.websocket_connect("/ws") as sock_a,
        client.websocket_connect("/ws") as sock_b,
    ):
        rpc_a = Rpc(sock_a)
        rpc_b = Rpc(sock_b)
        rpc_a.received()
        rpc_b.received()

        [primary] = rpc_a.call("teammate.list")["teammates"]
        primary_id = str(primary["id"])
        primary_sid = str(primary["session_id"])

        now = clock().timestamp()
        today = clock().date().isoformat()
        with closing(db.connect()) as database:
            bg_brief = _seed_primary_brief(
                database,
                primary_id=primary_id,
                primary_session_id=primary_sid,
                brief_id="brief-morning-1",
                task_id="task-brief-1",
                title="Confirm PopSQL credential rotation",
                for_date=today,
                delivered_at=now - 120.0,
                notification_id="notif-brief-1",
            )
            bg_wake, _ = _seed_primary_wakeup(
                database,
                primary_id=primary_id,
                primary_session_id=primary_sid,
                task_id="wake-1",
                title="GDPx offers a reference for your finance evals",
                delivered_at=now - 60.0,
                notification_id="notif-wake-1",
            )
            # Already-acked banner from an earlier proactive update should still be dismissed by
            # execution_id/session_id when Primary is read.
            bg_acked, _ = _seed_primary_wakeup(
                database,
                primary_id=primary_id,
                primary_session_id=primary_sid,
                task_id="wake-acked",
                title="Already shown banner",
                delivered_at=now - 90.0,
                notification_id="notif-wake-acked",
                notification_delivered=1,
            )
            # A future update delivered after seen_at must remain untouched.
            _seed_primary_wakeup(
                database,
                primary_id=primary_id,
                primary_session_id=primary_sid,
                task_id="wake-later",
                title="Later proactive update",
                delivered_at=now + 60.0,
                notification_id="notif-wake-later",
            )

        cards = {c["id"]: c for c in rpc_a.call("execution.list")["cards"]}
        assert cards["wake-1"]["primary_delivery"]["delivered_at"] == now - 60.0
        docs = {d["id"]: d for d in rpc_a.call("document.list")["documents"]}
        assert docs["brief-morning-1"]["read_at"] is None
        assert docs["brief-morning-1"]["primary_delivery"]["delivered_at"] == now - 120.0

        rpc_a.call(
            "sync.mark_read",
            {
                "session_id": primary_sid,
                "seen_at": now,
                "device_id": "mac-a",
                "request_key": "read-primary-1",
            },
        )

        events_b = rpc_b.received()
        dismissed = [e["payload"] for e in events_b if e["type"] == "notification.dismissed"]
        assert len(dismissed) == 1
        assert set(dismissed[0]["notification_ids"]) == {"notif-brief-1", "notif-wake-1"}
        assert primary_sid in dismissed[0]["session_ids"]
        assert bg_brief in dismissed[0]["session_ids"]
        assert bg_wake in dismissed[0]["session_ids"]
        assert bg_acked in dismissed[0]["session_ids"]
        assert {"task-brief-1", "wake-1", "wake-acked"}.issubset(set(dismissed[0]["execution_ids"]))
        assert "wake-later" not in dismissed[0]["execution_ids"]

        pages_events = [
            page for e in events_b if e["type"] == "pages.changed" for page in e["payload"]["pages"]
        ]
        assert "documents" in pages_events

        docs_after = {d["id"]: d for d in rpc_a.call("document.list")["documents"]}
        assert docs_after["brief-morning-1"]["read_at"] is not None

        # Only the future notification delivered after seen_at stays claimable once clock passes it.
        clock.now += timedelta(seconds=120)
        claimed = rpc_a.call("notification.claim", {"device_id": "mac-b"})["notifications"]
        assert [n["id"] for n in claimed] == ["notif-wake-later"]


def test_viewing_primary_suppresses_delivered_notifications_and_routes_unviewed_to_primary(
    rpc: Rpc, clock: MovableClock
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    primary_id = str(primary["id"])
    primary_sid = str(primary["session_id"])
    now = clock().timestamp()

    with closing(db.connect()) as database:
        _seed_primary_wakeup(
            database,
            primary_id=primary_id,
            primary_session_id=primary_sid,
            task_id="wake-viewed",
            title="Update while looking at Primary",
            delivered_at=now - 10.0,
            notification_id="notif-viewed",
        )

    # Actively viewing Primary suppresses notifications delivered into Primary.
    claimed_while_viewing = rpc.call(
        "notification.claim",
        {"device_id": "mac-1", "viewing_session_id": primary_sid},
    )["notifications"]
    assert claimed_while_viewing == []

    # An unviewed message notification delivered to Primary routes directly to Primary's chat.
    with closing(db.connect()) as database:
        _seed_primary_wakeup(
            database,
            primary_id=primary_id,
            primary_session_id=primary_sid,
            task_id="wake-unviewed",
            title="Update while away from Primary",
            delivered_at=now - 5.0,
            notification_id="notif-unviewed",
        )

    claimed_away = rpc.call("notification.claim", {"device_id": "mac-2"})["notifications"]
    assert len(claimed_away) == 1
    assert claimed_away[0]["id"] == "notif-unviewed"
    assert claimed_away[0]["session_id"] == primary_sid
    assert claimed_away[0]["execution_id"] is None
    assert claimed_away[0]["document_id"] is None

    # Already-read Primary cursor suppresses stale notifications delivered before seen_at.
    rpc.call(
        "sync.mark_read",
        {
            "session_id": primary_sid,
            "seen_at": now + 10.0,
            "device_id": "mac-2",
            "request_key": "read-primary-2",
        },
    )
    with closing(db.connect()) as database:
        _seed_primary_wakeup(
            database,
            primary_id=primary_id,
            primary_session_id=primary_sid,
            task_id="wake-stale",
            title="Stale update before read cursor",
            delivered_at=now + 5.0,
            notification_id="notif-stale",
        )

    assert rpc.call("notification.claim", {"device_id": "mac-3"})["notifications"] == []
