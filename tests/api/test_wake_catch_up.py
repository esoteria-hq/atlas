"""The computer Atlas runs on sleeps and wakes: nothing runs meanwhile, and on the wake Atlas
catches up by the scheduler's and the Round's own rules, and What Atlas did says how long it slept
and where the catch-up stands, saying so truly while work is only queued."""

import sys
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import config
from atlas.store import computer_sleeps, missed_runs, routines
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.api.sleeping_computer import SleepingComputer
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.waits import quiet_for, until

COMPUTER = "Mac" if sys.platform == "darwin" else "computer"


@pytest.fixture
def computer() -> SleepingComputer:
    return SleepingComputer()


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8, 30))


@pytest.fixture
def app_options(computer: SleepingComputer) -> dict[str, Any]:
    return {"run_briefs": False, "sleep_gauge": computer}


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as database:
        yield database


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def sleep_records(rpc: Rpc) -> list[Json]:
    page = rpc.call("trail.list", {"words": "slept"})
    return [each for each in page["records"] if str(each["id"]).startswith("sleep:")]


def routine(
    database: Any, routine_id: str, name: str, schedule: str, next_at: datetime, max_delay: int
) -> None:
    routines.save(
        database,
        routine_id=routine_id,
        name=name,
        instruction=f"Do the {name}",
        schedule=schedule,
        timezone="UTC",
        enabled=True,
        next_at=next_at.timestamp(),
        now=at(8).timestamp(),
        max_delay_seconds=max_delay,
        trigger_json=f'{{"kind": "schedule", "cron": "{schedule}"}}',
        follows_rep=False,
    )


def test_a_sleep_is_caught_up_by_the_schedulers_rules_and_told_truly_until_done(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    computer: SleepingComputer,
    database: Any,
) -> None:
    config.save_rep_timezone("UTC")
    routine(database, "digest", "Digest", "0 * * * *", at(9), 6 * 3600)
    routine(database, "standup", "Standup", "0 10 * * *", at(10), 3600)
    hold = Hold()
    fake_openai.reply(hold, "Digest written.")

    computer.sleep(at(8, 30), at(11, 15))
    assert quiet_for(0.7, lambda: sleep_records(rpc)), "nothing runs before the wake"
    clock.now = at(11, 15)
    hold.wait_reached()

    try:
        record = until(lambda: sleep_records(rpc))[0]
        assert record["text"] == f"Catching up after your {COMPUTER} slept 2 h 45 min"
        assert "Digest going, 1 of 3 runs due" in record["detail"]
        assert "Standup skipped (too late to run)" in record["detail"]
        assert record["detail"].startswith("Asleep from about 8:30 am to 11:15 am on Fri 9 Oct")
        assert "No connection to read" in record["detail"]
    finally:
        hold.release()

    done = until(
        lambda: [each for each in sleep_records(rpc) if each["text"].startswith("Caught up")]
    )[0]
    assert (
        done["text"]
        == f"Caught up after your {COMPUTER} slept 2 h 45 min, but some of it was skipped"
    )
    assert "Digest done, 1 of 3 runs due" in done["detail"]
    assert len(fake_openai.requests) == 1, "one run for the digest's three missed hours"
    card = database.execute(
        "SELECT communication FROM execution_cards WHERE routine_id='standup'"
    ).fetchone()
    assert card is not None and missed_runs.ASLEEP in card[0]


def test_the_clock_moving_or_a_moments_drift_is_no_sleep(
    rpc: Rpc, clock: MovableClock, computer: SleepingComputer, database: Any
) -> None:
    config.save_rep_timezone("UTC")
    computer.sleep(at(8, 40), at(8, 40).replace(microsecond=200_000))
    clock.now = at(11, 15)

    assert quiet_for(1.0, lambda: sleep_records(rpc))
    assert computer_sleeps.ids(database) == []
