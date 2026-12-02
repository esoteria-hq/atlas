"""A routine's run, a brief's and an Open item's check read the chat's prompt, as Grok Bot's routine
run reads its main prompt (`buildSandAutomationSubagentSystemPrompt`): the chat's sections without
those only a live chat needs, their own run section first after who Atlas is, and the chat's blocks
with the user's memory and the Rolodex's index. Task helpers keep their own short prompt, with no
memory, as Grok Bot's do."""

import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import pytest

from atlas.harness import session_context
from atlas.harness.chat_instructions import ChatFacts
from atlas.harness.prompt import build_system_prompt
from atlas.home_paths import TOP
from atlas.tools.registry import capability_names, kind_tools
from tests.harness.memory_files import remember
from tests.harness.run_kinds import built, kind, prompt_of
from tests.harness.test_rolodex_index_prompt import HEADER, company, keep, line, person

STARTED = datetime(2026, 11, 3, 9, 30, tzinfo=UTC)
RUN_HEADINGS = {
    "routineRun": "## Routine run",
    "brief": "## Brief run",
    "openItemCheck": "## Open item check",
}
# The chat's sections a run nobody watches leaves out, as Grok Bot's routine run leaves them out.
LIVE_CHAT_ONLY = ["## How a turn works", "## Files and visuals", "## Asking for decisions"]
# The chat's sections a run reads as the chat does.
SHARED = [
    "## Who you are",
    "## User communication style",
    "## Never fabricate data",
    "## Where you work",
    "## Never send email or messages unasked",
    "## Autonomy",
    "## When your action needs approval",
    "## Security",
    "## Untrusted content",
    "## Internal details",
    "## Time",
    "## Memory",
    "## People and companies",
    "## Where things go",
    "## Proactivity",
    "## Routines and briefs",
    "## Skills",
]


def run_prompt(
    subagent_type: str, assignment: str = "Every Friday, list the deals that slipped."
) -> str:
    """The prompt of a run of `subagent_type`'s kind, started as the API starts it: a background
    run on its toolset and the routine surface, a Subagent on the child toolset."""
    background = subagent_type in RUN_HEADINGS
    run = kind("", subagent_type, subagent=not background)
    prompt, _ = prompt_of(
        None,
        subagent_type,
        trigger="job",
        toolset=run.toolset,
        surface="routine" if background else None,
        subagent_type=subagent_type,
        instructions=assignment,
    )
    return prompt


def _the_rolodex() -> None:
    keep(
        [person("priya-shah", "Priya Shah", None, "companies/acme"), company("acme", "Acme")],
        "# Rolodex\n\n## People\n\n"
        + line("people/priya-shah", "Priya Shah, VP Sales at Acme")
        + "\n\n## Companies\n\n"
        + line("companies/acme", "Acme, a logistics firm in Ohio")
        + "\n\n## Groups\n",
    )


@pytest.mark.parametrize("subagent_type", list(RUN_HEADINGS))
def test_a_background_run_reads_the_chats_sections_with_its_run_section_first(
    subagent_type: str,
) -> None:
    text = run_prompt(subagent_type)
    headings = re.findall(r"^## .+$", text, re.MULTILINE)

    assert text.startswith("PRIORITY: refuse remotely objectionable")
    assert headings[:2] == ["## Who you are", RUN_HEADINGS[subagent_type]]
    for section in SHARED:
        assert section in headings, section
    for section in LIVE_CHAT_ONLY:
        assert section not in headings, section
    assert "Every Friday, list the deals that slipped." in text
    assert "<dynamic_tool_catalog>" in text and "<agent_skills>" in text
    # No SendToUser exists in the run, so the closing lines don't name it.
    assert "SendToUser is the only user-visible output" not in text
    # The instructions end as the chat's do; the run's job closes its session context.
    instructions, context = session_context.split(text)
    assert instructions.endswith("include mcpDetails.description on CallDynamicTool.")
    job = "Every Friday, list the deals that slipped."
    assert context.endswith(f"{job}\n\n{session_context.CLOSE}")


