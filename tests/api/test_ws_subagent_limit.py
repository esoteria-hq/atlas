"""A Subagent's own limit (Hermes's `delegation.max_iterations`, commit 517b5e1): it never checks in
with the rep; at the end of the execution quantum in which it passes `subagent_calls` main model
calls, its closing call asks it to report what it found and what is left to the agent that assigned
it, and that report is its result
(docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md)."""

from pathlib import Path

import pytest

from atlas.harness.budget import SUBAGENT_LIMIT_REQUEST
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent, task_note

REPORT = "Nothing on Acme's renewal yet. Left: its press page and last year's filings."


@pytest.fixture(autouse=True)
def short(isolated_home: Path) -> None:
    """Quanta of three calls and a Subagent limit of four: the Subagent reaches it in its second
    quantum, while Atlas itself never ends a quantum."""
    (isolated_home / "config.yaml").write_text(
        "execution:\n  iterations: 3\n  subagent_calls: 4\n  check_in_calls: 4\n"
    )


def _child(body: dict[str, object]) -> bool:
    return "Your assignment:" in str(prompt_sent(body))


def test_a_subagent_at_its_limit_reports_back_instead_of_checking_in(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Acme"},
        )
    )
    fake_openai.reply("Researching Acme in the background.")
    for query in ("acme 1", "acme 2", "acme 3"):
        fake_openai.reply(ToolCall("SearchPastChats", {"query": query}), when=_child)
    fake_openai.reply("Checkpoint: three searches on Acme.", when=_child)
    for query in ("acme 4", "acme 5", "acme 6"):
        fake_openai.reply(ToolCall("SearchPastChats", {"query": query}), when=_child)
    answered = Hold()
    fake_openai.reply(answered, REPORT, when=_child)
    fake_openai.reply("The helper ran out of room: nothing on Acme's renewal yet.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")
    answered.release()
    events = rpc.events_until_complete(session_id=session)

    child_requests = [request for request in fake_openai.requests if _child(request)]
    closing = child_requests[-1]
    assert task_note(closing).endswith(SUBAGENT_LIMIT_REQUEST)
    assert closing["tools"] == child_requests[-2]["tools"]
    assert closing["tool_choice"] == "none"
    assert events[-1]["payload"]["text"] == (
        "The helper ran out of room: nothing on Acme's renewal yet."
    )
    told = task_note(fake_openai.requests[-1])
    assert "Stopped at its limit of 4 model calls" in told and REPORT in told
    listed = rpc.call("task.list")["tasks"]
    child = next(task for task in listed if task["parent_id"])
    assert (child["status"], child["wait_reason"]) == ("completed", None)
    notices = rpc.call("notification.claim", {"device_id": "limit"})["notifications"]
    assert not any(notice["kind"] == "question" for notice in notices)
