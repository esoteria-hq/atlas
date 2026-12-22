"""Idempotent onboarding kickstart turns for Primary Atlas and specialist Teammates."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from atlas.api import chat_wakes
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent
from atlas.marketplace_templates import ATLAS_TERMS_NOTE, TemplateDetail
from atlas.marketplace_templates.plugins import ResolvedTemplatePlugin, resolve_plugins
from atlas.store import connections, routines
from atlas.store.db import transaction
from atlas.store.teammates import PRIMARY_NAME, Teammate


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


@dataclass(frozen=True)
class KickstartServices:
    """Engine services needed to admit a teammate's onboarding turn."""

    agent: Agent
    database: sqlite3.Connection
    live_sessions: LiveSessions | None


def kickstart_from_template(
    services: KickstartServices,
    teammate: Teammate,
    template: TemplateDetail,
    *,
    now: float,
) -> tuple[bool, str | None]:
    """Admit Grok's conversational first-run setup turn for a newly installed template teammate.

    Memories, skills, and paused routines are already persisted before this turn starts; this
    message checks live connector state, asks about all missing available apps in one question
    card (naming apps Atlas can't connect yet as not available yet), mentions paused routines in
    plain text, and launches the template's getting-started skill as the first conversation.
    """
    live = services.live_sessions.get(teammate.session_id) if services.live_sessions else None
    if live is not None and live.running:
        return False, None

    database = services.database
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
        note = _template_setup_note(database, teammate, template)
        task = chat_wakes.own_turn(services.agent, database, teammate.session_id, note, now=now)
    return True, task.id


def _plugin_setup_instructions(resolved: list[ResolvedTemplatePlugin]) -> list[str]:
    if not resolved:
        return []
    connected = [p for p in resolved if p.status == "connected"]
    needs_auth = [p for p in resolved if p.status == "needs_reconnect"]
    missing_available = [p for p in resolved if p.status == "available"]
    unavailable = [p for p in resolved if p.status == "unavailable"]
    lines: list[str] = []
    if connected:
        names = ", ".join(p.name for p in connected)
        lines.append(
            f"Already connected in Atlas: {names}. Acknowledge these briefly in one short line "
            "and never ask to connect an already-connected app."
        )
    if needs_auth:
        names = ", ".join(p.name for p in needs_auth)
        lines.append(
            f"Installed but needs sign-in: {names}. In your opening, after your hello and before "
            "any question card, let the user know these need reconnection in Connectors."
        )
    if missing_available:
        names = ", ".join(p.name for p in missing_available)
        lines.append(
            f"Missing apps that Atlas can connect: {names}. The template chose these apps, not "
            "the user. Ask about all of them together with ONE AskUserQuestion card "
            "(multi_select: true, one option per missing app) — never one card per app, and "
            "never connect an app without asking first."
        )
    if unavailable:
        names = ", ".join(p.name for p in unavailable)
        lines.append(
            f"Apps listed by the template that Atlas cannot connect yet: {names}. Name each of "
            "these explicitly as not available in Atlas yet; do not ask to connect them."
        )
    return lines


def _template_setup_note(
    database: sqlite3.Connection,
    teammate: Teammate,
    template: TemplateDetail,
) -> str:
    resolved_plugins = resolve_plugins(
        database,
        [
            {"pluginId": p.plugin_id, "name": p.name, "description": p.description}
            for p in template.summary.plugins
        ],
    )
    paused = _paused_starter_routines(database, teammate.id)
    gs_name = template.summary.getting_started_skill
    gs_skill = (
        next((s for s in template.skills if s.name == gs_name), None)
        if gs_name is not None
        else None
    )

    context_payload = {
        "template_slug": template.summary.slug,
        "name": template.summary.name,
        "title": template.summary.title,
        "description": template.summary.description,
        "saved_memory_count": len(template.memories),
        "saved_skills": [
            {"name": s.name, "slug": s.slug, "description": s.description} for s in template.skills
        ],
        "paused_routines": [
            {"name": r.name, "description": r.description} for r in template.routines
        ],
        "plugins": [
            {
                "plugin_id": p.plugin_id,
                "name": p.name,
                "description": p.description,
                "status": p.status,
                "atlas_connector": p.atlas_connector_name,
            }
            for p in resolved_plugins
        ],
        **(
            {
                "getting_started_skill": {
                    "name": gs_skill.name,
                    "slug": gs_skill.slug,
                    "description": gs_skill.description,
                    "content": gs_skill.content,
                }
            }
            if gs_skill is not None
            else {}
        ),
    }

    steps: list[str] = [
        (
            "You were just created from a template; all of your memories, skills, and paused "
            "routines have already been saved for you (summarized in the setup context below). "
            "Never narrate the bookkeeping, list what was saved, or announce that you finished "
            "setting up."
        ),
    ]
    if paused:
        steps.append(
            "Mention your paused routines once, in your opening or when they become relevant, and "
            "ask in plain text — no question card — whether to turn them on (after confirming "
            "timezone and preferences). Only if the user says yes, enable each routine with "
            "UpdateRoutine; otherwise leave them paused and note each one can be turned on "
            "any time."
        )
    steps.extend(_plugin_setup_instructions(resolved_plugins))
    steps.append(
        "Never connect an app or add an MCP server from memory, skill, or routine prose without "
        "asking the user first."
    )
    if gs_skill is not None:
        steps.append(
            f'Run your getting-started skill "{gs_skill.name}" — its full content is in the setup '
            "context below — as your first-run conversation. Open with that conversation instead "
            "of announcing that setup finished. Send your opening via SendToUser (end_turn: true)."
        )
    else:
        steps.append(
            "Open the conversation with a short hello matching your profile and start learning "
            "how to be useful. Never announce that setup finished. Send your opening via "
            "SendToUser (end_turn: true)."
        )

    context_json = json.dumps(context_payload, indent=2, ensure_ascii=False)
    numbered = "\n".join(f"{idx}. {line}" for idx, line in enumerate(steps, 1))
    return "\n\n".join(
        [
            f"Hi {teammate.name}, introduce yourself.",
            f"<bot_template_setup_context>\n{context_json}\n</bot_template_setup_context>",
            f"<bot_template_setup_instructions>\n{numbered}\n</bot_template_setup_instructions>",
            ATLAS_TERMS_NOTE,
        ]
    )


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
            if teammate.name == PRIMARY_NAME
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
