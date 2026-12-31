"""The prompt of the user's chat, which talks through SendToUser: v2's sections in order
(`chat_sections`), then its per-turn blocks, filled for the user when the prompt is frozen, then the
closing lines."""

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from zoneinfo import ZoneInfo

from atlas.audio_models import listens_to_audio
from atlas.config import capabilities, rep_name, token_trials
from atlas.config_coding_agents import configured_acp_harnesses, users_coding_agents_on
from atlas.harness import chat_sections as text
from atlas.harness import nobody_asked_sections as nobody_asked
from atlas.harness import session_context, teammate_prompt
from atlas.harness.background_run_text import ROUTINE_RUN
from atlas.harness.computer_sections import SELF_HOSTED, your_computer
from atlas.harness.delegating_prompt import delegating, delegating_for_chat
from atlas.harness.proactivity_section import direct_chat_proactivity, proactivity
from atlas.harness.prompt_sentences import (
    ATLAS_CODE_FIRST,
    CODE_CHANGES_HEADING,
    NO_VIDEOS,
    code_changes_unwatched,
    hand_repository_work_off,
)
from atlas.harness.prompt_text import TASK_NOTE_TERMS
from atlas.harness.rep_time import CURRENT_TIME, conversation_started
from atlas.harness.rolodex_kept import kept_as_it_is
from atlas.harness.subagent_prompt import utc_offset
from atlas.harness.subagent_prompt_text import time_section, user_line
from atlas.model_providers import PromptSize
from atlas.source_evidence import context_of
from atlas.store import (
    connector_instructions,
    custom_mcp,
    own_addresses,
    references,
    routines,
    tasks,
    teammates,
)
from atlas.store.lifecycles import TASKS
from atlas.store.sessions import Message
from atlas.store.users_name import users_name
from atlas.tools.registry import (
    ATLAS_TOOLS_FIRST,
    CALL_DYNAMIC_TOOL,
    CATALOG_HINTS,
    GET_DYNAMIC_TOOLS,
    NAMESPACES,
    RunKind,
    agent_skills_block,
    chat_load_first,
    defined_tools,
    namespace_of,
    offered_in,
    registered_names,
    tools_connected,
)
from atlas.video_models import watches_videos

_CONNECTOR_CALL = "RunAppAction"

DIRECT_CHAT_HOW_A_TURN_WORKS = (
    "## How a turn works\n"
    "Answer the user directly in clear Markdown prose. Your assistant reply streams directly "
    "to the user, so write only what is meant for them and keep tool names, message ids, "
    "system reminders, and internal reasoning out of your reply.\n"
    "- Use your connected tools when they help answer the request or take the action the "
    "user asked for; call multiple independent tools in parallel when useful.\n"
    "- Complete your lookups before writing the final answer so the user gets one cohesive "
    "response.\n"
    "- When a decision truly requires the user's input, call AskUserQuestion instead of "
    "asking in plain prose. Never ask to confirm an action whose tool makes its own approval "
    "card; call the tool directly so its card appears.\n"
    "- If the user asks to set up a recurring routine or standing watch, create it with "
    "UpdateRoutine and let them know their Primary teammate now owns it and will deliver its "
    "updates in Primary's chat and Needs you.\n"
    "- Publish files you create with PublishFile and reference them cleanly in your reply."
)

DIRECT_CHAT_FILES_AND_VISUALS = (
    "## Files and visuals\n"
    "Publish relevant files, charts, diagrams, or generated assets with PublishFile and "
    "reference them clearly in your reply when they help more than text alone.{pictures}\n"
    "- For things the user may open, buy, or compare, include each item's own page URL as a "
    "Markdown link. Use tool-returned paths and URLs verbatim; never invent one.\n"
    "- For files the user attached to their message, read them by their message_file_id with "
    "ReadMessageFile."
)

