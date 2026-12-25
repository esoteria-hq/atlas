"""Authenticated Device availability starts one current-scope assessment, never a source mirror."""

import sqlite3

from atlas.api.device_ws import Heard
from atlas.connections.reach import Using
from atlas.devices.devices import CONNECTOR_NAMES, Devices, LineSaid, OnTheLine
from atlas.store import device_source_bootstraps, observations
from atlas.store.db import transaction


def listener(using: Using, downstream: Heard) -> Heard:
    def heard(device: OnTheLine, said: LineSaid, before: frozenset[str]) -> None:
        downstream(device, said, before)
        if said not in {"hello", "connectors"}:
            return
        with transaction(using.database):
            key = device_source_bootstraps.observe(
                using.database,
                device.device_id,
                device.connectors,
                changed=said == "connectors",
            )
            # Apps and screen control carry no source data. A background assessment would
            # compete with the first voice request and has nothing it is allowed to read.
            # Record the scope above even when it just invalidated a previous data source.
            if not key or device.connectors <= {"mac_apps", "mac_screen_control"}:
                return
            now = using.clock().timestamp()
            observations.receive(
                using.database,
                observations.Observation(
                    "device.ready",
                    "device:" + device.device_id,
                    device.device_id,
                    key,
                    now,
                    {
                        "device_id": device.device_id,
                        "name": device.name,
                        "platform": device.platform,
                        "connectors": sorted(device.connectors),
                        "data_ready": False,
                        "complete_history": False,
                        "purpose": (
                            "This Device connection is available for an initial assessment. The "
                            "handshake contains no source contents. Retrieve actual relevant "
                            "permitted "
                            "notes, messages or selected files before related Open items. "
                            "Respect local "
                            "permissions and selected scope; do not mirror a file tree, whole chat "
                            "history or vault. A refused or sleeping Device is incomplete "
                            "coverage, "
                            "never completion. Keep ordinary empty assessment quiet."
                        ),
                    },
                    "connection",
                ),
                now,
            )

    return heard


def current(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    return (
        observation.connection_id == "device:" + observation.resource
        and device_source_bootstraps.current(
            database,
            observation.resource,
            observation.version,
        )
    )


def online(devices: Devices | None, observation: observations.Observation) -> bool:
    return bool(
        devices
        and any(
            device.device_id == observation.resource
            for connector in CONNECTOR_NAMES
            for device in devices.switched_on(connector)
        )
    )
