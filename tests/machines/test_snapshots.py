"""A broken cloud computer disk loses at most a short stretch of the user's work."""

import calendar
from pathlib import Path

import pytest

from atlas.machines.broker import Broker, Caller
from atlas.machines.records import Records
from tests.fakes.pretend_fleet import PretendFleet

pytestmark = pytest.mark.anyio

ROOT = Caller(profile=None)
DAY = 24 * 3600.0


def utc(month: int, day: int, hour: int) -> float:
    """That hour of 2026, UTC, in epoch seconds."""
    return float(calendar.timegm((2026, month, day, hour, 0, 0)))


class Clock:
    def __init__(self) -> None:
        self.now = utc(10, 1, 9)

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def fleet(clock: Clock) -> PretendFleet:
    return PretendFleet(clock)


@pytest.fixture
def broker(fleet: PretendFleet, clock: Clock, tmp_path: Path) -> Broker:
    return Broker(fleet, Records(tmp_path / "machines.json"), fleet.probe, idle=fleet, clock=clock)


async def awake(broker: Broker, fleet: PretendFleet, profile: str = "alice") -> str:
    await broker.answer(ROOT, {"op": "create", "profile": profile})
    machine_id = next(i for i, machine in fleet.machines.items() if machine.profile == profile)
    fleet.boot(machine_id)
    return machine_id


async def minutes_pass(broker: Broker, clock: Clock, minutes: int) -> None:
    for _ in range(minutes):
        clock.now += 60
        await broker.watch()


async def test_an_awake_machine_is_snapshotted_every_15_minutes(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)

    await minutes_pass(broker, clock, 14)
    before_15 = list(fleet.snapshotted)
    await minutes_pass(broker, clock, 46)

    assert before_15 == []
    assert fleet.snapshotted == [machine_id] * 4


async def test_a_machine_is_snapshotted_once_as_it_goes_to_sleep(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)
    fleet.machines[machine_id].idle_for = 5 * 60

    await minutes_pass(broker, clock, 2)
    asleep = fleet.machines[machine_id].state
    await minutes_pass(broker, clock, 60)

    assert asleep == "stopped"
    assert fleet.snapshotted == [machine_id]


async def test_a_machine_put_to_sleep_by_root_is_snapshotted_too(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)

    await broker.answer(ROOT, {"op": "sleep", "profile": "alice"})
    await minutes_pass(broker, clock, 30)

    assert fleet.snapshotted == [machine_id]


async def test_a_woken_machine_waits_its_interval_before_the_next_snapshot(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)
    await broker.answer(ROOT, {"op": "sleep", "profile": "alice"})
    await minutes_pass(broker, clock, 120)

    await broker.answer(ROOT, {"op": "wake", "profile": "alice"})
    fleet.boot(machine_id)
    await minutes_pass(broker, clock, 14)
    before_15 = len(fleet.snapshotted)
    await minutes_pass(broker, clock, 1)

    assert (before_15, len(fleet.snapshotted)) == (1, 2)


async def test_snapshots_older_than_7_days_are_removed_as_a_new_one_is_taken(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)
    fleet.take_snapshot("alice", "i-retired", clock.now - 8 * DAY)
    fleet.take_snapshot("alice", "i-retired", clock.now - 6 * DAY)
    fleet.take_snapshot("bob", "i-bobs", clock.now - 8 * DAY)

    await minutes_pass(broker, clock, 15)

    assert [(taken.profile, taken.taken_at) for taken in fleet.snapshots] == [
        ("alice", clock.now - 15 * 60 - 6 * DAY),
        ("bob", clock.now - 15 * 60 - 8 * DAY),
        ("alice", clock.now),
    ]
    assert fleet.snapshotted[-1] == machine_id


async def test_a_refused_snapshot_neither_keeps_a_machine_awake_nor_is_forgotten(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)
    fleet.snapshot_error = RuntimeError("SnapshotLimitExceeded")
    await minutes_pass(broker, clock, 15)
    fleet.machines[machine_id].idle_for = 5 * 60

    await minutes_pass(broker, clock, 2)
    asleep = fleet.machines[machine_id].state
    fleet.snapshot_error = None
    await minutes_pass(broker, clock, 15)

    assert asleep == "stopped"
    assert fleet.snapshotted == [machine_id]


async def test_a_refused_sleep_snapshot_is_asked_for_again_a_full_interval_later(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)
    fleet.machines[machine_id].idle_for = 5 * 60
    fleet.snapshot_error = RuntimeError("RequestLimitExceeded")
    await minutes_pass(broker, clock, 2)
    refused = fleet.snapshot_asks

    await minutes_pass(broker, clock, 14)
    before_the_interval = fleet.snapshot_asks
    fleet.snapshot_error = None
    await minutes_pass(broker, clock, 1)

    assert fleet.machines[machine_id].state == "stopped"
    assert (refused, before_the_interval) == (1, 1)
    assert fleet.snapshotted == [machine_id]


async def test_the_interval_and_retention_are_the_servers_to_set(
    fleet: PretendFleet, clock: Clock, tmp_path: Path
) -> None:
    broker = Broker(
        fleet,
        Records(tmp_path / "machines.json"),
        fleet.probe,
        idle=fleet,
        clock=clock,
        snapshot_every=30 * 60,
        snapshot_keep=DAY,
    )
    await awake(broker, fleet)
    fleet.take_snapshot("alice", "i-retired", clock.now - 2 * DAY)

    await minutes_pass(broker, clock, 60)

    assert [taken.taken_at for taken in fleet.snapshots] == [
        clock.now - 30 * 60,
        clock.now,
    ]


