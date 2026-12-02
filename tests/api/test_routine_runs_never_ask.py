"""A routine of the user's settles what it needs when it is made, so its runs never ask: a run
goes on with its best guess, or is stuck, and changes its own routine itself when its setup keeps
failing. A Connection assessment of a newly connected app never asks either; Atlas's other event
and check work may (`test_atlas_card_contract.py`)."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.atlas_card_results import settled
from tests.api.google_accounts import connect_google
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import refusals, routine_run
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

CAREERS = "Find prospects who hired a sales lead, from their careers pages only"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def offered(request: Json) -> set[str]:
    return {tool.get("name", "") for tool in request.get("tools", [])}


def test_neither_a_routine_run_nor_a_connection_assessment_asks(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    fake_openai.reply("Nothing new this week.")
    settled(rpc, routine_run(rpc))
    run = offered(fake_openai.requests[0])
    assert "AskUserQuestion" not in run

    fake_openai.reply("Account review finished quietly.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "AskUserQuestion" not in offered(fake_openai.requests[1])


def test_a_run_changes_its_own_routine_itself_with_no_card_waiting_on_the_user(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Weekly prospects",
            "instruction": "Find prospects who hired a sales lead",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": routine["id"], "instruction": CAREERS})
    )
    fake_openai.reply("Company pages never list hires, so I read careers pages from now on.")

    card = settled(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])

    assert refusals(fake_openai) == []
    assert (card["stuck_reason"], card["stuck_fix"], card["needs_you"]) == (None, None, False)
    [changed] = rpc.call("routine.list")["routines"]
    assert changed["instruction"] == CAREERS