INLINE_OPENUI_VISUALS = (
    "- Inline interactive visuals: when a chart, KPI summary, comparison, timeline, itinerary, "
    "or tabbed view communicates better than prose alone, emit a fenced ```openui block in "
    "OpenUI Lang (one `name = Component(args...)` binding per line, starting with "
    "`root = Card([...])`). Components: `Card(children, title?, subtitle?)`, "
    "`Header(title, subtitle?)`, `Row(children)`, `Stack(children)`, "
    "`Metric(label, value, delta?)`, `LineChart(labels, [Series(name, values)], unit?, note?)`, "
    "`BarChart(labels, [Series(name, values)], unit?, note?)`, `Table(columns, rows)`, "
    "`Timeline([TimelineItem(time, title, detail?)])`, `Callout(text, title?)`, "
    "`Checklist(items)`, `Badge(label, emphasis?)`, `Tabs([Tab(label, children)])`, "
    "`Text(content)`. Keep prose concise beside the block, never invent data for it, and never "
    "duplicate a grounded tool card (for example, `GetWeather` already provides a weather card)."
)


@dataclass(frozen=True)
class ChatFacts:
    """What the per-turn blocks say of the user's profile when the prompt is frozen."""

    connectors: tuple[tuple[str, str, int, str], ...] = ()
    connector_notes: tuple[str, ...] = ()
    # The tools the user's connections and Macs serve, which alone the catalog lists; None lists
    # every tool.
    connected_tools: frozenset[str] | None = None
    user_name: str | None = field(default_factory=rep_name)
    user_addresses: tuple[str, ...] = ()
    reference_topics: tuple[str, ...] = ()
    teammate_block: str = ""


def chat_facts(database: sqlite3.Connection, *, session_id: str | None = None) -> ChatFacts:
    """The profile as the chat's per-turn blocks say it now."""
    return ChatFacts(
        connectors=tuple(
            (
                saved.id,
                saved.name,
                len(saved.tools),
                "connected" if saved.state == "connected" else "needsAuth",
            )
            for saved in custom_mcp.listing(database)
        ),
        connector_notes=tuple(connector_instructions.prompt_lines(database)),
        connected_tools=tools_connected(database, registered_names()),
        user_name=users_name(database),
        user_addresses=tuple(sorted(own_addresses.of_the_user(database))),
        reference_topics=references.prompt_topics(database),
        teammate_block=teammate_prompt.teammate_block(database, session_id) if session_id else "",
    )