async def test_a_restarted_broker_keeps_the_interval_and_the_sleep_snapshot(
    broker: Broker, fleet: PretendFleet, clock: Clock, tmp_path: Path
) -> None:
    machine_id = await awake(broker, fleet)
    await minutes_pass(broker, clock, 10)

    def restarted() -> Broker:
        records = Records(tmp_path / "machines.json")
        return Broker(fleet, records, fleet.probe, idle=fleet, clock=clock)

    broker = restarted()
    await minutes_pass(broker, clock, 5)
    on_time = list(fleet.snapshotted)
    await minutes_pass(broker, clock, 3)
    await fleet.sleep(machine_id)
    await minutes_pass(restarted(), clock, 1)

    assert on_time == [machine_id]
    assert fleet.snapshotted == [machine_id] * 2


async def test_a_machine_asleep_for_days_keeps_its_last_snapshot_until_a_newer_one_completes(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    await awake(broker, fleet)
    start = clock.now
    fleet.take_snapshot("alice", "i-retired", start - 10 * DAY)
    fleet.new_snapshot_state = "pending"

    await minutes_pass(broker, clock, 15)
    while_pending = [taken.taken_at for taken in fleet.snapshots]
    fleet.snapshots[-1].state = "error"
    await minutes_pass(broker, clock, 15)
    after_an_error = [(taken.taken_at, taken.state) for taken in fleet.snapshots]
    fleet.snapshots[-1].state = "completed"
    await minutes_pass(broker, clock, 15)

    assert while_pending == [start - 10 * DAY, start + 15 * 60]
    assert after_an_error == [(start - 10 * DAY, "completed"), (start + 30 * 60, "pending")]
    assert [taken.taken_at for taken in fleet.snapshots] == [start + 30 * 60, start + 45 * 60]


async def test_a_refused_snapshot_is_asked_for_again_a_full_interval_later(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)
    fleet.snapshot_error = RuntimeError("RequestLimitExceeded")
    await minutes_pass(broker, clock, 15)
    fleet.snapshot_error = None

    await minutes_pass(broker, clock, 14)
    before_the_interval = list(fleet.snapshotted)
    await minutes_pass(broker, clock, 1)

    assert before_the_interval == []
    assert fleet.snapshotted == [machine_id]


async def test_older_than_a_day_only_the_newest_completed_snapshot_of_each_day_is_kept(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    await awake(broker, fleet)
    assert clock.now == utc(10, 1, 9)
    older_than_their_days_newest = [utc(9, 28, 8), utc(9, 30, 3)]
    their_days_newest = [utc(9, 28, 10), utc(9, 29, 17)]
    within_a_day = [utc(9, 30, 13), utc(9, 30, 14), utc(10, 1, 8)]
    for at in sorted([*older_than_their_days_newest, *their_days_newest, *within_a_day]):
        fleet.take_snapshot("alice", "i-old", at)
    fleet.take_snapshot("alice", "i-old", utc(9, 28, 11), state="error")

    await minutes_pass(broker, clock, 15)

    assert [taken.taken_at for taken in fleet.snapshots] == [
        *their_days_newest,
        *within_a_day,
        clock.now,
    ]


async def test_a_woken_machine_whose_sleep_snapshot_failed_is_snapshotted_soon(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake(broker, fleet)
    fleet.snapshot_error = RuntimeError("SnapshotLimitExceeded")
    await broker.answer(ROOT, {"op": "sleep", "profile": "alice"})
    await minutes_pass(broker, clock, 60)

    await broker.answer(ROOT, {"op": "wake", "profile": "alice"})
    fleet.boot(machine_id)
    fleet.snapshot_error = None
    await minutes_pass(broker, clock, 1)

    assert fleet.snapshotted == [machine_id]


async def test_snapshots_are_capped_at_snapshot_max_count_keeping_daily_and_newest(
    fleet: PretendFleet, clock: Clock, tmp_path: Path
) -> None:
    broker = Broker(
        fleet,
        Records(tmp_path / "machines.json"),
        fleet.probe,
        idle=fleet,
        clock=clock,
        snapshot_max_count=8,
    )
    await awake(broker, fleet)
    daily = [utc(9, 28, 12), utc(9, 29, 12), utc(9, 30, 6)]
    same_day = [clock.now - (20 - i) * 600 for i in range(20)]
    for at in sorted([*daily, *same_day]):
        fleet.take_snapshot("alice", "i-old", at)

    await minutes_pass(broker, clock, 15)

    kept = [taken.taken_at for taken in fleet.snapshots]
    assert len(kept) == 8
    # Keeps all 3 prior-day daily snapshots, the newest snapshot, and the 4 next-newest recent.
    assert kept == [*daily, *same_day[-4:], clock.now]


async def test_default_snapshot_cap_stops_unbounded_same_day_growth(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    await awake(broker, fleet)
    for i in range(40):
        fleet.take_snapshot("alice", "i-old", clock.now - (40 - i) * 300)

    await minutes_pass(broker, clock, 15)

    assert len(fleet.snapshots) == 12
    assert fleet.snapshots[-1].taken_at == clock.now
