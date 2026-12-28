"""Finite follow-ups, the user's recurring routines and conservative routine identity through chat
and a built-in brief."""

from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import follow_up, settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


def test_distinct_goals_are_not_merged_despite_identical_titles_and_times(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    for subject in ("invoice:123", "invoice:456"):
        creates(
            fake_openai, follow_up(clock, goal=subject, instruction="Remind me about " + subject)
        )
        fake_openai.reply("Reminder saved.")
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Remind me about " + subject + " tomorrow UTC.")
    assert len(rpc.call("routine.list")["routines"]) == 2


def test_a_builtin_brief_can_arrange_a_scoped_followup_with_its_narrowed_tools(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    from atlas import config

    config.save_rep_timezone("UTC")
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("# First move\nInvoice 123 needs attention; tomorrow's reminder is saved.")
    task_id = rpc.call("brief.generate", {"kind": "morning"})["task_id"]
    assert settled(rpc, task_id)["status"] == "completed"
    saved = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    assert saved["automation"]["origins"][0]["creator_task_id"] == task_id
