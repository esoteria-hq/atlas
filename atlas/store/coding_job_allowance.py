"""How a coding job the free week's used-up Model allowance stopped ends: the model relay refuses a
job's calls while the builder says the allowance is used up, so Atlas's coding agent ends it
failed in its own words; its end says why instead, and how to carry on. A job is refused, not held
as a run is (docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md)."""

import sqlite3
from typing import Final

from atlas.coding_agent_kinds import ATLAS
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
    """Whether the job is Atlas's coding agent's, whose model calls go through the model relay on
    Esoteria's key; the user's own coding agents call on theirs."""
    row = database.execute("SELECT agent FROM coding_jobs WHERE job_id=?", (job_id,)).fetchone()
    return row is not None and row[0] == ATLAS
