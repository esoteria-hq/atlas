"""System prompt, built at a session's first run from the sections of Atlas's main instructions,
the run's surface section among them, then its session context (`session_context`)."""

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from atlas.config import token_trials
from atlas.config_coding_agents import coding_harnesses_fingerprint, users_coding_agents_on
from atlas.harness import (
    background_prompts,
    chat_instructions,
    chat_prompt,
    code_prompt,
    compose_instructions,
    coordinator_prompt,
    session_context,
    slim_chat_prompt,
    subagent_prompt,
)
from atlas.harness import (
    background_run_text as runs,
)
from atlas.harness.chat_sections import (
    OPEN_THEIR_PAGE,
    WHAT_A_PAGE_HOLDS,
    WHO_YOU_ARE,
    memory_context,
    shell_starts,
    what_you_keep,
    your_cloud_computer,
)
from atlas.harness.delegating_prompt import delegating
from atlas.harness.prompt_fingerprint import fingerprint
from atlas.harness.prompt_text import (
    A_ROUTINE_KEEPS_ITS_OWN_RUNS,
    ACTING_BEFORE_YOURE_ASKED,
    ASKING,
    BIGGER_JOBS_HEADING,
    CHAT_FILE_CARDS,
    CHAT_SURFACE,
    CHAT_WORK,
    CHECK_TIMES,
    CONNECTED_APPS_NAMESPACE,
    CORRECTIONS_WIN,
    DOING_THE_WORK,
    DRIVE_FILES,
    FINDING_TOOLS,
    FOLLOW_THE_ROUTES,
    HEARD_HERE,
    HOW_YOU_WRITE,
    KEPT_ONLY_WHEN_SAVED,
    LASTING_WAYS_OF_WORKING,
    LATER_CHECKS,
    LEFT_OUT,
    LOOK_UP_WHEN_NEEDED,
    MANDATORY_POLICY,
    MEDIA_LINES,
    MEMORY,
    MEMORY_OR_OPEN_ITEMS,
    NO_TASK_FOLDER_YET,
    NO_USER_TO_ASK,
    ON_YOUR_OWN,
    OPEN_ITEMS,
    PEOPLE_HEADING,
    PEOPLE_IN_THE_ROLODEX,
    QUIET_SCHEDULING,
    RECORD_FIRST,
    ROLODEX_CATCH_UP,
    ROLODEX_CATCH_UP_BY_NOTE,
    ROLODEX_NOTES,
    ROLODEX_PAGES,
    ROLODEX_USERS_WORD,
    ROUTE_FITS_THE_QUESTION,
    ROUTES,
    RULES,
    SOURCES_DISAGREE,
    STAYS_IN_THE_CONVERSATION,
    TASK_FOLDER,
    TASK_NOTE,
    TASK_NOTE_TERMS,
    TO_DO_LISTS,
    TOP_FOLDER,
    WHAT_THE_WORK_IS_WORTH,
    WHERE_HOME,
    WHERE_MADE_FILES,
    WHERE_NOT_FILES,
    WHERE_PUBLISHED,
    WHERE_THINGS_ARE,
    WHERE_THINGS_GO_HEADING,
    WHICH_MEETINGS_GET_A_BRIEF,
    WRITING_AS_THE_USER,
)
from atlas.harness.rep_time import conversation_started, started_line
from atlas.harness.rolodex_index import index_block
from atlas.harness.rolodex_kept import how_it_is_kept, kept_as_it_is
from atlas.harness.run_surface_text import (
    LIVE_CARDS_FIRST,
    ROUTINE_CHAT,
    ROUTINE_DELIVERED,
    ROUTINE_FIRING,
    ROUTINE_SKILL,
    ROUTINE_SURFACE,
    ROUTINE_TOOLS_FRESH,
    WAKE_ASKS,
    WAKE_LEAVES,
    WAKE_SURFACE,
)
from atlas.harness.sending_prompt import (
    SENDING,
    SENDS,
    WHEN_BLOCKED,
)
from atlas.home_paths import TOP, shown
from atlas.memory.store import prompt_blocks
from atlas.model_providers import PromptSize
from atlas.store.code_sessions import CodeSession
from atlas.tools.registry import (
    ASK_USER_QUESTION,
    GET_DYNAMIC_TOOLS,
    RunKind,
    capability_line,
    skill_catalog_prompt,
)

