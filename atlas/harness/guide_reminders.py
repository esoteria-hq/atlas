"""Grok Bot's guide reminder: after a step's app calls succeed, the newest tool result tells the
model, for each app whose connector guide the conversation hasn't opened, to load that guide
before its next call of the app's tools. Recomputed from the history every step, so it comes
again on later steps until the guide is loaded, and again after a compaction drops the load
(docs/adr/2026-11-16-an-apps-tool-result-reminds-atlas-to-load-its-guide.md)."""

import logging
import sqlite3
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace

from atlas.harness.skill_loads import skill_loads
from atlas.store.sessions import Message, active_messages
from atlas.tools.registry import ToolContext, call_guides, concrete_call, parse_arguments

# Grok Bot's plugin guide reminder (`pluginGuideReminder`, `runner/reminders/
# plugin-guide-reminder.ts` in grok-bot-harness, tree 656edf6), in its Skill form; `skill` is
# the guide's name, where Grok Bot names its path.
GUIDE_REMINDER = (
    'Before your next {app} tool call, load the {app} guide with Skill (name "{skill}") and '
    "follow it."
)

logger = logging.getLogger(__name__)

# The guides of one call, by the name of the app the user knows it by.
type GuidesOf = Callable[[str, str], Mapping[str, str]]


def after_step(
    connection: sqlite3.Connection, context: ToolContext, offered: frozenset[str]
) -> list[str]:
    """The reminders the run's newest step calls for (`due`), the guides of its calls as the
    tool lookup names them (`registry.call_guides`), each logged as Grok Bot counts the ones it
    injects. None for a run not offered Skill, which can't load a guide."""
    if "Skill" not in offered:
        return []
    history = active_messages(connection, context.session_id)
    offering = replace(context, offered=offered)
    guides = step_guides(history, lambda name, arguments: call_guides(name, arguments, offering))
    lines = due(guides, opened_guides(history))
    for line in lines:
        logger.info("guide reminder for session %s: %s", context.session_id, line)
    return lines


def due(guides: Mapping[str, str], opened: Collection[str]) -> list[str]:
    """One reminder for each guide in `guides` (an app's name to its guide skill's name: the
    step's calls that worked) not among `opened` (the skills the context loaded), in order; a
    guide two apps share is named once."""
    lines: list[str] = []
    named: set[str] = set()
    for app, skill in guides.items():
        if skill not in opened and skill not in named:
            named.add(skill)
            lines.append(GUIDE_REMINDER.format(app=app, skill=skill))
    return lines


def step_guides(history: Sequence[Message], guides_of: GuidesOf) -> dict[str, str]:
    """The guides of the newest step's calls that worked (their result's `ok`), by app, each
    call read as the concrete call behind a bridge (`registry.concrete_call`); `guides_of` names
    one concrete call's guides, given its tool's name and arguments."""
    step = next((m for m in reversed(history) if m.role == "assistant"), None)
    if step is None or not step.tool_calls:
        return {}
    worked = {
        message.tool_call_id
        for message in history
        if message.role == "tool" and message.display_metadata.ok is True
    }
    guides: dict[str, str] = {}
    for call in step.tool_calls:
        if call.call_id in worked:
            guides |= guides_of(*concrete_call(call.name, call.arguments))
    return guides


def opened_guides(history: Sequence[Message]) -> frozenset[str]:
    """The skills whose own instructions (SKILL.md, not one of its other files) a Skill call in
    `history` loaded: what Grok Bot counts as the guide opened."""
    whole = {
        call.call_id
        for message in history
        for call in message.tool_calls
        if _loads_instructions(*concrete_call(call.name, call.arguments))
    }
    return frozenset(
        load.name
        for message in history
        if message.tool_call_id in whole
        for load in skill_loads([message])
    )


def _loads_instructions(name: str, arguments: str) -> bool:
    args = parse_arguments(arguments) or {}
    return name == "Skill" and args.get("file_path", "SKILL.md") in (None, "SKILL.md")
