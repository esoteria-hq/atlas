"""Once-per-episode cloud computer low-disk reminder injected into speaking chat runs."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable
from weakref import WeakKeyDictionary

from atlas.browsing_place import where_atlas_browses

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

type DiskPressure = Literal["ok", "soft", "hard"]

POLL_INTERVAL_SECONDS = 60.0
_LAST_CHECKED: WeakKeyDictionary[object, float] = WeakKeyDictionary()


class _StorageEntry(Protocol):
    @property
    def path(self) -> str: ...

    @property
    def bytes(self) -> int: ...


class _StorageStatus(Protocol):
    @property
    def free_bytes(self) -> int | None: ...

    @property
    def total_bytes(self) -> int | None: ...

    @property
    def pressure(self) -> DiskPressure: ...

    @property
    def episode_id(self) -> str | None: ...

    @property
    def largest(self) -> Sequence[_StorageEntry]: ...


@runtime_checkable
class _HasStorageStatus(Protocol):
    async def storage_status(self) -> _StorageStatus | None: ...


@dataclass(frozen=True)
class DiskPressureReminder:
    episode_id: str
    pressure: DiskPressure
    note: str


async def check(run: RunContext) -> DiskPressureReminder | None:
    """Poll the cloud computer's disk status (throttled, non-waking) and return a reminder note
    if the machine is under an unreminded low-disk episode."""
    if (
        not run.speaks
        or run.tool_context.run.subagent
        or run.tool_answers is not None
        or where_atlas_browses() == "atlas_chrome"
    ):
        return None
    computer = run.tool_context.services.cloud_computer
    if not isinstance(computer, _HasStorageStatus):
        return None
    now = run.now()
    last = _LAST_CHECKED.get(computer)
    if last is not None and now - last < POLL_INTERVAL_SECONDS:
        return None
    _LAST_CHECKED[computer] = now
    status = await computer.storage_status()
    if status is None or status.pressure not in ("soft", "hard") or not status.episode_id:
        return None
    if _already_reminded(run.connection, status.episode_id):
        return None
    return DiskPressureReminder(
        episode_id=status.episode_id,
        pressure=status.pressure,
        note=_format_note(status),
    )


def _already_reminded(connection: sqlite3.Connection, episode_id: str) -> bool:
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


def _format_note(status: _StorageStatus) -> str:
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


def _largest_words(status: _StorageStatus) -> str:
    return ", ".join(f"~/{entry.path} ({_human_bytes(entry.bytes)})" for entry in status.largest)


def _human_bytes(size: int) -> str:
    value = float(max(size, 0))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{size} B"
