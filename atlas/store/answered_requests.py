"""The requests the desktop sent under a request key, each accepted once with how it ended, so the
same key sent again never runs twice (`api/request_keys.py`). Only a fingerprint of each request
is kept, never its words or its answer."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.forgetting import Forgetting, Phase, Step

# How long a key is kept: far past the ten minutes a desktop holds one, and a restart; short
# enough that the table stays small.
KEPT_SECONDS = 24 * 3600

# How a request ended: "done" with a result, or "refused".
type Outcome = Literal["done", "refused"]


@dataclass(frozen=True)
class Accepted:
    method: str
    # An HMAC of the method and its params (`api/request_keys.fingerprint`), never the params
    # themselves, which can hold a pasted secret or words the user had Atlas forget; empty once
    # Forget everything ran.
    fingerprint: str
    # None while the request is carried out, and when a restart cut it off; for Forget everything
    # also when it broke (docs/adr/2026-11-09-one-request-key-per-user-intent.md). The answer
    # itself is never stored: it can hold the user's words (`api/request_keys.RequestsGoing`).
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
    """Note the request accepted before it runs, so a restart midway leaves it known and
    unanswered rather than forgotten; keys past `KEPT_SECONDS` go."""
    database.execute("DELETE FROM answered_requests WHERE accepted_at < ?", (now - KEPT_SECONDS,))
    database.execute(
        "INSERT INTO answered_requests (request_key, method, fingerprint, accepted_at) "
        "VALUES (?, ?, ?, ?)",
        (request_key, method, fingerprint, now),
    )


def accept_again(
    database: sqlite3.Connection, request_key: str, fingerprint: str, *, now: float
) -> None:
    """Note a key whose outcome is unknown accepted again, to run again
    (`api/contracts/request_keys.RUN_AGAIN_WHEN_UNKNOWN`): its outcome still unknown, kept from
    `now`."""
    database.execute(
        "UPDATE answered_requests SET fingerprint = ?, accepted_at = ? WHERE request_key = ?",
        (fingerprint, now, request_key),
    )


def answer(database: sqlite3.Connection, request_key: str, outcome: Outcome) -> None:
    database.execute(
        "UPDATE answered_requests SET outcome = ? WHERE request_key = ?", (outcome, request_key)
    )


def _forget_fingerprints(forgetting: Forgetting) -> None:
    # A fingerprint is a hash of the user's words: one guessed could be checked against it.
    forgetting.database.execute("UPDATE answered_requests SET fingerprint = ''")


FORGETTING = (Step("answered requests", Phase.AFTER_THE_SESSIONS, _forget_fingerprints),)
