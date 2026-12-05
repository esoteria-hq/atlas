"""A saved routine's run gets chat's tools, loaded the same way, minus the ones that need the user
there at that moment, proposing a rule, reading a chat's work to repeat it and changing Rolodex
pages, plus its own run controls; no routine is narrowed to the tools or accounts it listed when it
was saved. An Open item's check still asks (docs/adr/2026-10-29-routine-runs-get-chats-tools.md,
docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md)."""

from contextlib import closing
from typing import Any

import pytest

from atlas.connections.reach import NO_EMAIL
from atlas.integrations.blitz import KEY_NAME
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from atlas.tools.toolsets import drives_the_screen
from tests.api.atlas_card_results import settled
from tests.api.atlas_goals import make_atlas_goal, make_open_item_check
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.sales_quotes import price_list
from tests.api.test_atlas_card_contract import refusals
from tests.fakes.fake_blitz import KEY
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

NEEDS_THE_USER = {
    # A chat's one way to speak, and its Status line; a routine's run reports on Approvals
    # instead.
    "SendToUser",
    "ReactToMessage",
    "SetStatus",
    "AskToConnect",
    "RequestUserForm",
    "RequestSecret",
    "RemapSecureFormFields",
    "EnterSignInCode",
    "UsePasswordManager",
    "FillSentValue",
    # Handing the user the Screen: the chat's, the main agent's; a run leaves a login
    # card (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md).
    "RequestTakeOver",
}
# Reading a chat's finished work, proposing a rule and saving a skill from the user's own words.
# A standing check is added at the user's word in their chat, never by a routine's run.
CHATS_OWN = {
    "ReadRoutineSource",
    "ProposeRuleChange",
    "ShowInfoCards",
    "UpdateStandingChecks",
    "UpdateLessons",
    "UpdateSkill",
    # When and how often Atlas writes first is the user's word in their own chat.
    "SetWritingFirst",
    # Reading the user's Claude Code or Codex setup only when they ask in their chat
    # (docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md).
    "FetchConnectedActivity",
}
# Changing Rolodex pages: a routine run leaves a Rolodex note for the reading instead.
ROLODEX_CHANGES = {"UpdateRolodex", "ListRolodexHistory"}
RUN_CONTROLS = {"UpdateRoutineProgress", "PublishResultCard", "LeaveLoginCard"}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def offered(session_id: str) -> set[str]:
    """Every tool the session's runs may use: those defined and those found through discovery."""
    with closing(connect()) as database:
        pinned = frozen_tools(database, session_id) + frozen_tool_catalog(database, session_id)
    return {tool["name"] for tool in pinned}


def chat_offers(rpc: Rpc, fake_openai: FakeOpenAI) -> set[str]:
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    return offered(session_id)


def save_routine(rpc: Rpc) -> str:
    return str(
        rpc.call(
            "routine.save",
            {
                "name": "Fintech prospects",
                "instruction": "Find 10 new fintech prospects and put them in a sheet",
                "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
            },
        )["routine"]["id"]
    )


def run_offers(rpc: Rpc, routine_id: str) -> set[str]:
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    return offered(settled(rpc, task_id)["task"]["session_id"])


def test_a_routine_run_gets_chats_tools_but_those_that_need_the_user_there(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Everything chat may be offered: the cloud computer's tools and Atlas's paid service. The
    # Vault's tools are left out of the comparison: a profile without a Vault key offers none.
    monkeypatch.setenv(KEY_NAME, KEY)
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    price_list()
    name_cloud_computer()
    chat = chat_offers(rpc, fake_openai)
    fake_openai.reply("Nothing new this week.")
    run = run_offers(rpc, save_routine(rpc))

    assert chat - run == NEEDS_THE_USER | CHATS_OWN | ROLODEX_CHANGES
    assert run - chat == RUN_CONTROLS
    assert not (chat | run) & drives_the_screen()
    assert {"ReadPageElements", "Screenshot", "Task"} <= chat & run
    assert {
        "FindApolloProspects",
        "FindApolloEmails",
        "FindProspects",
        "ProposeSalesQuote",
        "RequestCardPurchase",
        "UploadFile",
        "CopyFromCloudComputer",
        "EditCrmRecord",
    } <= run


def test_a_routine_atlas_made_with_a_tool_list_can_call_a_tool_outside_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine_id = save_routine(rpc)
    make_atlas_goal(routine_id, "PublishResultCard")
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "email",
                "toolName": "SearchEmailThreads",
                "arguments": {"words": "fintech"},
            },
        )
    )
    fake_openai.reply("No mailbox to look in.")

    settled(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])

    assert refusals(fake_openai) == [NO_EMAIL]


def test_an_open_item_check_still_asks(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    routine_id = save_routine(rpc)
    make_open_item_check(routine_id)
    fake_openai.reply("Nothing moved.")

    assert "AskUserQuestion" in run_offers(rpc, routine_id)
