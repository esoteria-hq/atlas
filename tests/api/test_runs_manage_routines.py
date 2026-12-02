"""A routine's run manages routines with the `routine` tool, its own included: it ends, reschedules,
pauses or changes its own routine and sets up follow-ups for its goal, with no card, under the
same skill-read and 5-minute rules as chat
(.scratch/routines-rework/issues/06-runs-manage-routines.md)."""

import time
from datetime import timedelta

from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Json, Rpc
from tests.api.test_routine_tool import results
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.waits import HANG_GUARD

WATCH = {
    "name": "Kofi reply watch",
    "instruction": "Tell me when Kofi replies about the visit dates.\nFinished when: Kofi replied.",
    "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
}


def saved(rpc: Rpc, routine: Json = WATCH) -> Json:
    return rpc.call("routine.save", routine)["routine"]


def finished(rpc: Rpc, task_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] in {"completed", "failed", "stopped", "waiting"}:
            return card
        assert time.monotonic() < deadline, card
        time.sleep(0.02)


def run(rpc: Rpc, routine: Json) -> Json:
    return finished(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])


def listed(rpc: Rpc, routine_id: str) -> Json | None:
    return next((r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id), None)


def test_a_timed_run_deletes_its_own_routine_once_finished_and_no_later_run_starts(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    watch = saved(rpc)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "delete", "id": watch["id"]}))
    fake_openai.reply("Kofi replied: 4-5 November works. I ended the watch.")

    card = run(rpc, watch)

    (deleted,) = results(fake_openai, "UpdateRoutine")
    assert "error" not in deleted, deleted
    assert card["task"]["status"] == "completed"
    assert listed(rpc, watch["id"]) is None
    asked = len(fake_openai.requests)
    clock.now += timedelta(days=2)
    time.sleep(0.5)
    assert len(fake_openai.requests) == asked
    # No later run: no card but this run's. Two days on, this untouched result may itself have
    # faded off Home at its working day's end (`card_liveness.faded`), so it may be gone too.
    listed_ids = {c["task"]["id"] for c in rpc.call("execution.list")["cards"]}
    assert listed_ids <= {card["task"]["id"]}


def test_a_timed_run_reschedules_its_own_routine_and_the_next_run_follows_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    watch = saved(rpc)
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": watch["id"], "schedule": "0 9 * * 1"})
    )
    fake_openai.reply("No reply yet; checking Mondays from now on.")

    run(rpc, watch)

    (updated,) = results(fake_openai, "UpdateRoutine")
    assert "error" not in updated, updated
    routine = listed(rpc, watch["id"])
    assert routine is not None
    assert routine["trigger"]["cron"] == "0 9 * * 1"
    assert routine["enabled"] is True


def test_a_run_seeing_a_sign_in_failure_repeat_pauses_its_routine_saying_what_to_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    watch = saved(rpc)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": watch["id"]}))
    words = "Gmail keeps refusing Atlas's sign-in, so I paused this watch: reconnect Gmail."
    fake_openai.reply(words)

    card = run(rpc, watch)

    told = prompt_sent(fake_openai.requests[0])
    assert "after a repeated sign-in failure, pause it and say once what to reconnect" in told
    assert "never delete and re-create a routine to get past an error" in told
    assert card["task"]["status"] == "completed"
    assert (card["task"]["result"], card["stuck_reason"], card["needs_you"]) == (words, None, False)
    routine = listed(rpc, watch["id"])
    assert routine is not None and routine["enabled"] is False


def follow_up(clock: MovableClock, **more: object) -> Json:
    """A check the run sets up for its routine's goal, as the `routine` tool takes it."""
    return {
        "action": "create",
        "name": "Nudge Kofi",
        "prompt": "If Kofi still hasn't replied, draft a nudge for me to send.",
        "goal": "Kofi confirms the visit dates",
        "at": (clock() + timedelta(days=2)).replace(tzinfo=None).isoformat(timespec="minutes"),
        **more,
    }


