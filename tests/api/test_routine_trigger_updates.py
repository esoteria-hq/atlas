"""Routine edits preserve trigger fields the user did not change."""

from datetime import timedelta
from typing import Any

import pytest

from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.api.test_routine_tool import chat, results
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import KEY


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"schedule": "0 10 * * *"}, {"cron": "0 10 * * *"}),
        (
            {"trigger": {"type": "page", "url": "https://example.com/plans"}},
            {"watches": [{"kind": "page", "url": "https://example.com/plans"}]},
        ),
        ({"research_poll_seconds": 3600}, {"research_poll_seconds": 3600}),
    ],
)
def test_partial_schedule_edit_changes_only_named_trigger_fields(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, Any],
    expected: dict[str, Any],
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)
    trigger = {
        "kind": "schedule",
        "cron": "0 9 * * *",
        "timezone": "UTC",
        "watches": [{"kind": "page", "url": "https://example.com/pricing"}],
        "research_poll_seconds": 1800,
    }
    saved = rpc.call(
        "routine.save",
        {"name": "Prices", "instruction": "Tell me about price changes.", "trigger": trigger},
    )["routine"]
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "update", "id": saved["id"], **changes}))
    fake_openai.reply("Changed the routine.")
    chat(rpc, "Change only the specified routine setting.")

    assert "error" not in results(fake_openai, "UpdateRoutine")[-1]
    [routine] = rpc.call("routine.list")["routines"]
    assert routine["trigger"] == {**trigger, **expected}


def test_switching_to_one_off_discards_schedule_only_fields(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    saved = rpc.call(
        "routine.save",
        {
            "name": "Pipeline",
            "instruction": "Tell me what changed in the pipeline.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "research_poll_seconds": 1800},
        },
    )["routine"]
    at = (clock() + timedelta(days=1)).timestamp()
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "update", "id": saved["id"], "at": at}))
    fake_openai.reply("It will run once tomorrow.")
    chat(rpc, "Make this a one-off tomorrow instead.")

    assert "error" not in results(fake_openai, "UpdateRoutine")[-1]
    [routine] = rpc.call("routine.list")["routines"]
    assert routine["trigger"] == {"kind": "once", "at": at, "timezone": None}
