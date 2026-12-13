"""How a coding job the free week's used-up Model allowance stopped ends: its end says why, and
how to carry on (docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md)."""

import json
import sqlite3
from typing import Final

from atlas.coding_agent_kinds import wants_relay
from atlas.coding_job_results import Result
from atlas.config import model_allowance_used_up

STOPPED_AT_THE_ALLOWANCE: Final = (
    "This coding job stopped because your free week's AI allowance is used up. Start a plan,"
    " then ask Atlas to run it again."
)


def said_at_the_end(
    database: sqlite3.Connection, job_id: str, result: Result
) -> tuple[str, str | None]:
    """The summary and error the job's end keeps: its own, or why the allowance stopped it."""
    if result.state == "failed" and _on_the_relay(database, job_id) and model_allowance_used_up():
        return STOPPED_AT_THE_ALLOWANCE, STOPPED_AT_THE_ALLOWANCE
    return result.summary, result.error


def _on_the_relay(database: sqlite3.Connection, job_id: str) -> bool:
    row = database.execute(
        "SELECT agent, secret_names FROM coding_jobs WHERE job_id=?", (job_id,)
    ).fetchone()
    if row is None:
        return False
    secret_names = tuple(json.loads(row[1])) if row[1] else ()
    return wants_relay(str(row[0]), secret_names)