def test_a_run_sets_up_a_follow_up_for_its_goal_and_stopping_the_goal_stops_it(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    watch = saved(rpc)
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", follow_up(clock)))
    fake_openai.reply("No reply yet; I'll draft a nudge on Saturday if he stays quiet.")

    run(rpc, watch)

    (made,) = results(fake_openai, "UpdateRoutine")
    assert "error" not in made, made
    nudge = listed(rpc, made["routine"]["id"])
    assert nudge is not None and nudge["enabled"] is True
    assert nudge["automation"]["subject"] == "Kofi confirms the visit dates"
    assert rpc.call("routine.stop", {"routine_id": watch["id"]})["accepted"] is True
    stopped = listed(rpc, nudge["id"])
    assert stopped is not None and stopped["enabled"] is False
    assert stopped["automation"]["state"] == "stopped"


def test_a_follow_up_without_an_ending_is_refused_and_a_matching_one_is_reused(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    watch = saved(rpc)
    unending = {**follow_up(clock), "schedule": "0 9 * * *"}
    del unending["at"]
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", unending))
    fake_openai.reply(ToolCall("UpdateRoutine", follow_up(clock)))
    fake_openai.reply("Nudge check saved.")
    run(rpc, watch)
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", follow_up(clock)))
    fake_openai.reply("Nudge check already saved.")
    run(rpc, watch)

    refused, made, reused = results(fake_openai, "UpdateRoutine")
    assert "must end" in refused["error"]
    assert reused["routine"]["id"] == made["routine"]["id"]
    assert [r["name"] for r in rpc.call("routine.list")["routines"]].count("Nudge Kofi") == 1


def test_a_run_creating_a_routine_with_no_goal_is_told_to_give_one(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    watch = saved(rpc)
    plain = follow_up(clock)
    del plain["goal"]
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", plain))
    fake_openai.reply("Couldn't save it.")

    run(rpc, watch)

    (refused,) = results(fake_openai, "UpdateRoutine")
    assert "goal" in refused["error"]
    assert [r["id"] for r in rpc.call("routine.list")["routines"]] == [watch["id"]]


def test_a_one_off_check_that_ran_moves_itself_later_and_runs_again_then(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    check = saved(
        rpc,
        {
            "name": "Kofi reply check",
            "instruction": "See whether Kofi replied about the visit dates; tell me if he did.",
            "trigger": {"kind": "once", "at": (clock() + timedelta(hours=1)).timestamp()},
        },
    )
    tomorrow = clock() + timedelta(days=1)
    later = tomorrow.replace(tzinfo=None).isoformat(timespec="minutes")
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": check["id"], "at": later})
    )
    fake_openai.reply("Gmail didn't answer; I'll look again tomorrow.")

    clock.now += timedelta(hours=2)
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("execution.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    finished(rpc, rpc.call("execution.list")["cards"][0]["task"]["id"])

    (moved,) = results(fake_openai, "UpdateRoutine")
    assert "error" not in moved, moved
    routine = listed(rpc, check["id"])
    assert routine is not None
    assert (routine["enabled"], routine["ended"]) == (True, None)
    assert routine["next_at"] == tomorrow.timestamp()


def test_a_run_repairing_atlas_s_own_watch_keeps_it_atlas_s_goal_and_its_ending(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    watch = saved(rpc)
    daily = {
        **follow_up(clock),
        "prompt": "If Kofi still hasn't replied, draft a nudge.\nFinished when: Kofi replied.",
        "schedule": "0 9 * * *",
    }
    del daily["at"]
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", daily))
    fake_openai.reply("Daily nudge check saved.")
    run(rpc, watch)
    (made,) = results(fake_openai, "UpdateRoutine")
    before = listed(rpc, made["routine"]["id"])
    assert before is not None
    repaired = "If Kofi still hasn't replied, draft a short nudge for me to send from Gmail."
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": before["id"], "prompt": repaired})
    )
    fake_openai.reply("The nudge check now drafts from Gmail.")

    run(rpc, watch)

    _, updated = results(fake_openai, "UpdateRoutine")
    assert "error" not in updated, updated
    after = listed(rpc, before["id"])
    assert after is not None and after["instruction"] == repaired
    assert after["automation"] == before["automation"]
    assert updated["routine"]["set_up_by"].startswith("Atlas, following up its own work")
    assert rpc.call("routine.stop", {"routine_id": watch["id"]})["accepted"] is True
    stopped = listed(rpc, before["id"])
    assert stopped is not None and stopped["automation"]["state"] == "stopped"


def test_a_run_after_a_passing_failure_brings_its_next_run_earlier_once(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    watch = saved(rpc)
    soon = (clock() + timedelta(minutes=2)).replace(tzinfo=None).isoformat(timespec="minutes")
    sooner = clock() + timedelta(minutes=30)
    later = sooner.replace(tzinfo=None).isoformat(timespec="minutes")
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": watch["id"], "next_run": soon})
    )
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": watch["id"], "next_run": later})
    )
    fake_openai.reply("Gmail was busy; I'll look again in half an hour.")

    run(rpc, watch)

    too_soon, moved = results(fake_openai, "UpdateRoutine")
    assert "5 minutes" in too_soon["error"]
    assert "error" not in moved, moved
    routine = listed(rpc, watch["id"])
    assert routine is not None and routine["next_at"] == sooner.replace(second=0).timestamp()
    fake_openai.reply("Kofi hasn't replied yet.")
    clock.now = sooner + timedelta(minutes=1)
    deadline = time.monotonic() + HANG_GUARD
    while len(rpc.call("execution.list")["cards"]) < 2:
        assert time.monotonic() < deadline, rpc.call("task.list")
        time.sleep(0.05)
    after = listed(rpc, watch["id"])
    assert after is not None and after["next_at"] > clock().timestamp()
    assert after["trigger"]["cron"] == "0 9 * * *"


def test_a_routine_run_cant_start_its_own_routine_again_now(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    watch = saved(rpc)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "run", "id": watch["id"]}))
    fake_openai.reply("No reply yet.")

    run(rpc, watch)

    (refused,) = results(fake_openai, "UpdateRoutine")
    assert "only when the user asks" in refused["error"]
    routine = listed(rpc, watch["id"])
    assert routine is not None
    assert len(routine["runs"]) == 1


def test_a_run_cant_move_its_one_off_to_less_than_5_minutes_after_it_started(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    once = saved(
        rpc,
        {
            "name": "Kofi reply check",
            "instruction": "Check whether Kofi replied about the visit dates. Tell me here.",
            "trigger": {"kind": "once", "at": (clock() + timedelta(hours=1)).timestamp()},
        },
    )
    soon = (clock() + timedelta(minutes=2)).replace(tzinfo=None).isoformat(timespec="minutes")
    later = (clock() + timedelta(minutes=10)).replace(tzinfo=None).isoformat(timespec="minutes")
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "update", "id": once["id"], "at": soon}))
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": once["id"], "at": later})
    )
    fake_openai.reply("No reply yet; looking again in 10 minutes.")

    run(rpc, once)

    refused, moved = results(fake_openai, "UpdateRoutine")
    assert "5 minutes" in refused["error"]
    assert "error" not in moved, moved
    routine = listed(rpc, once["id"])
    assert routine is not None
    assert routine["next_at"] == (clock() + timedelta(minutes=10)).timestamp()
