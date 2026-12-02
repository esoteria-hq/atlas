"""The machine broker: root creates and deletes each profile's cloud computer; a profile wakes
only its own, and hears starting, ready, or why it can't wake."""

import logging
from pathlib import Path

import pytest

from atlas.machines.broker import Broker, Caller
from atlas.machines.records import Records
from tests.fakes.pretend_fleet import PretendFleet

pytestmark = pytest.mark.anyio

ROOT = Caller(profile=None)
ALICE = Caller(profile="alice")
BOB = Caller(profile="bob")
STARTING = {"state": "starting", "reason": ""}
READY = {"state": "ready", "reason": ""}

type Json = dict[str, object]


@pytest.fixture
def fleet() -> PretendFleet:
    return PretendFleet()


@pytest.fixture
def records_file(tmp_path: Path) -> Path:
    return tmp_path / "machines.json"


@pytest.fixture
def broker(fleet: PretendFleet, records_file: Path) -> Broker:
    return Broker(fleet, Records(records_file), fleet.probe)


async def created(broker: Broker, fleet: PretendFleet, profile: str) -> tuple[str, Json]:
    """Root creates `profile`'s machine, which boots; its id and what root was given."""
    made = await broker.answer(ROOT, {"op": "create", "profile": profile})
    machine_id = next(i for i, m in fleet.machines.items() if m.profile == profile)
    fleet.boot(machine_id)
    return machine_id, made


async def test_root_creates_a_profiles_machine_and_is_given_its_address_and_a_new_key(
    broker: Broker, fleet: PretendFleet
) -> None:
    machine_id, made = await created(broker, fleet, "alice")

    assert made["address"] == "http://10.0.1.11:8790"
    assert isinstance(made["key"], str) and len(made["key"]) == 64
    assert fleet.machines[machine_id].profile == "alice"


async def test_a_profile_wakes_its_sleeping_machine_and_hears_starting_then_ready(
    broker: Broker, fleet: PretendFleet
) -> None:
    machine_id, made = await created(broker, fleet, "alice")
    fleet.stop_all()

    first = await broker.answer(ALICE, {"op": "wake"})
    again = await broker.answer(ALICE, {"op": "wake"})
    fleet.boot(machine_id)
    woken = await broker.answer(ALICE, {"op": "wake"})

    assert (first, again, woken) == (STARTING, STARTING, READY)
    assert fleet.started == [machine_id]
    assert fleet.machines[machine_id].keys_probed_with == [made["key"]]


async def test_the_broker_logs_why_a_profile_started_its_machine(
    broker: Broker, fleet: PretendFleet, caplog: pytest.LogCaptureFixture
) -> None:
    await created(broker, fleet, "alice")
    await created(broker, fleet, "bob")
    fleet.stop_all()
    caplog.set_level(logging.INFO, logger="atlas.machines.broker")

    await broker.answer(ALICE, {"op": "wake", "reason": "a link in the request"})
    await broker.answer(BOB, {"op": "wake"})

    assert [record.getMessage() for record in caplog.records] == [
        "starting alice's cloud computer: a link in the request",
        "starting bob's cloud computer: a step",
    ]


async def test_a_running_machine_whose_service_isnt_answering_yet_is_still_starting(
    broker: Broker, fleet: PretendFleet
) -> None:
    machine_id, _ = await created(broker, fleet, "alice")
    fleet.machines[machine_id].service_up = False

    assert await broker.answer(ALICE, {"op": "wake"}) == STARTING


async def test_a_profile_without_a_machine_is_told_so(broker: Broker) -> None:
    assert await broker.answer(BOB, {"op": "wake"}) == {
        "state": "unavailable",
        "reason": "This Atlas has no cloud computer, so it works without one.",
    }


async def test_a_profile_only_ever_wakes_its_own_machine(
    broker: Broker, fleet: PretendFleet
) -> None:
    alice_machine, _ = await created(broker, fleet, "alice")
    bob_machine, _ = await created(broker, fleet, "bob")
    fleet.stop_all()

    asked_for_bob = await broker.answer(ALICE, {"op": "wake", "profile": "bob"})
    created_by_alice = await broker.answer(ALICE, {"op": "create", "profile": "carol"})
    deleted_by_alice = await broker.answer(ALICE, {"op": "delete", "profile": "bob"})

    refusal = "A profile may only wake its own cloud computer."
    assert asked_for_bob == created_by_alice == deleted_by_alice == {"error": refusal}
    assert fleet.started == []
    assert fleet.machines[bob_machine].state == "stopped"
    assert {m.profile for m in fleet.machines.values()} == {"alice", "bob"}
    assert alice_machine != bob_machine


