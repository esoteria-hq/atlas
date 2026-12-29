"""A routine of the user's settles what it needs when it is made, so its runs never ask: a run
goes on with its best guess, or is stuck, and changes its own routine itself when its setup keeps
failing."""

from typing import Any

import pytest

from tests.api.atlas_card_results import settled
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

CAREERS = "Find prospects who hired a sales lead, from their careers pages only"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def offered(request: Json) -> set[str]:
    return {tool.get("name", "") for tool in request.get("tools", [])}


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
    assert (card["stuck"], card["needs_you"]) == (None, False)
    [changed] = rpc.call("routine.list")["routines"]
    assert changed["instruction"] == CAREERS
