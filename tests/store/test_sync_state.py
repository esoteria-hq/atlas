import sqlite3

from atlas.proactive.reconnect_alerts import (
    RECONNECT_ALERT_DEDUPE_SECONDS,
    ReconnectAlertRequest,
    dispatch_stuck_routine_reconnect_alert,
)
from atlas.store import connections, sessions, sync_state, tasks
from atlas.store.sync_state import PinChange, ReadCursorUpdate


def test_seen_cursor_is_monotonic_and_baseline_seeds_once(database: sqlite3.Connection) -> None:
    initial = sync_state.get_snapshot(database)
    assert initial.seen_baseline is None
    assert initial.seen_cursors == {}
    assert initial.pinned_sessions == []
    assert initial.pinned_library == []
    assert initial.reconnect_alert_channel == "none"
    assert initial.reconnect_alert_target is None

    outcome1 = sync_state.mark_session_read(
        database,
        ReadCursorUpdate(
            session_id="sess-1",
            seen_at=100.0,
            last_message_id="msg-1",
            baseline=90.0,
            device_id="mac-1",
            now=100.0,
        ),
    )
    snap1 = outcome1.snapshot
    assert outcome1.settled_notification_ids == []
    assert snap1.seen_baseline == 90.0
    assert snap1.seen_cursors == {"sess-1": 100.0}
    assert sync_state.is_session_read_after(database, "sess-1", 100.0) is True
    assert sync_state.is_session_read_after(database, "sess-1", 100.1) is False
    assert sync_state.is_session_read_after(database, "sess-missing", 1.0) is False

    snap2 = sync_state.mark_session_read(
        database,
        ReadCursorUpdate(
            session_id="sess-1",
            seen_at=80.0,
            last_message_id="msg-old",
            baseline=50.0,
            device_id="iphone-1",
            now=105.0,
        ),
    ).snapshot
    assert snap2.seen_baseline == 90.0
    assert snap2.seen_cursors["sess-1"] == 100.0
    row = database.execute(
        "SELECT last_message_id, updated_by_device FROM session_seen_cursors WHERE session_id = ?",
        ("sess-1",),
    ).fetchone()
    assert row == ("msg-1", "mac-1")

    snap3 = sync_state.mark_session_read(
        database,
        ReadCursorUpdate(
            session_id="sess-1",
            seen_at=150.0,
            last_message_id="msg-2",
            baseline=120.0,
            device_id="iphone-1",
            now=150.0,
        ),
    ).snapshot
    assert snap3.seen_baseline == 90.0
    assert snap3.seen_cursors["sess-1"] == 150.0
    row = database.execute(
        "SELECT last_message_id, updated_by_device FROM session_seen_cursors WHERE session_id = ?",
        ("sess-1",),
    ).fetchone()
    assert row == ("msg-2", "iphone-1")


def test_pins_order_newest_first_with_item_id_tiebreak_and_unpin(
    database: sqlite3.Connection,
) -> None:
    sync_state.set_pin(
        database, PinChange(kind="session", item_id="s-b", pinned=True, device_id="mac", now=10.0)
    )
    sync_state.set_pin(
        database, PinChange(kind="session", item_id="s-a", pinned=True, device_id="mac", now=10.0)
    )
    sync_state.set_pin(
        database, PinChange(kind="session", item_id="s-c", pinned=True, device_id="mac", now=20.0)
    )
    sync_state.set_pin(
        database, PinChange(kind="library", item_id="doc-1", pinned=True, device_id="mac", now=15.0)
    )
    snap = sync_state.set_pin(
        database, PinChange(kind="library", item_id="doc-2", pinned=True, device_id="mac", now=25.0)
    )

    assert snap.pinned_sessions == ["s-c", "s-a", "s-b"]
    assert snap.pinned_library == ["doc-2", "doc-1"]

    snap_after = sync_state.set_pin(
        database, PinChange(kind="session", item_id="s-a", pinned=False, device_id="web", now=30.0)
    )
    assert snap_after.pinned_sessions == ["s-c", "s-b"]
    assert snap_after.pinned_library == ["doc-2", "doc-1"]


def test_mark_session_read_settles_undelivered_notifications(database: sqlite3.Connection) -> None:
    sessions.create_session(database, "s-read", source="chat", model="gpt-5", now=10.0)
    sessions.create_session(database, "s-other", source="chat", model="gpt-5", now=10.0)
    t_read = tasks.begin(
        database,
        session_id="s-read",
        message_id=1,
        instruction="Check inbox",
        trigger="chat",
        toolset="chat",
        owner="engine",
        now=10.0,
    )
    t_other = tasks.begin(
        database,
        session_id="s-other",
        message_id=1,
        instruction="Other work",
        trigger="chat",
        toolset="chat",
        owner="engine",
        now=10.0,
    )

    database.execute(
        "INSERT INTO task_notifications "
        "(id, task_id, session_id, kind, heading, created_at, delivered) "
        "VALUES (?, ?, ?, 'question', 'First?', 11.0, 0), "
        "(?, ?, ?, 'stuck', 'Second?', 12.0, 0), "
        "(?, ?, ?, 'stuck', 'Already done', 13.0, 1), "
        "(?, ?, ?, 'question', 'Other session', 14.0, 0)",
        (
            "n-1",
            t_read.id,
            "s-read",
            "n-2",
            t_read.id,
            "s-read",
            "n-3",
            t_read.id,
            "s-read",
            "n-4",
            t_other.id,
            "s-other",
        ),
    )

    outcome = sync_state.mark_session_read(
        database, ReadCursorUpdate(session_id="s-read", seen_at=20.0, device_id="mac", now=20.0)
    )
    assert outcome.settled_notification_ids == ["n-1", "n-2"]

    rows = database.execute(
        "SELECT id, delivered FROM task_notifications ORDER BY id ASC"
    ).fetchall()
    assert rows == [("n-1", 1), ("n-2", 1), ("n-3", 1), ("n-4", 0)]


