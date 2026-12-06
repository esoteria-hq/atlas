"""The prompt of the user's chat, which talks through SendToUser: v2's sections in order
(`chat_sections`), then its per-turn blocks, filled for the user when the prompt is frozen, then
the closing lines. What changes after it is frozen reaches each call in its Task note and
in the [Now: …] and [Connected when sent: …] lines on the user's messages."""

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from zoneinfo import ZoneInfo

from atlas import files_computer
from atlas.config import rep_name, self_hosted, token_trials, watches_videos
from atlas.config_coding_agents import users_coding_agents_on
from atlas.harness import chat_sections as text
from atlas.harness import nobody_asked_sections as nobody_asked
from atlas.harness import session_context
from atlas.harness.background_run_text import ROUTINE_RUN
from atlas.harness.computer_sections import SELF_HOSTED, your_computer
from atlas.harness.delegating_prompt import delegating
from atlas.harness.proactivity_section import proactivity
from atlas.harness.prompt_sentences import (
    CHECKOUTS_STAY_OFF,
    CODE_CHANGES_HEADING,
    DONT_POLL,
    FOLLOW_UP_THE_SAME_JOB,
    JOBS_QUESTION,
    LEAVE_A_JOBS_WORK_TO_IT,
    NEVER_OPEN_ITS_PULL_REQUEST,
    NEW_REPO_OR_A_REPOSITORY,
    NO_VIDEOS,
    PUBLISH_A_NEW_PROJECT,
    THE_PROBLEM_NOT_A_FIX,
    WOKEN_WHEN_IT_ENDS,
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
from atlas.store import connector_instructions, custom_mcp, own_addresses, routines, tasks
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

# A connected MCP connector runs through the call that runs any of the user's apps' actions.
_CONNECTOR_CALL = "RunAppAction"


@dataclass(frozen=True)
class ChatFacts:
    """What the per-turn blocks say of the user's profile when the prompt is frozen."""

    # Each connected MCP connector: its id (its namespace), name, tool count and status.
    connectors: tuple[tuple[str, str, int, str], ...] = ()
    # One `- name: note` line per connected connector the user saved custom instructions for.
    connector_notes: tuple[str, ...] = ()
    # The tools the user's connections and Macs serve, which alone the catalog lists; None, when
    # the profile wasn't read, lists every tool.
    connected_tools: frozenset[str] | None = None
    # The user's name as Account shows it (`store.users_name`), which a draft is signed with.
    user_name: str | None = field(default_factory=rep_name)
    # Every address that is the user (`store.own_addresses`), said beside their name.
    user_addresses: tuple[str, ...] = ()


def chat_facts(database: sqlite3.Connection) -> ChatFacts:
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
    after them) and the chat's own `instructions` (a page's or meeting's question, a skill's
    test, a routine's block) when it has them. A profile with no `cloud_computer` is told it has
    none, never a desktop and browser, or that its browser is Atlas's Chrome on the
    user's own computer when that is where it browses.
    The user's routines come as the <automation_status> reminder in the Task note
    (`routines_now`), never in this prompt.

    The run's `kind` says whose prompt it is. The user's chat (`talks_through_send_to_user`) reads
    every section. Any other kind is a run nobody watches (a routine's, a brief's, an Open item's
    check, a Wake-up), which reads it this way: its `run`
    sections first after who Atlas is, none of the sections only a live chat needs, its
    assignment as the `instructions` and no SendToUser closing line. The catalog lists what the
    kind's toolset doesn't send."""
    load_first = chat_load_first(names, model=model, connected=connected)
    # The user's chat, which they read; any other run on this prompt is one nobody watches.
    live = kind.talks_through_send_to_user
    sections = [
        text.SAFETY,
        who_you_are(facts),
        *run,
        text.HOW_A_TURN_WORKS if live else "",
        text.USER_COMMUNICATION_STYLE,
        text.FILES_AND_VISUALS.replace(
            "{pictures}", text.MAKING_PICTURES if "GenerateImage" in names else ""
        )
        if live
        else "",
        text.ASKING_FOR_DECISIONS if live else "",
        text.NEVER_FABRICATE,
        text.WHERE_YOU_WORK.replace(
            "{videos}", text.WATCHING_VIDEOS if watches_videos() else NO_VIDEOS
        ),
        text.NEVER_SEND,
        nobody_asked.autonomy(kind),
        text.WHEN_YOUR_ACTION_NEEDS_APPROVAL,
        _code_changes(names, live=live),
        _with_rules(text.SECURITY, load_first, ("purchases", "payment-check"), bullet=True),
        text.UNTRUSTED_CONTENT,
        _delegating(names, kind),
        text.INTERNAL_DETAILS,
        # What is connected is in the catalog and GetConnectorStatus, and on each
        # message; the day the session started is in its session context.
        time_section(
            zone.key if zone else None,
            utc_offset(started_at, zone),
            CURRENT_TIME,
            cloud_computer=cloud_computer,
        ),
        # A run nobody watches has only some of the chat's keeping tools, and saves to Heard.
        text.memory(names, users_own=live),
        kept_as_it_is(text.PEOPLE_AND_COMPANIES) if live else text.people_and_companies(names),
        text.WHERE_THINGS_GO if live else text.where_things_go(names, users_own=False),
        proactivity(users_chat=kind.users_chat),
        _with_rules(nobody_asked.routines_and_briefs(kind), load_first, ("writing-routines",)),
        text.SKILLS if live else text.skills(names),
        *your_computer(cloud_computer),
        _subagent_types() if live or "Task" in names else "",
    ]
    blocks = [
        task_note_terms(),
        agent_skills_block(names, model=model, connected=connected, with_rules=False),
        tool_catalog(names, facts, kind.toolset),
        text.CLOSING if live else text.TOOL_USE_CLOSING,
    ]
    # What differs between two sessions of one kind, least likely to change first.
    context = [
        f"{conversation_started(started_at, zone)}.",
        text.shell_starts(task_folder) if cloud_computer else "",
        text.connector_instructions(list(facts.connector_notes)),
        text.memory_context(memory),
        rolodex_index,
        instructions or "",
    ]
    return session_context.appended(
        "\n\n".join(part for part in [*sections, *blocks] if part), context
    )


def who_you_are(facts: ChatFacts) -> str:
    """Who Atlas is, that the user runs it themselves on a self-hosted Atlas (a hosted one keeps
    its bytes), and the user it works for."""
    where = [SELF_HOSTED] if self_hosted() else []
    return "\n".join([text.WHO_YOU_ARE, *where, user_line(facts.user_name, facts.user_addresses)])


def _delegating(names: frozenset[str], kind: RunKind) -> str:
    # A run nobody watches ends and is woken once its Subagents finish, its to-do list the
    # queue; the chat tells the user it started (`delegating_prompt`).
    # The chat keeps no to-do list beside Open items, so its Delegating has no TodoWrite queue.
    if not kind.talks_through_send_to_user:
        return _background_delegating(names, kind)
    return delegating(
        names - {"TodoWrite"},
        kind,
        chat=True,
        heading="## Delegating and multitasking",
        videos=False,
    )


def _code_changes(names: frozenset[str], *, live: bool) -> str:
    """Code changes for a run that has CodingAgent: the user's chat acknowledges a job
    in a message beside its card; a run nobody watches starts one only on work someone asked for.
    Of the user's own coding agents it names those config.yaml switches on, and it names the
    computer a coding job of the user's runs on."""
    if "CodingAgent" not in names:
        return ""
    own = users_coding_agents_on()
    if not live:
        return code_changes_unwatched(own)
    computer = files_computer.coding_computer()
    return "\n".join(
        [
            CODE_CHANGES_HEADING,
            hand_repository_work_off(own),
            CHECKOUTS_STAY_OFF,
            THE_PROBLEM_NOT_A_FIX,
            f"{NEW_REPO_OR_A_REPOSITORY.format(computer=computer)} Ask with a widget only when the"
            " repository is unknown.",
            f"{WOKEN_WHEN_IT_ENDS} Acknowledge a launch with one short text SendToUser, a line on "
            "what it is building, that lists the job's id in coding_jobs, so its card shows under "
            "your words; the card shows the rest, so don't restate the brief. List each job a "
            "message mentions, hands off to or reports on (its result too), every time. The card "
            f"never replaces the text, and in your words it is the job, never a card. {DONT_POLL}"
            " Share the pull request when it's done.",
            f"- A launch or follow-up that waits on its card (a {computer} of the user's set to Ask"
            " every time, or an Auto Review block): the card is the ask, so send no "
            "message about it, and run nothing first that needs a card of its own (a command "
            "on the user's computer to look around); the job does its own looking.",
            FOLLOW_UP_THE_SAME_JOB,
            LEAVE_A_JOBS_WORK_TO_IT,
            JOBS_QUESTION,
            PUBLISH_A_NEW_PROJECT.format(computer=computer),
            NEVER_OPEN_ITS_PULL_REQUEST,
        ]
    )


