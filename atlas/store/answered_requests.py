"""The requests the desktop sent under a request key, each accepted once with how it ended, so the
same key sent again never runs twice."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.forgetting import Forgetting, Phase, Step

KEPT_SECONDS = 24 * 3600

type Outcome = Literal["done", "refused"]


@dataclass(frozen=True)
class Accepted:
    method: str
    # An HMAC of the method and its params, never the params themselves; empty once Forget
    # everything ran.
    fingerprint: str
    # None while running or cut off (docs/adr/2026-11-09-one-request-key-per-user-intent.md).
    outcome: Outcome | None

    @property
    def forgotten(self) -> bool:
        return self.fingerprint == ""


def find(database: sqlite3.Connection, request_key: str) -> Accepted | None:
    row = database.execute(
        "SELECT method, fingerprint, outcome FROM answered_requests WHERE request_key = ?",
        (request_key,),
    ).fetchone()
    if row is None:
        return None
    outcome: Outcome | None = "done" if row[2] == "done" else "refused" if row[2] else None
    return Accepted(row[0], row[1], outcome)


def accept(
    database: sqlite3.Connection, request_key: str, method: str, fingerprint: str, *, now: float
) -> None:
    """Before the request runs, so a restart midway leaves it known and unanswered."""
    database.execute("DELETE FROM answered_requests WHERE accepted_at < ?", (now - KEPT_SECONDS,))
    database.execute(
        "INSERT INTO answered_requests (request_key, method, fingerprint, accepted_at) "
        "VALUES (?, ?, ?, ?)",
        (request_key, method, fingerprint, now),
    )


def accept_again(
    database: sqlite3.Connection, request_key: str, fingerprint: str, *, now: float
) -> None:
    database.execute(
        "UPDATE answered_requests SET fingerprint = ?, accepted_at = ? WHERE request_key = ?",
        (fingerprint, now, request_key),
    )


def answer(database: sqlite3.Connection, request_key: str, outcome: Outcome) -> None:
    database.execute(
        "UPDATE answered_requests SET outcome = ? WHERE request_key = ?", (outcome, request_key)
    )


def _forget_fingerprints(forgetting: Forgetting) -> None:
    forgetting.database.execute("UPDATE answered_requests SET fingerprint = ''")


FORGETTING = (Step("answered requests", Phase.AFTER_THE_SESSIONS, _forget_fingerprints),)
