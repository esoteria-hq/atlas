"""Work an Atlas card owns that pauses on the user (a provider that stays down, a stall, too long
a context, its step stretch, a Check-in, an allowance used up) makes that card stuck with a
fix the engine carries out and Atlas's plain reason, never a bare wait the screen would have to
word (`.scratch/card-system/spec.md` decision 7). A checkpoint it couldn't save is Atlas's own to
pick up again (`test_resumes.py`), never a stuck card."""

from contextlib import closing

import pytest

from atlas.store import stuck_cards, task_suspension, tasks, waits
from atlas.store.db import connect
from atlas.store.waits import Wait
from tests.store.test_notifications import card_work

_PAUSES: list[Wait] = [
    "provider-exhausted",
    "stalled",
    "context",
    "iterations",
    "check-in",
    "budget",
    "quota",
]


@pytest.mark.parametrize("wait", _PAUSES)
def test_work_paused_on_the_rep_makes_its_card_stuck_with_try_again(wait: Wait) -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.finish(database, task, "waiting", now=2, wait_reason=wait, result="engine words")
        stuck = stuck_cards.find(database, task.id)
        assert stuck is not None and stuck.fix == "try_again"
        assert wait not in stuck.reason and "engine words" not in stuck.reason
        assert stuck.reason.endswith(".")


def test_work_that_lost_its_place_makes_no_stuck_card() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.finish(database, task, "waiting", now=2, wait_reason="checkpoint")
        assert stuck_cards.find(database, task.id) is None


def test_work_out_of_computer_time_is_stuck_by_its_root_and_a_helper_finishes_its_turn() -> None:
    with closing(connect()) as database:
        root = card_work(database)
        helper = tasks.begin(
            database,
            session_id=root.session_id,
            message_id=1,
            instruction="Read the page",
            trigger="event",
            toolset="child",
            owner="runner",
            now=1,
            parent_id=root.id,
        )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='children' WHERE id=?", (root.id,)
        )
        task_suspension.suspend_family(database, root.id, "budget", now=2)
        stuck = stuck_cards.find(database, root.id)
        assert stuck is not None and stuck.fix == "try_again"
        assert stuck_cards.stuck_work(database, root.id) == root.id
        mid_turn = tasks.find(database, helper.id)
        assert mid_turn is not None
        assert (mid_turn.status, mid_turn.wait_reason) == ("running", "budget")
        assert task_suspension.stops_at_its_turn(database, mid_turn)


def test_a_chats_pause_makes_no_stuck_card() -> None:
    with closing(connect()) as database:
        task = card_work(database, card=False)
        tasks.finish(database, task, "waiting", now=2, wait_reason="check-in")
        assert stuck_cards.find(database, task.id) is None


def test_the_months_hours_and_an_apps_limit_each_say_their_own_cause() -> None:
    hours, limit = waits.PAUSED_ON_THE_REP["budget"], waits.PAUSED_ON_THE_REP["quota"]
    assert "month's cloud computer hours" in hours and "computer" not in limit
