"""Canvas linkage helpers for RoutineView responses."""

import sqlite3

from atlas.api.contracts.routines import RoutineLinkedCanvas
from atlas.store import canvases


def map_by_routine(
    connection: sqlite3.Connection, routine_ids: list[str]
) -> dict[str, list[RoutineLinkedCanvas]]:
    """Return RoutineLinkedCanvas lists keyed by routine ID for `routine_ids`."""
    raw = canvases.linked_by_routines(connection, routine_ids)
    return {
        routine_id: [
            RoutineLinkedCanvas(
                canvas_id=item.canvas_id,
                file_id=item.file_id,
                title=item.title,
                last_updated_at=item.last_updated_at,
            )
            for item in items
        ]
        for routine_id, items in raw.items()
    }


def for_routine(
    connection: sqlite3.Connection,
    routine_id: str,
    cached: dict[str, list[RoutineLinkedCanvas]] | None,
) -> list[RoutineLinkedCanvas]:
    """Return linked Canvases for `routine_id`, reusing `cached` when present."""
    if cached is not None:
        return cached.get(routine_id, [])
    return map_by_routine(connection, [routine_id]).get(routine_id, [])
