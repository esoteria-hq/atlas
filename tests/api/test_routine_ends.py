"""A goal Atlas saved ends with its deadline, its stuck card becoming the result saying so, and a
routine the user saved ends at its end date (`.scratch/card-system/spec.md` decision 1)."""

import time
from contextlib import closing
from datetime import timedelta

from atlas.store import stuck_cards
from atlas.store.db import connect
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import follow_up, waiting_to_retry
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


def test_an_expired_goals_stuck_card_becomes_the_result_saying_it_ended(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(fake_openai, follow_up(clock, ends_at=(clock() + timedelta(days=2)).isoformat()))
    fake_openai.reply("Check saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Resolve invoice 123 before the day after tomorrow.")
    saved = rpc.call("routine.list")["routines"][0]
    task_id = waiting_to_retry(fake_openai, rpc, clock, saved["id"])
    with closing(connect()) as database:
        stuck_cards.stuck(
            database, task_id, "Atlas couldn't reach the billing app.", now=clock().timestamp()
        )
    assert rpc.call("execution.get", {"task_id": task_id})["card"]["stuck_fix"] == "try_again"
    clock.now += timedelta(days=3)
    deadline = time.monotonic() + HANG_GUARD
    while (card := rpc.call("execution.get", {"task_id": task_id})["card"])["stuck_reason"]:
        assert time.monotonic() < deadline, card
        time.sleep(0.01)
    assert (card["stuck_fix"], card["needs_you"]) == (None, False)
    assert card["communication"] == (
        "This work ended before it finished. Its routine's deadline passed."
        " It got nothing done before then."
    )
    assert rpc.call("task.continue", {"task_id": task_id})["accepted"] is False


def test_a_users_routine_stops_at_its_end_date_and_says_it_ended(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    ends_at = (clock() + timedelta(days=2)).timestamp()
    saved = rpc.call(
        "routine.save",
        {
            "name": "Launch week",
            "instruction": "Each morning this week, tell me what moved on the launch.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
            "ends_at": ends_at,
        },
    )["routine"]
    assert saved["ends_at"] == ends_at

    clock.now += timedelta(days=3)
    deadline = time.monotonic() + HANG_GUARD
    while (routine := rpc.call("routine.list")["routines"][0])["enabled"]:
        assert time.monotonic() < deadline, routine
        time.sleep(0.01)

    assert routine["ended"] == "ended"
    assert routine["next_at"] is None
    assert fake_openai.requests == []
    assert rpc.call("routine.run", {"routine_id": saved["id"]})["status"] == "off"


def test_an_end_date_before_the_first_run_is_refused(rpc: Rpc, clock: MovableClock) -> None:
    import pytest

    from tests.api.rpc import RpcError

    with pytest.raises(RpcError, match="end date"):
        rpc.call(
            "routine.save",
            {
                "name": "Too short",
                "instruction": "Tell me what moved.",
                "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
                "ends_at": (clock() + timedelta(minutes=1)).timestamp(),
            },
        )
