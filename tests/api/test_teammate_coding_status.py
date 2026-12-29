"""Live `coding_count` and `working` status on `TeammateStatus` and `TeammateView`."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Any

from atlas.store import code_sessions, db, sessions, tasks, teammate_code_runs, teammates
from atlas.store.code_sessions import CodeSession
from atlas.store.db import transaction
from atlas.store.teammate_code_runs import NewCodeRun
from atlas.store.teammates import TeammateCreateOptions
from atlas.store.waits import Wait
from tests.api.rpc import Rpc

NOW = 1_900_000_000.0


def _ensure_code_session(
    database: sqlite3.Connection,
    session_id: str,
    teammate_id: str,
    *,
    title: str,
    now: float,
) -> None:
    if sessions.find_session(database, session_id) is None:
        sessions.create_session(
            database,
            session_id,
            source="chat",
            model="gpt-5.6-luna",
            now=now,
            surface="code",
        )
        sessions.set_title(database, session_id, title, source="derived")
    code_sessions.upsert(
        database,
        CodeSession(
            session_id=session_id,
            workspace_root=f"/tmp/{session_id}",
            repo="acme/demo",
            branch="main",
            approval_mode="auto",
            updated_at=now,
            teammate_id=teammate_id,
        ),
    )


def _record_code_task(
    database: sqlite3.Connection,
    session_id: str,
    teammate_id: str,
    *,
    title: str,
    now: float,
    status: str = "running",
    wait_reason: Wait | None = None,
    delivered: bool = False,
    superseded: bool = False,
) -> tuple[tasks.Task, str]:
    _ensure_code_session(database, session_id, teammate_id, title=title, now=now)
    msg_id = sessions.add_message(database, session_id, sessions.Message("user", title), now=now)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction=title,
        trigger="chat",
        toolset="code",
        owner="engine-test",
        now=now,
    )
    run = teammate_code_runs.record(
        database,
        NewCodeRun(
            code_session_id=session_id,
            code_task_id=task.id,
            teammate_id=teammate_id,
            title=title,
        ),
        now=now + 0.5,
    )
    if status == "ready":
        tasks.requeue(database, task, now=now + 1)
    elif status == "waiting":
        assert wait_reason is not None
        tasks.finish(database, task, "waiting", wait_reason=wait_reason, now=now + 1)
    elif status == "stopped":
        tasks.stop(database, task.id, now=now + 1)
    elif status in ("completed", "failed"):
        tasks.finish(database, task, status, result=f"Task {status}.", now=now + 1)
    if superseded:
        with transaction(database):
            database.execute("UPDATE tasks SET superseded = 1 WHERE id = ?", (task.id,))
    if delivered:
        teammate_code_runs.claim_delivery(database, run.id, now=now + 2)
    refreshed = tasks.find(database, task.id)
    assert refreshed is not None
    return refreshed, run.id


def _teammate_views(rpc: Rpc, teammate_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    listed = rpc.call("teammate.list")["teammates"]
    [from_list] = [item for item in listed if item["id"] == teammate_id]
    from_get = rpc.call("teammate.get", {"id": teammate_id})["teammate"]
    return from_list, from_get


def test_coding_count_zero_when_idle_or_only_terminal_or_delivered_runs(rpc: Rpc) -> None:
    bot = rpc.call(
        "teammate.create",
        {"request_key": "tm-coding-zero", "name": "Proto Bot", "label": "Engineering"},
    )["teammate"]
    assert bot["coding_count"] == 0
    assert bot["working"] is False

    with closing(db.connect()) as database:
        _record_code_task(
            database,
            "cs-completed",
            bot["id"],
            title="Done",
            now=NOW + 1,
            status="completed",
            delivered=True,
        )
        _record_code_task(
            database,
            "cs-failed",
            bot["id"],
            title="Failed",
            now=NOW + 2,
            status="failed",
            delivered=True,
        )
        _record_code_task(
            database,
            "cs-stopped",
            bot["id"],
            title="Stopped",
            now=NOW + 3,
            status="stopped",
            delivered=True,
        )
        _record_code_task(
            database,
            "cs-delivered",
            bot["id"],
            title="Already delivered",
            now=NOW + 4,
            status="running",
            delivered=True,
        )

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 0
        assert view["working"] is False


def test_coding_count_tracks_running_and_at_work_waiting_over_rpcs(rpc: Rpc) -> None:
    bot = rpc.call(
        "teammate.create",
        {"request_key": "tm-coding-active", "name": "Code Bot", "label": "Engineering"},
    )["teammate"]

    with closing(db.connect()) as database:
        running_task, _ = _record_code_task(
            database, "cs-running", bot["id"], title="Running patch", now=NOW + 15, status="running"
        )

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 1
        assert view["working"] is True

    with closing(db.connect()) as database:
        tasks.finish(
            database, running_task, "waiting", wait_reason="background-command", now=NOW + 20
        )

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 1
        assert view["working"] is True


def test_coding_count_multiple_sessions_deduplication_and_needs_you_drop(rpc: Rpc) -> None:
    bot = rpc.call(
        "teammate.create",
        {"request_key": "tm-coding-multi", "name": "Build Bot", "label": "Engineering"},
    )["teammate"]

    with closing(db.connect()) as database:
        first_task, first_run_id = _record_code_task(
            database, "cs-shared", bot["id"], title="First pass", now=NOW + 30, status="running"
        )
        second_same_session, _ = _record_code_task(
            database,
            "cs-shared",
            bot["id"],
            title="Active follow-up",
            now=NOW + 31,
            status="running",
        )
        second_session_task, _ = _record_code_task(
            database,
            "cs-second",
            bot["id"],
            title="Second repo",
            now=NOW + 32,
            status="running",
        )

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 2
        assert view["working"] is True

    with closing(db.connect()) as database:
        assert tasks.finish(
            database, second_session_task, "waiting", wait_reason="approval", now=NOW + 35
        )

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 1
        assert view["working"] is True

    with closing(db.connect()) as database:
        assert teammate_code_runs.claim_waiting_notice(
            database, first_run_id, f"question:{first_task.id}"
        )
        assert tasks.finish(database, first_task, "waiting", wait_reason="answer", now=NOW + 40)
        assert tasks.finish(
            database, second_same_session, "waiting", wait_reason="approval", now=NOW + 41
        )

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 0
        assert view["working"] is False

    with closing(db.connect()) as database:
        completing_task, completing_run_id = _record_code_task(
            database, "cs-finish", bot["id"], title="Finish me", now=NOW + 44, status="running"
        )

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 1
        assert view["working"] is True

    with closing(db.connect()) as database:
        # Claim delivery alongside completion so the engine's background upkeep tick doesn't
        # wake `bot`'s own session mid-assertion (`working` for the wake turn itself is expected).
        assert teammate_code_runs.claim_delivery(database, completing_run_id, now=NOW + 45)
        assert tasks.finish(database, completing_task, "completed", result="Merged", now=NOW + 45)

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 0
        assert view["working"] is False

    with closing(db.connect()) as database:
        _, delivering_run_id = _record_code_task(
            database, "cs-deliver", bot["id"], title="Deliver me", now=NOW + 46, status="running"
        )

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 1
        assert view["working"] is True

    with closing(db.connect()) as database:
        assert teammate_code_runs.claim_delivery(database, delivering_run_id, now=NOW + 47)

    from_list, from_get = _teammate_views(rpc, bot["id"])
    for view in (from_list, from_get):
        assert view["coding_count"] == 0
        assert view["working"] is False


def test_store_status_handles_ready_and_ignores_superseded_runs(
    database_in_memory: sqlite3.Connection,
) -> None:
    bot = teammates.create_teammate(
        database_in_memory, TeammateCreateOptions(name="Store Bot", label="Engineering"), now=NOW
    )
    _record_code_task(
        database_in_memory, "cs-ready", bot.id, title="Ready task", now=NOW + 1, status="ready"
    )
    _record_code_task(
        database_in_memory,
        "cs-superseded",
        bot.id,
        title="Superseded task",
        now=NOW + 2,
        status="running",
        superseded=True,
    )

    status = teammates.status_by_teammate(database_in_memory)[bot.id]
    assert status.coding_count == 1
    assert status.working is True
