"""Device observations retain exact selection and refresh current evidence after every wait: the
Device family's fresh-read adapter (`fresh_reads`), which only reads."""

import sqlite3
from dataclasses import replace
from typing import Any

from atlas.api import device_current
from atlas.api.fresh_reads import Fresh, Gone, Transient
from atlas.authority import AuthorityChanged
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.store import (
    device_receipts,
    device_source_bootstraps,
    device_watches,
    observations,
    tasks,
)
from atlas.store import devices as devices_store

SOURCES: dict[str, observations.ObservationSource] = {
    "mac_files": "device.file",
    "imessage": "device.imessage",
    "apple_notes": "device.note",
    "obsidian": "device.obsidian",
}
# A Device read is up to four asks of 15 s each: the files scope, then a file of up to 2 MiB in
# 1 MiB chunks (`desktop/src/main/mac-files`).
READ_WITHIN_S = 60.0
OFFLINE = "The selected Device is offline."


def selected(
    database: sqlite3.Connection, observation: observations.Observation
) -> device_watches.Watch | None:
    watch_id = observation.context.get("watch_id")
    watch = device_watches.find(database, watch_id) if isinstance(watch_id, str) else None
    if (
        watch
        and watch.enabled
        and watch.revision == observation.context.get("watch_revision")
        and observation.connection_id == "device:" + watch.device_id
        and observation.source == SOURCES[watch.connector]
        and (
            observation.resource == watch.resource
            or (
                watch.connector == "mac_files"
                and watch.resource.endswith("/")
                and observation.resource.startswith(watch.resource)
            )
        )
        and device_source_bootstraps.current(database, watch.device_id, watch.scope_key)
    ):
        return watch
    return None


def _is_ambient_imessage(observation: observations.Observation) -> bool:
    return observation.source == "device.imessage" and observation.context.get("ambient") is True


def current(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    if _is_ambient_imessage(observation):
        device_id = observation.context.get("device_id")
        return bool(
            isinstance(device_id, str)
            and device_id
            and observation.connection_id == "device:" + device_id
            and any(
                device.id == device_id
                for device in devices_store.with_connector(database, "imessage")
            )
        )
    return selected(database, observation) is not None


def online(devices: Devices | None, observation: observations.Observation) -> bool:
    device_id, connector = (
        observation.context.get("device_id"),
        observation.context.get("connector"),
    )
    return bool(
        devices
        and isinstance(connector, str)
        and any(d.device_id == device_id for d in devices.switched_on(connector))
    )


async def read(
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    devices: Devices | None,
) -> Fresh:
    """The selected resource as its Device has it now. Raises Transient while that Device is
    offline, and Gone once the watch changed or was removed."""
    if devices is None or not online(devices, observation):
        raise Transient(
            OFFLINE,
            sentence=OFFLINE
            + " Open Atlas on that Device to restore this source before continuing.",
        )
    if _is_ambient_imessage(observation):
        if not current(using.database, observation):
            raise Gone("the Mac's iMessage switch was turned off")
        return Fresh(dict(observation.context))
    watch = selected(using.database, observation)
    if watch is None:
        raise Gone("the Mac's watch of it changed or was removed")

    def authorize() -> None:
        if not current(using.database, observation) or not tasks.owned(
            using.database, task, now=using.clock().timestamp()
        ):
            raise AuthorityChanged("The Device source selection or Task ownership changed.")

    context = await device_current.snapshot(
        devices, replace(watch, resource=observation.resource), authorize
    )
    current_resource: dict[str, Any] = context.get("current_resource") or {}
    context["known_atlas_action_receipts"] = device_receipts.known(
        using.database,
        watch.device_id,
        watch.connector,
        observation.resource,
        current_resource.get("fingerprint"),
        current_resource.get("vault_id"),
    )
    if watch.connector == "imessage":
        context["exact_send_echo_identity_available"] = False
        context["receipt_meaning"] = (
            "Successful send receipts prove the requested destination and text, "
            "not a particular delivered native row. Preserve independent "
            "user messages; never classify every from_me message as an Atlas echo."
        )
    return Fresh(context)
