"""Following a session's events over /ws: session.create, session.resume and, after a reconnect,
session.events.since. Each session numbers its events in its own epoch, which outlives an engine
restart (`atlas.store.event_numbers`). A chat's client hears its turn state afresh after each
resume and catch-up answer (`turn.state`)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from atlas.api import request_keys
from atlas.api.contracts.registry_sessions import (
    SESSION_CREATE,
    SESSION_EVENTS_SINCE,
    SESSION_RESUME,
)
from atlas.api.contracts.replay import SessionEventsSinceParams, SessionEventsSinceResult
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.sessions import (
    InflightComeback,
    InflightRun,
    SessionCreateParams,
    SessionCreateResult,
    SessionResumeParams,
    SessionResumeResult,
)
from atlas.api.history import chat_grouping, history_comeback, history_comebacks
from atlas.api.live_sessions import LiveSession
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.harness import run_admission
from atlas.store import sessions as stored
from atlas.store import tasks, waits

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def _session_create(
    connection: RpcConnection, params: SessionCreateParams
) -> SessionCreateResult:
    """A new session; under a request key, the chat that key names, the same each time it comes
    (`request_keys.NAMED_BY_THEIR_KEY`): live, stored, or made again after a restart. The area
    and starter it was started from are kept with it once its first message stores it."""
    if params.request_key is None:
        session = connection.sessions.create()
    else:
        session = connection.sessions.open(request_keys.chat_named_by(params.request_key))
    session.area, session.starter = params.area, params.starter
    connection.attach(session)
    return SessionCreateResult(session_id=session.id, epoch=session.epoch)


async def _session_resume(
    connection: RpcConnection, params: SessionResumeParams
) -> SessionResumeResult:
    session = observable_session(connection, params.session_id)
    connection.attach(session)
    task = tasks.current(connection.database, session.id)
    continuing = bool(
        task
        and not task.stop_requested
        and not task.superseded
        and (
            # Held by Forget everything, nothing runs until it ends: its job says so instead.
            (task.status == "ready" and not run_admission.held(task))
            or (task.status == "waiting" and task.wait_reason in waits.RESUMING)
        )
    )
    inflight = session.inflight
    if continuing and inflight is None and task:
        inflight = InflightRun(prompt=task.instruction, text="", parts=[], waiting=None)
    if inflight is not None and task is not None:
        inflight = _as_comeback(connection, task, inflight)
    _turn_after_answer(session)
    return SessionResumeResult(
        running=session.running or continuing,
        inflight=inflight,
        epoch=session.epoch,
        latest_seq=session.latest_seq,
    )


def _as_comeback(connection: RpcConnection, task: tasks.Task, inflight: InflightRun) -> InflightRun:
    """The run going, said to be a Comeback's when `task` is one, with its item's next check as
    the history says it: only once its reply shows the user something, else under the Comeback
    before it, so a window reading both says it once."""
    database, now = connection.database, connection.accounts.clock().timestamp()
    grouped = chat_grouping(database, task.session_id, now=now)
    came = history_comebacks(database, task.session_id, grouped, now=now).get(task.message_id)
    if came is None:
        return inflight
    comeback = InflightComeback(
        **history_comeback(came).model_dump(), reply_id=task.message_id, at=came.at
    )
    return inflight.model_copy(update={"comeback": comeback})


async def _session_events_since(
    connection: RpcConnection, params: SessionEventsSinceParams
) -> SessionEventsSinceResult:
    session = observable_session(connection, params.session_id)
    # Attached in the same step the missed events are read, so the live ones follow them.
    connection.attach(session)
    events = session.events_since(params.last_seen) if params.epoch == session.epoch else None
    _turn_after_answer(session)
    return SessionEventsSinceResult(
        events=events or [],
        latest_seq=session.latest_seq,
        truncated=events is None,
        epoch=session.epoch,
    )


def _turn_after_answer(session: LiveSession) -> None:
    """The chat's turn state, afresh, once the answer is out: after a catch-up's missed events, so
    it is the newest the client has. The handler's answer is queued when it returns; this runs on
    the loop's next turn."""
    asyncio.get_running_loop().call_soon(lambda: session.tell_turn(fresh=True))


def observable_session(connection: RpcConnection, session_id: str) -> LiveSession:
    """Read/replay chat and Compose on the authenticated profile; submitting stays chat-only."""
    found = stored.find_session(connection.database, session_id)
    session = connection.sessions.get(session_id)
    if found is not None and found.source not in {"chat", "compose"}:
        raise _not_found(session_id)
    if found is None and session is None:
        raise _not_found(session_id)
    return session if session is not None else connection.sessions.open(session_id)


def _not_found(session_id: str) -> RpcError:
    return RpcError(RpcErrorCode.SESSION_NOT_FOUND, f"No session {session_id!r}.")


FOLLOW_ANSWERS = (
    answered_by(SESSION_CREATE, _session_create),
    answered_by(SESSION_RESUME, _session_resume),
    answered_by(SESSION_EVENTS_SINCE, _session_events_since),
)
