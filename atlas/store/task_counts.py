"""How much of the profile's work is running or ready."""

import sqlite3


def running(
    database: sqlite3.Connection,
    *,
    now: float,
    excluding: str | None = None,
    subagents: bool = False,
    background: bool = False,
) -> int:
    """Running tasks whose lease still holds at `now`; with `subagents`, only delegated ones;
    with `background`, only non-interactive root tasks (outside chat and compose)."""
    return database.execute(
        "SELECT COUNT(*) FROM tasks WHERE status='running' AND lease_until>? AND id IS NOT ? "
        "AND (NOT ? OR parent_id IS NOT NULL) "
        "AND (NOT ? OR (parent_id IS NULL AND trigger NOT IN ('chat','compose')))",
        (now, excluding, subagents, background),
    ).fetchone()[0]


def ready(database: sqlite3.Connection) -> int:
    return database.execute("SELECT COUNT(*) FROM tasks WHERE status='ready'").fetchone()[0]