async def test_root_deletes_a_profiles_machine_with_its_disks(
    broker: Broker, fleet: PretendFleet
) -> None:
    machine_id, _ = await created(broker, fleet, "alice")

    assert await broker.answer(ROOT, {"op": "delete", "profile": "alice"}) == {"deleted": True}

    assert fleet.machines[machine_id].state == "gone"
    assert (await broker.answer(ALICE, {"op": "wake"}))["state"] == "unavailable"


async def test_root_puts_a_locked_profiles_machine_to_sleep_keeping_its_disks(
    broker: Broker, fleet: PretendFleet
) -> None:
    machine_id, _ = await created(broker, fleet, "alice")
    fleet.machines[machine_id].state = "running"

    slept = await broker.answer(ROOT, {"op": "sleep", "profile": "alice"})
    nothing = await broker.answer(ROOT, {"op": "sleep", "profile": "bob"})
    refused = await broker.answer(ALICE, {"op": "sleep"})

    assert (slept, nothing) == ({"asleep": True}, {"asleep": False})
    assert fleet.machines[machine_id].state == "stopped"
    assert refused == {"error": "A profile may only wake its own cloud computer."}


async def test_a_second_machine_for_a_profile_is_refused(
    broker: Broker, fleet: PretendFleet
) -> None:
    await created(broker, fleet, "alice")

    again = await broker.answer(ROOT, {"op": "create", "profile": "alice"})

    assert again == {"error": "alice already has a cloud computer."}
    assert len(fleet.machines) == 1


async def test_a_machine_deleted_outside_atlas_is_unavailable(
    broker: Broker, fleet: PretendFleet
) -> None:
    machine_id, _ = await created(broker, fleet, "alice")
    del fleet.machines[machine_id]

    assert await broker.answer(ALICE, {"op": "wake"}) == {
        "state": "unavailable",
        "reason": "Your cloud computer is gone, so Atlas works without one.",
    }


async def test_the_broker_remembers_every_machine_across_a_restart(
    fleet: PretendFleet, records_file: Path
) -> None:
    first = Broker(fleet, Records(records_file), fleet.probe)
    machine_id, _ = await created(first, fleet, "alice")
    fleet.stop_all()

    restarted = Broker(fleet, Records(records_file), fleet.probe)

    assert await restarted.answer(ALICE, {"op": "wake"}) == STARTING
    assert fleet.started == [machine_id]


async def test_root_lists_every_machine_with_its_state(broker: Broker, fleet: PretendFleet) -> None:
    await created(broker, fleet, "alice")
    await created(broker, fleet, "bob")
    fleet.stop_all()

    listed = await broker.answer(ROOT, {"op": "list"})

    assert listed == {
        "machines": [
            {
                "profile": "alice",
                "machine_id": "i-0001",
                "address": "10.0.1.11",
                "state": "stopped",
                "runtime_estimated": True,
                "runtime_uncertain": False,
                "awake_hours": 0.0,
            },
            {
                "profile": "bob",
                "machine_id": "i-0002",
                "address": "10.0.1.12",
                "state": "stopped",
                "runtime_estimated": True,
                "runtime_uncertain": False,
                "awake_hours": 0.0,
            },
        ]
    }


async def test_without_aws_settings_the_broker_says_it_isnt_set_up(records_file: Path) -> None:
    broker = Broker(None, Records(records_file), PretendFleet().probe)

    made = await broker.answer(ROOT, {"op": "create", "profile": "alice"})

    assert made == {
        "error": "The machine broker has no AWS settings yet (/etc/atlas/machines.json).",
        "not_set_up": True,
    }


async def test_an_unknown_request_is_refused(broker: Broker) -> None:
    assert await broker.answer(ROOT, {"op": "reboot"}) == {"error": "No such request: 'reboot'."}


async def test_root_inspects_a_machine_for_what_would_break_its_isolation(
    broker: Broker, fleet: PretendFleet
) -> None:
    await created(broker, fleet, "alice")

    inspected = await broker.answer(ROOT, {"op": "inspect", "profile": "alice"})
    by_alice = await broker.answer(ALICE, {"op": "inspect"})

    assert inspected == {"instance_role": None, "metadata": "disabled"}
    assert by_alice == {"error": "A profile may only wake its own cloud computer."}
