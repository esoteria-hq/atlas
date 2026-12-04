"""A sleep across Round slots: the slots that passed asleep are missed and say why, never run
late, and the slot current at the wake has its one Round."""

from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import config
from atlas.store import heartbeat_file, rounds
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.sleeping_computer import SleepingComputer
from tests.api.test_rounds import openings, wait_rounds
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    heartbeat_file.add("Watch for any charge over $100")


@pytest.fixture
def computer() -> SleepingComputer:
    return SleepingComputer()


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options(computer: SleepingComputer) -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds"}, "sleep_gauge": computer}


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def test_round_slots_passed_asleep_are_missed_and_the_current_one_runs_once(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, computer: SleepingComputer
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    clock.now = at(9, 5)
    wait_rounds(fake_openai, 1)

    fake_openai.reply("Nothing needs the user.")
    computer.sleep(at(9, 10), at(12, 20))
    clock.now = at(12, 20)
    wait_rounds(fake_openai, 2)

    with closing(connect()) as database:
        passed = rounds.slots(database, since=at(9).timestamp(), until=at(13).timestamp())
    assert [(slot.slot_at, slot.state, slot.reason) for slot in passed] == [
        (at(10).timestamp(), "missed", rounds.ASLEEP),
        (at(11).timestamp(), "missed", rounds.ASLEEP),
    ]
    record = until(
        lambda: [
            each
            for each in rpc.call("trail.list", {"words": "slept"})["records"]
            if each["text"].startswith("Caught up")
        ]
    )[0]
    assert "2 Rounds missed while asleep, 12:00 pm Round done" in record["detail"]
    assert quiet_for(0.7, lambda: len(openings(fake_openai)) > 2), "no slot is replayed"
