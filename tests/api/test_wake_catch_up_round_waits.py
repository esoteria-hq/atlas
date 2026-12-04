"""A Round slot the Round waited out for the Coordinator, deciding on reports all through it, is
passed by for that reason: Atlas was running, so the slot is never told as missed."""

from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import config
from atlas.store import heartbeat_file, rounds
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_rounds import quiet, wait_rounds
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import until


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    heartbeat_file.add("Watch for any charge over $100")


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds"}}


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as database:
        yield database


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def test_a_slot_waited_out_for_a_busy_coordinator_is_not_told_as_missed(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, database: Any
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    clock.now = at(9, 5)
    wait_rounds(fake_openai, 1)
    until(lambda: rounds.last_ended(database))

    deciding = Hold()
    fake_openai.reply(deciding, "Decided.", when=is_coordinator_call)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 3 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply("Three quiet deals.")
    rpc.call("routine.run", {"routine_id": routine["id"]})
    deciding.wait_reached()
    try:
        clock.now = at(10, 5)
        quiet()
        clock.now = at(11, 5)
        quiet()
        passed = rounds.slots(database, since=at(10).timestamp(), until=at(11).timestamp())
        assert [slot.state for slot in passed] == ["skipped"], passed
        assert passed[0].reason != rounds.NOT_RUNNING
    finally:
        deciding.release()
