"""The Files folders the Rolodex's readings read whole (`rolodex_reading`): the first fill reads
every folder open while it reads the Mac's documents back, and a folder that opens after that
fill is done is read whole by a reading of its own, once."""

import sqlite3

from atlas.api import rolodex_reading_due as when_due
from atlas.devices import local_folders
from atlas.devices.devices import Devices
from atlas.store import rolodex_readings

_FOLDERS = {
    "desktop": ("Desktop", "~/Desktop"),
    "documents": ("Documents", "~/Documents"),
    "downloads": ("Downloads", "~/Downloads"),
    "icloud_drive": ("iCloud Drive", "~/Library/Mobile Documents/com~apple~CloudDocs"),
}


def open_now(devices: Devices | None) -> frozenset[str] | None:
    """The Files folders open to Atlas on the Macs on the line now; None when no Mac says."""
    said = [d.files_open for d in devices.files_open()] if devices else []
    known = [folders for folders in said if folders is not None]
    return frozenset[str]().union(*known) if known else None


def unread(database: sqlite3.Connection, opened: frozenset[str], now: float) -> list[str]:
    """The folders of `opened` no reading read whole, but those handed a reading that failed less
    than an hour ago."""
    handed = rolodex_readings.folders_handed(database)
    fills = [each.folders for each in handed if each.kind == "first_fill"]
    if not fills:
        return []
    read = frozenset[str].intersection(*fills)
    wait = when_due.AFTER_A_FAILURE.total_seconds()
    for each in handed:
        if each.kind == "documents" and (
            each.status == "completed" or now < each.started_at + wait
        ):
            read |= each.folders
    return sorted(opened - read)


def _engines(folder: str) -> tuple[str, str]:
    return local_folders.NAMES.get(folder, folder), local_folders.shown(folder)


def words(folders: list[str], back_to: str) -> str:
    """A reading's message for folders opened after the documents were read back: all of each,
    back to `back_to` (YYYY-MM-DD)."""
    named = [_FOLDERS.get(folder) or _engines(folder) for folder in folders]
    them = "them" if len(named) > 1 else "it"
    return (
        "A reading of the user's documents in a folder newly open to Atlas:"
        f" {', '.join(f'{name} ({path})' for name, path in named)} opened to Atlas"
        f" after the documents were read back, so no reading has read what is in {them}. Read"
        f" every document in {them} back to {back_to}, newest first: list them with"
        " ListChangedComputerDocuments from that day and Read (its machineId) each whose path is in"
        f" {them}; the documents elsewhere are read already. Write the pages as you go, and once"
        " done log `documents | read <the folder's name> whole`."
    )
