"""Once-per-episode cloud computer low-disk reminder injected into speaking chat runs."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING
from weakref import WeakKeyDictionary

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_storage import CloudStorageStatus, DiskPressure

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

POLL_INTERVAL_SECONDS = 60.0
_LAST_CHECKED: WeakKeyDictionary[CloudComputer, float] = WeakKeyDictionary()


@dataclass(frozen=True)
class DiskPressureReminder:
    episode_id: str
    pressure: DiskPressure
    note: str


async def check(run: RunContext) -> DiskPressureReminder | None:
    """Poll the cloud computer's disk status (throttled, non-waking) and return a reminder note
    if the machine is under an unreminded low-disk episode."""
    if not run.speaks or run.tool_context.run.subagent or run.tool_answers is not None:
        return None
    computer = run.tool_context.services.cloud_computer
    if not isinstance(computer, CloudComputer):
        return None
    now = run.now()
    last = _LAST_CHECKED.get(computer)
    if last is not None and now - last < POLL_INTERVAL_SECONDS:
        return None
    _LAST_CHECKED[computer] = now
    status = await computer.storage_status()
    if status is None or status.pressure not in ("soft", "hard") or not status.episode_id:
        return None
    if already_reminded(run.connection, status.episode_id):
        return None
    return DiskPressureReminder(
        episode_id=status.episode_id,
        pressure=status.pressure,
        note=_format_note(status),
    )


def already_reminded(connection: sqlite3.Connection, episode_id: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM disk_pressure_reminders WHERE episode_id=?", (episode_id,)
    ).fetchone()
    return row is not None


def claim(connection: sqlite3.Connection, episode_id: str, pressure: str, *, now: float) -> bool:
    """Record `episode_id` as reminded; returns True only on the first claim."""
    cursor = connection.execute(
        "INSERT OR IGNORE INTO disk_pressure_reminders(episode_id, pressure, reminded_at) "
        "VALUES (?, ?, ?)",
        (episode_id, pressure, now),
    )
    return cursor.rowcount > 0


def _format_note(status: CloudStorageStatus) -> str:
    level = "critically low" if status.pressure == "hard" else "low"
    space = _space_words(status.free_bytes, status.total_bytes)
    largest = _largest_words(status)
    parts = [f"[Cloud computer storage is {level}{space}."]
    if largest:
        parts.append(f"Largest items in the home folder: {largest}.")
    parts.append(
        "Avoid disk-heavy work right now, mention this to the user once in plain words, and "
        "never delete any files without their explicit yes.]"
    )
    return " ".join(parts)


def _space_words(free_bytes: int | None, total_bytes: int | None) -> str:
    if free_bytes is None:
        return ""
    if total_bytes is None:
        return f" ({_human_bytes(free_bytes)} free)"
    return f" ({_human_bytes(free_bytes)} free of {_human_bytes(total_bytes)})"


def _largest_words(status: CloudStorageStatus) -> str:
    return ", ".join(f"~/{entry.path} ({_human_bytes(entry.bytes)})" for entry in status.largest)


def _human_bytes(size: int) -> str:
    value = float(max(size, 0))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{size} B"
