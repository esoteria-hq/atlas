"""Teammate Identity & Roster prompt block and per-turn freshness check."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from atlas.marketplace_templates import ATLAS_TERMS_NOTE
from atlas.source_evidence import context_of
from atlas.store import routines, sessions, teammate_memories, teammate_outcomes, teammates
from atlas.store.sessions import Message
from atlas.store.teammate_outcomes import Outcome, OutcomeSpend
from atlas.tools.registry import list_teammate_skills

_OPEN = "<teammate_identity>"
_CLOSE = "</teammate_identity>"
_UPDATED_HEADER = (
    "[Teammate profile, memory, or roster changed since this chat began; "
    "this replaces the earlier <teammate_identity> block.]"
)
_TWO_TIER_GUIDANCE = (
    "## Two-tier memory\n"
    "- Use UpdateMemory with scope='teammate' (memory_kind='profile' for standing job rules and "
    "workflow preferences, or memory_kind='journal' for dated work notes) for facts private to "
    "your role.\n"
    "- Use UpdateMemory with scope='shared' and a shared section (Notes, Context, Facts, "
    "Preferences, etc.) for general facts about the user or their company that every Teammate "
    "and Normal Chat should share.\n"
    "- RecallMemory searches both your private memory ([Own memory]) and shared memory "
    "([Shared memory])."
)
_TEAMMATE_TOOLS_GUIDANCE = (
    "## Teammate tools\n"
    "- Use CreateTeammate to spin up a new persistent specialist Teammate with optional starter "
    "memories and paused starter routines, then announce it to the user.\n"
    "- Use UpdateTeammateProfile to update your own name, label, standing description, or avatar. "
    "If the user asks to rename you or give you a new name in chat, call UpdateTeammateProfile "
    "with the new name right away.\n"
    "- Use SendToTeammate to hand off work asynchronously to another Teammate on the Team roster. "
    "When replying to an inbound Teammate handoff, reply back via SendToTeammate and stay silent "
    "to the user (no SendToUser) unless user approval or input is needed.\n"
    "- Call AtlasCode directly by name (never Task or CodingAgent for local/device "
    "repositories) to delegate repository coding tasks to Atlas's own coding "
    "harness. Discover local repositories with action='repos', launch a coding session with "
    "action='launch' using an outcome-first brief (symptoms, goal, constraints, verification "
    "criteria; not line-by-line edits), pass create_worktree=true for an isolated git branch "
    "or auto_create_pr=true to isolate, push, and open a draft PR, and send follow-ups to the "
    "same session with action='reply'. Launch returns immediately and wakes you automatically "
    "when finished, so never poll get in a loop.\n"
    "- Use TeammateOutcome to track and drive a measurable Outcome (metric, baseline/backfilled "
    "readings, target, ROI tasks, optional USD budget cap, and versioned approval cards). Load "
    "the `teammate-outcomes` skill with Skill before scoping or running an Outcome."
)
_PRIMARY_TEAMMATE_TOOLS_GUIDANCE = (
    "- As the Primary teammate, you can also pass target_name or teammate_id (and hidden) to "
    "UpdateTeammateProfile to rename, update standing instructions, or hide/show another Teammate "
    "on the roster."
)


def _one_line(text: str, *, limit: int = 120) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1].rstrip() + "…"


def _routine_summary(routine: routines.Routine) -> str:
    state = "enabled" if routine.enabled else "paused"
    trigger = routines.trigger(routine)
    if trigger is None:
        when = "built-in brief"
    elif trigger.get("kind") == "schedule":
        when = f"schedule {trigger.get('cron')}"
    elif trigger.get("kind") == "once":
        when = "one-off"
    elif trigger.get("kind") == "github":
        when = f"GitHub {trigger.get('repo')}"
    else:
        when = str(trigger.get("source") or trigger.get("kind"))
    return f"- {routine.name} [{state}]: {when}"


def _roster_line(member: teammates.Teammate, current_id: str) -> str:
    tags: list[str] = []
    if member.is_primary:
        tags.append("primary")
    if member.id == current_id:
        tags.append("you")
    label = f" — {member.label}" if member.label else ""
    tag_text = f" ({', '.join(tags)})" if tags else ""
    summary = f": {_one_line(member.description)}" if member.description else ""
    return f"- {member.name} [{member.id}]{label}{tag_text}{summary}"


def _own_skills_section(teammate_id: str) -> str:
    own_skills = list_teammate_skills(teammate_id)
    if not own_skills:
        return ""
    lines = [
        f"- {skill.name} (slug: {skill.slug}): {_one_line(skill.description)}"
        for skill in own_skills
    ]
    return "## Your skills\nLoad any of your skills with Skill using its slug.\n" + "\n".join(lines)


def _routines_section(database: sqlite3.Connection, teammate_id: str) -> str:
    own_routines = routines.of_teammate(database, teammate_id)
    if not own_routines:
        return ""
    return "## Your routines\n" + "\n".join(_routine_summary(each) for each in own_routines)


def _roster_section(database: sqlite3.Connection, current_id: str) -> str:
    roster = teammates.list_teammates(database, include_hidden=False)
    if not roster:
        return ""
    return "## Team roster\n" + "\n".join(_roster_line(each, current_id) for each in roster)


def _format_value(value: float | None, unit: str) -> str:
    if value is None:
        return "unset"
    formatted = f"{value:g}"
    if not unit:
        return formatted
    if unit in ("%", "ms", "s"):
        return f"{formatted}{unit}"
    return f"{formatted} {unit}"


def _format_spend(spend: OutcomeSpend) -> str:
    if spend.limit_usd is not None and spend.period != "none":
        return (
            f"${spend.period_spent_usd:.2f} / ${spend.limit_usd:.2f} USD ({spend.period}; "
            f"total ${spend.total_spent_usd:.2f})"
        )
    return f"${spend.total_spent_usd:.2f} USD (no cap)"


def _active_outcome_section(database: sqlite3.Connection, teammate_id: str) -> str:
    active: Outcome | None = teammate_outcomes.get_active(database, teammate_id)
    if active is None:
        return ""
    latest = teammate_outcomes.latest_reading_value(database, active.id)
    spend_now = max(active.updated_at, active.started_at or active.created_at)
    spend = teammate_outcomes.spend_for_outcome(database, active, now=spend_now)
    lines = [
        "## Active Outcome",
        (
            f"- Title: {active.title} "
            f"(id: {active.id}, status: {active.status}, rev: {active.revision})"
        ),
        f"- Metric: {active.metric_name} ({active.cadence}, direction: {active.direction})",
        (
            f"- Progress: baseline {_format_value(active.baseline, active.unit)} | "
            f"latest {_format_value(latest, active.unit)} | "
            f"target {_format_value(active.target, active.unit)}"
        ),
        f"- Spend & budget: {_format_spend(spend)}",
    ]
    if active.goal:
        lines.append(f"- Goal: {_one_line(active.goal, limit=240)}")
    if active.info:
        lines.append(f"- Info: {active.info}")
    if active.tasks:
        task_lines = [
            f"  - [{task.status}] {task.title}"
            + (f" ({task.expected_effect})" if task.expected_effect else "")
            + (f" [~${task.estimated_usd:.2f}]" if task.estimated_usd is not None else "")
            for task in active.tasks
        ]
        lines.append("- ROI tasks:\n" + "\n".join(task_lines))
    if active.pending_approval is not None:
        pending = active.pending_approval
        lines.append(
            f"- Pending approval: {pending.kind} (rev {pending.revision}, waiting on user)"
        )
    return "\n".join(lines)


def _header_line(member: teammates.Teammate) -> str:
    role_bits = [member.name]
    if member.label:
        role_bits.append(f"({member.label})")
    if member.is_primary:
        role_bits.append("[Primary teammate]")
    return f"You are {' '.join(role_bits)} (id: {member.id})."


def teammate_block(database: sqlite3.Connection, session_id: str) -> str:
    """Render `<teammate_identity>` for a Teammate's persistent session; `""` for `direct_chat`
    or non-teammate sessions."""
    session = sessions.find_session(database, session_id)
    if session is not None and session.chat_mode == "direct":
        return ""
    member = teammates.find_by_session(database, session_id)
    if member is None:
        return ""

    tools_guidance = (
        f"{_TEAMMATE_TOOLS_GUIDANCE}\n{_PRIMARY_TEAMMATE_TOOLS_GUIDANCE}"
        if member.is_primary
        else _TEAMMATE_TOOLS_GUIDANCE
    )
    sections = [
        part
        for part in (
            _header_line(member),
            f"## Standing instructions\n{member.description}" if member.description else "",
            ATLAS_TERMS_NOTE if member.template_slug else "",
            teammate_memories.prompt_block(database, member.id),
            _active_outcome_section(database, member.id),
            _own_skills_section(member.id),
            _routines_section(database, member.id),
            _roster_section(database, member.id),
            _TWO_TIER_GUIDANCE,
            tools_guidance,
        )
        if part
    ]
    return "\n".join([_OPEN, "\n\n".join(sections), _CLOSE])


def _extract_block(text: str) -> str | None:
    start = text.rfind(_OPEN)
    if start == -1:
        return None
    end = text.find(_CLOSE, start)
    if end == -1:
        return None
    return text[start : end + len(_CLOSE)]


def _last_seen_block(frozen_prompt: str, history: Sequence[Message]) -> str | None:
    for message in reversed(history):
        for note in reversed(message.notes):
            found = _extract_block(context_of(note.evidence))
            if found is not None:
                return found
    return _extract_block(frozen_prompt)


def delegated_code_context(database: sqlite3.Connection, teammate_id: str | None) -> str:
    """Compact delegating-teammate context injected into an Atlas Code session prompt."""
    if not teammate_id:
        return ""
    member = teammates.get_teammate(database, teammate_id)
    if member is None:
        return ""
    role = f" ({member.label})" if member.label else ""
    parts = [
        "## Delegated by teammate",
        f"You were launched by Teammate {member.name}{role} to complete a coding task on its "
        "behalf. Work autonomously, verify changes with real commands and tests, and end your "
        "turn with a concise final report covering what changed, files touched, exact verification "
        "results, and any blockers or questions so the teammate can review and update the user.",
    ]
    if member.description:
        desc = member.description.strip()
        if len(desc) > 1500:
            desc = desc[:1499].rstrip() + "…"
        parts.append(f"### Teammate standing context\n{desc}")
    mem_block = teammate_memories.prompt_block(database, member.id)
    if mem_block:
        parts.append(mem_block)
    return "\n\n".join(parts)


def teammate_context_now(
    database: sqlite3.Connection,
    session_id: str,
    frozen_prompt: str,
    history: Sequence[Message] = (),
) -> str:
    """Return an updated `<teammate_identity>` note when a Teammate's description, memory,
    routines, or Team Roster changed since the frozen prompt or last update note; `""` otherwise."""
    current = teammate_block(database, session_id)
    if not current:
        return ""
    if _last_seen_block(frozen_prompt, history) == current:
        return ""
    return f"{_UPDATED_HEADER}\n{current}"