type Trigger = Literal["chat", "compose", "job", "event", "round"]
type Surface = Literal[
    "chat",
    "code",
    "compose",
    "routine",
    "wake",
    "financial",
    "rolodex",
    "coordinator",
    "tidy_up",
    "settle",
    "items_cleanup",
]

SURFACE_OF: dict[Trigger, Surface] = {
    "chat": "chat",
    "compose": "compose",
    "job": "routine",
    "event": "wake",
    "round": "coordinator",
}


def prompt_version(size: PromptSize = "full") -> str:
    """The main instructions' fingerprint (`prompt_fingerprint`), the token trials switched on
    (`config.token_trials`), the user's own coding agents switched on (`config_coding_agents`) and
    the slim prompt (`size`), as a session stores the version its prompt was built for: a change
    to the instructions or a switch rebuilds it and pins its tools again at its next run."""
    slim = ["slim"] if size == "slim" else []
    harnesses = [fp] if (fp := coding_harnesses_fingerprint()) else []
    return "+".join(
        [fingerprint(), *sorted(token_trials()), *users_coding_agents_on(), *harnesses, *slim]
    )


def size_built(version: str | None) -> PromptSize:
    """The prompt size a session's stored `version` (`prompt_version`) was built with."""
    return "slim" if version is not None and "slim" in version.split("+") else "full"


def build_system_prompt(
    *,
    kind: RunKind,
    trigger: Trigger,
    model: str,
    started_at: datetime,
    zone: ZoneInfo | None,
    tool_names: Collection[str] = (),
    instructions: str | None = None,
    surface: Surface | None = None,
    readonly: bool = False,
    connected: Collection[str] = (),
    cloud_computer: bool = False,
    task_folder: str | None = None,
    chat_facts: chat_instructions.ChatFacts | None = None,
    size: PromptSize = "full",
    code_session: CodeSession | None = None,
    git_status: str | None = None,
    remote_instructions: tuple[tuple[str, str], ...] = (),
    remote_skill_index: str = "",
    delegating_teammate: str = "",
) -> str:
    """The system prompt frozen for a session, built again when its version or model changes.
    Sections are joined by blank lines, most stable first, so prompts share the longest possible
    prefix: the stable tier, then the run's context, then what is particular to this session."""
    shown: Surface = (
        "code" if surface == "code" or kind.name == "code" else (surface or SURFACE_OF[trigger])
    )
    request = _Request(
        kind,
        frozenset(tool_names),
        trigger,
        shown,
        model,
        started_at,
        zone,
        instructions,
        readonly,
        connected,
        cloud_computer,
        task_folder,
        chat_facts or chat_instructions.ChatFacts(),
        size,
        code_session,
        git_status,
        remote_instructions,
        remote_skill_index,
        delegating_teammate,
    )
    build = _OWN_PROMPTS.get(shown) or (
        _subagent if kind.subagent or kind.background else _SURFACE_PROMPTS.get(shown, _main)
    )
    return build(request)


@dataclass(frozen=True)
class _Request:
    """What one prompt is built from: `build_system_prompt`'s arguments, the surface resolved."""

    kind: RunKind
    names: frozenset[str]
    trigger: Trigger
    surface: Surface
    model: str
    started_at: datetime
    zone: ZoneInfo | None
    instructions: str | None
    readonly: bool
    connected: Collection[str]
    cloud_computer: bool
    task_folder: str | None
    chat_facts: chat_instructions.ChatFacts
    size: PromptSize
    code_session: CodeSession | None = None
    git_status: str | None = None
    remote_instructions: tuple[tuple[str, str], ...] = ()
    remote_skill_index: str = ""
    delegating_teammate: str = ""

    @property
    def started(self) -> str:
        """The day the conversation started: the last line of a Time section, or the prompt's
        date line where it has none."""
        return started_line(self.started_at, self.zone)


def _tidy_up(request: _Request) -> str:
    return background_prompts.tidy_up(
        task_note=_task_note(),
        zone=request.zone and request.zone.key,
        offset=subagent_prompt.utc_offset(request.started_at, request.zone),
        started=f"{conversation_started(request.started_at, request.zone)}.",
        cloud_computer=request.cloud_computer,
        role={
            "settle": background_prompts.SETTLE,
            "items_cleanup": background_prompts.ITEMS_CLEANUP,
        }.get(request.surface, background_prompts.TIDY_UP),
    )


