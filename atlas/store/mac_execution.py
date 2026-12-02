"""Each computer's Execution setting (GLOSSARY: Execution setting), Grok Bot's "Execution on this
computer": whether Atlas may run commands that change that computer, asked every time (the
default, for a computer with no row), always allowed, or never. Only the user writes it: in
Settings, or with Always allow or Never on a command's card
(docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md)."""

import sqlite3
from typing import Literal, cast

from atlas.store.db import transaction

type Execution = Literal["ask", "always", "never"]

ASK: Execution = "ask"


def mode(database: sqlite3.Connection, device_id: str) -> Execution:
    row = database.execute(
        "SELECT mode FROM mac_execution WHERE device_id = ?", (device_id,)
    ).fetchone()
    return cast(Execution, row[0]) if row else ASK


def set_mode(
    database: sqlite3.Connection, device_id: str, chosen: Execution, *, now: float
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO mac_execution (device_id, mode, changed_at) VALUES (?, ?, ?)"
            " ON CONFLICT(device_id) DO UPDATE SET mode = excluded.mode,"
            " changed_at = excluded.changed_at",
            (device_id, chosen, now),
        )
