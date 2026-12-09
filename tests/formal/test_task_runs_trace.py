"""Dynamic TLA+ trace validation for `formal/task_runs/TaskRuns.tla` against real SQLite writes."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path

from atlas.store import approvals, db, runs, sessions, tasks
from atlas.store.usage import Usage
from tests.formal.tlc_trace import REPO, dedupe_snapshots, validate_trace

MODEL_DIR = REPO / "formal" / "task_runs"
MATCHES = """
Matches(obs) ==
    /\\ status = obs.status
    /\\ stopReq = obs.stopReq
    /\\ wait = obs.wait
    /\\ epoch = obs.epoch
    /\\ (owner # NoEngine) = obs.hasOwner
    /\\ card = obs.card
    /\\ ending["r1"] = obs.runEndings[1]
    /\\ ending["r2"] = obs.runEndings[2]
    /\\ ending["r3"] = obs.runEndings[3]
"""
CONSTANTS = """
    Runs = {"r1", "r2", "r3"}
    NoRun = NoRun
    MaxEngines = 2
    MaxPresses = 2
    LeaseCanRunOut = TRUE
    BudgetCanRunOut = TRUE
"""
INVARIANTS = ("TypeOK", "StopStaysStopped", "NothingOwnsIdleWork")


def _db(tmp_path: Path) -> tuple[sqlite3.Connection, str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(tmp_path / "atlas.db")
    conn.execute("PRAGMA foreign_keys = ON")
    db.migrate(conn)
    sid = "sess-trace"
    sessions.create_session(conn, sid, source="chat", model="gpt-6-luna", now=1.0)
    return conn, sid


def _snapshot(conn: sqlite3.Connection, sid: str, task_id: str | None) -> dict[str, object]:
    if task_id is None:
        return {
            "status": "none",
            "stopReq": False,
            "wait": "none",
            "epoch": 0,
            "hasOwner": False,
            "card": "none",
            "runEndings": ["none", "none", "none"],
        }
    row = conn.execute(
        "SELECT status, stop_requested, wait_reason, owner, epoch FROM tasks WHERE id = ?",
        (task_id,),
    ).fetchone()
    assert row is not None
    status, stop_req, wait_reason, owner, epoch = row
    run_rows = conn.execute(
        "SELECT ending FROM runs WHERE task_id = ? ORDER BY rowid ASC LIMIT 3", (task_id,)
    ).fetchall()
    endings = ["going" if r[0] is None else str(r[0]) for r in run_rows]
    while len(endings) < 3:
        endings.append("none")
    card_row = conn.execute(
        "SELECT status FROM approvals WHERE session_id = ? ORDER BY rowid DESC LIMIT 1", (sid,)
    ).fetchone()
    card_map = {
        None: "none",
        "pending": "pending",
        "sending": "going",
        "sent": "settled",
        "failed": "settled",
        "unknown": "settled",
        "dismissed": "withdrawn",
    }
    card_state = card_map[card_row[0] if card_row else None]
    return {
        "status": str(status),
        "stopReq": bool(stop_req),
        "wait": str(wait_reason or "none"),
        "epoch": int(epoch),
        "hasOwner": owner is not None,
        "card": card_state,
        "runEndings": endings,
    }


def _check(trace: Sequence[Mapping[str, object]]):
    return validate_trace(
        MODEL_DIR,
        "TaskRuns",
        matches_tla=MATCHES,
        constants_cfg=CONSTANTS,
        invariants=INVARIANTS,
        trace=dedupe_snapshots(trace),
        max_gap=3,
    )


def test_real_task_runs_traces_match_tla_spec(tmp_path: Path) -> None:
    # Scenario 1: Normal run answering and completing.
    conn, sid = _db(tmp_path / "s1")
    trace: list[dict[str, object]] = [_snapshot(conn, sid, None)]
    msg = sessions.add_message(conn, sid, sessions.Message("user", "Hello"), now=10.0)
    task = tasks.begin(
        conn,
        session_id=sid,
        message_id=msg,
        instruction="Hello",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=10.0,
    )
    trace.append(_snapshot(conn, sid, task.id))
    run = runs.begin(
        conn,
        session_id=sid,
        task_id=task.id,
        trigger="chat",
        toolset="chat",
        surface="desktop",
        prompt_version="v1",
        model="gpt-6-luna",
        now=10.0,
    )
    trace.append(_snapshot(conn, sid, task.id))
    tasks.finish(conn, task, "completed", now=12.0)
    trace.append(_snapshot(conn, sid, task.id))
    runs.end(conn, run.id, ending="answered", detail=None, usage=Usage(), now=12.0)
    trace.append(_snapshot(conn, sid, task.id))
    conn.close()
    res = _check(trace)
    assert res.accepted, res.output

    # Scenario 2: User stops a running task; late failure cannot overwrite stopped.
    conn2, sid2 = _db(tmp_path / "s2")
    trace2: list[dict[str, object]] = [_snapshot(conn2, sid2, None)]
    msg2 = sessions.add_message(conn2, sid2, sessions.Message("user", "Work"), now=10.0)
    task2 = tasks.begin(
        conn2,
        session_id=sid2,
        message_id=msg2,
        instruction="Work",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=10.0,
    )
    trace2.append(_snapshot(conn2, sid2, task2.id))
    run2 = runs.begin(
        conn2,
        session_id=sid2,
        task_id=task2.id,
        trigger="chat",
        toolset="chat",
        surface="desktop",
        prompt_version="v1",
        model="gpt-6-luna",
        now=10.0,
    )
    trace2.append(_snapshot(conn2, sid2, task2.id))
    tasks.stop(conn2, task2.id, now=11.0)
    trace2.append(_snapshot(conn2, sid2, task2.id))
    assert not tasks.finish(conn2, task2, "failed", now=11.5)
    trace2.append(_snapshot(conn2, sid2, task2.id))
    assert tasks.finish(conn2, task2, "stopped", now=12.0)
    trace2.append(_snapshot(conn2, sid2, task2.id))
    runs.end(conn2, run2.id, ending="stopped", detail=None, usage=Usage(), now=12.0)
    trace2.append(_snapshot(conn2, sid2, task2.id))
    conn2.close()
    res2 = _check(trace2)
    assert res2.accepted, res2.output

    # Scenario 3: Approval card pauses task waiting on approval, then settles and completes.
    conn3, sid3 = _db(tmp_path / "s3")
    trace3: list[dict[str, object]] = [_snapshot(conn3, sid3, None)]
    msg3 = sessions.add_message(conn3, sid3, sessions.Message("user", "Send"), now=10.0)
    task3 = tasks.begin(
        conn3,
        session_id=sid3,
        message_id=msg3,
        instruction="Send",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=10.0,
    )
    trace3.append(_snapshot(conn3, sid3, task3.id))
    run3 = runs.begin(
        conn3,
        session_id=sid3,
        task_id=task3.id,
        trigger="chat",
        toolset="chat",
        surface="desktop",
        prompt_version="v1",
        model="gpt-6-luna",
        now=10.0,
    )
    trace3.append(_snapshot(conn3, sid3, task3.id))
    card3 = approvals.create_card(
        conn3,
        session_id=sid3,
        tool_call_id="tc-1",
        connection_id=None,
        account="a@example.com",
        kind="email.send",
        payload={"to": ["b@example.com"], "subject": "Hi", "body": "Body"},
        summary="Email",
        now=10.5,
    )
    trace3.append(_snapshot(conn3, sid3, task3.id))
    tasks.finish(conn3, task3, "waiting", wait_reason="approval", now=11.0)
    trace3.append(_snapshot(conn3, sid3, task3.id))
    runs.end(conn3, run3.id, ending="waiting", detail=None, usage=Usage(), now=11.0)
    trace3.append(_snapshot(conn3, sid3, task3.id))
    approvals.start_sending(conn3, card3.id, card3.payload, now=12.0, by="pressed")
    trace3.append(_snapshot(conn3, sid3, task3.id))
    approvals.finish(conn3, card3.id, "sent")
    tasks.wake_waiting(conn3, [task3.id], "approval", now=13.0)
    trace3.append(_snapshot(conn3, sid3, task3.id))
    claimed = tasks.claim(conn3, task3.id, owner="eng-1", now=14.0)
    assert claimed is not None
    trace3.append(_snapshot(conn3, sid3, task3.id))
    run3b = runs.begin(
        conn3,
        session_id=sid3,
        task_id=task3.id,
        trigger="chat",
        toolset="chat",
        surface="desktop",
        prompt_version="v1",
        model="gpt-6-luna",
        now=14.0,
    )
    trace3.append(_snapshot(conn3, sid3, task3.id))
    tasks.finish(conn3, claimed, "completed", now=15.0)
    trace3.append(_snapshot(conn3, sid3, task3.id))
    runs.end(conn3, run3b.id, ending="answered", detail=None, usage=Usage(), now=15.0)
    trace3.append(_snapshot(conn3, sid3, task3.id))
    conn3.close()
    res3 = _check(trace3)
    assert res3.accepted, res3.output


def test_corrupted_task_runs_traces_are_rejected() -> None:
    base = {
        "status": "none",
        "stopReq": False,
        "wait": "none",
        "epoch": 0,
        "hasOwner": False,
        "card": "none",
        "runEndings": ["none", "none", "none"],
    }
    running = {**base, "status": "running", "epoch": 1, "hasOwner": True}

    # 1. Idle waiting task still holding an owner violates NothingOwnsIdleWork.
    bad_owner = [base, running, {**running, "status": "waiting", "wait": "approval"}]
    assert not _check(bad_owner).accepted

    # 2. Stopped task jumping back to running while stopReq stays True.
    stopped = {**running, "status": "stopped", "stopReq": True, "hasOwner": False}
    bad_resume = [base, running, stopped, {**stopped, "status": "running", "hasOwner": True}]
    assert not _check(bad_resume).accepted

    # 3. Completed task jumping directly to failed (forbidden move).
    completed = {**running, "status": "completed", "hasOwner": False}
    bad_fail = [base, running, completed, {**completed, "status": "failed"}]
    assert not _check(bad_fail).accepted
