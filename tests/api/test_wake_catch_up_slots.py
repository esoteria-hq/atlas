"""Which of a routine's runs a wake catches up: after a
sleep a recurring routine runs its latest slot still allowed to run, once, and the earlier ones
pass; without a sleep the scheduler's rule stays as it was. A routine the scheduler refuses says
why, so its catch-up ends, and a slot the Round waited out for the Coordinator is never told as
missed."""

from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import config
from atlas.store import computer_sleeps, missed_runs, routine_stuck, routines
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.api.sleeping_computer import SleepingComputer
from tests.api.test_rounds import quiet
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.waits import quiet_for, until


@pytest.fixture
def computer() -> SleepingComputer:
    return SleepingComputer()


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8, 5))


@pytest.fixture
def app_options(computer: SleepingComputer) -> dict[str, Any]:
    return {"run_briefs": False, "sleep_gauge": computer}


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as database:
        yield database


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def hourly(database: Any, name: str, first: datetime, **saved: Any) -> None:
    routines.save(
        database,
        routine_id=name.lower(),
        name=name,
        instruction=f"Do the {name}",
        schedule="0 * * * *",
        timezone="UTC",
        enabled=True,
        next_at=first.timestamp(),
        now=at(8).timestamp(),
        trigger_json='{"kind": "schedule", "cron": "0 * * * *"}',
        follows_rep=False,
        **saved,
    )


def caught_up(rpc: Rpc) -> Json:
    return until(
        lambda: [
            each
            for each in rpc.call("trail.list", {"words": "slept"})["records"]
            if str(each["id"]).startswith("sleep:") and each["text"].startswith("Caught up")
        ]
    )[0]


def runs(database: Any, routine_id: str) -> list[tuple[float, str | None, bool]]:
    """Each slot the routine's runs and skips record: its moment, why it was skipped, and whether a
    run started for it."""
    return [
        (float(row[0]), row[1], row[2] is not None)
        for row in database.execute(
            "SELECT scheduled_at, skip_reason, task_id FROM routine_runs WHERE routine_id=?"
            " ORDER BY scheduled_at",
            (routine_id,),
        )
    ]


def test_after_a_long_sleep_an_hourly_routine_runs_its_latest_slot_once(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    computer: SleepingComputer,
    database: Any,
) -> None:
    config.save_rep_timezone("UTC")
    hourly(database, "Digest", at(9))
    fake_openai.reply("Digest written.")

    computer.sleep(at(8, 10), at(23, 15))
    clock.now = at(23, 15)

    record = caught_up(rpc)
    assert "Digest done, 1 of 15 runs due" in record["detail"], record["detail"]
    assert runs(database, "digest") == [(at(23).timestamp(), None, True)], (
        "the 11 pm slot, still inside its hour, runs; the 14 before it pass unrun"
    )
    assert len(fake_openai.requests) == 1
    assert quiet_for(0.7, lambda: len(fake_openai.requests) > 1), "the slot runs once"
    card = database.execute(
        "SELECT 1 FROM execution_cards WHERE routine_id='digest' AND communication IS NOT NULL"
    ).fetchone()
    assert card is None, "a slot that ran brings no missed-run card"


def test_without_a_sleep_a_late_slot_is_skipped_as_before(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, database: Any
) -> None:
    config.save_rep_timezone("UTC")
    hourly(database, "Digest", at(9))

    clock.now = at(11, 15)

    until(lambda: runs(database, "digest"))
    assert runs(database, "digest") == [
        (at(9).timestamp(), "The occurrence is outside its catch-up window.", False)
    ]
    card = until(
        lambda: database.execute(
            "SELECT communication FROM execution_cards WHERE routine_id='digest'"
        ).fetchone()
    )
    assert missed_runs.LATE in card[0]
    assert computer_sleeps.ids(database) == []
    assert fake_openai.requests == []


def test_a_stuck_routine_that_fell_due_asleep_is_told_as_skipped(
    rpc: Rpc, clock: MovableClock, computer: SleepingComputer, database: Any
) -> None:
    config.save_rep_timezone("UTC")
    hourly(database, "Digest", at(9), max_delay_seconds=6 * 3600)
    routine_stuck.stick(
        database,
        "digest",
        None,  # pyright: ignore[reportArgumentType] - stuck before any run of it, as the column allows
        routine_stuck.Stuck("Gmail needs signing in again", "connect", "google"),
        at(8).timestamp(),
    )
    database.commit()

    computer.sleep(at(8, 10), at(11, 15))
    clock.now = at(11, 15)

    record = caught_up(rpc)
    assert "Digest skipped (it is stuck)" in record["detail"], record["detail"]


def test_a_one_off_due_before_the_sleep_is_not_told_as_falling_due_in_it(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    computer: SleepingComputer,
    database: Any,
) -> None:
    config.save_rep_timezone("UTC")
    routines.save(
        database,
        routine_id="report",
        name="Report",
        instruction="Write the report",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=at(8, 20).timestamp(),
        now=at(8).timestamp(),
        trigger_json=f'{{"kind": "once", "at": {at(8, 20).timestamp()}}}',
        follows_rep=False,
    )
    hold = Hold()
    fake_openai.reply(hold, "Report written.")
    rpc.call("routine.run", {"routine_id": "report"})
    hold.wait_reached()
    try:
        clock.now = at(8, 20)
        quiet()
        computer.sleep(at(8, 25), at(9, 30))
        clock.now = at(9, 30)
        until(lambda: computer_sleeps.ids(database))
        sleep = computer_sleeps.catch_up(database, computer_sleeps.ids(database)[0])
        assert sleep is not None and sleep.routines == (), (
            "the report waited behind its earlier run since 8:20, before the sleep began"
        )
    finally:
        hold.release()