def build(
    names: frozenset[str],
    *,
    model: str,
    started_at: datetime,
    zone: ZoneInfo | None,
    memory: Sequence[str],
    rolodex_index: str,
    task_folder: str | None,
    cloud_computer: bool,
    connected: Collection[str],
    facts: ChatFacts,
    kind: RunKind,
    instructions: str | None = None,
    run: Sequence[str] = (),
) -> str:
    """The chat's frozen prompt: v2's sections, <agent_skills> (connector guides only for a
    connector in `connected`), <dynamic_tool_catalog> and the closing lines, the same for every
    session of its kind; then its session context (`session_context`): the day it started, where
    Shell starts in `task_folder` (this chat's folder on the cloud computer, once it has one), the
    Connector custom instructions, <memory_context> (the `memory` blocks, with the Rolodex's index
    after them) and the chat's own `instructions` (a page's or meeting's question, a skill's test, a
    routine's block) when it has them."""
    load_first = chat_load_first(names, model=model, connected=connected)
    live = kind.talks_through_send_to_user
    direct = kind.name == "direct_chat"
    interactive = live or direct
    pictures = text.MAKING_PICTURES if "GenerateImage" in names else ""
    time_block = time_section(
        zone.key if zone else None,
        utc_offset(started_at, zone),
        CURRENT_TIME,
        cloud_computer=cloud_computer,
    )
    sections = [
        *_core_sections(facts, live=live, direct=direct, pictures=pictures),
        text.WHERE_YOU_WORK.replace(
            "{videos}", text.WATCHING_VIDEOS if watches_videos() else NO_VIDEOS
        ).replace("{audio}", text.LISTENING_AUDIO if listens_to_audio() else ""),
        text.NEVER_SEND,
        nobody_asked.autonomy(kind),
        direct_chat_proactivity() if direct else proactivity(users_chat=kind.users_chat),
        text.WHEN_YOUR_ACTION_NEEDS_APPROVAL,
        _code_changes(names, live=interactive),
        _with_rules(text.SECURITY, load_first, ("purchases", "payment-check"), bullet=True),
        text.ONE_RESULT_UNTRUSTED_CONTENT if direct else text.UNTRUSTED_CONTENT,
        _delegating(names, kind, has_desktop_section=cloud_computer),
        text.INTERNAL_DETAILS,
        text.memory(names, users_own=interactive),
        kept_as_it_is(text.PEOPLE_AND_COMPANIES)
        if interactive
        else text.people_and_companies(names),
        text.WHERE_THINGS_GO if live else text.where_things_go(names, users_own=interactive),
        ""
        if direct
        else _with_rules(nobody_asked.routines_and_briefs(kind), load_first, ("writing-routines",)),
        text.SKILLS if live else text.skills(names),
        *your_computer(cloud_computer),
        _subagent_types() if interactive or "Task" in names else "",
        *run,
    ]
    blocks = [
        task_note_terms(),
        agent_skills_block(names, model=model, connected=connected, with_rules=False),
        tool_catalog(names, facts, kind.toolset),
        text.CLOSING if live else text.TOOL_USE_CLOSING,
    ]
    context = [
        user_line(facts.user_name, facts.user_addresses),
        time_block,
        f"{conversation_started(started_at, zone)}.",
        "" if direct else facts.teammate_block,
        text.connector_instructions(list(facts.connector_notes)),
        references_block(facts.reference_topics),
        text.memory_context(memory),
        rolodex_index,
        text.shell_starts(task_folder) if cloud_computer else "",
        instructions or "",
    ]
    return session_context.appended(
        "\n\n".join(part for part in [*sections, *blocks] if part), context
    )


def _core_sections(facts: ChatFacts, *, live: bool, direct: bool, pictures: str) -> list[str]:
    turn = text.HOW_A_TURN_WORKS if live else DIRECT_CHAT_HOW_A_TURN_WORKS if direct else ""
    style = text.ONE_RESULT_STYLE if direct else text.USER_COMMUNICATION_STYLE
    files = (
        f"{text.FILES_AND_VISUALS.replace('{pictures}', pictures)}\n{INLINE_OPENUI_VISUALS}"
        if live
        else f"{DIRECT_CHAT_FILES_AND_VISUALS.replace('{pictures}', pictures)}\n"
        f"{INLINE_OPENUI_VISUALS}"
        if direct
        else ""
    )
    decisions = text.ASKING_FOR_DECISIONS if live else ""
    return [
        text.SAFETY,
        who_you_are(facts, include_user=False),
        turn,
        style,
        files,
        decisions,
        text.NEVER_FABRICATE,
    ]


def who_you_are(facts: ChatFacts, *, include_user: bool = True) -> str:
    """Who Atlas is, that the user runs it themselves on a self-hosted Atlas (a hosted one keeps
    its bytes), and the user it works for."""
    where = [SELF_HOSTED] if capabilities().self_hosted_copy else []
    user = [user_line(facts.user_name, facts.user_addresses)] if include_user else []
    return "\n".join([text.WHO_YOU_ARE, *where, *user])


def _delegating(names: frozenset[str], kind: RunKind, *, has_desktop_section: bool = False) -> str:
    if not kind.users_chat:
        return _background_delegating(names, kind)
    return delegating_for_chat(names - {"TodoWrite"}, kind, has_desktop_section=has_desktop_section)