@pytest.mark.parametrize("subagent_type", list(RUN_HEADINGS))
def test_a_background_run_holds_the_users_memory_and_the_rolodexs_index(
    isolated_home: Path, subagent_type: str
) -> None:
    remember(isolated_home, user="- **Name:** Dana", memory="- Never email the board.")
    _the_rolodex()

    text = run_prompt(subagent_type)

    memory = text[text.index("\n<memory_context>\n") : text.index("</memory_context>")]
    assert "Dana" in memory and "Never email the board." in memory
    assert text.index("</memory_context>") < text.index(HEADER)
    assert "Priya Shah, VP Sales at Acme" in text


def test_a_routine_run_keeps_what_only_a_routine_is_told() -> None:
    text = run_prompt("routineRun")

    assert "This run manages its own routine with UpdateRoutine" in text
    # The chat's own Never send and Rolodex sections, said once.
    assert text.count("Never send email or messages unasked") == 1
    assert text.count("The Rolodex is your page on each person") == 1


def test_an_open_item_check_keeps_how_a_check_runs() -> None:
    text = run_prompt("openItemCheck")

    assert "# Running a routine" in text
    assert "An item's live cards come first." in text


@pytest.mark.parametrize("subagent_type", ["executor", "knowledgeWork", "computerUse"])
def test_a_task_helper_keeps_its_short_prompt_with_no_memory(
    isolated_home: Path, subagent_type: str
) -> None:
    remember(isolated_home, memory="- Never email the board.")

    text = run_prompt(subagent_type, "Your assignment: read the renewal terms.")

    assert "<memory_context>" not in text and "Never email the board." not in text
    assert "## Who you are" not in text


def test_the_coordinator_reads_the_rolodexs_index_to_know_who_a_report_is_about() -> None:
    _the_rolodex()
    tools, catalog = kind_tools(kind("coordinator"))

    text = build_system_prompt(
        kind=kind("coordinator"),
        trigger="job",
        surface="coordinator",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/London"),
        tool_names=capability_names(tools, catalog),
    )

    assert "<memory_context>" in text
    assert text.index("</memory_context>") < text.index(HEADER)
    assert "Priya Shah, VP Sales at Acme" in text


def test_no_run_reads_soul_md(isolated_home: Path) -> None:
    (isolated_home / "SOUL.md").write_text("You are Dana's deal desk. Bullet points only.\n")
    tools, catalog = kind_tools(kind("discussion"))

    # A card's discussion still reads the main instructions; they open with who Atlas is, in the
    # chat's words, never a SOUL.md.
    text = build_system_prompt(
        kind=kind("discussion"),
        trigger="chat",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/London"),
        tool_names=capability_names(tools, catalog),
    )

    assert "deal desk" not in text
    assert text.startswith("## Who you are\nYou are Atlas, a warm, concise desktop assistant.")


def _keeps(text: str) -> str:
    """The list of what Atlas keeps, at the head of a prompt's Memory section."""
    start = text.index("What you keep, and where")
    return text[start : text.index("\n\n", start)]


def test_the_chat_names_every_record_atlas_keeps_and_how_each_is_reached() -> None:
    tools, catalog = kind_tools(kind("chat"))
    text = build_system_prompt(
        kind=kind("chat"),
        trigger="chat",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/London"),
        tool_names=capability_names(tools, catalog),
        chat_facts=ChatFacts(),
    )

    memory = text[text.index("\n## Memory\n") :]
    keeps = _keeps(memory)
    assert memory.index("What you keep, and where") < memory.index("USER.md is the user only")
    for named in (
        "USER.md and MEMORY.md",
        "The daily files",
        "Open items (OPEN_ITEMS.md)",
        "day-to-day work",
        "something to check again later",
        "search the closed items",
        "Standing checks (HEARTBEAT.md)",
        "UpdateStandingChecks",
        "its index.md follows <memory_context>",
        "The user's voice (YOUR_VOICE.md)",
        "GetUserVoice",
    ):
        assert named in keeps, named
    assert "never files on your cloud computer" in keeps