def _rolodex_reading(request: _Request) -> str:
    if request.kind.name == "rolodex_check":
        return background_prompts.rolodex_check(
            task_note=_task_note(),
            memory=prompt_blocks(),
            zone=request.zone and request.zone.key,
            offset=subagent_prompt.utc_offset(request.started_at, request.zone),
            started=f"{conversation_started(request.started_at, request.zone)}.",
            cloud_computer=request.cloud_computer,
        )
    return background_prompts.rolodex_reading(
        names=request.names,
        task_note=_task_note(),
        memory=prompt_blocks(),
        zone=request.zone and request.zone.key,
        offset=subagent_prompt.utc_offset(request.started_at, request.zone),
        started=f"{conversation_started(request.started_at, request.zone)}.",
        cloud_computer=request.cloud_computer,
    )


def _financial(request: _Request) -> str:
    from atlas.harness import financial_prompt
    from atlas.harness.background_run_text import financial_run

    names = request.names
    return session_context.appended(
        "\n\n".join(
            [
                WHO_YOU_ARE,
                financial_run(names),
                financial_prompt.rules(_rules(can_ask=False)),
                financial_prompt.ROLE,
                _finding_tools(names),
                financial_prompt.SOURCES_DISAGREE,
                financial_prompt.TASK_NOTE,
            ]
        ),
        [request.started, *prompt_blocks()],
    )


def _coordinator(request: _Request) -> str:
    names = request.names
    if not request.kind.round:
        return subagent_prompt.build(
            "coordinator",
            tool_names=names,
            assignment="",
            started_at=request.started_at,
            zone=request.zone,
            user_name=request.chat_facts.user_name,
            user_addresses=request.chat_facts.user_addresses,
            cloud_computer=request.cloud_computer,
            task_note=_task_note(),
            context=[memory_context(prompt_blocks()), index_block(names)],
        )
    return subagent_prompt.build(
        "coordinatorRound",
        tool_names=names,
        assignment="",
        started_at=request.started_at,
        zone=request.zone,
        user_name=request.chat_facts.user_name,
        user_addresses=request.chat_facts.user_addresses,
        cloud_computer=request.cloud_computer,
        sections=[
            _finding_tools(names),
            _bigger_jobs(names, delegates="Task" in names),
            delegating(names, request.kind, chat=False) if "Task" in names else "",
            ""
            if request.size == "slim"
            else skill_catalog_prompt(
                names, model=request.model, subagent=True, connected=request.connected
            ),
            your_cloud_computer(None) if "Shell" in names else "",
        ],
        task_note=_task_note(),
        context=[
            memory_context(prompt_blocks()),
            index_block(names),
            shell_starts(request.task_folder)
            if request.cloud_computer and "Shell" in names
            else "",
        ],
    )


def _subagent(request: _Request) -> str:
    names = request.names
    if request.kind.name in _RUN_SECTIONS:
        return _background_run(request)
    return subagent_prompt.build(
        request.kind.subagent_type or "executor",
        tool_names=names,
        assignment=request.instructions or "",
        started_at=request.started_at,
        zone=request.zone,
        user_name=request.chat_facts.user_name,
        user_addresses=request.chat_facts.user_addresses,
        cloud_computer=request.cloud_computer,
        readonly=request.readonly,
        sections=[
            _finding_tools(names),
            ""
            if request.size == "slim"
            else skill_catalog_prompt(
                names, model=request.model, subagent=True, connected=request.connected
            ),
        ],
        task_note=_task_note(),
    )


def _background_run(request: _Request) -> str:
    return _on_the_chats_prompt(request, _RUN_SECTIONS[request.kind.name](request.names))


def _wake(request: _Request) -> str:
    """A Wake-up reads the chat's prompt (docs/adr/2026-11-04-wake-ups-read-the-chats-prompt.md)."""
    names = request.names
    if request.kind.name == "first_discovery":
        return _main(request)
    from atlas.harness.background_run_text import wake_up

    return _on_the_chats_prompt(
        request,
        [
            wake_up(names),
            WAKE_SURFACE.replace(
                "{blocked}", WAKE_ASKS if ASK_USER_QUESTION in names else WAKE_LEAVES
            ),
            LIVE_CARDS_FIRST if {"UpdateOpenItems", "PublishResultCard"} <= names else "",
            coordinator_prompt.OWN_WORK,
            _bigger_jobs(names, delegates="Task" in names, level="##"),
        ],
    )