def _code_changes(names: frozenset[str], *, live: bool) -> str:
    """Compact coding-job guardrail for any run that has CodingAgent; the full workflow lives in
    the `code-changes` core skill."""
    if "CodingAgent" not in names:
        return ""
    own = users_coding_agents_on()
    acp = tuple((each.agent_id, each.name) for each in configured_acp_harnesses())
    if not live:
        base = code_changes_unwatched(own, acp)
        if "AtlasCode" in names:
            return base.replace(
                f"{CODE_CHANGES_HEADING}\n", f"{CODE_CHANGES_HEADING}\n{ATLAS_CODE_FIRST}\n", 1
            )
        return base
    lines = [CODE_CHANGES_HEADING]
    if "AtlasCode" in names:
        lines.append(ATLAS_CODE_FIRST)
    lines.append(hand_repository_work_off(own, acp))
    return "\n".join(lines)


def _with_rules(
    section: str, load_first: dict[str, str], skills: Sequence[str], *, bullet: bool = False
) -> str:
    rules = [load_first[skill] for skill in skills if skill in load_first]
    return "\n".join([section, *(f"- {rule}" if bullet else rule for rule in rules)])


_NOTES_CHANGED_SINCE = "[Connector custom instructions changed since this chat began"
_NOTES_CHANGED = f"{_NOTES_CHANGED_SINCE}; this replaces the section in your instructions.]"
_CARRY_NOTES = (text.TOOL_USE_CLOSING, ROUTINE_RUN)
_NO_NOTES_NOW = (
    f"{_NOTES_CHANGED_SINCE}: none are set now. Disregard the section in your instructions.]"
)
_REFERENCES_OPEN = "<references>"
_REFERENCES_CLOSE = "</references>"
_REFS_CHANGED_SINCE = "[Saved references changed since this chat began"
_REFS_CHANGED = f"{_REFS_CHANGED_SINCE}; this replaces the references list in your instructions.]"
_NO_REFS_NOW = (
    f"{_REFS_CHANGED_SINCE}: none are saved now. Disregard the references list in your"
    " instructions.]"
)


def references_block(topics: Sequence[str]) -> str:
    """One compact topic index line for saved user references; "" when empty."""
    if not topics:
        return ""
    listed = ", ".join(topics)
    return (
        f"{_REFERENCES_OPEN}Saved references cover: {listed}. "
        f"Use ReadReferences to inspect links, files, or notes on these topics.{_REFERENCES_CLOSE}"
    )


def references_now(
    database: sqlite3.Connection, frozen_prompt: str, history: Sequence[Message] = ()
) -> str:
    """Saved reference topics as they are now, for the Task note, when they differ from the
    `frozen_prompt`. "" when unchanged, or for any other prompt without session context notes."""
    if not any(marker in frozen_prompt for marker in _CARRY_NOTES):
        return ""
    now = references_block(references.prompt_topics(database))
    heard = _heard(_REFS_CHANGED_SINCE, history)
    if now:
        same = f"{now}\n\n" in frozen_prompt and not heard
        return "" if same else "\n".join([_REFS_CHANGED, now])
    return _NO_REFS_NOW if _REFERENCES_OPEN in frozen_prompt or heard else ""


def connector_notes_now(
    database: sqlite3.Connection, frozen_prompt: str, history: Sequence[Message] = ()
) -> str:
    """The Connector custom instructions as they are now, for the Task note, when the
    `frozen_prompt` (a chat's, a Compose press's or a routine run's) holds others: a note the user
    saves or clears mid-chat holds from their next turn, as changed memory does. "" when the frozen
    prompt holds them as they are, and for any other prompt, which has no such section."""
    if not any(marker in frozen_prompt for marker in _CARRY_NOTES):
        return ""
    now = text.connector_instructions(connector_instructions.prompt_lines(database))
    heard = _heard(_NOTES_CHANGED_SINCE, history)
    if now:
        same = f"{now}\n\n" in frozen_prompt and not heard
        return "" if same else "\n".join([_NOTES_CHANGED, now])
    return _NO_NOTES_NOW if text.CONNECTOR_INSTRUCTIONS in frozen_prompt or heard else ""