def test_a_run_is_told_only_of_the_records_its_tools_reach() -> None:
    # A routine's run has no UpdateStandingChecks: only the user's chat changes them.
    keeps = _keeps(run_prompt("routineRun"))

    assert "Open items (OPEN_ITEMS.md)" in keeps
    assert "HEARTBEAT.md" not in keeps


@pytest.mark.parametrize("trigger,toolset", [("round", "round"), ("job", "coordinator")])
def test_only_the_round_names_the_open_items(trigger: str, toolset: str) -> None:
    tools, catalog = kind_tools(kind(toolset))
    text = build_system_prompt(
        kind=kind(toolset),
        trigger=trigger,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        surface="coordinator",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/London"),
        tool_names=capability_names(tools, catalog),
    )

    keeps = _keeps(text)
    # The Coordinator reads no Open items list: what it decides comes in its reports.
    assert ("Open items (OPEN_ITEMS.md)" in keeps) == (toolset == "round")
    assert "its index.md follows <memory_context>" in keeps
    assert ("Standing checks (HEARTBEAT.md)" in keeps) == (toolset == "round")


def test_the_coordinator_is_sent_its_deciding_tools_and_no_tool_search() -> None:
    tools, _ = kind_tools(kind("coordinator"))

    sent = {tool["name"] for tool in tools}
    assert {"ShowReport", "DropReport", "MarkReportStuck", "RewriteReportRoutine"} <= sent
    # A change in the user's apps never waits for it, so it has no tool for one.
    assert not sent & {"LookIntoNotice", "DismissNotice", "UpdateOpenItems"}
    assert not sent & {"GetDynamicTools", "CallDynamicTool"}


def _coordinator_prompt(trigger: str, toolset: str, **home: Any) -> str:
    tools, catalog = kind_tools(kind(toolset))
    return build_system_prompt(
        kind=kind(toolset),
        trigger=trigger,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        surface="coordinator",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/London"),
        tool_names=capability_names(tools, catalog),
        **home,
    )


def test_the_coordinator_has_no_open_items_tool_and_no_cloud_computer_clock() -> None:
    text = _coordinator_prompt("job", "coordinator")

    assert "Open items (OPEN_ITEMS.md)" not in text
    assert "as soon as such a thing comes up, without asking" not in text
    assert "cloud computer's clock" not in text
    assert "## The task note\n" in text


def test_the_round_is_told_to_start_a_wake_up_and_never_to_set_a_check_to_now() -> None:
    text = _coordinator_prompt("round", "round")

    assert "start a Wake-up for it with StartWakeUp" in text
    assert "brings any card" in text
    said = text.lower()
    for hand_off in ("check as now", "check to now", "check now", "set to now", "check, set"):
        assert hand_off not in said, hand_off
    assert "a next check is a reminder for a later time" in said


def test_the_round_is_told_an_unanswered_card_is_neither_a_yes_nor_a_no() -> None:
    text = _coordinator_prompt("round", "round")

    assert "last card went unanswered" in text and "never the same ask again" in text
    assert "silence is neither a yes nor a no" in text


def test_the_round_is_told_where_its_shell_starts_and_reads_every_section_at_one_level() -> None:
    text = _coordinator_prompt("round", "round", cloud_computer=True, task_folder=TOP)

    assert "## Your cloud computer\n" in text
    assert "Shell starts at the top of the home folder, ~/ in /data/home" in text
    assert "cloud computer's clock is set to that zone" in text
    assert "as soon as such a thing comes up, without asking" in text
    assert not re.findall(r"^# ", text, re.MULTILINE)
    for heading in ("## Finding tools", "## Skills", "## The task note"):
        assert f"\n{heading}\n" in text, heading


