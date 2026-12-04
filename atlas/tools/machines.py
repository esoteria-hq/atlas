"""`ListMachines`: the user's computers Atlas runs on (`atlas.devices`), each with
the `machineId` that Shell, Read and the copy tools take to act there instead of on the cloud
computer, whether it is on the device line now, and what is switched on there. Where the
engine's own Device reads a computer's files beside the app on it, the app says so: one computer,
its files read through that Device (`ENGINE_DEVICE_ID`)."""

import json
import socket

from atlas.connector_tiles import mac_app_tile
from atlas.devices.devices import CONNECTOR_NAMES, ENGINE_DEVICE_ID, Devices
from atlas.store import devices as stored
from atlas.tools.registry import JsonObject, ToolContext, register

# What each tool that takes a machineId needs switched on there, for the model, where every
# computer listed is a Mac.
_NEEDS = (
    "Shell needs Commands switched on there, Read and the copy tools Files; the user switches them"
    f" on in Atlas on that computer: {mac_app_tile('Commands')} and the Files tile."
)
# The same where a computer listed isn't a Mac: Shell runs only on a Mac (`mac_commands`), never
# with a Windows PC's Commands; Read and the copy tools take any desktop's machineId.
_SHELL_ON_A_MAC = (
    "Shell takes only a Mac's machineId, with Commands switched on there:"
    f" {mac_app_tile('Commands')}."
)
_READ_NEEDS = (
    "Read and the copy tools need Files switched on there, in Atlas on that computer:"
    f" {mac_app_tile('Files')}."
)


# Where the engine's own Device reads a computer's files (a Self-hosted Atlas off a Mac).
_READ_OFF_A_MAC = (
    "Read reaches the files of {name} through machineId"
    f" {ENGINE_DEVICE_ID}, which reads that computer's folders itself, as switched on in Atlas's"
    " settings file."
)
_THROUGH_THE_ENGINE = (
    f"This computer's files are read through machineId {ENGINE_DEVICE_ID}: the same computer."
)


def list_machines(_args: JsonObject, context: ToolContext) -> str:
    devices = context.devices
    on_line = devices.on_line() if isinstance(devices, Devices) else frozenset[str]()
    listed = stored.listed(context.database)
    engine = next((d for d in listed if d.id == ENGINE_DEVICE_ID), None)
    # An app names its computer by host name; the engine's own Device does too, but on a PC it is
    # This PC.
    here = {engine.name.casefold(), socket.gethostname().casefold()} if engine else set[str]()
    a_mac = any(device.platform == "macos" for device in listed)
    machines = [
        {
            "machineId": device.id,
            "label": device.name,
            "kind": "desktop",
            "platform": device.platform,
            "connected": device.id in on_line,
            "switched_on": [CONNECTOR_NAMES.get(each, each) for each in device.connectors],
            **(
                {"files": _THROUGH_THE_ENGINE}
                if device is not engine and device.name.casefold() in here
                else {}
            ),
        }
        for device in listed
    ]
    if not machines:
        message = (
            "The user has no computers registered with Atlas: Atlas works on one once they"
            " install Atlas there and sign in."
        )
    elif engine is not None:
        reads = _READ_OFF_A_MAC.format(name=engine.name)
        message = f"{len(machines)} registered. " + (
            f"{_SHELL_ON_A_MAC} {reads}" if a_mac else reads
        )
    elif all(device.platform == "macos" for device in listed):
        message = f"{len(machines)} registered. {_NEEDS}"
    else:
        message = f"{len(machines)} registered. {_SHELL_ON_A_MAC} {_READ_NEEDS}"
    return json.dumps({"machines": machines, "message": message}, ensure_ascii=False)


_LIST_MACHINES: JsonObject = {
    "description": (
        "List the user's registered machines with their machineId, label, kind (desktop), and"
        " current local-exec connection status. Pass a desktop's machineId to Read (a Mac's to"
        " Shell) to use that machine instead of the cloud computer, or to CopyToCloudComputer and"
        " CopyFromCloudComputer for file transfers. Each also lists what is switched on there"
        f" (Files, Commands, Apps, Apple Notes, iMessage, Obsidian). {_SHELL_ON_A_MAC}"
        f" {_READ_NEEDS} A machine not connected may be asleep, or Atlas isn't running on it."
        " Returns the machines, the one seen last first."
    ),
    "parameters": {"type": "object", "properties": {}},
}

register(
    "ListMachines",
    _LIST_MACHINES,
    list_machines,
    namespace="computer",
    step=("check", "your computers"),
)
