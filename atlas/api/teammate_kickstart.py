"""Idempotent onboarding kickstart turns for Primary Atlas and specialist Teammates."""

from __future__ import annotations

import sqlite3

from atlas.api import chat_wakes
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent
from atlas.store import connections, routines
from atlas.store.db import transaction
from atlas.store.teammates import Teammate


def kickstart(
    agent: Agent,
    database: sqlite3.Connection,
    live_sessions: LiveSessions | None,
    teammate: Teammate,
    *,
    now: float,
) -> tuple[bool, str | None]:
    """Admit a one-time hidden onboarding greeting turn on an empty Teammate session.

    Strict no-op when the session already has messages or an active (`queued`/`ready`/`running`)
    task, returning `(False, None)`. Otherwise admits a hidden turn via `chat_wakes.own_turn`
    and returns `(True, task.id)`.
    """
    live = live_sessions.get(teammate.session_id) if live_sessions is not None else None
    if live is not None and live.running:
        return False, None

    with transaction(database):
        has_messages = (
            database.execute(
                "SELECT 1 FROM messages WHERE session_id = ? LIMIT 1",
                (teammate.session_id,),
            ).fetchone()
            is not None
        )
        if has_messages:
            return False, None
        has_active_task = (
            database.execute(
                "SELECT 1 FROM tasks WHERE session_id = ? "
                "AND status IN ('queued', 'ready', 'running') LIMIT 1",
                (teammate.session_id,),
            ).fetchone()
            is not None
        )
        if has_active_task:
            return False, None
        note = _kickstart_note(database, teammate)
        task = chat_wakes.own_turn(agent, database, teammate.session_id, note, now=now)
    return True, task.id


def _connected_apps(database: sqlite3.Connection) -> list[str]:
    return list(
        dict.fromkeys(
            conn.app_name
            for conn in connections.list_connections(database)
            if conn.state == "connected"
        )
    )


def _paused_starter_routines(database: sqlite3.Connection, teammate_id: str) -> list[str]:
    return [
        routine.name
        for routine in routines.of_teammate(database, teammate_id)
        if not routine.deleted and not routine.enabled
    ]


def _kickstart_note(database: sqlite3.Connection, teammate: Teammate) -> str:
    apps = _connected_apps(database)
    apps_line = (
        f"Connected apps right now: {', '.join(apps)}."
        if apps
        else "No external apps are connected yet."
    )
    if teammate.is_primary:
        rename_hint = (
            "Let them know they can also give you any name they want right here in chat."
            if teammate.name == "Primary"
            else ""
        )
        return "\n".join(
            line
            for line in [
                f"[Kickstart] This is the user's first visit to your Primary teammate chat "
                f"({teammate.name}).",
                apps_line,
                "Greet the user warmly and briefly mention their connected apps (if any).",
                rename_hint,
                "Ask what they'd like help with first, offering 2-3 concise starter options "
                "(as a short choice widget or plain options).",
                "Send your greeting concisely via SendToUser (end_turn: true).",
            ]
            if line
        )

    role = f" ({teammate.label})" if teammate.label else ""
    paused = _paused_starter_routines(database, teammate.id)
    lines = [
        f"[Kickstart] You are {teammate.name}{role}, a newly created specialist Teammate "
        "starting your first conversation with the user.",
        apps_line,
        f"Introduce yourself concisely as {teammate.name}{role} and mention any connected apps "
        "relevant to your role.",
    ]
    if paused:
        names = ", ".join(f"“{name}”" for name in paused)
        lines.append(
            f"You have paused starter routine(s) ready to review: {names}. Ask the user to "
            "confirm or enable them and share any approval boundaries."
        )
    else:
        lines.append(
            "Ask the user for your standing job, which sources or accounts to focus on, "
            "and your approval boundaries."
        )
    lines.append("Send your greeting concisely via SendToUser (end_turn: true).")
    return "\n".join(lines)
