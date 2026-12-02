"""A cloud computer sleeps when idle: the broker watches every minute, puts a machine nothing has
used for 5 minutes to sleep, counts each machine's awake hours by month, and past its month's
hours (200, here 2 to keep the tests short) puts it to sleep and refuses to wake it, telling the
rep why."""

import asyncio
import calendar
from pathlib import Path

import pytest

from atlas.machines.broker import Broker, Caller
from atlas.machines.records import Records
from tests.fakes.pretend_fleet import PretendFleet
from tests.machines.test_hibernation import HibernationPeer
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

ROOT = Caller(profile=None)
ALICE = Caller(profile="alice")
OCTOBER_1 = calendar.timegm((2026, 10, 1, 9, 0, 0))
HOURS = 2
OUT_OF_HOURS = {
    "state": "out_of_hours",
    "reason": "The cloud computer has used its 2 hours for this month, so it can't wake until "
    "the month is over.",
}


class Clock:
    def __init__(self) -> None:
        self.now = float(OCTOBER_1)

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def fleet() -> PretendFleet:
    return PretendFleet()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def broker(fleet: PretendFleet, clock: Clock, tmp_path: Path) -> Broker:
    records = Records(tmp_path / "machines.json")
    return Broker(fleet, records, fleet.probe, idle=fleet, clock=clock, awake_hours=HOURS)


async def awake_alice(broker: Broker, fleet: PretendFleet) -> str:
    await broker.answer(ROOT, {"op": "create", "profile": "alice"})
    machine_id = next(iter(fleet.machines))
    fleet.boot(machine_id)
    return machine_id


async def minutes_pass(broker: Broker, clock: Clock, minutes: int) -> None:
    """The broker's watch, once a minute."""
    for _ in range(minutes):
        clock.now += 60
        await broker.watch()