def _compose(request: _Request) -> str:
    return compose_instructions.build(
        request.names,
        model=request.model,
        started_at=request.started_at,
        zone=request.zone,
        memory=prompt_blocks(),
        rolodex_index=index_block(request.names),
        connected=request.connected,
        facts=request.chat_facts,
        cloud_computer=request.cloud_computer,
        size=request.size,
    )


def _chat(request: _Request) -> str:
    if request.kind.name == "direct_chat":
        return _on_the_chats_prompt(request)
    if not request.kind.talks_through_send_to_user:
        return _main(request)
    if request.size == "slim" and request.kind.users_chat:
        return slim_chat_prompt.build(
            request.names,
            started_at=request.started_at,
            zone=request.zone,
            memory=prompt_blocks(),
            rolodex_index=index_block(request.names),
            task_folder=request.task_folder,
            cloud_computer=request.cloud_computer,
            facts=request.chat_facts,
            instructions=request.instructions,
        )
    return _on_the_chats_prompt(request)


def _on_the_chats_prompt(request: _Request, run: Sequence[str] = ()) -> str:
    names = request.names
    if request.size == "slim":
        return slim_chat_prompt.build(
            names,
            started_at=request.started_at,
            zone=request.zone,
            memory=prompt_blocks(),
            rolodex_index=index_block(names),
            task_folder=request.task_folder,
            cloud_computer=request.cloud_computer,
            facts=request.chat_facts,
            instructions=request.instructions,
            run=[section for section in run if section],
            direct=request.kind.name == "direct_chat",
            toolset=request.kind.toolset,
        )
    return chat_instructions.build(
        names,
        kind=request.kind,
        model=request.model,
        started_at=request.started_at,
        zone=request.zone,
        memory=prompt_blocks(),
        rolodex_index=index_block(names),
        task_folder=request.task_folder,
        cloud_computer=request.cloud_computer,
        connected=request.connected,
        facts=request.chat_facts,
        instructions=request.instructions,
        run=[section for section in run if section],
    )


def _main(request: _Request) -> str:
    names = request.names
    chat = request.surface == "chat"
    delegates = "Task" in names
    stable = [
        who_you_are(chat=chat),
        _rules(can_ask=True, chat=chat),
        _doing_the_work(names, chat=chat),
        delegating(names, request.kind, chat=chat) if delegates else "",
        WHAT_THE_WORK_IS_WORTH,
        _chat_initiative(names) if chat else _acting(names),
        _routes(names),
        _where_things_are(names, cloud_computer=request.cloud_computer),
        _finding_tools(names, routes=True),
        _people(names),
        _where_things_go(names, chat=chat),
        ON_YOUR_OWN,
        SENDING if names & SENDS else "",
        WHEN_BLOCKED if names else "",
        _bigger_jobs(names, chat=chat, delegates=delegates),
        _task_note(),
        _surface(request),
    ]
    skills = (
        ""
        if request.size == "slim"
        else skill_catalog_prompt(names, model=request.model, connected=request.connected)
    )
    context = [
        request.started,
        *prompt_blocks(),
        index_block(names),
        _task_folder(request.task_folder) if request.cloud_computer else "",
        request.instructions or "",
    ]
    return session_context.appended(
        "\n\n".join(layer for layer in [*stable, skills] if layer), context
    )


def _code(request: _Request) -> str:
    return code_prompt.build_code_prompt(
        code_prompt.CodePromptInput(
            started_at=request.started_at,
            zone=request.zone,
            tool_names=request.names,
            code_session=request.code_session,
            git_status=request.git_status,
            instructions=request.instructions,
            readonly=request.readonly,
            remote_instructions=request.remote_instructions,
            remote_skill_index=request.remote_skill_index,
            delegating_teammate=request.delegating_teammate,
        )
    )


_OWN_PROMPTS: dict[Surface, Callable[[_Request], str]] = {
    "code": _code,
    "rolodex": _rolodex_reading,
    "tidy_up": _tidy_up,
    "settle": _tidy_up,
    "items_cleanup": _tidy_up,
    "financial": _financial,
    "coordinator": _coordinator,
}
_SURFACE_PROMPTS: dict[Surface, Callable[[_Request], str]] = {
    "compose": _compose,
    "chat": _chat,
    "wake": _wake,
}