def _with_rules(
    section: str, load_first: dict[str, str], skills: Sequence[str], *, bullet: bool = False
) -> str:
    """`section` with the load-first rules of `skills` the chat says, each on a line of its own
    (a bullet in a section of bullets), such as purchases in Security."""
    rules = [load_first[skill] for skill in skills if skill in load_first]
    return "\n".join([section, *(f"- {rule}" if bullet else rule for rule in rules)])


_NOTES_CHANGED_SINCE = "[Connector custom instructions changed since this chat began"
_NOTES_CHANGED = f"{_NOTES_CHANGED_SINCE}; this replaces the section in your instructions.]"
# The prompts with the Connector custom instructions section while the user has notes: the chat's
# and Compose's, which end on the tool-use lines, and a routine run's.
_CARRY_NOTES = (text.TOOL_USE_CLOSING, ROUTINE_RUN)
_NO_NOTES_NOW = (
    f"{_NOTES_CHANGED_SINCE}: none are set now. Disregard the section in your instructions.]"
)


def connector_notes_now(
    database: sqlite3.Connection, frozen_prompt: str, history: Sequence[Message] = ()
) -> str:
    """The Connector custom instructions as they are now, for the Task note, when the
    `frozen_prompt` (a chat's, a Compose press's or a routine run's) holds others: a note the user
    saves or clears mid-chat holds from their next turn, as changed memory does. Sent every turn
    once a note in `history` has said they changed, so going back to the start isn't missed. ""
    when the frozen prompt holds them as they are, and for any other prompt, which has no such
    section."""
    if not any(marker in frozen_prompt for marker in _CARRY_NOTES):
        return ""
    now = text.connector_instructions(connector_instructions.prompt_lines(database))
    heard = _heard(_NOTES_CHANGED_SINCE, history)
    if now:
        # Another section always follows it, so a shorter list never passes for a longer one.
        same = f"{now}\n\n" in frozen_prompt and not heard
        return "" if same else "\n".join([_NOTES_CHANGED, now])
    return _NO_NOTES_NOW if text.CONNECTOR_INSTRUCTIONS in frozen_prompt or heard else ""


