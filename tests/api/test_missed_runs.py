"""A routine's run that never happened reaches the rep as one result card for the routine saying
which run and why, replaced by a later one and never notifying; a run skipped because the last is
still going leaves nothing (`.scratch/card-system/spec.md` decision 1)."""

import time
from datetime import UTC, datetime

from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.waits import HANG_GUARD


def _missed(rpc: Rpc) -> list[Json]:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = [
            c for c in rpc.call("execution.list")["cards"] if c["title"].endswith("didn't run")
        ]
        if cards:
            return cards
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_a_run_past_its_catch_up_window_is_one_card_saying_which_run_and_why(
    rpc: Rpc, clock: MovableClock
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    clock.now = datetime(2026, 10, 12, 11, 0, tzinfo=UTC)
    [card] = _missed(rpc)
    assert card["title"] == "Pipeline review didn't run"
    assert card["communication"] == (
        "Your Pipeline review routine didn't run on Monday at 9:00 am: Atlas wasn't running in"
        " time to start it. It runs again at its next time."
    )
    assert (card["routine_id"], card["needs_you"]) == (routine["id"], False)
    # It only says how Atlas's own work went: What Atlas did keeps it, Today's output doesn't.
    assert card["status_card"] is True
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    clock.now = datetime(2026, 10, 19, 11, 0, tzinfo=UTC)
    deadline = time.monotonic() + HANG_GUARD
    while rpc.call("routine.list")["routines"][0]["next_at"] < clock.now.timestamp():
        assert time.monotonic() < deadline
        time.sleep(0.02)
    # The second missed run replaces the first one's words: still one card.
    assert [c["id"] for c in _missed(rpc)] == [card["id"]]
