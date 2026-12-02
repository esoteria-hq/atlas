"""A Subagent's report reaches the agent that assigned it shortened, with the full text kept."""

import json
import logging
import re
from datetime import timedelta

import pytest

from tests.api.rpc import Rpc
from tests.api.woken_runs import tell
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import (
    FakeOpenAI,
    Hold,
    ToolCall,
    conversation,
    prompt_sent,
    task_note,
    task_state,
)

REPORT_LIMIT = 12_000
LONG_REPORT = "BEGIN " + "a" * 15_000 + " MIDDLE-MARKER " + "b" * 15_000 + " END"


def _child(body: dict[str, object]) -> bool:
    return "Your assignment:" in str(prompt_sent(body))


def test_a_long_report_reaches_the_parent_shortened_and_the_rest_stays_readable(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    answered, resumed = Hold(), Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Acme"},
        )
    )
    fake_openai.reply("Researching Acme in the background.")
    fake_openai.reply(answered, LONG_REPORT, when=_child)
    fake_openai.reply(resumed, ToolCall("CheckSubagent"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate the Acme research")
    answered.release()
    resumed.wait_reached()

    outcome = task_state(fake_openai.requests[-1])
    shown = outcome["child_outcomes"][0]["result"]
    assert len(shown) <= 400
    assert shown.startswith("BEGIN") and "MIDDLE-MARKER" not in shown
    path = re.search(r"saved/[a-z0-9-]+\.txt", shown)
    assert path is not None
    fake_openai.reply(ToolCall("SearchFiles", {"pattern": "MIDDLE-MARKER", "path": path[0]}))
    fake_openai.reply(tell("Acme research is in."))
    resumed.release()
    rpc.events_until_complete(session_id=session)

    status = json.loads(conversation(fake_openai.requests[-2])[-1]["output"])
    assert len(status["children"][0]["result"]) <= REPORT_LIMIT
    assert "MIDDLE-MARKER" not in status["children"][0]["result"]
    found = conversation(fake_openai.requests[-1])[-1]["output"]
    assert "MIDDLE-MARKER" in found


def test_a_report_carries_how_long_the_subagent_really_worked(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # Issue 69: an executor that ran 31 seconds reported "several minutes", and its parent told
    # the user "about ten minutes". The parent reads the time measured, beside the report.
    working, resumed = Hold(), Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Acme"},
        )
    )
    fake_openai.reply("Researching Acme in the background.")
    fake_openai.reply(
        working, "14 attempts over several minutes; Acme renews in March.", when=_child
    )
    fake_openai.reply(resumed, ToolCall("CheckSubagent"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate the Acme research")
    working.wait_reached()
    clock.now = clock.now + timedelta(seconds=31)
    working.release()
    resumed.wait_reached()

    assert task_state(fake_openai.requests[-1])["child_outcomes"][0]["worked_for"] == "31 seconds"
    fake_openai.reply(tell("Acme renews in March."))
    resumed.release()
    rpc.events_until_complete(session_id=session)

    checked = json.loads(conversation(fake_openai.requests[-1])[-1]["output"])
    assert checked["children"][0]["worked_for"] == "31 seconds"


def test_a_short_report_reaches_the_parent_unchanged(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Acme"},
        )
    )
    fake_openai.reply("Researching Acme in the background.")
    answered = Hold()
    fake_openai.reply(answered, "Acme renews in March.", when=_child)
    fake_openai.reply("Acme renews in March, per the research.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate the Acme research")
    answered.release()
    rpc.events_until_complete(session_id=session)

    assert '"result": "Acme renews in March."' in task_note(fake_openai.requests[-1])
    # Grok Bot's word on passing a result on: name what finished, or stay silent.
    assert "Lead with the concrete thing that finished, not a bare pronoun" in task_note(
        fake_openai.requests[-1]
    )


def test_the_engine_log_names_each_subagent_as_it_starts_and_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, caplog: pytest.LogCaptureFixture
) -> None:
    # Issue 70 (B11): dispatch showed only in the database and the Trace, never in engine.log.
    caplog.set_level(logging.INFO, logger="atlas.harness")
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Acme"},
        )
    )
    fake_openai.reply("Researching Acme in the background.")
    answered = Hold()
    fake_openai.reply(answered, "Acme renews in March.", when=_child)
    fake_openai.reply("Acme renews in March, per the research.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate the Acme research")
    answered.release()
    rpc.events_until_complete(session_id=session)

    [child] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
    lines = {record.getMessage() for record in caplog.records}
    started = f"Subagent executor {child['id']} for parent {child['parent_id']} started"
    ended = f"Subagent executor {child['id']} for parent {child['parent_id']} ended completed"
    assert {started, ended} <= lines


def test_a_parent_reads_a_saved_result_its_subagents_report_points_to(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas.store import saved_results
    from tests.api.tool_runs import tool_output

    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Acme"},
        )
    )
    fake_openai.reply("Researching Acme in the background.")
    answered = Hold()
    fake_openai.reply(answered, "Acme notes saved.", when=_child)
    fake_openai.reply("Thanks.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate the Acme research")
    answered.release()
    rpc.events_until_complete(session_id=session)
    child = next(task for task in rpc.call("task.list")["tasks"] if task["parent_id"])
    saved = saved_results.save(child["session_id"], "acme notes", "CHILD-NOTE-731", now=1.0)
    fake_openai.reply(ToolCall("Read", {"path": f"saved/{saved.name}.txt"}, call_id="from-child"))
    fake_openai.reply("Read the child's notes.")

    rpc.submit(session, "Read what the helper saved")

    assert "CHILD-NOTE-731" in str(tool_output(fake_openai, "from-child"))
