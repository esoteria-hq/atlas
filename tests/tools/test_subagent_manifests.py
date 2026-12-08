"""Every Subagent type's manifest covers every registered tool once: given, or withheld with a
written reason (docs/specs/2026-11-01-subagents.md)."""

import pytest

from atlas.tools.registry import (
    BACKGROUND_TYPES,
    SUBAGENT_TYPES,
    register,
    registered_names,
    subagent_manifest,
    unregister,
)
from atlas.tools.subagent_types import unplaced
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER, tools_in


@pytest.mark.parametrize("subagent_type", [*SUBAGENT_TYPES, *BACKGROUND_TYPES])
def test_every_registered_tool_is_given_or_withheld_with_a_reason(subagent_type: str) -> None:
    manifest = subagent_manifest(subagent_type)  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
    groups = [manifest.gives, *(each.tools for each in manifest.withheld)]
    placed = [tool for group in groups for tool in group]

    assert not (nobodys := unplaced(registered_names())), (
        f"{sorted(nobodys)} placed in no group of atlas/tools/subagent_types.py: add each to"
        " _WORK if executor and knowledgeWork may use it, else to the group that withholds it"
    )
    assert sorted(placed) == sorted(registered_names())
    assert all(each.reason.strip() and each.tools for each in manifest.withheld)


def test_a_tool_placed_in_no_group_reaches_no_subagent() -> None:
    register(
        "ReadUnplacedProbe",
        {"description": "", "parameters": {"type": "object"}},
        lambda _args, _context: "{}",
        namespace="atlas",
        step=("read", "a probe"),
    )
    try:
        given = {each: subagent_manifest(each).gives for each in SUBAGENT_TYPES}
    finally:
        unregister("ReadUnplacedProbe")

    assert [each for each, tools in given.items() if "ReadUnplacedProbe" in tools] == []


def test_an_executor_works_but_never_talks_sends_browses_or_keeps_atlas() -> None:
    executor = subagent_manifest("executor")

    assert {"WebSearch", "Shell", "EditCrmRecord", "SearchEmailThreads"} <= executor.gives
    assert "SaveEmailDraft" not in executor.gives
    assert "talks to the user" in (executor.reason("AskUserQuestion") or "")
    assert "under the user's name" in (executor.reason("DraftExternalMessage") or "")
    assert "computerUse" in (executor.reason("ClickElement") or "")
    assert "main agent" in (executor.reason("UpdateRoutine") or "")
    assert "don't start Subagents" in (executor.reason("Task") or "")
    assert "knowledgeWork" in (executor.reason("RunSkillHelper") or "")


def test_only_knowledgework_loads_skills_and_only_computeruse_drives_the_browser() -> None:
    by_type = {each: subagent_manifest(each) for each in SUBAGENT_TYPES}

    assert [each for each, m in by_type.items() if "RunSkillHelper" in m.gives] == ["knowledgeWork"]
    assert [each for each, m in by_type.items() if "ClickElement" in m.gives] == ["computerUse"]
    assert "WebSearch" not in by_type["computerUse"].gives
    assert not by_type["watchVideo"].gives and not by_type["videoReview"].gives


def test_no_subagent_hands_the_user_the_screen() -> None:
    """A computerUse Subagent can't hand the user the screen
    (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md)."""
    by_type = {each: subagent_manifest(each) for each in SUBAGENT_TYPES}

    assert [each for each, m in by_type.items() if "RequestTakeOver" in m.gives] == []
    assert "talks to the user" in (by_type["computerUse"].reason("RequestTakeOver") or "")
    assert "RequestTakeOver" in tools_in("chat")


def test_only_the_users_own_conversation_hands_the_user_the_screen() -> None:
    """Compose and unwatched work never hand over the screen
    (docs/adr/2026-11-04-compose-works-without-the-cloud-computer.md,
    docs/adr/2026-10-29-a-run-nobody-watches-leaves-a-login-card.md)."""
    holds = {"chat", "discussion", "brief_discussion", "sign_in"}
    lacks = {"compose", "wake_up", "proactive", "round", "routine", "brief", "first_discovery"}

    assert {each for each in holds | lacks if "RequestTakeOver" in tools_in(each)} == holds


def test_only_computeruse_gets_the_element_tools_and_computer() -> None:
    by_type = {each: subagent_manifest(each) for each in SUBAGENT_TYPES}
    drives = {"Computer", "ClickElement", "TypeIntoElement", "OpenUrl", "ClickPoint", "PressKey"}

    assert drives | {"Screenshot", "ReadPageElements"} <= by_type["computerUse"].gives
    assert [each for each, m in by_type.items() if drives & m.gives] == ["computerUse"]


def test_the_main_agent_may_take_a_screenshot_but_never_drives_the_screen() -> None:
    chat = tools_in("chat")

    assert {"Screenshot", "ReadPageElements", "RecordScreen"} <= set(chat)
    assert not {"Computer", "ClickElement", "TypeIntoElement", "OpenUrl", "ClickPoint"} & set(chat)


def test_a_readonly_executor_has_no_tool_that_changes_anything() -> None:
    readonly = subagent_manifest("executor", readonly=True)

    assert {"WebSearch", "SearchEmailThreads", "Read", "Shell", "AwaitShell"} <= readonly.gives
    assert not {"EditCrmRecord", "EditCalendarEvent", "SaveEmailDraft"} & readonly.gives
    assert (
        not {"WriteFile", "EditFile", "DeleteFile", "CopyToCloudComputer", "DownloadFigmaNode"}
        & readonly.gives
    )
    assert "changes nothing" in (readonly.reason("EditCrmRecord") or "")
    placed = [
        tool for group in (readonly.gives, *(w.tools for w in readonly.withheld)) for tool in group
    ]
    assert sorted(placed) == sorted(registered_names())