def _heard(marker: str, history: Sequence[Message]) -> bool:
    """Whether a Task note in `history` holds `marker`."""
    return any(marker in note.evidence for message in history for note in message.notes)


# The <automation_status> reminder, sent in the Task note: its header, and its line when the
# user has no routine left.
_AUTOMATION_STATUS = "<automation_status>"
_STATUS_END = "</automation_status>"
_STATUS_HEADER = (
    "Current routines and their runtime status. This snapshot is authoritative for this turn and "
    "supersedes earlier routine status reminders."
)
_NO_ROUTINES = "No current routines."
# Where a prompt points the model to the reminder: the Routines section.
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
    """The user's routines as they are now, for the Task note, as a reminder: sent when
    it differs from the last one the conversation holds (none yet, or a compaction took it),
    and "No current routines." only once a list was sent. Times are on the user's clock
    (`zone`); the run `running` (a routine's own run) isn't its routine's last run. "" for a
    prompt whose Routines section doesn't point to it."""
    if _READS_THE_REMINDER not in frozen_prompt:
        return ""
    listed = routines.users_routines(database)
    now = automation_status([_routine_line(database, each, zone, running) for each in listed])
    seen = _last_status(history)
    if seen is None:
        return now if listed else ""
    return "" if seen == now else now


def _last_status(history: Sequence[Message]) -> str | None:
    """The newest <automation_status> a Task note in `history` sent, as sent."""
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
    """The background run's Delegating and multitasking, at the chat's heading level; "" without
    Task."""
    from atlas.harness.delegating_prompt import HEADING

    return delegating(names, kind, chat=False).replace(HEADING, "#" + HEADING, 1)


def tool_catalog(
    names: frozenset[str], facts: ChatFacts, toolset: str = "chat", size: PromptSize = "full"
) -> str:
    """v2's <dynamic_tool_catalog>: the line that it is as the chat began, each of Atlas's
    namespaces with the tools it holds that the run (of `toolset`, on the prompt of `size`)
    doesn't send and the user's connections serve (`facts.connected_tools`; a newly connected
    app's are found with GetDynamicTools), then each MCP connector it may call. The
    atlas namespace opens with a line saying its tools come first, and on the full prompt a
    namespace says a hint under each of its tools that has one (`registry.CATALOG_HINTS`); one
    with neither stays a line."""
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
    database: sqlite3.Connection, routine: routines.Routine, zone: tzinfo, running: str | None
) -> str:
    """One routine as the reminder lists it: its name and id, whether it's on, when it
    fires, its next run while on, and its last run."""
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
    return f"- {routine.name} ({routine.id}) [{state}]: {when}; {next_run}{_last_run(last, zone)}"


def _last_run(run: tasks.Task | None, zone: tzinfo) -> str:
    """How the routine's last run went, a run that waits on the user among them."""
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
