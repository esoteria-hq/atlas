"""A refused next-run update leaves the routine exactly as the user saved it."""

from datetime import timedelta

import pytest

from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.api.test_routine_tool import results, saved_in_chat
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.mark.parametrize("minutes", [2, 60 * 24 * 8])
def test_refused_next_run_keeps_the_definition_and_its_revision(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, minutes: int
) -> None:
    session, routine_id = saved_in_chat(fake_openai, rpc)
    [before] = rpc.call("routine.list")["routines"]
    local = (
        (clock() + timedelta(minutes=minutes)).replace(tzinfo=None).isoformat(timespec="minutes")
    )
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "update",
                "id": routine_id,
                "instruction": "Review every deal. Tell me here; stay quiet when nothing changed.",
                "next_run": local,
            },
        )
    )
    fake_openai.reply("That next run could not be saved.")

    rpc.submit(session, "Include every deal and bring the next run forward")

    refused = results(fake_openai, "UpdateRoutine")[-1]
    assert "error" in refused, refused
    [after] = rpc.call("routine.list")["routines"]
    assert after == before


def test_next_run_cannot_postpone_an_existing_earlier_run(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session, routine_id = saved_in_chat(fake_openai, rpc)

    def bring_forward(minutes: int) -> None:
        local = (clock() + timedelta(minutes=minutes)).isoformat(timespec="minutes")
        fake_openai.reply(READ_THE_SKILL)
        fake_openai.reply(
            ToolCall("UpdateRoutine", {"action": "update", "id": routine_id, "next_run": local})
        )
        fake_openai.reply("I checked when it runs next.")
        rpc.submit(session, "Bring the next run forward")

    bring_forward(30)
    [before] = rpc.call("routine.list")["routines"]
    bring_forward(60)

    assert "error" in results(fake_openai, "UpdateRoutine")[-1]
    [after] = rpc.call("routine.list")["routines"]
    assert after == before
