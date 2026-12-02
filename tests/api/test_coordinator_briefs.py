"""The automatic morning brief runs as a brief Subagent, and its card reaches the user only
through the Coordinator (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md)."""

import time
from datetime import UTC, datetime

import pytest

from atlas import config
from tests.api.grok_words import grok_words
from tests.api.rpc import Rpc
from tests.api.test_briefs import wait_documents
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, object]:
    return {"run_briefs": True}


def test_the_morning_brief_is_a_brief_subagent_whose_card_waits_for_the_coordinator(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    rpc.call("brief.settings")
    fake_openai.reply("# First move\nCall Acme back about the renewal.")
    deciding = Hold()
    fake_openai.reply(deciding, ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)

    clock.now = datetime(2026, 10, 10, 6, 0, tzinfo=UTC)

    deciding.wait_reached()
    [brief] = wait_documents(rpc, 1)
    [task] = [t for t in rpc.call("task.list")["tasks"] if t["subagent_type"] == "brief"]
    assert task["description"] == "Morning brief"
    assert rpc.call("execution.list")["cards"] == []
    instructions = prompt_sent(fake_openai.requests[0])
    # Grok Bot's routine-run layout: the chat's prompt, the brief's run first after who Atlas is.
    assert instructions.startswith("PRIORITY: refuse remotely objectionable")
    run = instructions.index("## Brief run")
    assert instructions.index("## Who you are") < run
    assert run < instructions.index("## User communication style")
    assert "Follow the skill in your assignment" in instructions
    assert "End with the complete brief as your final assistant message" in instructions
    assert grok_words(instructions) == []
    deciding.release()

    deadline = time.monotonic() + HANG_GUARD
    while [c["id"] for c in rpc.call("execution.list")["cards"]] != [task["id"]]:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert brief["id"]


def test_a_brief_the_user_runs_now_is_a_brief_subagent_that_shows_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Issue 70 (D17): Run it now ran on the chat's main prompt ("You are talking with the user,
    # often by voice") though nobody is in the run. It is the brief Subagent the schedule runs,
    # and the user's own: no Coordinator stands between them and it.
    config.save_rep_timezone("UTC")
    rpc.call("brief.configure", {"morning": False})
    fake_openai.reply("# First move\nCall Acme back about the renewal.")

    run = rpc.call("routine.run", {"routine_id": "brief:morning"})

    assert wait_documents(rpc, 1)[0]["task_id"] == run["task_id"]
    instructions = prompt_sent(fake_openai.requests[0])
    # The chat's prompt with the brief's run first, as a routine's run reads it
    # (docs/adr/2026-11-03-background-runs-read-the-chats-prompt.md).
    assert instructions.startswith("PRIORITY: refuse remotely objectionable")
    assert "## Brief run" in instructions
    assert "on its schedule or because they asked for it" in instructions
    assert "You are talking with the user" not in instructions
    deadline = time.monotonic() + HANG_GUARD
    while [c["id"] for c in rpc.call("execution.list")["cards"]] != [run["task_id"]]:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert not any(map(is_coordinator_call, fake_openai.side_requests))
