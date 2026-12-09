"""Dynamic TLA+ trace validation for `ChatCards.tla` against real SQLite writes."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path

from atlas.store import approvals, db, failed_cards, sessions, tasks
from tests.formal.tlc_trace import REPO, dedupe_snapshots, validate_trace

MODEL_DIR = REPO / "formal" / "chat_cards"
MATCHES = """
Matches(obs) ==
    /\\ kind = obs.kind
    /\\ status = obs.status
    /\\ byUser = obs.byUser
    /\\ reported = obs.reported
    /\\ went = obs.went
    /\\ turn = obs.turn
"""
CONSTANTS = """
    Kinds = {"email", "held"}
    MaxYes = 3
    MaxWrites = 2
    MaxRestarts = 2
    MaxForgets = 1
"""
INVARIANTS = (
    "TypeOK",
    "SentAtMostOnce",
    "NothingGoesWithoutYes",
    "ToldOnce",
    "WokenWithItsOutcome",
)


def _db(tmp_path: Path) -> tuple[sqlite3.Connection, str, tasks.Task]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(tmp_path / "atlas.db")
    conn.execute("PRAGMA foreign_keys = ON")
    db.migrate(conn)
    sid = "sess-card-trace"
    sessions.create_session(conn, sid, source="chat", model="gpt-6-luna", now=1.0)
    msg = sessions.add_message(conn, sid, sessions.Message("user", "Draft email"), now=10.0)
    task = tasks.begin(
        conn,
        session_id=sid,
        message_id=msg,
        instruction="Draft email",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=10.0,
    )
    return conn, sid, task


def _snapshot(
    conn: sqlite3.Connection, sid: str, card_id: str, *, kind: str, went: int
) -> dict[str, object]:
    card_row = conn.execute(
        "SELECT status, decided_by, reported_at FROM approvals WHERE id = ?", (card_id,)
    ).fetchone()
    unfinished = conn.execute(
        "SELECT 1 FROM tasks WHERE session_id = ? AND status IN ('ready', 'running') LIMIT 1",
        (sid,),
    ).fetchone()
    turn = "going" if unfinished is not None else "idle"
    if card_row is None:
        return {
            "kind": kind,
            "status": "gone",
            "byUser": False,
            "reported": False,
            "went": went,
            "turn": turn,
        }
    status, decided_by, reported_at = card_row
    return {
        "kind": kind,
        "status": str(status),
        "byUser": str(status) == "dismissed" and decided_by is not None,
        "reported": reported_at is not None,
        "went": went,
        "turn": turn,
    }


def _check(trace: Sequence[Mapping[str, object]]):
    return validate_trace(
        MODEL_DIR,
        "ChatCards",
        matches_tla=MATCHES,
        constants_cfg=CONSTANTS,
        invariants=INVARIANTS,
        trace=dedupe_snapshots(trace),
        max_gap=3,
    )


def test_real_chat_card_traces_match_tla_spec(tmp_path: Path) -> None:
    # Scenario 1: Email card drafted -> turn ends -> user approves -> sends -> wakes Atlas -> idle.
    conn, sid, task = _db(tmp_path / "c1")
    card = approvals.create_card(
        conn,
        session_id=sid,
        tool_call_id="tc-email-1",
        connection_id=None,
        account="rowan@example.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Hi", "body": "Body"},
        summary="Email to priya@acme.com",
        now=10.0,
    )
    trace = [_snapshot(conn, sid, card.id, kind="email", went=0)]
    tasks.finish(conn, task, "completed", now=11.0)
    trace.append(_snapshot(conn, sid, card.id, kind="email", went=0))
    approvals.start_sending(conn, card.id, card.payload, now=12.0, by="pressed")
    trace.append(_snapshot(conn, sid, card.id, kind="email", went=0))
    approvals.finish(conn, card.id, "sent")
    approvals.heard(conn, card.id, now=13.0)
    msg_wake = sessions.add_message(conn, sid, sessions.Message("user", "wake"), now=13.0)
    wake_task = tasks.begin(
        conn,
        session_id=sid,
        message_id=msg_wake,
        instruction="wake",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=13.0,
    )
    trace.append(_snapshot(conn, sid, card.id, kind="email", went=1))
    tasks.finish(conn, wake_task, "completed", now=14.0)
    trace.append(_snapshot(conn, sid, card.id, kind="email", went=1))
    conn.close()
    res = _check(trace)
    assert res.accepted, res.output

    # Scenario 2: Failed send + Try again succeeds and wakes Atlas.
    conn2, sid2, task2 = _db(tmp_path / "c2")
    card2 = approvals.create_card(
        conn2,
        session_id=sid2,
        tool_call_id="tc-email-2",
        connection_id=None,
        account="rowan@example.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Hi", "body": "Body"},
        summary="Email to priya@acme.com",
        now=10.0,
    )
    trace2 = [_snapshot(conn2, sid2, card2.id, kind="email", went=0)]
    tasks.finish(conn2, task2, "completed", now=11.0)
    trace2.append(_snapshot(conn2, sid2, card2.id, kind="email", went=0))
    approvals.start_sending(conn2, card2.id, card2.payload, now=12.0, by="pressed")
    trace2.append(_snapshot(conn2, sid2, card2.id, kind="email", went=0))
    approvals.finish(conn2, card2.id, "failed", problem="timeout")
    approvals.heard(conn2, card2.id, now=13.0)
    msg_f = sessions.add_message(conn2, sid2, sessions.Message("user", "failed wake"), now=13.0)
    wake_f = tasks.begin(
        conn2,
        session_id=sid2,
        message_id=msg_f,
        instruction="failed wake",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=13.0,
    )
    trace2.append(_snapshot(conn2, sid2, card2.id, kind="email", went=0))
    tasks.finish(conn2, wake_f, "completed", now=14.0)
    trace2.append(_snapshot(conn2, sid2, card2.id, kind="email", went=0))
    failed_cards.try_again(conn2, card2.id, now=15.0, by="pressed")
    trace2.append(_snapshot(conn2, sid2, card2.id, kind="email", went=0))
    approvals.finish(conn2, card2.id, "sent")
    approvals.heard(conn2, card2.id, now=16.0)
    msg_s = sessions.add_message(conn2, sid2, sessions.Message("user", "sent wake"), now=16.0)
    wake_s = tasks.begin(
        conn2,
        session_id=sid2,
        message_id=msg_s,
        instruction="sent wake",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=16.0,
    )
    trace2.append(_snapshot(conn2, sid2, card2.id, kind="email", went=1))
    tasks.finish(conn2, wake_s, "completed", now=17.0)
    trace2.append(_snapshot(conn2, sid2, card2.id, kind="email", went=1))
    conn2.close()
    res2 = _check(trace2)
    assert res2.accepted, res2.output

    # Scenario 3: Held action denied by user wakes Atlas.
    conn3, sid3, task3 = _db(tmp_path / "c3")
    card3 = approvals.create_card(
        conn3,
        session_id=sid3,
        tool_call_id="tc-held-1",
        connection_id=None,
        account="rowan@example.com",
        kind="tool.action",
        payload={"tool": "delete_row"},
        summary="Delete row",
        now=10.0,
    )
    trace3 = [_snapshot(conn3, sid3, card3.id, kind="held", went=0)]
    tasks.finish(conn3, task3, "completed", now=11.0)
    trace3.append(_snapshot(conn3, sid3, card3.id, kind="held", went=0))
    approvals.dismiss(conn3, card3.id, now=12.0, by="pressed")
    approvals.heard(conn3, card3.id, now=12.0)
    msg_d = sessions.add_message(conn3, sid3, sessions.Message("user", "denied wake"), now=12.0)
    wake_d = tasks.begin(
        conn3,
        session_id=sid3,
        message_id=msg_d,
        instruction="denied wake",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=12.0,
    )
    trace3.append(_snapshot(conn3, sid3, card3.id, kind="held", went=0))
    tasks.finish(conn3, wake_d, "completed", now=13.0)
    trace3.append(_snapshot(conn3, sid3, card3.id, kind="held", went=0))
    conn3.close()
    res3 = _check(trace3)
    assert res3.accepted, res3.output


def test_corrupted_chat_card_traces_are_rejected() -> None:
    pending_going = {
        "kind": "email",
        "status": "pending",
        "byUser": False,
        "reported": False,
        "went": 0,
        "turn": "going",
    }
    pending_idle = {**pending_going, "turn": "idle"}
    sending_idle = {**pending_idle, "status": "sending"}

    # 1. Sent email never wakes Atlas (turn stays idle, reported stays False).
    missed_wake = [
        pending_going,
        pending_idle,
        sending_idle,
        {**sending_idle, "status": "sent", "went": 1, "reported": False, "turn": "idle"},
    ]
    assert not _check(missed_wake).accepted

    # 2. Double send (went = 2) violates SentAtMostOnce.
    double_send = [
        pending_going,
        pending_idle,
        sending_idle,
        {**sending_idle, "status": "sent", "went": 2, "reported": True, "turn": "going"},
    ]
    assert not _check(double_send).accepted

    # 3. Dismissed card jumping directly to sending without BringBack.
    dismissed_to_send = [
        pending_going,
        pending_idle,
        {**pending_idle, "status": "dismissed", "byUser": True},
        {**pending_idle, "status": "sending", "byUser": True},
    ]
    assert not _check(dismissed_to_send).accepted
