"""Following a session's events over /ws: session.create, session.resume and, after a reconnect,
session.events.since."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from atlas.api import request_keys
from atlas.api.contracts.replay import SessionEventsSinceParams, SessionEventsSinceResult
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.sessions import (
    InflightComeback,
    InflightRun,
    PromptSubmitParams,
    SessionCreateParams,
    SessionCreateResult,
    SessionResumeParams,
    SessionResumeResult,
)
from atlas.api.contracts.stored_sessions import SessionSetModelParams, SessionSetModelResult
from atlas.api.history import chat_grouping, history_comeback, history_comebacks
from atlas.api.live_sessions import LiveSession
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness import run_admission
from atlas.store import plan_limit_waits, tasks, waits
from atlas.store import sessions as stored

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
    session.chat_mode = params.chat_mode
    session.model_override = params.model_override
    session.effort_override = params.effort_override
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
    live = connection.agent.status_lines.snapshot(session.id)
    session.seed_status_line(live)
    return SessionResumeResult(
        running=session.running or continuing,
        inflight=inflight,
        epoch=session.epoch,
        latest_seq=session.latest_seq,
        status_line=live.text if live else None,
        on_cloud_computer=live.on_cloud_computer if live else False,
    )


def _as_comeback(connection: RpcConnection, task: tasks.Task, inflight: InflightRun) -> InflightRun:
    database, now = connection.database, connection.accounts.clock().timestamp()
    if stored.current_reply_id(database, task.session_id) != task.message_id:
        return inflight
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


def prepare_submit_options(
    connection: RpcConnection, session: LiveSession, params: PromptSubmitParams
) -> tuple[str, stored.ChatOptions]:
    """Apply any per-turn model/effort overrides and return `(toolset, chat_options)`."""
    update_model = "model_override" in params.model_fields_set
    update_effort = "effort_override" in params.model_fields_set
    if update_model:
        session.model_override = params.model_override
    if update_effort:
        session.effort_override = params.effort_override
    existing = stored.find_session(connection.database, session.id)
    if existing is not None and (update_model or update_effort):
        stored.set_model_override(
            connection.database,
            session.id,
            model_override=params.model_override if update_model else stored.UNSET,
            effort_override=params.effort_override if update_effort else stored.UNSET,
        )
        if update_model:
            connection.agent.warm_chats.evict(session.id)
        existing = stored.find_session(connection.database, session.id)
    chat_mode = existing.chat_mode if existing is not None else (session.chat_mode or "teammate")
    options = stored.ChatOptions(
        chat_mode=chat_mode,
        model_override=existing.model_override if existing is not None else session.model_override,
        effort_override=existing.effort_override
        if existing is not None
        else session.effort_override,
    )
    return ("direct_chat" if chat_mode == "direct" else "chat"), options


async def _session_set_model(
    connection: RpcConnection, params: SessionSetModelParams
) -> SessionSetModelResult:
    found = stored.find_session(connection.database, params.session_id)
    live = connection.sessions.get(params.session_id)
    if found is not None and found.source != "chat":
        raise _not_found(params.session_id)
    if found is None and live is None:
        raise _not_found(params.session_id)
    update_model = "model_override" in params.model_fields_set
    update_effort = "effort_override" in params.model_fields_set
    if live is not None:
        if update_model:
            live.model_override = params.model_override
        if update_effort:
            live.effort_override = params.effort_override
    if found is not None and (update_model or update_effort):
        stored.set_model_override(
            connection.database,
            found.id,
            model_override=params.model_override if update_model else stored.UNSET,
            effort_override=params.effort_override if update_effort else stored.UNSET,
        )
        if update_model:
            connection.agent.warm_chats.evict(found.id)
            if params.model_override != found.model_override:
                plan_limit_waits.go_on_now(connection.database, found.id, now=connection.now())
        found = stored.find_session(connection.database, found.id)
    if found is not None:
        return SessionSetModelResult(
            model_override=found.model_override, effort_override=found.effort_override
        )
    assert live is not None
    return SessionSetModelResult(
        model_override=live.model_override, effort_override=live.effort_override
    )


FOLLOW_ANSWERS = (
    rpc(
        "session.create",
        _session_create,
        (
            "Start a session and attach this client to it. Nothing is stored until its first"
            " message. Under a request key, the chat that key names: the same chat each time,"
            " after a restart too."
        ),
    ),
    rpc(
        "session.set_model",
        _session_set_model,
        (
            "Set or clear the per-session model and/or reasoning effort override for a chat "
            "session, before its first message or mid-chat."
        ),
    ),
    rpc(
        "session.resume",
        _session_resume,
        (
            "Attach this client to a stored chat session, live or not, so it receives the"
            " session's events and can submit to it; returns the run going now, if any, as of"
            " the session's latest event."
        ),
    ),
    rpc(
        "session.events.since",
        _session_events_since,
        (
            "After a reconnect: attach this client to the session again and return the events"
            " it missed, or say it must reload the session because they can't be replayed"
            " exactly."
        ),
    ),
)
