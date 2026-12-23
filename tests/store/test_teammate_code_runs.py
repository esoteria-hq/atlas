"""Store contract for Teammate-owned Atlas Code sessions and delegated coding runs."""

from __future__ import annotations

import sqlite3

from atlas.store import (
    code_sessions,
    sessions,
    tasks,
    teammate_attention,
    teammate_code_runs,
    teammates,
)
from atlas.store.code_sessions import CodeSession
from atlas.store.teammate_code_runs import NewCodeRun
from atlas.store.teammates import TeammateCreateOptions

NOW = 1_798_000_000.0


def _make_code_session(
    database: sqlite3.Connection,
    session_id: str,
    *,
    teammate_id: str,
    workspace_root: str = "/tmp/repo-a",
) -> CodeSession:
    sessions.create_session(
        database,
        session_id,
        source="chat",
        model="gpt-5",
        now=NOW,
        surface="code",
    )
    return code_sessions.upsert(
        database,
        CodeSession(
            session_id=session_id,
            workspace_root=workspace_root,
            repo="acme/repo-a",
            branch="main",
            approval_mode="auto",
            updated_at=NOW,
            teammate_id=teammate_id,
        ),
    )


def _make_code_task(
    database: sqlite3.Connection,
    session_id: str,
    *,
    instruction: str = "Fix the flaky test.",
) -> tasks.Task:
    msg_id = sessions.add_message(
        database,
        session_id,
        sessions.Message("user", instruction),
        now=NOW,
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction=instruction,
        trigger="chat",
        toolset="code",
        owner="engine-1",
        now=NOW,
    )


def test_code_session_tracks_owning_teammate_and_lists_by_teammate(
    database: sqlite3.Connection,
) -> None:
    atlas = teammates.ensure_primary(database, now=NOW)
    coder = teammates.create_teammate(
        database,
        TeammateCreateOptions(name="Proto Bot", label="Engineering"),
        now=NOW,
    )
    _make_code_session(database, "code-1", teammate_id=coder.id, workspace_root="/tmp/repo-a")
    _make_code_session(database, "code-2", teammate_id=atlas.id, workspace_root="/tmp/repo-b")

    loaded = code_sessions.get(database, "code-1")
    assert loaded is not None
    assert loaded.teammate_id == coder.id

    only_coder = code_sessions.list_by_teammate(database, coder.id)
    assert [s.session_id for s in only_coder] == ["code-1"]


def test_teammate_code_run_delivery_is_idempotent_and_drives_teammate_working_status(
    database: sqlite3.Connection,
) -> None:
    atlas = teammates.ensure_primary(database, now=NOW)
    coder = teammates.create_teammate(
        database,
        TeammateCreateOptions(name="Builder", label="Engineering"),
        now=NOW,
    )
    _make_code_session(database, "code-run-1", teammate_id=coder.id)
    code_task = _make_code_task(database, "code-run-1")
    tasks.requeue(database, code_task, now=NOW)

    run = teammate_code_runs.record(
        database,
        NewCodeRun(
            code_session_id="code-run-1",
            code_task_id=code_task.id,
            teammate_id=coder.id,
            reply_to_teammate_id=atlas.id,
            reply_to_teammate_name=atlas.name,
            title="Fix flaky test",
        ),
        now=NOW,
    )
    assert run.reply_to_teammate_id == atlas.id
    assert run.delivered_at is None

    statuses = teammates.status_by_teammate(database)
    assert statuses[coder.id].working is True
    assert statuses[atlas.id].working is False

    claimed = tasks.claim(database, code_task.id, "engine-1", now=NOW + 1)
    assert claimed is not None
    tasks.finish(database, claimed, "completed", result="Fixed and verified.", now=NOW + 2)

    pending = teammate_code_runs.pending_deliveries(database)
    assert [item.run.id for item in pending] == [run.id]
    assert pending[0].task_status == "completed"
    assert pending[0].task_result == "Fixed and verified."

    assert teammate_code_runs.claim_delivery(database, run.id, now=NOW + 3) is True
    assert teammate_code_runs.claim_delivery(database, run.id, now=NOW + 4) is False
    assert teammate_code_runs.pending_deliveries(database) == []

    after_statuses = teammates.status_by_teammate(database)
    assert after_statuses[coder.id].working is False


def test_waiting_code_session_question_surfaces_in_teammate_attention(
    database: sqlite3.Connection,
) -> None:
    coder = teammates.create_teammate(
        database,
        TeammateCreateOptions(name="Builder", label="Engineering"),
        now=NOW,
    )
    _make_code_session(database, "code-wait-1", teammate_id=coder.id)
    code_task = _make_code_task(database, "code-wait-1", instruction="Refactor auth")
    tasks.requeue(database, code_task, now=NOW)
    claimed = tasks.claim(database, code_task.id, "engine-1", now=NOW + 1)
    assert claimed is not None
    tasks.finish(database, claimed, "waiting", wait_reason="answer", now=NOW + 2)

    teammate_code_runs.record(
        database,
        NewCodeRun(
            code_session_id="code-wait-1",
            code_task_id=code_task.id,
            teammate_id=coder.id,
            title="Refactor auth",
        ),
        now=NOW,
    )
    latest = teammate_code_runs.latest_for_session(database, "code-wait-1")
    assert latest is not None
    assert teammate_code_runs.claim_waiting_notice(database, latest.id, "waiting:answer") is True
    assert teammate_code_runs.claim_waiting_notice(database, latest.id, "waiting:answer") is False

    items = teammate_attention.list_items(database, teammate_id=coder.id)
    assert any(item.kind == "question" and item.task_id == code_task.id for item in items)
