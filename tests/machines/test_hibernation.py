"""Hibernation capability, operation identity and readiness cross the public broker boundary."""

from pathlib import Path

import pytest

from atlas.machines.broker import Broker, Caller
from atlas.machines.fleet import NewMachine
from atlas.machines.records import Records
from tests.fakes.pretend_fleet import PretendFleet

pytestmark = pytest.mark.anyio


class HibernationPeer(PretendFleet):
    def __init__(self) -> None:
        super().__init__()
        self.identity = ""
        self.phase = "reconciling"
        self.restore = "memory"
        self.hibernate_enabled = True
        self.hibernated: list[str] = []

    async def create(self, profile: str, *, token: str = "") -> NewMachine:
        machine = await super().create(profile, token=token)
        return NewMachine(machine.machine_id, machine.address, self.hibernate_enabled)

    async def hibernate(self, machine_id: str) -> None:
        self.hibernated.append(machine_id)
        self.stop_all()

    async def prepare_hibernation(
        self, address: str, key: str, idle_for: float, identity: str
    ) -> bool:
        self.identity = identity
        return await self.prepare(address, key, idle_for)

    async def recover(self, address: str, key: str) -> dict[str, object] | None:
        return {
            "operation_id": self.identity,
            "phase": self.phase,
            "restore": self.restore,
            "reason": "Checking tasks",
        }


async def test_memory_wake_never_reports_ready_before_authority_reconciliation(
    tmp_path: Path,
) -> None:
    fleet = HibernationPeer()
    file = tmp_path / "records.json"
    root, alice = Caller(None), Caller("alice")
    broker = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    await broker.answer(root, {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    fleet.machines["i-0001"].idle_for = 300
    await broker.watch()
    assert fleet.hibernated == ["i-0001"]
    assert fleet.slept == []
    assert (await broker.answer(alice, {"op": "status"}))["state"] == "sleeping"
    assert fleet.started == []
    restarted = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    assert (await restarted.answer(alice, {"op": "wake"}))["state"] == "starting"
    fleet.boot("i-0001")
    recovery = await restarted.answer(alice, {"op": "wake"})
    assert recovery["state"] == "recovering"
    assert recovery["recovery_id"] == fleet.identity
    fleet.phase = "awake"
    fleet.machines["i-0001"].sleeping = False
    assert (await restarted.answer(alice, {"op": "wake"}))["state"] == "ready"


@pytest.mark.parametrize("phase", ["updating", "reconciling"])
async def test_idle_watch_cannot_resuspend_a_computer_recovering_from_confirmed_sleep(
    tmp_path: Path, phase: str
) -> None:
    fleet = HibernationPeer()
    file = tmp_path / "records.json"
    broker = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    await broker.answer(Caller(None), {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    fleet.machines["i-0001"].idle_for = 300
    await broker.watch()
    resumed = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    assert (await resumed.answer(Caller("alice"), {"op": "wake"}))["state"] == "starting"
    fleet.boot("i-0001")
    fleet.machines["i-0001"].idle_for = 300
    fleet.machines["i-0001"].sleeping = True
    fleet.phase = phase
    await resumed.watch()
    assert fleet.hibernated == ["i-0001"]
    assert (await resumed.answer(Caller("alice"), {"op": "wake"}))["state"] in {
        "updating",
        "recovering",
    }
    fleet.phase = "awake"
    fleet.machines["i-0001"].sleeping = False
    assert (await resumed.answer(Caller("alice"), {"op": "wake"}))["state"] == "ready"
    await resumed.watch()
    assert fleet.hibernated == ["i-0001", "i-0001"]


@pytest.mark.parametrize("hibernate", [True, False])
async def test_guard_crash_requires_current_authority_without_a_previous_sleep(
    tmp_path: Path,
    hibernate: bool,
) -> None:
    fleet = HibernationPeer()
    fleet.hibernate_enabled = hibernate
    broker = Broker(fleet, Records(tmp_path / "records.json"), fleet.probe, idle=fleet)
    await broker.answer(Caller(None), {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    fleet.machines["i-0001"].sleeping = True
    fleet.identity, fleet.restore = "d" * 32, "cold"
    answer = await broker.answer(Caller("alice"), {"op": "wake"})
    assert answer["state"] == "recovering"
    assert answer["recovery_id"] == fleet.identity
    fleet.phase = "failed"
    assert (await broker.answer(Caller("alice"), {"op": "wake"}))["state"] == "unavailable"


class DeclinedHibernation(HibernationPeer):
    async def prepare_hibernation(
        self, address: str, key: str, idle_for: float, identity: str
    ) -> bool:
        return False

    async def recover(self, address: str, key: str) -> dict[str, object]:
        return {"released": True}


async def test_allowance_stop_after_declined_hibernation_does_not_require_lost_memory(
    tmp_path: Path,
) -> None:
    fleet = DeclinedHibernation()
    file = tmp_path / "records.json"
    broker = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    await broker.answer(Caller(None), {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    fleet.machines["i-0001"].idle_for = 300
    await broker.watch()
    assert fleet.slept == [] and fleet.hibernated == []
    capped = Broker(fleet, Records(file), fleet.probe, idle=fleet, awake_hours=0)
    await capped.watch()
    assert fleet.slept == ["i-0001"] and fleet.hibernated == []
    restored = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    assert (await restored.answer(Caller("alice"), {"op": "wake"}))["state"] == "starting"
    fleet.boot("i-0001")
    assert (await restored.answer(Caller("alice"), {"op": "wake"}))["state"] == "ready"


class ColdRecoveryPeer(HibernationPeer):
    async def prepare_hibernation(
        self, address: str, key: str, idle_for: float, identity: str
    ) -> bool:
        return False


async def test_idle_watch_preserves_unadopted_cold_recovery_authority(tmp_path: Path) -> None:
    fleet = ColdRecoveryPeer()
    file = tmp_path / "records.json"
    broker = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    await broker.answer(Caller(None), {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    fleet.machines["i-0001"].sleeping = True
    fleet.machines["i-0001"].idle_for = 300
    fleet.identity, fleet.restore = "d" * 32, "cold"
    await broker.watch()
    restarted = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    answer = await restarted.answer(Caller("alice"), {"op": "wake"})
    assert answer["state"] == "recovering", answer
    assert answer["recovery_id"] == "d" * 32
    assert fleet.slept == [] and fleet.hibernated == []


async def test_deleting_a_hibernated_profile_clears_sleep_confirmed_for_recreated_machine(
    tmp_path: Path,
) -> None:
    fleet = HibernationPeer()
    file = tmp_path / "records.json"
    records = Records(file)
    broker = Broker(fleet, records, fleet.probe, idle=fleet)
    root = Caller(None)
    await broker.answer(root, {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    fleet.machines["i-0001"].idle_for = 300
    await broker.watch()
    assert records.sleep_confirmed("alice") is True

    assert await broker.answer(root, {"op": "delete", "profile": "alice"}) == {"deleted": True}
    assert records.sleep_confirmed("alice") is False
    assert Records(file).sleep_confirmed("alice") is False

    await broker.answer(root, {"op": "create", "profile": "alice"})
    fleet.boot("i-0002")
    fleet.machines["i-0002"].idle_for = 300
    await broker.watch()
    assert fleet.hibernated == ["i-0001", "i-0002"]