def who_you_are(*, chat: bool = False) -> str:
    """Who Atlas is, in the chat's words as every run says it, then how the main instructions'
    runs write: a chat's with no one-line next-step offer, as the chat's own prompt has none."""
    writing = (
        HOW_YOU_WRITE.partition(" A specific next step is different:")[0] if chat else HOW_YOU_WRITE
    )
    return f"{WHO_YOU_ARE}\n\n{writing}"


def _rules(*, can_ask: bool, chat: bool = False) -> str:
    asking = chat_prompt.ASKING if chat else ASKING if can_ask else NO_USER_TO_ASK
    return f"{RULES.format(asking=asking)}\n{MANDATORY_POLICY}"


def _acting(names: frozenset[str]) -> str:
    tracking, memory = "UpdateOpenItems" in names, "UpdateMemory" in names
    kept = [*(["Open items"] if tracking else []), *(["memory"] if memory else [])]
    return ACTING_BEFORE_YOURE_ASKED.format(
        own_records=f", {' and '.join(kept)}" if kept else "",
        the_rest="The rest waits in Open items" if tracking else "The rest can wait",
        shape="shorten the parts they skip, expand what they ask about, and save what you learn "
        "to memory"
        if memory
        else "shorten the parts they skip and expand what they ask about",
    )


def _chat_initiative(names: frozenset[str]) -> str:
    kept = [
        *(["Open items"] if "UpdateOpenItems" in names else []),
        *(["memory"] if "UpdateMemory" in names else []),
    ]
    return chat_prompt.INITIATIVE.format(own_records=f", {' and '.join(kept)}" if kept else "")


def _doing_the_work(names: frozenset[str], *, chat: bool = False) -> str:
    work = CHAT_WORK if chat else DOING_THE_WORK
    return "\n".join([work, *([WRITING_AS_THE_USER] if "GetUserVoice" in names else [])])


def _routes(names: frozenset[str]) -> str:
    routes = ROUTES.format(
        session_search=" (SearchPastChats)" if "SearchPastChats" in names else ""
    )
    return "\n".join([routes, ROUTE_FITS_THE_QUESTION])


def _where_things_are(names: frozenset[str], *, cloud_computer: bool) -> str:
    made_files = WHERE_MADE_FILES if "SearchPublishedFiles" in names else ""
    published = WHERE_PUBLISHED.format(made_files=made_files) if "PublishFile" in names else ""
    return WHERE_THINGS_ARE.format(
        not_files=WHERE_NOT_FILES if cloud_computer else "",
        home=WHERE_HOME if cloud_computer else "",
        published=published,
    )


def _task_folder(folder: str | None) -> str:
    if folder is None:
        return NO_TASK_FOLDER_YET
    return TOP_FOLDER if folder == TOP else TASK_FOLDER.format(folder=shown(folder))


def _finding_tools(names: frozenset[str], *, routes: bool = False) -> str:
    if GET_DYNAMIC_TOOLS not in names:
        return ""
    line = capability_line(names)
    finding = f"{FINDING_TOOLS}{FOLLOW_THE_ROUTES if routes else '.'}"
    apps_hint = CONNECTED_APPS_NAMESPACE if {"SearchAppActions", "RunAppAction"} <= names else ""
    return "\n".join(part for part in (finding, apps_hint, line) if part)


def _task_note() -> str:
    if "task_note_definitions_in_prompt" in token_trials():
        return f"{TASK_NOTE}\n{TASK_NOTE_TERMS}"
    return TASK_NOTE


_RECORD = "People and Open items"


def _people(names: frozenset[str]) -> str:
    if "SearchRolodex" not in names:
        return ""
    catch_up = {"UpdateRolodex": ROLODEX_CATCH_UP, "LeaveRolodexNote": ROLODEX_CATCH_UP_BY_NOTE}
    sentences = [
        ROLODEX_PAGES,
        OPEN_THEIR_PAGE,
        WHAT_A_PAGE_HOLDS,
        how_it_is_kept(),
        *[sentence for tool, sentence in catch_up.items() if tool in names][:1],
        LEFT_OUT,
        LOOK_UP_WHEN_NEEDED,
        *(
            [RECORD_FIRST.format(record="People and Open items")]
            if "UpdateOpenItems" in names
            else []
        ),
        SOURCES_DISAGREE,
        CORRECTIONS_WIN,
    ]
    return f"{PEOPLE_HEADING}\n" + " ".join(sentences)


