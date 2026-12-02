"""The tokens a coding job's model calls carry to the model relay (`atlas.api.model_relay`): minted
for one job when it starts or is followed up, and live only minutes (`LIFETIME`) unless renewed:
each time the engine sees the job still working (`coding_jobs.observed`, and the user's Mac on the
line for a job there) its tokens get another `LIFETIME`, one that lapsed meanwhile included (a Mac
back from sleep, a cloud computer the engine couldn't read), so the running coding agent's own
token works again without a new one reaching it; its end, or its task's Stop, revokes them for good.
Only a token's SHA-256 is kept, beside its job and the task that launched the job, whose spending
its calls count against."""

import secrets
import sqlite3
from dataclasses import dataclass

from atlas.bearer import token_digest
from atlas.store.db import transaction

# How long a token lives past its minting or last renewal, in seconds. The engine reads a working
# job every upkeep pass (seconds apart), so this is many missed passes, and an engine restarting
# for a deploy; a token copied out of the job works no longer than this once it isn't renewed.
LIFETIME = 15 * 60

# A token's end: `expires_at`, or, for one minted before tokens lapsed, `LIFETIME` after it was.
_ENDS = f"COALESCE(expires_at, created_at + {LIFETIME})"


@dataclass(frozen=True)
class Holder:
    """Whose a live token is: its coding job, and the task the job's model calls count under."""

    job_id: str
    task_id: str


def mint(database: sqlite3.Connection, *, job_id: str, task_id: str, now: float) -> str:
    """A new token for `job_id`, launched by `task_id`, live for `LIFETIME`; the token itself is
    returned once and never stored. A job may hold several (a follow-up after its end mints
    another)."""
    token = secrets.token_urlsafe(32)
    with transaction(database):
        database.execute(
            "INSERT INTO coding_job_tokens (token_sha256, job_id, task_id, created_at, expires_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (token_digest(token), job_id, task_id, now, now + LIFETIME),
        )
    return token


def renew(database: sqlite3.Connection, *, job_ids: list[str], now: float) -> None:
    """Give each token of `job_ids`, the engine having just seen those jobs working, another
    `LIFETIME` from `now`, one that lapsed included; a revoked one stays ended."""
    with transaction(database):
        database.executemany(
            "UPDATE coding_job_tokens SET expires_at = ? WHERE job_id = ? AND revoked_at IS NULL",
            [(now + LIFETIME, job_id) for job_id in job_ids],
        )


def revoke(database: sqlite3.Connection, *, job_id: str, now: float) -> None:
    """End every token of `job_id`; revoking again changes nothing."""
    with transaction(database):
        database.execute(
            "UPDATE coding_job_tokens SET revoked_at = ? WHERE job_id = ? AND revoked_at IS NULL",
            (now, job_id),
        )


def revoke_one(database: sqlite3.Connection, token: str, *, now: float) -> None:
    """End `token` alone (one minted for a follow-up that never reached the job)."""
    with transaction(database):
        database.execute(
            "UPDATE coding_job_tokens SET revoked_at = ? WHERE token_sha256 = ?"
            " AND revoked_at IS NULL",
            (now, token_digest(token)),
        )


def holder(database: sqlite3.Connection, token: str, *, now: float) -> Holder | None:
    """The job a presented token belongs to while it is live at `now`; None for one never minted,
    revoked or lapsed."""
    row = database.execute(
        f"SELECT job_id, task_id FROM coding_job_tokens WHERE token_sha256 = ?"
        f" AND revoked_at IS NULL AND {_ENDS} > ?",
        (token_digest(token), now),
    ).fetchone()
    return None if row is None else Holder(row[0], row[1])
