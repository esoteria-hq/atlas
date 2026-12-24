"""Read model and `/ws` RPC for Teammate-delegated Atlas Code session cards."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.teammates import (
    TeammateCodeSessionCard,
    TeammateCodeSessionsParams,
    TeammateCodeSessionsResult,
    TeammateCodeSessionState,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import (
    code_sessions,
    question_steps,
    sessions,
    tasks,
    teammate_code_runs,
    teammates,
    waits,
)
from atlas.store import devices as stored_devices
from atlas.store.code_sessions import CodeSession
from atlas.store.lifecycles import TASKS

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_NOTE_CHARS = 140


@dataclass(frozen=True)
class _CardStatus:
    state: TeammateCodeSessionState
    task_id: str | None = None
    note: str = ""
    finished_at: float | None = None


def _snippet(text: str, limit: int = _NOTE_CHARS) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _pending_approval_note(database: sqlite3.Connection, code_session_id: str) -> str | None:
    row = database.execute(
        "SELECT heading, summary FROM approvals "
        "WHERE session_id = ? AND status = 'pending' "
        "ORDER BY created_at ASC, rowid ASC LIMIT 1",
        (code_session_id,),
    ).fetchone()
    if row is None:
        return None
    label = str(row[0] or row[1] or "Approval needed").strip()
    return _snippet(label or "Approval needed")


def _waiting_question_note(database: sqlite3.Connection, task_id: str) -> str | None:
    newest = question_steps.newest(database, task_id)
    if newest is None:
        return None
    asked = question_steps.questions_asked(newest[1])
    if not asked:
        return None
    return _snippet("; ".join(q.question for q in asked))


def _waiting_reason_note(task: tasks.Task) -> str:
    if task.wait_reason == "approval":
        return "Approval needed"
    if task.wait_reason == "answer":
        return "Needs your answer to continue."
    if waits.declared(task.wait_reason) and task.wait_reason in waits.PAUSED_ON_THE_REP:
        return _snippet(waits.PAUSED_ON_THE_REP[task.wait_reason])
    if task.result.strip():
        return _snippet(task.result)
    return "Waiting on your input."


def _terminal_card_status(task: tasks.Task | None) -> _CardStatus:
    if task is None:
        return _CardStatus("idle")
    if task.status == "completed":
        return _CardStatus("done", task.id, finished_at=task.updated_at)
    if task.status == "failed":
        note = _snippet(task.result) if task.result.strip() else ""
        return _CardStatus("failed", task.id, note, finished_at=task.updated_at)
    if task.status == "stopped":
        return _CardStatus("stopped", task.id, finished_at=task.updated_at)
    return _CardStatus("idle")


def _card_status(
    database: sqlite3.Connection,
    code_session_id: str,
    current: tasks.Task | None,
    latest: tasks.Task | None,
) -> _CardStatus:
    approval_note = _pending_approval_note(database, code_session_id)
    if approval_note is not None:
        return _CardStatus("needs_you", current.id if current else None, approval_note)
    if current is not None and current.status == "waiting":
        question_note = _waiting_question_note(database, current.id)
        if question_note is not None:
            return _CardStatus("needs_you", current.id, question_note)
        if current.wait_reason not in waits.AT_WORK:
            return _CardStatus("needs_you", current.id, _waiting_reason_note(current))
    if current is not None and current.status in TASKS.group("unfinished"):
        return _CardStatus("working", current.id)
    return _terminal_card_status(latest or current)


def _device_name(
    database: sqlite3.Connection,
    device_id: str | None,
    device_name_for: Callable[[str | None], str] | None,
) -> str:
    if device_name_for is not None:
        return device_name_for(device_id)
    if device_id is None:
        return ""
    return stored_devices.name_of(database, device_id) or ""


def _build_card(
    database: sqlite3.Connection,
    bound: CodeSession,
    teammate_id: str,
    device_name_for: Callable[[str | None], str] | None,
) -> TeammateCodeSessionCard:
    stored_session = sessions.find_session(database, bound.session_id)
    current = tasks.current(database, bound.session_id)
    latest = tasks.latest_top_level(database, bound.session_id)
    latest_run = teammate_code_runs.latest_for_session(database, bound.session_id)
    status = _card_status(database, bound.session_id, current, latest)

    created_at = (
        latest_run.created_at
        if latest_run is not None
        else (stored_session.started_at if stored_session is not None else bound.updated_at)
    )
    updated_at = max(
        bound.updated_at,
        created_at,
        latest.updated_at if latest is not None else 0.0,
        current.updated_at if current is not None else 0.0,
        stored_session.last_activity_at if stored_session is not None else 0.0,
    )
    session_title = (stored_session.title or "").strip() if stored_session is not None else ""
    run_title = latest_run.title if latest_run is not None else ""
    title = session_title or run_title or bound.repo or "Coding session"

    return TeammateCodeSessionCard(
        code_session_id=bound.session_id,
        teammate_id=bound.teammate_id or teammate_id,
        task_id=status.task_id,
        title=title,
        repo=bound.repo,
        branch=bound.branch,
        workspace_root=bound.workspace_root,
        device_name=_device_name(database, bound.device_id, device_name_for),
        approval_mode=bound.approval_mode,
        state=status.state,
        note=status.note,
        created_at=created_at,
        updated_at=updated_at,
        finished_at=status.finished_at,
    )


def list_cards(
    database: sqlite3.Connection,
    teammate_id: str,
    *,
    limit: int = 20,
    device_name_for: Callable[[str | None], str] | None = None,
) -> list[TeammateCodeSessionCard]:
    """Live status cards for Atlas Code sessions delegated by `teammate_id`, newest first."""
    bound_list = code_sessions.list_by_teammate(database, teammate_id, limit=limit)
    cards = [_build_card(database, bound, teammate_id, device_name_for) for bound in bound_list]
    cards.sort(key=lambda card: (card.updated_at, card.code_session_id), reverse=True)
    return cards


def _connection_device_name(connection: RpcConnection, device_id: str | None) -> str:
    if device_id is None:
        return ""
    live = connection.devices.called(device_id, "mac_commands")
    if live is not None:
        return live.name
    return stored_devices.name_of(connection.database, device_id) or ""


async def _teammate_code_sessions(
    connection: RpcConnection, params: TeammateCodeSessionsParams
) -> TeammateCodeSessionsResult:
    found = teammates.get_teammate(connection.database, params.teammate_id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.teammate_id!r}.")
    cards = list_cards(
        connection.database,
        found.id,
        limit=params.limit,
        device_name_for=partial(_connection_device_name, connection),
    )
    return TeammateCodeSessionsResult(sessions=cards)


TEAMMATE_CODE_ANSWERS = (
    rpc(
        "teammate.code_sessions",
        _teammate_code_sessions,
        "List Atlas Code sessions delegated by a Teammate with live status cards.",
    ),
)
