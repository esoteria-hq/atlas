"""Hermes's loop guardrails (`agent/tool_guardrails.py`, commit 517b5e1) through the engine socket:
a repeat is noted, refused past its limit without running, and only calling a refused call again
pauses the Task (docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md). The cases
port Hermes's `tests/agent/test_tool_guardrails.py` and `test_tool_call_guardrail_runtime.py`."""

import json
from pathlib import Path

import pytest

from atlas.integrations.tavily import KEY_NAME
from tests.api.cloud_computers import name_cloud_computer
from tests.api.guard_runs import current_task, loop_note, script_calls, tool_result
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import browse
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_tavily import KEY

SEARCH = ("SearchPastChats", {"query": "unfindable-acme"})
MISSING = ("Read", {"path": "notepad/missing.md"})


def test_other_public_pages_do_not_reset_a_repeated_failed_navigation(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    missing = "https://vendor.example/unavailable"
    urls: list[str] = []
    for number in range(3):
        other = f"https://vendor.example/source-{number}"
        fake_cloud_computer.page(other, title="Public source", snapshot="Verified information")
        urls.extend([missing, other])
    calls = [
        ToolCall("OpenUrl", {"url": url}, call_id=f"call-{number}")
        for number, url in enumerate(urls)
    ]

    # The browsing is the computerUse Subagent's, which the chat waits for.
    session_id = browse(
        fake_openai,
        rpc,
        "Read the vendor's public sources; use an alternate if a page fails.",
        *calls,
        report="Status: done. The alternate official sources are available.",
    )

    failed_reads = [
        request
        for request in fake_cloud_computer.requests
        if request.path == "/browser/navigate" and request.body.get("url") == missing
    ]
    assert len(failed_reads) == 2
    assert "Stop retrying it unchanged" in tool_result(fake_openai, 4)
    [subagent] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    assert subagent["status"] == "completed"
    assert current_task(rpc, session_id)["status"] == "completed"


def test_the_same_search_is_noted_from_the_second_refused_after_the_fifth_then_pauses(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    script_calls(fake_openai, *[SEARCH] * 7, then="This must never be dispatched.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Find the old Acme conversation")

    assert loop_note(tool_result(fake_openai, 0)) == ""
    assert loop_note(tool_result(fake_openai, 1)).startswith(
        "SearchPastChats returned the same result 2 times."
    )
    assert "returned the same result 5 times" in loop_note(tool_result(fake_openai, 4))
    refused = tool_result(fake_openai, 5)
    assert refused.startswith('{"error": "Blocked SearchPastChats: this call returned the same')
    assert "unfindable" not in refused
    assert len(fake_openai.requests) == 7
    task = current_task(rpc, session_id)
    assert (task["status"], task["wait_reason"]) == ("waiting", "stalled")
    assert task["result"].startswith("Paused after repeated SearchPastChats operations")
    assert events[-1]["payload"]["text"] == task["result"]
    steps = [(step["name"], step["status"]) for step in task["steps"]]
    assert steps == [("SearchPastChats", "completed")] * 7
    notices = rpc.call("notification.claim", {"device_id": "loops"})["notifications"]
    assert [notice["kind"] for notice in notices] == ["stuck"]


def test_continue_after_the_pause_starts_the_counts_afresh(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    for number in range(7):
        fake_openai.reply(ToolCall(*SEARCH, call_id=f"call-{number}"))
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Find the old Acme conversation")
    fake_openai.reply(ToolCall(*SEARCH, call_id="again"))
    fake_openai.reply("Still nothing; try another name?")

    paused = current_task(rpc, session_id)
    assert paused["wait_reason"] == "stalled"
    accepted = rpc.call("task.continue", {"task_id": paused["id"]})
    events = rpc.events_until_complete(session_id=session_id)

    assert accepted["accepted"]
    again = next(
        str(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "again" and item["type"] == "function_call_output"
    )
    assert "Blocked" not in again and loop_note(again) == ""
    assert events[-1]["payload"]["text"] == "Still nothing; try another name?"


def test_the_counts_carry_across_execution_quanta(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 4\n")
    for number in range(4):
        fake_openai.reply(ToolCall(*SEARCH, call_id=f"call-{number}"))
    fake_openai.reply("Checkpoint: searched Acme four times with nothing found.")
    for number in range(4, 6):
        fake_openai.reply(ToolCall(*SEARCH, call_id=f"call-{number}"))
    fake_openai.reply("Nothing about Acme came up.")
    session_id = rpc.call("session.create")["session_id"]

    first = rpc.submit(session_id, "Find the old Acme conversation")
    second = rpc.events_until_complete(session_id=session_id)

    assert first[-1]["payload"]["status"] == "yielded"
    assert tool_result(fake_openai, 5).startswith('{"error": "Blocked SearchPastChats')
    assert second[-1]["payload"]["text"] == "Nothing about Acme came up."


def test_a_call_failing_the_same_way_is_noted_from_the_second_and_refused_after_the_fifth(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    script_calls(fake_openai, *[MISSING] * 6, then="That page isn't there.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Read my notes on Acme")

    assert loop_note(tool_result(fake_openai, 0)) == ""
    assert "Read has failed 2 times with identical arguments." in loop_note(
        tool_result(fake_openai, 1)
    )
    assert tool_result(fake_openai, 5).startswith(
        '{"error": "Blocked Read: the same tool call failed 5 times with identical arguments.'
    )
    assert events[-1]["payload"]["text"] == "That page isn't there."
    assert current_task(rpc, session_id)["status"] == "completed"


def test_a_change_in_between_makes_the_next_try_a_new_attempt(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write = ("WriteFile", {"path": "notepad/missing.md", "content": "Acme: nothing yet."})
    script_calls(fake_openai, MISSING, MISSING, write, ("Read", {"path": "notepad/other.md"}))
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Read my notes on Acme")

    assert "failed 2 times with identical arguments" in loop_note(tool_result(fake_openai, 1))
    assert loop_note(tool_result(fake_openai, 3)) == ""


def test_rereading_an_unchanged_page_after_working_on_is_never_counted_as_a_loop(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    plan = ("Read", {"path": "notepad/plan.md"})
    calls: list[tuple[str, Json]] = [
        ("WriteFile", {"path": "notepad/plan.md", "content": "Acme, Globex, Initech."})
    ]
    for n in range(7):
        item = {"id": f"account-{n}", "text": f"Account {n}", "status": "completed"}
        calls += [
            plan,
            ("TodoWrite", {"action": "update", "expected_revision": n, "items": [item]}),
        ]
    script_calls(fake_openai, *calls)
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Work through my accounts")

    rereads = [tool_result(fake_openai, n) for n in range(1, 15, 2)]
    assert all(loop_note(told) == "" and "Blocked" not in told for told in rereads)
    assert current_task(rpc, session_id)["status"] == "completed"


def test_one_tool_failing_with_different_arguments_is_noted_then_set_aside_then_pauses(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    misses = [("Read", {"path": f"notepad/missing-{n}.md"}) for n in range(10)]
    script_calls(fake_openai, *misses, then="This must never be dispatched.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Read my notes on Acme")

    assert loop_note(tool_result(fake_openai, 1)) == ""
    assert loop_note(tool_result(fake_openai, 2)).startswith(
        "Read has failed 3 times on this task. This looks like a loop."
    )
    assert loop_note(tool_result(fake_openai, 7)).startswith(
        "Stopped Read: it failed 8 times on this task."
    )
    assert tool_result(fake_openai, 8).startswith('{"error": "Stopped Read: it failed 8 times')
    assert len(fake_openai.requests) == 10
    assert current_task(rpc, session_id)["wait_reason"] == "stalled"


def test_a_repeating_cycle_is_noted_at_its_third_lap_and_refused_after_its_fifth(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    item = {"id": "acme", "text": "Research Acme", "status": "completed"}
    start = ("TodoWrite", {"action": "update", "expected_revision": 0, "items": [item]})
    read = ("TodoWrite", {"action": "read"})
    again = ("TodoWrite", {"action": "update", "expected_revision": 1, "items": [item]})
    script_calls(fake_openai, start, *[read, again] * 5, read)
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Research Acme")

    assert loop_note(tool_result(fake_openai, 4)) == ""
    assert loop_note(tool_result(fake_openai, 6)).startswith(
        "the last 3 rounds repeated the same cycle of 2 tool calls (ending with TodoWrite)"
    )
    assert tool_result(fake_openai, 11).startswith(
        '{"error": "Stopped TodoWrite: the same repeating cycle of tool calls (period 2)'
    )


def test_the_same_change_repeated_is_noted_from_the_third_and_refused_after_the_fifth(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    item = {"id": "acme", "text": "Research Acme", "status": "completed"}
    start = ("TodoWrite", {"action": "update", "expected_revision": 0, "items": [item]})
    again = ("TodoWrite", {"action": "update", "expected_revision": 1, "items": [item]})
    script_calls(fake_openai, start, *[again] * 6)
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Research Acme")

    assert loop_note(tool_result(fake_openai, 2)) == ""
    assert "this is the 3rd consecutive identical call to TodoWrite" in loop_note(
        tool_result(fake_openai, 3)
    )
    assert tool_result(fake_openai, 6).startswith(
        '{"error": "Stopped TodoWrite: the same call with identical arguments returned the same '
        "result 5 times in a row."
    )


def test_checking_on_subagents_is_honest_waiting_never_counted(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    status: tuple[str, Json] = ("CheckSubagent", {})
    script_calls(fake_openai, *[status] * 7)
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "How are the helpers doing?")

    assert all(loop_note(tool_result(fake_openai, n)) == "" for n in range(7))
    assert all("Blocked" not in tool_result(fake_openai, n) for n in range(7))


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch, isolated_home: Path) -> None:
    """A Tavily key on the server, so chat offers WebSearch, and a cap of two searches a run."""
    monkeypatch.setenv(KEY_NAME, KEY)
    (isolated_home / "config.yaml").write_text(
        "execution:\n  web_searches_per_run: 2\n  iterations: 4\n"
    )


def _answered_without_tools(request: Json) -> bool:
    """The call was made with no tool it may call: Atlas's closing answer."""
    return request.get("tool_choice") == "none" or not request.get("tools")


# The user, 2026-11-06: a helper researching bookstores reached the cap and paused as stalled,
# waiting on the user, with most of the answer already found. Hermes stops searching and answers.
@pytest.mark.usefixtures("web")
def test_at_the_search_cap_atlas_stops_searching_and_answers_from_what_it_found(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    for number in range(3):
        query = {"query": f"Acme head of sales {number}"}
        fake_openai.reply(ToolCall("WebSearch", query, call_id=f"call-{number}"))
    fake_openai.reply("From what I found: Acme's head of sales is Dana.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Who runs sales at Acme?")

    assert not tool_result(fake_openai, 1).startswith('{"error"')
    # Its error alone: the result also carries the run's news (a silence reminder).
    assert json.loads(tool_result(fake_openai, 2))["error"] == SEARCHES_SPENT
    assert _answered_without_tools(fake_openai.requests[-1])
    task = current_task(rpc, session_id)
    assert (task["status"], task["wait_reason"]) == ("completed", None)


SEARCHES_SPENT = (
    "Blocked WebSearch: this stretch of work has already made 2 web searches, its limit. This"
    " looks like a runaway search loop. Work with the results you already have and give the user"
    " your answer."
)


# Live 2026-11-06: four searches asked for in one step past the cap paused the task at once, the
# later three counted as "searching again" before the model could see the first refusal.
@pytest.mark.usefixtures("web")
def test_searches_refused_together_in_one_step_never_pause_the_task(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        *(
            ToolCall(
                "WebSearch", {"query": f"Acme head of sales {number}"}, call_id=f"call-{number}"
            )
            for number in range(4)
        )
    )
    fake_openai.reply("From what I found: Acme's head of sales is Dana.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Who runs sales at Acme?")

    assert [json.loads(tool_result(fake_openai, n)).get("error") for n in (2, 3)] == [
        SEARCHES_SPENT,
        SEARCHES_SPENT,
    ]
    assert _answered_without_tools(fake_openai.requests[-1])
    task = current_task(rpc, session_id)
    assert (task["status"], task["wait_reason"]) == ("completed", None)
