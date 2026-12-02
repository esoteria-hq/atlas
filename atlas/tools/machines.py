"""`ListMachines`, Grok Bot's: the user's computers Atlas runs on (`atlas.devices`), each with
the `machineId` that Shell, Read and the copy tools take to act there instead of on the cloud
computer, whether it is on the device line now, and what is switched on there."""

import json

from atlas.connector_tiles import mac_app_tile
from atlas.devices.devices import CONNECTOR_NAMES, Devices
from atlas.store import devices as stored
from atlas.tools.registry import JsonObject, ToolContext, register

# What each tool that takes a machineId needs switched on there, for the model.
_NEEDS = (
    "Shell needs Commands switched on there, Read and the copy tools Files; the user switches"
    f" them on in Atlas on that computer: {mac_app_tile('Commands')} and the Files tile."
)


def list_machines(_args: JsonObject, context: ToolContext) -> str:
    devices = context.devices
    on_line = devices.on_line() if isinstance(devices, Devices) else frozenset[str]()
    machines = [
        {
            "machineId": device.id,
            "label": device.name,
            "kind": "desktop",
            "platform": device.platform,
            "connected": device.id in on_line,
            "switched_on": [CONNECTOR_NAMES.get(each, each) for each in device.connectors],
        }
        for device in stored.listed(context.database)
    ]
    if not machines:
        message = (
            "The user has no computers registered with Atlas: Atlas works on one once they"
            " install Atlas there and sign in."
        )
    else:
        message = f"{len(machines)} registered. {_NEEDS}"
    return json.dumps({"machines": machines, "message": message}, ensure_ascii=False)


_LIST_MACHINES: JsonObject = {
    "description": (
        "List the user's registered machines with their machineId, label, kind (desktop), and"
        " current local-exec connection status. Pass a desktop's machineId to Shell or Read to"
        " use that machine instead of the cloud computer, or to CopyToCloudComputer and"
        " CopyFromCloudComputer for file transfers. Each also lists what is switched on there"
        " (Files, Commands, Apps, Apple Notes, iMessage, Obsidian): " + _NEEDS + " A machine not"
        " connected may be asleep, or Atlas isn't running on it. Returns the machines, the one"
        " seen last first."
    ),
    "parameters": {"type": "object", "properties": {}},
}

register(
    "ListMachines", _LIST_MACHINES, list_machines, namespace="mac", step=("check", "your computers")
)
