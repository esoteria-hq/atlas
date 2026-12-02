"""Finite follow-ups, the user's recurring routines and conservative routine identity through chat
and a built-in brief."""

import time
from datetime import timedelta

from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import follow_up, settled
from tests.api.test_open_item_routines import outputs
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


def test_atlas_own_recurring_follow_up_without_an_end_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(fake_openai, follow_up(clock, schedule="0 9 * * *", at=None))
    fake_openai.reply("I couldn't save a check with no end.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Check invoice 123 later.")

    assert "must end" in outputs(fake_openai)[-1]["error"]
    assert rpc.call("routine.list")["routines"] == []


def test_the_users_watch_until_they_cancel_keeps_its_recurrence(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(
        fake_openai,
        {
            "name": "Invoice 123 watch",
            "prompt": "Check invoice 123 and tell me here when it changes.",
            "schedule": "0 9 * * *",
        },
    )
    fake_openai.reply("The watch runs every day until you cancel it.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Watch invoice 123 until I cancel.")

    [routine] = rpc.call("routine.list")["routines"]
    assert routine["trigger"]["cron"] == "0 9 * * *"
    assert routine["next_at"] > clock().timestamp()


def test_explicit_weekly_work_keeps_its_recurrence_without_a_monitoring_horizon(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    creates(
        fake_openai,
        {
            "name": "Wednesday opener",
            "prompt": "Write one original cold-call opening sentence.",
            "schedule": "0 14 * * 3",
        },
    )
    fake_openai.reply("Weekly opener saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Every Wednesday at 14:00 UTC, write one original cold-call opener.")
    routine = rpc.call("routine.list")["routines"][0]
    assert routine["trigger"]["cron"] == "0 14 * * 3"
    timing = outputs(fake_openai)[-1]["routine"]
    assert (timing["timing"], timing["earlyMinutes"], timing["lateMinutes"]) == ("flexible", 15, 15)
    first = routine["next_at"]
    fake_openai.reply("What is your team doing to keep handoffs simple this week?")
    # A default flexible run may start up to fifteen minutes after its nominal time.
    clock.now = clock() + timedelta(seconds=first - clock().timestamp(), minutes=15)
    deadline = time.monotonic() + HANG_GUARD
    saved = routine
    while time.monotonic() < deadline:
        saved = rpc.call("routine.list")["routines"][0]
        if saved["next_at"] != first:
            break
        time.sleep(0.01)
    assert saved["next_at"] == first + timedelta(days=7).total_seconds()
    assert saved["enabled"] is True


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
