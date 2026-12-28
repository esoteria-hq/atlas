"""A cloud computer that is on but whose service has stopped answering heals itself."""

import calendar
from pathlib import Path

import pytest

from atlas.machines.broker import Broker, Caller
from atlas.machines.records import Records
from tests.fakes.pretend_fleet import PretendFleet

pytestmark = pytest.mark.anyio

ROOT = Caller(profile=None)
ALICE = Caller(profile="alice")
STARTING = {"state": "starting", "reason": ""}
READY = {"state": "ready", "reason": ""}
RESTARTING = {
    "state": "starting",
    "reason": "Your cloud computer stopped answering, so Atlas is restarting it. "
    "Saved files remain; anything unsaved on it may be lost.",
}
STARTING_FRESH = {
    "state": "starting",
    "reason": "Your cloud computer still wasn't answering after a restart, so Atlas is "
    "starting it fresh. Saved files remain.",
}
GIVEN_UP = {
    "state": "unavailable",
    "reason": "Your cloud computer isn't answering, even after Atlas restarted it twice. "
    "Atlas tries it again in half an hour, and works without it until then.",
}


class Clock:
    def __init__(self) -> None:
        self.now = float(calendar.timegm((2026, 10, 1, 9, 0, 0)))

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
    return Broker(fleet, Records(tmp_path / "machines.json"), fleet.probe, idle=fleet, clock=clock)


async def hung_machine(broker: Broker, fleet: PretendFleet) -> str:
    await broker.answer(ROOT, {"op": "create", "profile": "alice"})
    machine_id = next(iter(fleet.machines))
    fleet.boot(machine_id)
    fleet.machines[machine_id].service_up = False
    return machine_id


async def test_a_machine_silent_for_five_minutes_is_restarted_and_the_rep_told(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await hung_machine(broker, fleet)

    first = await broker.answer(ALICE, {"op": "wake"})
    clock.now += 299
    still = await broker.answer(ALICE, {"op": "wake"})
    clock.now += 2
    restarting = await broker.answer(ALICE, {"op": "wake"})

    assert (first, still, restarting) == (STARTING, STARTING, RESTARTING)
    assert fleet.rebooted == [machine_id]


async def test_the_watch_restarts_a_silent_machine_nobody_is_waking(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await hung_machine(broker, fleet)

    for _ in range(6):
        await broker.watch()
        clock.now += 60

    assert fleet.rebooted == [machine_id]
    assert fleet.slept == []


async def test_a_machine_that_answers_again_starts_its_silence_over(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await hung_machine(broker, fleet)

    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 200
    fleet.machines[machine_id].service_up = True
    answered = await broker.answer(ALICE, {"op": "wake"})
    fleet.machines[machine_id].service_up = False
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 200
    later = await broker.answer(ALICE, {"op": "wake"})

    assert (answered, later) == (READY, STARTING)
    assert fleet.rebooted == []


async def test_still_silent_after_its_restart_it_is_turned_off_and_started_fresh(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await hung_machine(broker, fleet)
    fleet.reboot_heals = False

    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    fresh = await broker.answer(ALICE, {"op": "wake"})
    stopped = fleet.machines[machine_id].state
    clock.now += 60
    started = await broker.answer(ALICE, {"op": "wake"})

    assert fresh == STARTING_FRESH
    assert stopped == "stopped"
    assert started == STARTING
    assert fleet.started == [machine_id]


async def test_silent_after_a_fresh_start_too_is_given_up_on_for_half_an_hour(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await hung_machine(broker, fleet)
    fleet.reboot_heals = False

    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    await broker.answer(ALICE, {"op": "wake"})
    await broker.answer(ALICE, {"op": "wake"})
    fleet.boot(machine_id)
    fleet.machines[machine_id].service_up = False
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    gave_up = await broker.answer(ALICE, {"op": "wake"})

    assert gave_up == GIVEN_UP
    assert fleet.rebooted == [machine_id]
    assert fleet.machines[machine_id].state == "stopped"


async def test_a_fresh_start_much_later_gets_its_own_five_minutes(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await hung_machine(broker, fleet)
    fleet.reboot_heals = False
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 600
    await broker.answer(ALICE, {"op": "wake"})
    fleet.boot(machine_id)
    fleet.machines[machine_id].service_up = False

    booting = await broker.answer(ALICE, {"op": "wake"})

    assert booting == STARTING


async def test_recreating_a_given_up_machine_clears_prior_silence_state(
    broker: Broker, fleet: PretendFleet, clock: Clock
) -> None:
    machine_id = await hung_machine(broker, fleet)
    fleet.reboot_heals = False

    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    await broker.answer(ALICE, {"op": "wake"})
    await broker.answer(ALICE, {"op": "wake"})
    fleet.boot(machine_id)
    fleet.machines[machine_id].service_up = False
    await broker.answer(ALICE, {"op": "wake"})
    clock.now += 301
    assert await broker.answer(ALICE, {"op": "wake"}) == GIVEN_UP

    assert await broker.answer(ROOT, {"op": "delete", "profile": "alice"}) == {"deleted": True}
    await broker.answer(ROOT, {"op": "create", "profile": "alice"})
    new_machine = list(fleet.machines)[-1]
    fleet.boot(new_machine)

    assert await broker.answer(ALICE, {"op": "wake"}) == READY
