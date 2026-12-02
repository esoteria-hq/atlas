"""Operator holds cannot be bypassed by a Profile or a restarted broker."""

from pathlib import Path

import pytest

from atlas.machines.broker import Broker, Caller
from atlas.machines.records import Records
from tests.fakes.pretend_fleet import PretendFleet

pytestmark = pytest.mark.anyio


async def test_operator_hold_survives_restart_and_refuses_profile_changes(tmp_path: Path) -> None:
    fleet = PretendFleet()
    file = tmp_path / "records.json"
    root, alice = Caller(None), Caller("alice")
    before = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    await before.answer(root, {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    held = await before.answer(root, {"op": "maintenance", "profile": "alice", "action": "hold"})
    assert held["held"] is True
    after = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    assert (await after.answer(alice, {"op": "wake"}))["state"] == "unavailable"
    assert "error" in await after.answer(alice, {"op": "maintenance", "action": "release"})
    await after.watch()
    assert fleet.slept == []
    assert (
        await after.answer(root, {"op": "maintenance", "profile": "alice", "action": "release"})
    )["held"] is False
    assert (await after.answer(alice, {"op": "wake"}))["state"] == "ready"


class ReplacementPeer(PretendFleet):
    async def recover(self, address: str, key: str) -> dict[str, object] | None:
        return {"operation_id": "d" * 32, "phase": "reconciling"}


async def test_cutover_requires_a_stopped_source_and_preserves_recovery_after_restart(
    tmp_path: Path,
) -> None:
    fleet = ReplacementPeer()
    file = tmp_path / "replacement.json"
    root, alice = Caller(None), Caller("alice")
    before = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    await before.answer(root, {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    candidate = await fleet.create("alice")
    fleet.boot(candidate.machine_id)
    await before.answer(root, {"op": "maintenance", "profile": "alice", "action": "hold"})
    staged = await before.answer(
        root,
        {
            "op": "maintenance",
            "profile": "alice",
            "action": "stage",
            "expected": "i-0001",
            "candidate": {
                "machine_id": candidate.machine_id,
                "address": candidate.address,
                "key": "replacement-key",
                "hibernate": True,
            },
            "restore_plan": {"operation_id": "d" * 32, "tasks": []},
        },
    )
    assert staged["held"] is True
    binding = {"op": "maintenance", "profile": "alice", "action": "bind", "expected": "i-0001"}
    assert "error" in await before.answer(root, binding)
    await fleet.sleep("i-0001")
    assert (await before.answer(root, binding))["held"] is True
    after = Broker(fleet, Records(file), fleet.probe, idle=fleet)
    await after.answer(root, {"op": "maintenance", "profile": "alice", "action": "release"})
    waking = await after.answer(alice, {"op": "wake"})
    assert waking["state"] == "recovering"
    assert waking["recovery_id"] == "d" * 32
    assert fleet.started == []
    assert "error" in await after.answer(root, {"op": "delete", "profile": "alice"})
