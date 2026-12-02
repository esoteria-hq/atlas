"""Incoming work waits for an in-flight cloud computer stop before it can be admitted."""

import asyncio
from pathlib import Path

import pytest

from atlas.machines.broker import Broker, Caller
from atlas.machines.probe import Activity
from atlas.machines.records import Records
from tests.fakes.pretend_fleet import PretendFleet
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio
ROOT = Caller(profile=None)
ALICE = Caller(profile="alice")


class DelayedStopFleet(PretendFleet):
    def __init__(self) -> None:
        super().__init__()
        self.stopping = asyncio.Event()
        self.finish_stop = asyncio.Event()

    async def sleep(self, machine_id: str) -> None:
        self.stopping.set()
        await self.finish_stop.wait()
        await super().sleep(machine_id)


async def test_new_work_waits_until_an_in_flight_stop_is_finished(tmp_path: Path) -> None:
    fleet = DelayedStopFleet()
    broker = Broker(fleet, Records(tmp_path / "machines.json"), fleet.probe, idle=fleet)
    await broker.answer(ROOT, {"op": "create", "profile": "alice"})
    machine_id = next(iter(fleet.machines))
    fleet.boot(machine_id)
    fleet.machines[machine_id].idle_for = 300
    watch = asyncio.create_task(broker.watch())
    await asyncio.wait_for(fleet.stopping.wait(), HANG_GUARD)
    wake = asyncio.create_task(broker.answer(ALICE, {"op": "wake"}))
    try:
        await asyncio.sleep(0.01)
        assert not wake.done(), "Incoming work must not hear ready while stop is in flight."
    finally:
        fleet.finish_stop.set()
        await watch
        answer = await wake
    assert answer["state"] == "starting"
    assert fleet.started == [machine_id]


class NewlyBusyFleet(PretendFleet):
    async def probe(self, address: str, key: str) -> Activity | None:
        observed = await super().probe(address, key)
        for machine in self.machines.values():
            if machine.address == address:
                machine.idle_for = 0
        return observed


async def test_work_starting_after_the_idle_probe_cancels_shutdown(tmp_path: Path) -> None:
    fleet = NewlyBusyFleet()
    broker = Broker(fleet, Records(tmp_path / "machines.json"), fleet.probe, idle=fleet)
    await broker.answer(ROOT, {"op": "create", "profile": "alice"})
    machine_id = next(iter(fleet.machines))
    fleet.boot(machine_id)
    fleet.machines[machine_id].idle_for = 300

    await broker.watch()

    assert fleet.slept == []
    assert fleet.machines[machine_id].state == "running"


class LaggingStateFleet(PretendFleet):
    async def sleep(self, machine_id: str) -> None:
        self.slept.append(machine_id)


async def test_pending_stop_survives_restart_and_stale_running_state(tmp_path: Path) -> None:
    fleet = LaggingStateFleet()
    records = tmp_path / "machines.json"
    before = Broker(fleet, Records(records), fleet.probe, idle=fleet)
    await before.answer(ROOT, {"op": "create", "profile": "alice"})
    machine_id = next(iter(fleet.machines))
    fleet.boot(machine_id)
    fleet.machines[machine_id].idle_for = 300
    await before.watch()

    after = Broker(fleet, Records(records), fleet.probe, idle=fleet)
    assert (await after.answer(ALICE, {"op": "wake"}))["state"] == "starting"
    assert fleet.machines[machine_id].sleeping is True
    fleet.stop_all()
    assert (await after.answer(ALICE, {"op": "wake"}))["state"] == "starting"
    fleet.boot(machine_id)
    assert (await after.answer(ALICE, {"op": "wake"}))["state"] == "ready"
    assert fleet.machines[machine_id].sleeping is False
    assert fleet.started == [machine_id]


class FailedPreparationFleet(PretendFleet):
    async def prepare(self, address: str, key: str, idle_for: float) -> bool:
        await super().prepare(address, key, idle_for)
        return False


async def test_an_unconfirmed_preparation_never_stops_and_a_wake_releases_it(
    tmp_path: Path,
) -> None:
    fleet = FailedPreparationFleet()
    broker = Broker(fleet, Records(tmp_path / "machines.json"), fleet.probe, idle=fleet)
    await broker.answer(ROOT, {"op": "create", "profile": "alice"})
    machine_id = next(iter(fleet.machines))
    fleet.boot(machine_id)
    fleet.machines[machine_id].idle_for = 300

    await broker.watch()
    assert fleet.slept == []
    assert (await broker.answer(ALICE, {"op": "wake"}))["state"] == "ready"
    assert fleet.machines[machine_id].sleeping is False
    assert fleet.started == []


class FailedStopFleet(PretendFleet):
    async def sleep(self, machine_id: str) -> None:
        if not self.slept:
            self.slept.append(machine_id)
            raise OSError("AWS response lost")
        await super().sleep(machine_id)


async def test_a_lost_stop_response_does_not_release_work_after_broker_restart(
    tmp_path: Path,
) -> None:
    fleet = FailedStopFleet()
    records = tmp_path / "machines.json"
    before = Broker(fleet, Records(records), fleet.probe, idle=fleet)
    await before.answer(ROOT, {"op": "create", "profile": "alice"})
    machine_id = next(iter(fleet.machines))
    fleet.boot(machine_id)
    fleet.machines[machine_id].idle_for = 300
    with pytest.raises(OSError, match="AWS response lost"):
        await before.watch()

    after = Broker(fleet, Records(records), fleet.probe, idle=fleet)
    assert (await after.answer(ALICE, {"op": "wake"}))["state"] == "starting"
    assert fleet.machines[machine_id].sleeping is True
    assert (await after.answer(ALICE, {"op": "wake"}))["state"] == "starting"
    fleet.boot(machine_id)
    assert (await after.answer(ALICE, {"op": "wake"}))["state"] == "ready"