async def test_a_machine_nothing_used_for_5_minutes_sleeps(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake_alice(broker, fleet)
    fleet.machines[machine_id].idle_for = 4 * 60

    await minutes_pass(broker, clock, 1)
    awake_at_14 = fleet.machines[machine_id].state
    fleet.machines[machine_id].idle_for = 5 * 60
    await minutes_pass(broker, clock, 1)

    assert awake_at_14 == "running"
    assert fleet.slept == [machine_id]


class SlowSavingFleet(PretendFleet):
    """The service's first preparation closes admission, then its browsers' save outlasts the
    broker's wait, so the broker hears nothing back."""

    def __init__(self) -> None:
        super().__init__()
        self.preparations = 0

    async def prepare(self, address: str, key: str, idle_for: float) -> bool:
        self.preparations += 1
        prepared = await super().prepare(address, key, idle_for)
        return prepared and self.preparations > 1


async def test_a_machine_whose_first_preparation_went_unanswered_still_sleeps(
    clock: Clock, tmp_path: Path
) -> None:
    fleet = SlowSavingFleet()
    broker = Broker(
        fleet, Records(tmp_path / "machines.json"), fleet.probe, idle=fleet, clock=clock
    )
    machine_id = await awake_alice(broker, fleet)
    fleet.machines[machine_id].idle_for = 5 * 60

    await minutes_pass(broker, clock, 1)
    awake_after_the_first = fleet.machines[machine_id].state
    await minutes_pass(broker, clock, 1)

    assert awake_after_the_first == "running"
    assert fleet.slept == [machine_id]


async def test_a_machine_in_use_stays_awake(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake_alice(broker, fleet)
    fleet.machines[machine_id].idle_for = 0.0

    await minutes_pass(broker, clock, 90)

    assert fleet.slept == []


async def test_an_unanswered_service_is_not_proof_that_the_machine_is_idle(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake_alice(broker, fleet)
    fleet.machines[machine_id].service_up = False

    await minutes_pass(broker, clock, 6)

    assert fleet.slept == []


async def test_awake_hours_are_counted_by_month_and_listed_for_admins(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake_alice(broker, fleet)

    await minutes_pass(broker, clock, 90)
    fleet.machines[machine_id].state = "stopped"
    await minutes_pass(broker, clock, 60)

    listed = await broker.answer(ROOT, {"op": "list"})
    assert listed["machines"][0]["awake_hours"] == 1.5


async def test_past_its_hours_in_a_month_a_wake_is_refused_with_a_plain_reason(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake_alice(broker, fleet)
    await minutes_pass(broker, clock, HOURS * 60 + 1)
    fleet.machines[machine_id].state = "stopped"
    fleet.started.clear()

    assert await broker.answer(ALICE, {"op": "wake"}) == OUT_OF_HOURS
    assert fleet.started == []


async def test_a_machine_past_its_hours_is_put_to_sleep_even_in_use(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake_alice(broker, fleet)
    fleet.machines[machine_id].idle_for = 0.0

    await minutes_pass(broker, clock, HOURS * 60 + 1)

    assert fleet.slept == [machine_id]


async def test_a_new_month_wakes_it_again(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake_alice(broker, fleet)
    await minutes_pass(broker, clock, HOURS * 60 + 1)
    fleet.machines[machine_id].state = "stopped"
    clock.now = calendar.timegm((2026, 11, 1, 0, 0, 1))

    assert (await broker.answer(ALICE, {"op": "wake"}))["state"] == "starting"


async def follow(broker: Broker, seen: str = "") -> "asyncio.Task[dict[str, object]]":
    """Alice's engine asks to follow, having last heard `seen`, and the broker has its ask
    before anything else runs."""
    following = asyncio.create_task(broker.answer(ALICE, {"op": "follow", "seen": seen}))
    await asyncio.sleep(0)
    return following


async def settled() -> None:
    """Every follow already answered has run to its end."""
    for _ in range(5):
        await asyncio.sleep(0)


def stage(answer: dict[str, object]) -> dict[str, object]:
    """What a follow's answer says of the machine, without the stamp it is heard by."""
    return {"state": answer["state"], "reason": answer["reason"]}


async def test_the_profile_following_hears_each_sleep_the_watch_decides_as_it_decides_it(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    """A profile's engine keeps a `follow` asked; the watch's idle sleep answers it then, and a
    stop past the month's hours answers out of hours, as a wake or a status read would say."""
    machine_id = await awake_alice(broker, fleet)
    following = await follow(broker)
    fleet.machines[machine_id].idle_for = 4 * 60
    await minutes_pass(broker, clock, 1)
    await settled()
    told_while_in_use = following.done()
    fleet.machines[machine_id].idle_for = 5 * 60
    await minutes_pass(broker, clock, 1)
    idle = await asyncio.wait_for(following, HANG_GUARD)

    assert await broker.answer(ALICE, {"op": "wake"}) == {"state": "starting", "reason": ""}
    fleet.boot(machine_id)
    fleet.machines[machine_id].idle_for = 0.0
    following = await follow(broker, str(idle["stamp"]))
    await minutes_pass(broker, clock, HOURS * 60 + 1)
    ceiling = await asyncio.wait_for(following, HANG_GUARD)

    assert not told_while_in_use
    assert stage(idle) == {"state": "sleeping", "reason": ""}
    assert stage(ceiling) == OUT_OF_HOURS
    assert await broker.answer(ALICE, {"op": "status"}) == OUT_OF_HOURS
    assert fleet.slept == [machine_id, machine_id]


class RefusingFleet(PretendFleet):
    """AWS refuses the first stop, as it may (throttling); the next goes through."""

    def __init__(self) -> None:
        super().__init__()
        self.refusals = 1

    async def sleep(self, machine_id: str) -> None:
        if self.refusals:
            self.refusals -= 1
            raise RuntimeError("AWS refused the stop")
        await super().sleep(machine_id)


async def test_a_sleep_is_told_only_once_its_stop_went_through(
    clock: Clock, tmp_path: Path
) -> None:
    fleet = RefusingFleet()
    broker = Broker(
        fleet, Records(tmp_path / "machines.json"), fleet.probe, idle=fleet, clock=clock
    )
    machine_id = await awake_alice(broker, fleet)
    following = await follow(broker)
    fleet.machines[machine_id].idle_for = 5 * 60

    with pytest.raises(RuntimeError):
        await minutes_pass(broker, clock, 1)
    await settled()
    told_while_awake = following.done()
    await minutes_pass(broker, clock, 1)

    assert not told_while_awake
    assert stage(await asyncio.wait_for(following, HANG_GUARD)) == {
        "state": "sleeping",
        "reason": "",
    }
    assert fleet.slept == [machine_id]


async def test_a_sleep_decided_between_two_follows_is_heard_by_the_next(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    """The engine was between asks (or restarting) as the watch slept the machine: its next
    follow, naming the last stamp it heard (none after a restart), is answered at once; one
    naming the stamp it heard waits, and so does one after a wake, which said newer."""
    machine_id = await awake_alice(broker, fleet)
    fleet.machines[machine_id].idle_for = 5 * 60
    await minutes_pass(broker, clock, 1)

    after_a_restart = await asyncio.wait_for(await follow(broker), HANG_GUARD)
    heard_it = await follow(broker, str(after_a_restart["stamp"]))
    await settled()
    waits_when_heard = not heard_it.done()
    heard_it.cancel()
    late = await asyncio.wait_for(await follow(broker, "an-old-stamp"), HANG_GUARD)
    await broker.answer(ALICE, {"op": "wake"})
    after_a_wake = await follow(broker)
    await settled()
    waits_after_a_wake = not after_a_wake.done()
    after_a_wake.cancel()

    assert stage(after_a_restart) == {"state": "sleeping", "reason": ""}
    assert late == after_a_restart
    assert waits_when_heard
    assert waits_after_a_wake


async def test_a_profile_holds_one_follow_the_newest(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await awake_alice(broker, fleet)
    first = await follow(broker)
    second = await follow(broker)
    fleet.machines[machine_id].idle_for = 5 * 60
    await minutes_pass(broker, clock, 1)
    await settled()

    assert first.cancelled()
    assert stage(await asyncio.wait_for(second, HANG_GUARD))["state"] == "sleeping"


class SlowToStopPeer(HibernationPeer):
    """AWS has taken the hibernation, and still says the machine is running."""

    async def hibernate(self, machine_id: str) -> None:
        self.hibernated.append(machine_id)


async def test_a_hibernation_is_told_as_a_status_read_then_says_it(
    clock: Clock, tmp_path: Path
) -> None:
    fleet = SlowToStopPeer()
    broker = Broker(
        fleet, Records(tmp_path / "machines.json"), fleet.probe, idle=fleet, clock=clock
    )
    machine_id = await awake_alice(broker, fleet)
    following = await follow(broker)
    fleet.machines[machine_id].idle_for = 5 * 60
    await minutes_pass(broker, clock, 1)
    told = await asyncio.wait_for(following, HANG_GUARD)

    assert fleet.hibernated == [machine_id]
    assert stage(told) == {"state": "sleeping", "reason": ""}
    assert await broker.answer(ALICE, {"op": "status"}) == stage(told)


async def test_a_broker_that_was_down_retains_uncertain_time_it_missed(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    await awake_alice(broker, fleet)
    await minutes_pass(broker, clock, 1)

    clock.now += 6 * 3600  # the broker was down; nobody saw whether the machine was awake
    await broker.watch()

    listed = await broker.answer(ROOT, {"op": "list"})
    assert listed["machines"][0]["awake_hours"] == 6.0
    assert listed["machines"][0]["runtime_uncertain"] is True


async def test_broker_restart_keeps_the_running_interval(
    fleet: PretendFleet, clock: Clock, tmp_path: Path
) -> None:
    file = tmp_path / "persistent-machines.json"
    original = Broker(fleet, Records(file), fleet.probe, idle=fleet, clock=clock, awake_hours=20)
    await awake_alice(original, fleet)
    await original.watch()
    clock.now += 6 * 3600
    restarted = Broker(fleet, Records(file), fleet.probe, idle=fleet, clock=clock, awake_hours=20)
    await restarted.watch()
    listed = await restarted.answer(ROOT, {"op": "list"})
    assert listed["machines"][0]["awake_hours"] == 6.0