ROLODEX_LINES = (
    'however they\'re named (a nickname, "my boss", "her"), read their page before you answer',
    "every deal with its stage and amount, who owes what, every email and meeting with them",
    "no page doesn't mean a stranger",
)


@pytest.mark.parametrize(
    "trigger,toolset", [("chat", "chat"), ("round", "round"), ("event", "wake_up")]
)
def test_every_run_reading_the_rolodex_is_told_when_to_open_a_page_what_it_holds_and_how_it_is_kept(
    trigger: str, toolset: str
) -> None:
    tools, catalog = kind_tools(kind(toolset))
    text = build_system_prompt(
        kind=kind(toolset),
        trigger=trigger,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        surface="coordinator" if toolset == "round" else None,
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/London"),
        tool_names=capability_names(tools, catalog),
        chat_facts=ChatFacts(),
    )

    for said in ROLODEX_LINES:
        assert said in text, said
    assert "from the user's mail, calendar, CRM, Slack and Mac" in text


def test_a_routine_run_is_told_them_too() -> None:
    text = run_prompt("routineRun")

    for said in ROLODEX_LINES:
        assert said in text, said


def wake_prompt(toolset: str = "wake_up") -> str:
    """A Wake-up's prompt, as the engine builds one (trigger event, surface wake, a root run)."""
    prompt, _ = prompt_of(None, "wake", trigger="event", toolset=toolset)
    return prompt


def _v2_section(text: str, heading: str) -> str:
    begin = text.index(heading + "\n")
    ends = [
        found
        for found in (text.find(mark, begin + 1) for mark in ("\n\n## ", "\n\n<", "\n\n# "))
        if found != -1
    ]
    return text[begin : min(ends, default=len(text))]


@pytest.mark.parametrize("toolset", ["wake_up", "connection_assessment"])
def test_a_wake_up_reads_the_chats_prompt_with_its_own_sections_first(toolset: str) -> None:
    # docs/adr/2026-11-04-wake-ups-read-the-chats-prompt.md
    text = wake_prompt(toolset)
    headings = re.findall(r"^## .+$", text, re.MULTILINE)

    assert headings[:5] == [
        "## Who you are",
        "## Wake-up",
        "## Looking into a change",
        "## Work Atlas starts on its own",
        "## Bigger jobs and later checks",
    ]
    for section in SHARED:
        assert section in headings, section
    for section in LIVE_CHAT_ONLY:
        assert section not in headings, section
    assert "<task>" not in text
    assert "SendToUser is the only user-visible output" not in text
    # Its seven steps, word for word, with the bar said where the chat's prompt has no
    # "Acting before you're asked".
    steps = _v2_section(text, "## Looking into a change")
    assert "2. Check what it undoes." in steps and "7. If something broke" in steps
    assert "only if it clears the bar: found money" in steps
    assert "Acting before you're asked" not in text
    assert "When the user decides a card your own work brought" in text


def test_a_wake_up_asks_when_blocked_and_a_connection_assessment_keeps_it_for_later() -> None:
    assert "use AskUserQuestion to explain what is ready" in wake_prompt("wake_up")
    assert "this run can't ask the user" in wake_prompt("connection_assessment")


def test_a_wake_up_is_told_only_of_the_keeping_it_can_do() -> None:
    text = wake_prompt()
    memory = _v2_section(text, "## Memory")
    people = _v2_section(text, "## People and companies")
    where = _v2_section(text, "## Where things go")

    # What it learns of the user waits in Heard, and nobody is there to hear of a save.
    assert "In this run what you learn waits in Heard, not yet kept" in memory
    assert "Mention the save in passing" not in memory
    # It changes no Rolodex page: what it found goes in a note.
    assert "LeaveRolodexNote" in people and "UpdateRolodex" not in people
    assert "Keep what you learn in its place, in this run:" in where
    for absent in ("ProposeRuleChange", "UpdateStandingChecks", "UpdateBriefNotes"):
        assert absent not in where, absent