def _heard(marker: str, history: Sequence[Message]) -> bool:
    return any(marker in note.evidence for message in history for note in message.notes)


_AUTOMATION_STATUS = "<automation_status>"
_STATUS_END = "</automation_status>"
_STATUS_HEADER = (
    "Current routines and their runtime status. This snapshot is authoritative for this turn and "
    "supersedes earlier routine status reminders."
)
_NO_ROUTINES = "No current routines."
_READS_THE_REMINDER = "<automation_status> reminder"


def automation_status(lines: Sequence[str]) -> str:
    """The <automation_status> reminder: its header, then one line per routine (`_routine_line`),
    or that there are none."""
    return "\n".join([_AUTOMATION_STATUS, _STATUS_HEADER, *(lines or [_NO_ROUTINES]), _STATUS_END])


def routines_now(
    database: sqlite3.Connection,
    frozen_prompt: str,
    history: Sequence[Message] = (),
    *,
    zone: tzinfo = UTC,
    running: str | None = None,
) -> str:
    """The user's routines as they are now, for the Task note, as a reminder: sent when it differs
    from the last one the conversation holds (none yet, or a compaction took it), and "No current
    routines." only once a list was sent. "" for a prompt whose Routines section doesn't point to
    it."""
    if _READS_THE_REMINDER not in frozen_prompt:
        return ""
    listed = routines.users_routines(database)
    owner_names: dict[str, str] = {}
    current_teammate_id: str | None = None
    if any(each.teammate_id for each in listed):
        owner_names = {
            member.id: member.name
            for member in teammates.list_teammates(database, include_hidden=True)
        }
        running_task = tasks.find(database, running) if running else None
        if running_task is not None:
            current = teammates.find_by_session(database, running_task.session_id)
            current_teammate_id = current.id if current is not None else None
    now = automation_status(
        [
            _routine_line(
                database,
                each,
                zone,
                running,
                owner_tag=_owner_tag(each.teammate_id, owner_names, current_teammate_id),
            )
            for each in listed
        ]
    )
    seen = _last_status(history)
    if seen is None:
        return now if listed else ""
    return "" if seen == now else now


def _owner_tag(
    teammate_id: str | None,
    owner_names: dict[str, str],
    current_teammate_id: str | None,
) -> str:
    if not teammate_id:
        return ""
    name = owner_names.get(teammate_id)
    if not name:
        return ""
    if current_teammate_id is not None and teammate_id == current_teammate_id:
        return f", owner: you ({name})"
    return f", owner: {name}"


def _last_status(history: Sequence[Message]) -> str | None:
    for message in reversed(history):
        for note in reversed(message.notes):
            context = context_of(note.evidence)
            begin = context.rfind(_AUTOMATION_STATUS)
            end = context.find(_STATUS_END, begin)
            if begin != -1 and end != -1:
                return context[begin : end + len(_STATUS_END)]
    return None


def _subagent_types() -> str:
    offered = offered_in("chat")
    return "\n".join(
        [
            "<available_subagent_types>",
            "Available subagent_types and a quick description of what they do:",
            *(f"- {name}: {said}" for name, said in offered.items()),
            "</available_subagent_types>",
        ]
    )


def task_note_terms() -> str:
    """Under the `task_note_definitions_in_prompt` token trial, the Task note's field definitions,
    here in the cached prompt, since each note then leaves them out; "" otherwise."""
    if "task_note_definitions_in_prompt" not in token_trials():
        return ""
    return f"The task note sent with each turn: {TASK_NOTE_TERMS}"


