"""The tokens a coding job's model calls carry to the model relay: minted for one job when it
starts or is followed up, and live only minutes (`LIFETIME`) unless renewed."""

import secrets
import sqlite3
from dataclasses import dataclass

from atlas.bearer import token_digest
from atlas.store.db import transaction

LIFETIME = 15 * 60

_ENDS = f"COALESCE(expires_at, created_at + {LIFETIME})"


@dataclass(frozen=True)
class Holder:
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
    """Give each token of `job_ids` another `LIFETIME` from `now`, one that lapsed included; a
    revoked one stays ended."""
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