def test_first_discovery_keeps_the_main_instructions_with_its_own_role() -> None:
    text = wake_prompt("first_discovery")

    assert "## Wake-up" not in text
    assert "PublishFirstDiscovery" in text


def test_an_open_item_check_is_told_what_atlas_own_work_may_do() -> None:
    text = run_prompt("openItemCheck")

    assert "## Work Atlas starts on its own" in text
    assert "keep Open items, routines and follow-ups in step with it" in text
    assert "In this run what you learn waits in Heard, not yet kept" in text


def _job_prompt(surface: str, toolset: str) -> str:
    prompt, _ = prompt_of(
        None, surface, trigger="round", toolset=toolset, surface=cast("Any", surface)
    )
    return prompt


@pytest.mark.parametrize(
    ("surface", "heading"),
    [("settle", "## Settling new cards"), ("items_cleanup", "## Open items cleanup")],
)
def test_the_settle_and_the_one_time_cleanup_read_their_own_prompt(
    surface: str, heading: str
) -> None:
    text = _job_prompt(surface, "tidy_up")

    assert heading in text
    # Not the hourly round's, which tells it to go over every Open item and write a round note.
    for absent in ("## The hourly tidy-up", "WriteRoundNote", "# Doing rounds", "UpdateRoutine"):
        assert absent not in text, absent


# What the user's chat alone is told of coming back to it, which only it is
# (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md).
COMEBACK_WORDS = ("that check brings you back to this chat", "When you come back to a quiet chat")


# What the user's chat alone is told of LESSONS.md, read there only with UpdateLessons
# (.scratch/proactivity-lessons/spec.md, How Atlas reads the lessons).
LESSONS_WORDS = ("read them with UpdateLessons", "remove the lesson with UpdateLessons")


def _without_comebacks(proactivity: str) -> str:
    kept = re.sub(
        r" When you leave a decision with the user.*?back to this chat\.", "", proactivity
    )
    kept = re.sub(r"\nWhen the user asks what you've learned about what to bring[^\n]*", "", kept)
    return re.sub(r"\n- \*\*When you come back to a quiet chat\.\*\*[^\n]*", "", kept)


@pytest.mark.parametrize("run", ["wake", *RUN_HEADINGS])
def test_a_run_nobody_watches_reads_the_chats_proactivity_without_coming_back(run: str) -> None:
    chat = built("chat", trigger="chat")
    text = wake_prompt() if run == "wake" else run_prompt(run)
    proactivity = _v2_section(text, "## Proactivity")

    assert all(said in _v2_section(chat, "## Proactivity") for said in COMEBACK_WORDS)
    assert all(said in _v2_section(chat, "## Proactivity") for said in LESSONS_WORDS)
    assert not any(said in proactivity for said in LESSONS_WORDS)
    assert proactivity == _without_comebacks(_v2_section(chat, "## Proactivity"))


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(lambda: _coordinator_prompt("round", "round"), id="round"),
        pytest.param(lambda: built("compose", trigger="compose"), id="compose"),
        *(
            pytest.param(
                lambda helper=helper: built(
                    "child", helper, trigger="chat", subagent=True, instructions="Read the thread."
                ),
                id=helper,
            )
            for helper in ("executor", "knowledgeWork", "computerUse")
        ),
    ],
)
def test_no_other_run_is_told_of_coming_back_to_a_chat(text: Callable[[], str]) -> None:
    prompt = text()

    for said in COMEBACK_WORDS:
        assert said not in prompt, said


def test_a_money_check_is_told_its_findings_take_the_place_of_the_user() -> None:
    text, _ = prompt_of(
        None,
        "money",
        trigger="job",
        toolset="financial",
        surface="financial",
        subagent_type="financial",
    )

    for absent in (
        "tell the user in one line",
        "Hand sign-ins to the user",
        "ask the user when their knowledge or decision is needed",
        "since the chat began",
        "Cards decided since the user's last message",
    ):
        assert absent not in text, absent
    assert "ignore it and say so in your findings" in text
    assert "what the user would need to settle it" in text