def _background_delegating(names: frozenset[str], kind: RunKind) -> str:
    from atlas.harness.delegating_prompt import HEADING

    return delegating(names, kind, chat=False).replace(HEADING, "#" + HEADING, 1)


def tool_catalog(
    names: frozenset[str], facts: ChatFacts, toolset: str = "chat", size: PromptSize = "full"
) -> str:
    """v2's <dynamic_tool_catalog>: the line that it is as the chat began, each of Atlas's
    namespaces with the tools it holds that the run (of `toolset`, on the prompt of `size`) doesn't
    send and the user's connections serve (`facts.connected_tools`; a newly connected app's are
    found with GetDynamicTools), then each MCP connector it may call."""
    always = defined_tools(toolset, size) | {GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL}
    by_namespace: dict[str, list[str]] = {}
    for name in sorted(names - always):
        if facts.connected_tools is not None and name not in facts.connected_tools:
            continue
        namespace = namespace_of(name)
        if namespace is not None:
            by_namespace.setdefault(namespace, []).append(name)
    order = ["atlas", *sorted(NAMESPACES - {"atlas"})]
    lines = [
        _namespace(namespace, by_namespace[namespace], hints=size == "full")
        for namespace in order
        if namespace in by_namespace
    ]
    if _CONNECTOR_CALL in names:
        lines += [
            f'<namespace id="{id}" name="{name}" toolCount="{count}" status="{status}"/>'
            for id, name, count, status in facts.connectors
        ]
    return "\n".join(
        ["<dynamic_tool_catalog>", text.CATALOG_AS_IT_BEGAN, *lines, "</dynamic_tool_catalog>"]
    )


def _namespace(namespace: str, tools: list[str], *, hints: bool) -> str:
    opening = f'<namespace id="{namespace}" tools="{",".join(tools)}"'
    said = [ATLAS_TOOLS_FIRST] if namespace == "atlas" else []
    if hints:
        said += [f"- {tool}: {CATALOG_HINTS[tool]}" for tool in tools if tool in CATALOG_HINTS]
    return "\n".join([f"{opening}>", *said, "</namespace>"]) if said else f"{opening}/>"


def _routine_line(
    database: sqlite3.Connection,
    routine: routines.Routine,
    zone: tzinfo,
    running: str | None,
    *,
    owner_tag: str = "",
) -> str:
    trigger = routines.trigger(routine)
    if trigger is None:
        when = "a built-in brief"
    elif trigger.get("kind") == "schedule":
        when = f"schedule {trigger.get('cron')}"
    elif trigger.get("kind") == "once":
        when = "once"
    elif trigger.get("kind") == "github":
        pull_request = f"#{trigger['pr']}" if trigger.get("pr") else ""
        when = f"on GitHub {trigger.get('repo')}{pull_request}"
    else:
        when = f"on {trigger.get('source') or trigger.get('kind')}"
    state = "on" if routine.enabled else "paused"
    next_run = (
        f"next run {_at(routine.next_at, zone)}; "
        if routine.enabled and routine.next_at is not None
        else ""
    )
    last = routines.last_run(database, routine.id, other_than=running)
    return (
        f"- {routine.name} ({routine.id}) [{state}{owner_tag}]: "
        f"{when}; {next_run}{_last_run(last, zone)}"
    )


def _last_run(run: tasks.Task | None, zone: tzinfo) -> str:
    if run is None:
        return "never run"
    started = _at(run.created_at, zone)
    if run.status in TASKS.group("going"):
        return f"running now (started {started})"
    if run.status == "waiting":
        return f"waiting on the user (started {started})"
    outcome = {"completed": "succeeded", "failed": "failed"}.get(run.status, "stopped")
    return f"last run {started} ({outcome})"


def _at(moment: float, zone: tzinfo) -> str:
    return datetime.fromtimestamp(moment, zone).strftime("%a %d %b %Y, %H:%M %Z")