def _where_things_go(names: frozenset[str], *, chat: bool = False) -> str:
    memory = "UpdateMemory" in names
    tracking = "UpdateOpenItems" in names
    if not memory and not tracking:
        return ""
    sentences = [
        *([MEMORY] if memory else []),
        *([HEARD_HERE] if memory and not chat else []),
        *([PEOPLE_IN_THE_ROLODEX] if "SearchRolodex" in names else []),
        *([kept_as_it_is(ROLODEX_USERS_WORD)] if "UpdateRolodex" in names else []),
        *([ROLODEX_NOTES] if "LeaveRolodexNote" in names and "UpdateRolodex" not in names else []),
        *([chat_prompt.OPEN_ITEMS if chat else OPEN_ITEMS] if tracking else []),
        *([MEMORY_OR_OPEN_ITEMS] if memory and tracking and not chat else []),
        STAYS_IN_THE_CONVERSATION,
        *([LASTING_WAYS_OF_WORKING] if "UpdateSkill" in names else []),
        *([WHICH_MEETINGS_GET_A_BRIEF] if "UpdateBriefNotes" in names else []),
        KEPT_ONLY_WHEN_SAVED,
    ]
    return (
        f"{WHERE_THINGS_GO_HEADING}\n"
        + " ".join(sentences)
        + f"\n{what_you_keep(names, memory=memory)}"
    )


def _bigger_jobs(
    names: frozenset[str],
    *,
    chat: bool = False,
    delegates: bool = False,
    level: str = "#",
) -> str:
    schedules = "UpdateRoutine" in names
    sentences = [
        text
        for offered, text in (
            (
                "TodoWrite" in names and not delegates,
                chat_prompt.TO_DO_LISTS if chat else TO_DO_LISTS,
            ),
            (schedules, chat_prompt.LATER_CHECKS if chat else LATER_CHECKS),
            (schedules and "UpdateOpenItems" in names, CHECK_TIMES),
            (schedules, QUIET_SCHEDULING),
        )
        if offered
    ]
    heading = BIGGER_JOBS_HEADING.replace("# ", f"{level} ", 1)
    return f"{heading}\n" + " ".join(sentences) if sentences else ""


def _routine_firing(names: frozenset[str]) -> str:
    each: tuple[tuple[frozenset[str], str], ...] = (
        (frozenset(), ROUTINE_FIRING),
        (frozenset({"Skill"}), ROUTINE_SKILL),
        (frozenset({GET_DYNAMIC_TOOLS}), ROUTINE_TOOLS_FRESH),
        (frozenset({"ReadTranscript"}), ROUTINE_CHAT),
        (frozenset({"UpdateRoutineProgress"}), ROUTINE_DELIVERED),
    )
    return " ".join(text for tools, text in each if tools <= names)


def _routine_run(names: frozenset[str]) -> list[str]:
    return [
        runs.routine_run(names),
        _routine_firing(names),
        A_ROUTINE_KEEPS_ITS_OWN_RUNS if "UpdateRoutine" in names else "",
    ]


def _brief_run(names: frozenset[str]) -> list[str]:
    return [runs.brief_run(names)]


def _open_item_check(names: frozenset[str]) -> list[str]:
    return [
        runs.open_item_check(names),
        ROUTINE_SURFACE,
        LIVE_CARDS_FIRST if {"UpdateOpenItems", "PublishResultCard"} <= names else "",
        coordinator_prompt.OWN_WORK,
        _bigger_jobs(names, delegates="Task" in names, level="##"),
    ]


_RUN_SECTIONS: dict[str, Callable[[frozenset[str]], list[str]]] = {
    "routine_run": _routine_run,
    "open_item_check": _open_item_check,
    "brief": _brief_run,
}


def _surface(request: _Request) -> str:
    names = request.names
    if request.kind.name == "first_discovery":
        from atlas.harness.discovery_prompt import ROLE

        return ROLE
    if request.surface != "chat":
        return ""
    drive = [DRIVE_FILES] if names & {"WriteDocument", "PublishFile"} else []
    files = [CHAT_FILE_CARDS] if "PublishFile" in names else []
    return " ".join([CHAT_SURFACE, *files, *([MEDIA_LINES] if files else []), *drive])