def test_reconnect_alert_routing_disabled_unconnected_sent_deduped_and_failed(
    database: sqlite3.Connection,
) -> None:
    disabled = dispatch_stuck_routine_reconnect_alert(
        database,
        ReconnectAlertRequest(
            routine_id="r-1", routine_name="Daily CRM Sync", provider="hubspot", now=1000.0
        ),
    )
    assert disabled.status == "skipped_disabled"
    assert disabled.channel == "none"

    sync_state.set_reconnect_alert_routing(database, "slack", "#ops-alerts", now=1001.0)
    unconnected = dispatch_stuck_routine_reconnect_alert(
        database,
        ReconnectAlertRequest(
            routine_id="r-1", routine_name="Daily CRM Sync", provider="hubspot", now=1002.0
        ),
    )
    assert unconnected.status == "skipped_unconnected"
    assert unconnected.channel == "slack"

    connections.save_connection(
        database,
        provider="slack",
        address="maya@northwind.io",
        name="Maya",
        scopes=(),
        now=1005.0,
    )

    calls: list[tuple[str, str, str | None]] = []

    def fake_sender(channel: str, message: str, target: str | None) -> bool:
        calls.append((channel, message, target))
        return True

    sent = dispatch_stuck_routine_reconnect_alert(
        database,
        ReconnectAlertRequest(
            routine_id="r-1", routine_name="Daily CRM Sync", provider="hubspot", now=1010.0
        ),
        sender=fake_sender,
    )
    assert sent.status == "sent"
    assert sent.channel == "slack"
    expected_msg = (
        'Routine "Daily CRM Sync" needs hubspot reconnected to continue running. '
        "Open Atlas > Connectors to reconnect."
    )
    assert sent.detail == expected_msg
    assert calls == [("slack", expected_msg, "#ops-alerts")]

    deduped = dispatch_stuck_routine_reconnect_alert(
        database,
        ReconnectAlertRequest(
            routine_id="r-1",
            routine_name="Daily CRM Sync",
            provider="hubspot",
            now=1010.0 + RECONNECT_ALERT_DEDUPE_SECONDS - 1.0,
        ),
        sender=fake_sender,
    )
    assert deduped.status == "deduped"
    assert len(calls) == 1

    sent_again = dispatch_stuck_routine_reconnect_alert(
        database,
        ReconnectAlertRequest(
            routine_id="r-1",
            routine_name="Daily CRM Sync",
            provider="hubspot",
            now=1010.0 + RECONNECT_ALERT_DEDUPE_SECONDS,
        ),
        sender=fake_sender,
    )
    assert sent_again.status == "sent"
    assert len(calls) == 2

    def failing_sender(_channel: str, _message: str, _target: str | None) -> bool:
        raise RuntimeError("secret-token-should-not-leak")

    failed = dispatch_stuck_routine_reconnect_alert(
        database,
        ReconnectAlertRequest(
            routine_id="r-2", routine_name="Morning Brief", provider="google", now=2000.0
        ),
        sender=failing_sender,
    )
    assert failed.status == "failed"
    assert "secret-token-should-not-leak" not in failed.detail


def test_reconnect_alert_routing_for_teams(database: sqlite3.Connection) -> None:
    sync_state.set_reconnect_alert_routing(database, "teams", None, now=3000.0)
    teams_unconnected = dispatch_stuck_routine_reconnect_alert(
        database,
        ReconnectAlertRequest(
            routine_id="r-3", routine_name="Pipeline Watch", provider="salesforce", now=3001.0
        ),
    )
    assert teams_unconnected.status == "skipped_unconnected"
    assert teams_unconnected.channel == "teams"

    connections.save_connection(
        database,
        provider="microsoft",
        address="maya@northwind.io",
        name="Maya",
        scopes=(),
        now=3002.0,
    )
    teams_sent = dispatch_stuck_routine_reconnect_alert(
        database,
        ReconnectAlertRequest(
            routine_id="r-3", routine_name="Pipeline Watch", provider="salesforce", now=3005.0
        ),
    )
    assert teams_sent.status == "sent"
    assert teams_sent.channel == "teams"
