"""Proof suite, routine schedules (.scratch/one-inbox/issues/04-proactivity-proof-suite.md):
a schedule's next run is its time on the user's clock, or the zone the user named, across
daylight saving (docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md); a malformed one
is refused. A scheduled routine runs at its time and not before, once per occurrence; a run
later than its catch-up window (`max_delay_seconds`) is skipped and told on one "didn't run"
card; a one-off keeps its moment and runs however late; a routine switched off, stopped or
past its end runs nothing (docs/guides/engine/routines.md)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import pytest

from atlas import config
from tests.api.model_calls import at_rest
from tests.api.proactive_cases_routines import (
    START,
    is_routine_run,
    local,
    param,
    routine_runs,
)
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.waits import quiet_for, until


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model, "run_briefs": False}


# Schedules: where a saved routine's next run lands.


@dataclass(frozen=True)
class Schedule:
    id: str
    cron: str
    # The user's saved zone (None: unknown, so UTC), and the zone the user named on the trigger.
    user: str | None
    named: str | None
    now: datetime
    # The next run, as a wall-clock time in `zone`.
    zone: str
    at: tuple[int, ...]
    xfail: str = ""


def _oct(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


SCHEDULES = [
    Schedule("daily-8-no-zone-is-utc", "0 8 * * *", None, None, START, "UTC", (2026, 10, 10, 8)),
    Schedule(
        "daily-16-later-today-utc", "0 16 * * *", "UTC", None, START, "UTC", (2026, 10, 9, 16)
    ),
    Schedule(
        "daily-15-now-is-next-day", "0 15 * * *", "UTC", None, START, "UTC", (2026, 10, 10, 15)
    ),
    Schedule(
        "daily-8-kolkata",
        "0 8 * * *",
        "Asia/Kolkata",
        None,
        START,
        "Asia/Kolkata",
        (2026, 10, 10, 8),
    ),
    Schedule(
        "daily-21-kolkata-tonight",
        "0 21 * * *",
        "Asia/Kolkata",
        None,
        START,
        "Asia/Kolkata",
        (2026, 10, 9, 21),
    ),
    Schedule(
        "daily-8-new-york",
        "0 8 * * *",
        "America/New_York",
        None,
        START,
        "America/New_York",
        (2026, 10, 10, 8),
    ),
    Schedule(
        "daily-16-new-york-today",
        "0 16 * * *",
        "America/New_York",
        None,
        START,
        "America/New_York",
        (2026, 10, 9, 16),
    ),
    Schedule(
        "daily-9-los-angeles-today",
        "0 9 * * *",
        "America/Los_Angeles",
        None,
        START,
        "America/Los_Angeles",
        (2026, 10, 9, 9),
    ),
    Schedule(
        "daily-quarter-past-kathmandu",
        "15 6 * * *",
        "Asia/Kathmandu",
        None,
        START,
        "Asia/Kathmandu",
        (2026, 10, 10, 6, 15),
    ),
    Schedule(
        "daily-9-tokyo", "0 9 * * *", "Asia/Tokyo", None, START, "Asia/Tokyo", (2026, 10, 10, 9)
    ),
    Schedule("monday-9-utc", "0 9 * * 1", "UTC", None, START, "UTC", (2026, 10, 12, 9)),
    Schedule(
        "weekdays-8-from-friday-afternoon",
        "0 8 * * 1-5",
        "UTC",
        None,
        START,
        "UTC",
        (2026, 10, 12, 8),
    ),
    Schedule(
        "friday-1730-new-york-today",
        "30 17 * * 5",
        "America/New_York",
        None,
        START,
        "America/New_York",
        (2026, 10, 9, 17, 30),
    ),
    Schedule("first-of-month-midnight", "0 0 1 * *", "UTC", None, START, "UTC", (2026, 11, 1, 0)),
    Schedule("every-15-minutes", "*/15 * * * *", "UTC", None, START, "UTC", (2026, 10, 9, 15, 15)),
    Schedule(
        "named-zone-beats-the-users",
        "0 9 * * *",
        "Asia/Kolkata",
        "America/New_York",
        START,
        "America/New_York",
        (2026, 10, 10, 9),
    ),
    Schedule(
        "named-zone-with-no-user-zone",
        "0 9 * * *",
        None,
        "Europe/Berlin",
        START,
        "Europe/Berlin",
        (2026, 10, 10, 9),
    ),
    # Daylight saving: the run keeps its wall-clock time on the far side of the change.
    Schedule(
        "new-york-after-fall-back",
        "0 9 * * 0",
        "America/New_York",
        None,
        _oct(31, 12),
        "America/New_York",
        (2026, 11, 1, 9),
    ),
    Schedule(
        "new-york-daily-across-fall-back",
        "0 7 * * *",
        "America/New_York",
        None,
        _oct(31, 12),
        "America/New_York",
        (2026, 11, 1, 7),
    ),
    Schedule(
        "london-after-fall-back",
        "0 9 * * *",
        "Europe/London",
        None,
        _oct(24, 12),
        "Europe/London",
        (2026, 10, 25, 9),
    ),
    Schedule(
        "sydney-after-spring-forward",
        "0 9 * * *",
        "Australia/Sydney",
        None,
        _oct(3, 12),
        "Australia/Sydney",
        (2026, 10, 4, 9),
    ),
    Schedule(
        "berlin-weekly-across-fall-back",
        "30 8 * * 1",
        "Europe/Berlin",
        None,
        _oct(24, 12),
        "Europe/Berlin",
        (2026, 10, 26, 8, 30),
    ),
]


@pytest.mark.parametrize("row", [param(row) for row in SCHEDULES])
def test_a_schedules_next_run_is_its_time_on_the_users_clock(
    row: Schedule, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = row.now
    if row.user:
        config.save_rep_timezone(row.user)
    saved = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "description": "Reviews the pipeline.",
            "instruction": "Review the pipeline and tell me what moved.",
            "trigger": {"kind": "schedule", "cron": row.cron, "timezone": row.named},
        },
    )["routine"]

    assert saved["next_at"] == local(row.zone, *row.at), (
        datetime.fromtimestamp(saved["next_at"], ZoneInfo(row.zone)),
        row.at,
    )


@pytest.mark.parametrize(
    "trigger",
    [
        pytest.param({"kind": "schedule", "cron": "every morning"}, id="words"),
        pytest.param({"kind": "schedule", "cron": "61 * * * *"}, id="minute-61"),
        pytest.param({"kind": "schedule", "cron": "0 25 * * *"}, id="hour-25"),
        pytest.param({"kind": "schedule", "cron": "0 8 * *"}, id="four-fields"),
        pytest.param({"kind": "schedule", "cron": "0 8 * * * *"}, id="six-fields"),
        pytest.param(
            {"kind": "schedule", "cron": "0 8 * * *", "timezone": "Mars/Base"}, id="unknown-zone"
        ),
        pytest.param({"kind": "once", "at": float("nan")}, id="once-at-nan"),
    ],
)
def test_a_malformed_schedule_is_refused_and_nothing_is_saved(trigger: Json, rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call(
            "routine.save",
            {"name": "Broken", "instruction": "Do the thing.", "trigger": trigger},
        )
    assert rpc.call("routine.list")["routines"] == [] or all(
        r["built_in"] for r in rpc.call("routine.list")["routines"]
    )


# Firing: whether a saved routine runs as the clock moves.


@dataclass(frozen=True)
class Firing:
    id: str
    trigger: Json
    # The clock's moves, in order, each a UTC moment; the case checks after the last.
    moves: tuple[datetime, ...]
    runs: int
    # Whether the routine's "didn't run" card is on Home after the moves (None: not checked).
    missed: bool | None = False
    user: str = "UTC"
    max_delay: int = 3600
    enabled: bool = True
    # Done to the routine after it is saved, before the moves.
    then: Literal["", "stop", "switch_off", "delete"] = ""
    ends_at: datetime | None = None
    xfail: str = ""


DAILY_16 = {"kind": "schedule", "cron": "0 16 * * *"}
ONCE_16 = {"kind": "once", "at": _oct(9, 16).timestamp()}

FIRINGS = [
    Firing("a-minute-before-runs-nothing", DAILY_16, (_oct(9, 15, 59),), 0),
    Firing("at-its-time-runs-once", DAILY_16, (_oct(9, 16),), 1),
    Firing("half-an-hour-on-still-once", DAILY_16, (_oct(9, 16), _oct(9, 16, 30)), 1),
    Firing("late-within-its-window-runs", DAILY_16, (_oct(9, 16, 59),), 1),
    Firing("later-than-its-window-is-a-missed-card", DAILY_16, (_oct(9, 17, 1),), 0, missed=True),
    Firing(
        "no-window-a-minute-late-is-missed",
        DAILY_16,
        (_oct(9, 16, 1),),
        0,
        missed=True,
        max_delay=0,
    ),
    Firing("a-wider-window-runs-later", DAILY_16, (_oct(9, 17, 30),), 1, max_delay=7200),
    Firing("next-day-runs-again", DAILY_16, (_oct(9, 16), _oct(9, 20), _oct(10, 16)), 2),
    Firing("three-days-three-runs", DAILY_16, (_oct(9, 16), _oct(10, 16), _oct(11, 16)), 3),
    Firing(
        "a-missed-day-after-a-run-is-a-missed-card",
        DAILY_16,
        (_oct(9, 16), _oct(10, 18)),
        1,
        missed=True,
    ),
    Firing(
        "the-day-after-a-missed-day-runs-again",
        DAILY_16,
        (_oct(9, 16), _oct(10, 18), _oct(11, 16)),
        2,
        missed=None,
    ),
    Firing("saved-off-runs-nothing", DAILY_16, (_oct(9, 16),), 0, enabled=False),
    Firing(
        "switched-off-runs-nothing-and-misses-nothing",
        DAILY_16,
        (_oct(9, 16), _oct(9, 18)),
        0,
        then="switch_off",
    ),
    Firing("stopped-runs-nothing", DAILY_16, (_oct(9, 16),), 0, then="stop"),
    Firing("deleted-runs-nothing", DAILY_16, (_oct(9, 16),), 0, then="delete"),
    Firing("past-its-end-runs-nothing", DAILY_16, (_oct(10, 16),), 0, ends_at=_oct(9, 18)),
    Firing("before-its-end-runs", DAILY_16, (_oct(9, 16),), 1, ends_at=_oct(9, 18)),
    Firing(
        "monday-routine-waits-for-monday",
        {"kind": "schedule", "cron": "0 9 * * 1"},
        (_oct(10, 9), _oct(11, 9)),
        0,
    ),
    Firing(
        "monday-routine-runs-on-monday",
        {"kind": "schedule", "cron": "0 9 * * 1"},
        (_oct(12, 9),),
        1,
    ),
    Firing(
        "kolkata-22-a-minute-before",
        {"kind": "schedule", "cron": "0 22 * * *"},
        (_oct(9, 16, 29),),
        0,
        user="Asia/Kolkata",
    ),
    Firing(
        "kolkata-22-at-1630-utc",
        {"kind": "schedule", "cron": "0 22 * * *"},
        (_oct(9, 16, 30),),
        1,
        user="Asia/Kolkata",
    ),
    Firing(
        "new-york-noon-is-1600-utc",
        {"kind": "schedule", "cron": "0 12 * * *"},
        (_oct(9, 15, 59), _oct(9, 16)),
        1,
        user="America/New_York",
    ),
    Firing(
        "named-zone-runs-on-its-time",
        {"kind": "schedule", "cron": "0 18 * * *", "timezone": "Europe/Berlin"},
        (_oct(9, 16),),
        1,
        user="Asia/Kolkata",
    ),
    Firing("one-off-at-its-moment-runs-once", ONCE_16, (_oct(9, 16), _oct(10, 16)), 1),
    Firing("one-off-before-its-moment-runs-nothing", ONCE_16, (_oct(9, 15, 30),), 0),
    Firing("one-off-runs-however-late", ONCE_16, (_oct(9, 23),), 1),
    Firing("one-off-switched-off-runs-nothing", ONCE_16, (_oct(9, 16),), 0, then="switch_off"),
]


def missed_cards(rpc: Rpc) -> list[Json]:
    return [c for c in rpc.call("execution.list")["cards"] if c["title"].endswith("didn't run")]


@pytest.mark.parametrize("row", [param(row) for row in FIRINGS])
def test_a_scheduled_routine_runs_at_its_time_and_not_before(
    row: Firing, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone(row.user)
    for _ in range(4):
        fake_openai.reply("Nothing new.", when=is_routine_run)
    saved = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "description": "Reviews the pipeline.",
            "instruction": "Review the pipeline and tell me what moved.",
            "trigger": row.trigger,
            "enabled": row.enabled,
            "max_delay_seconds": row.max_delay,
            **({"ends_at": row.ends_at.timestamp()} if row.ends_at else {}),
        },
    )["routine"]
    if row.then == "stop":
        assert rpc.call("routine.stop", {"routine_id": saved["id"]})["accepted"]
    elif row.then == "switch_off":
        assert rpc.call("routine.set", {"routine_id": saved["id"], "enabled": False})["accepted"]
    elif row.then == "delete":
        rpc.call("routine.delete", {"routine_id": saved["id"]})
    for moment in row.moves:
        before = routine_runs()
        clock.now = moment
        # Each move settles: the scheduler's tick has seen it (a due routine moves on) and any
        # run it started has ended.
        until(lambda moment=moment: _ticked(rpc, saved["id"], moment))
        until(lambda: at_rest(rpc.call("task.list")["tasks"]))
        assert routine_runs() >= before
    if row.runs == 0:
        assert quiet_for(0.5, lambda: routine_runs() > 0)
    assert routine_runs() == row.runs
    assert all(is_routine_run(body) for body in fake_openai.requests)
    for body in fake_openai.requests:
        assert "Review the pipeline and tell me what moved." in prompt_sent(body)
    if row.missed is not None:
        assert bool(missed_cards(rpc)) is row.missed, missed_cards(rpc)
    if row.missed:
        [card] = missed_cards(rpc)
        assert "Atlas wasn't running in time to start it" in (card["communication"] or "")
        assert card["needs_you"] is False


def _ticked(rpc: Rpc, routine_id: str, moment: datetime) -> bool:
    """Whether the scheduler has seen `moment`: the routine is no longer due at or before it."""
    listed = [r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id]
    if not listed:
        return True
    [routine] = listed
    due = routine["next_at"]
    return due is None or due > moment.timestamp() or not routine["enabled"]
