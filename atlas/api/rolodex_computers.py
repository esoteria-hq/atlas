"""Which computers a Rolodex reading lists the user's changed documents on."""

import sqlite3

from atlas import files_computer
from atlas.devices.devices import Devices
from atlas.store import devices as stored

_MAC_FILES = "mac_files"


def on_each(database: sqlite3.Connection) -> str:
    """What a reading that lists changed documents is told of the computers to list them on: each
    Mac remembered with Files on and the computer Atlas runs on, by machineId; "" with one."""
    if not files_computer.both():
        return ""
    macs = [
        f"machineId {mac.id} ({mac.name})"
        for mac in stored.with_connector(database, _MAC_FILES)
        if mac.platform == "macos"
    ]
    engine = (
        f"machineId {files_computer.ENGINE_MACHINE_ID}"
        f" (the {files_computer.engine_word()} Atlas runs on)"
    )
    return (
        "\n\nThe documents are on more than one of the user's computers: list the changed ones on"
        f" each, with ListChangedComputerDocuments with {' and with '.join([*macs, engine])}."
        " Log how far the documents are read only once every one of them has answered; while one"
        " doesn't, log nothing of the documents, so the next reading reads them from where the log"
        " says."
    )


def mac_on_line(devices: Devices) -> bool:
    """Whether the Mac's documents can be read now: a Mac on the line has a folder of Files open.
    While a Mac and the engine's own Device both read them, a Mac's, as the engine's is never away:
    a reading begun without it owes the Mac's documents."""
    open_now = devices.files_open()
    if files_computer.both():
        return any(device.platform == "macos" for device in open_now)
    return bool(open_now)
