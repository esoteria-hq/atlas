"""Root's durable cutover gate. Profiles never receive candidate bindings or their keys."""

from dataclasses import asdict, replace
from typing import Any

from atlas.machines.records import MachineRecord, Records


def maintain(records: Records, profile: str, request: dict[str, Any]) -> dict[str, Any]:
    """Apply root's journal under the broker Profile lock; bind needs its verified fleet gate.

    Refusals retain the hold. Repeated binding to the same staged candidate is safe.
    """
    machine = records.machine(profile)
    if machine is None:
        return {"error": "This Profile has no machine."}
    state = records.maintenance(profile)
    match request.get("action"):
        case "status":
            return {"machine": asdict(machine), **state}
        case "hold":
            state["held"] = True
        case "release":
            state["held"] = False
        case "stage":
            if not state.get("held") or request.get("expected") != machine.machine_id:
                return {"error": "Hold the current binding before staging a replacement."}
            candidate = MachineRecord(**request["candidate"])
            if candidate.machine_id == machine.machine_id:
                return {"error": "A replacement must be a different instance."}
            state["candidate"] = asdict(candidate)
            state["restore_plan"] = request["restore_plan"]
            state["source_machine_id"] = machine.machine_id
            state["retired_machines"] = sorted(
                set(state.get("retired_machines", [])) | {machine.machine_id}
            )
        case "bind":
            if not state.get("held") or not state.get("candidate"):
                return {"error": "A held replacement is required."}
            if (
                machine.machine_id != request.get("expected")
                and machine.machine_id != state["candidate"]["machine_id"]
            ):
                return {"error": "The source binding changed; keep the Profile held."}
            records.replace_binding(
                profile, MachineRecord(**state["candidate"]), state["restore_plan"]["operation_id"]
            )
            state["bound"] = True
        case "ordinary":
            if not state.get("held"):
                return {"error": "Hold and stop the computer before changing its sleep mode."}
            records.add(profile, replace(machine, hibernate=False))
        case _:
            return {"error": "Unknown maintenance action."}
    records.maintain(profile, state)
    return {"held": bool(state.get("held"))}