def test_only_usercomputeruse_drives_the_users_own_apps_and_nothing_else() -> None:
    by_type = {each: subagent_manifest(each) for each in SUBAGENT_TYPES}
    driving = by_type["userComputerUse"]

    assert [each for each, m in by_type.items() if "ClickInComputerApp" in m.gives] == [
        "userComputerUse"
    ]
    assert {
        "ListComputerApps",
        "ReadComputerAppState",
        "LookAtComputerApp",
        "TypeInComputerApp",
    } <= driving.gives
    assert driving.gives <= DRIVES_THE_USERS_COMPUTER
    assert "userComputerUse Subagent" in (by_type["executor"].reason("ClickInComputerApp") or "")
    assert "computerUse drives the cloud computer" in (driving.reason("ClickElement") or "")


def test_the_coordinator_only_decides_on_reports_and_changes_nothing_else() -> None:
    decisions = {
        "ShowReport",
        "MarkReportStuck",
        "RewriteReportRoutine",
        "DropReport",
    }
    assert set(tools_in("coordinator")) == decisions | {
        "SearchRolodex",
        "ReadRolodexFile",
        "CodingAgent",
    }
    for each in SUBAGENT_TYPES:
        assert not decisions & subagent_manifest(each).gives
    for each in BACKGROUND_TYPES:
        assert not decisions & subagent_manifest(each).gives


def test_a_routines_run_has_chats_tools_less_what_needs_the_user_there() -> None:
    run = subagent_manifest("routineRun")

    assert run.gives == set(tools_in("routine"))
    assert {"UpdateRoutine", "UpdateRoutineProgress", "PublishResultCard", "Task"} <= run.gives
    assert "nobody there" in (run.reason("AskUserQuestion") or "")
    assert run.reason("ShowReport")


def test_the_financial_subagent_has_only_its_research_reads_and_its_assessment() -> None:
    financial = subagent_manifest("financial")

    assert financial.gives == set(tools_in("financial"))
    assert (
        "SubmitFinancialFindings" in financial.gives
        and "DraftExternalMessage" not in financial.gives
    )
    assert "changes nothing" in (financial.reason("SendEmail") or "")


def test_an_open_item_check_has_atlas_own_work_tools_and_may_ask_through_atlas() -> None:
    check = subagent_manifest("openItemCheck")

    assert check.gives == set(tools_in("proactive"))
    assert {"UpdateOpenItems", "PublishResultCard", "AskUserQuestion"} <= check.gives
    assert check.reason("ReadRoutineSource")


def test_a_brief_subagent_has_the_briefs_tools_and_nothing_else() -> None:
    brief = subagent_manifest("brief")

    assert brief.gives == set(tools_in("brief"))
    assert "SetBriefCategory" in brief.gives
    assert brief.reason("ReadRoutineSource")


def test_saved_secret_sign_in_tools_stay_in_the_users_own_chat() -> None:
    private_sign_in = {"FillVaultLogin", "EnterSignInCode", "UsePasswordManager", "RequestUserForm"}
    assert private_sign_in <= set(tools_in("chat"))
    for kind in SUBAGENT_TYPES:
        manifest = subagent_manifest(kind)
        assert not private_sign_in & manifest.gives
        assert all(manifest.reason(name) for name in private_sign_in)


def test_executor_and_knowledge_work_read_memory_and_no_subagent_keeps_a_to_do_list() -> None:
    for reads in ("executor", "knowledgeWork"):
        assert "RecallMemory" in subagent_manifest(reads).gives, reads
        assert "UpdateMemory" not in subagent_manifest(reads).gives, reads
    for on_a_screen in ("computerUse", "userComputerUse"):
        manifest = subagent_manifest(on_a_screen)
        assert "RecallMemory" not in manifest.gives, on_a_screen
        assert "passes any facts it needs" in (manifest.reason("RecallMemory") or ""), on_a_screen
    for started in ("executor", "knowledgeWork", "computerUse", "userComputerUse"):
        manifest = subagent_manifest(started)
        assert "TodoWrite" not in manifest.gives, started
        assert "fans work out" in (manifest.reason("TodoWrite") or ""), started


def test_no_helper_and_no_routine_run_reads_the_vault() -> None:
    assert "ListVaultEntries" in set(tools_in("chat"))
    for kind in (*SUBAGENT_TYPES, "routineRun"):
        manifest = subagent_manifest(kind)
        assert "ListVaultEntries" not in manifest.gives
        assert manifest.reason("ListVaultEntries")
    assert "ListVaultEntries" not in subagent_manifest("executor", readonly=True).gives


def test_only_foreground_conversations_offer_save_email_draft() -> None:
    for foreground in ("chat", "discussion", "brief_discussion"):
        assert "SaveEmailDraft" in set(tools_in(foreground)), foreground
    for disallowed in (
        "routine",
        "brief",
        "proactive",
        "wake_up",
        "round",
        "connection_assessment",
        "first_discovery",
        "child",
        "compose",
    ):
        assert "SaveEmailDraft" not in set(tools_in(disallowed)), disallowed
    for kind in (*SUBAGENT_TYPES, *BACKGROUND_TYPES):
        manifest = subagent_manifest(kind)
        assert "SaveEmailDraft" not in manifest.gives, kind
        assert manifest.reason("SaveEmailDraft"), kind
