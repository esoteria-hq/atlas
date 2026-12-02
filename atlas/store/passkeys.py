"""Each computer's passkey and the one-time challenges a purchase's Approve is signed over
(`approvals.spend_approval` checks the signature): a Device registers one public key, once, and a
challenge is taken at most once, before it runs out."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction

type PasskeyAlgorithm = Literal["es256", "rs256"]


@dataclass(frozen=True)
class Passkey:
    device_id: str
    # DER SubjectPublicKeyInfo.
    public_key: bytes
    algorithm: PasskeyAlgorithm
    registered_at: float


@dataclass(frozen=True)
class Challenge:
    id: str
    device_id: str
    card_id: str
    challenge: bytes
    expires_at: float


class AlreadyRegistered(Exception):
    """This computer has a passkey already; a second never replaces it."""


def passkey_of(database: sqlite3.Connection, device_id: str) -> Passkey | None:
    row = database.execute(
        "SELECT device_id, public_key, algorithm, registered_at FROM passkeys WHERE device_id = ?",
        (device_id,),
    ).fetchone()
    return None if row is None else Passkey(row[0], bytes(row[1]), row[2], row[3])


def register(
    database: sqlite3.Connection,
    device_id: str,
    public_key: bytes,
    algorithm: PasskeyAlgorithm,
    *,
    now: float,
) -> None:
    """Keep `device_id`'s passkey. Raises AlreadyRegistered when it has one: a key someone else
    sends for this computer must never take the place of the user's."""
    with transaction(database):
        try:
            database.execute(
                "INSERT INTO passkeys (device_id, public_key, algorithm, registered_at)"
                " VALUES (?, ?, ?, ?)",
                (device_id, public_key, algorithm, now),
            )
        except sqlite3.IntegrityError as error:
            raise AlreadyRegistered(device_id) from error


def issue(
    database: sqlite3.Connection,
    *,
    device_id: str,
    card_id: str,
    challenge: bytes,
    now: float,
    lasts: float,
) -> Challenge:
    """A new challenge for `card_id`, good for `lasts` seconds; challenges already run out are
    dropped on the way."""
    issued = Challenge(uuid.uuid4().hex, device_id, card_id, challenge, now + lasts)
    with transaction(database):
        database.execute("DELETE FROM passkey_challenges WHERE expires_at <= ?", (now,))
        database.execute(
            "INSERT INTO passkey_challenges (id, device_id, card_id, challenge, expires_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (issued.id, device_id, card_id, challenge, issued.expires_at),
        )
    return issued


def take(database: sqlite3.Connection, challenge_id: str, *, now: float) -> Challenge | None:
    """The challenge, marked taken, while it is untaken and not run out; None otherwise, so an
    assertion is good for one Approve only."""
    with transaction(database):
        row = database.execute(
            "UPDATE passkey_challenges SET taken_at = ?"
            " WHERE id = ? AND taken_at IS NULL AND expires_at > ?"
            " RETURNING id, device_id, card_id, challenge, expires_at",
            (now, challenge_id, now),
        ).fetchone()
    return None if row is None else Challenge(row[0], row[1], row[2], bytes(row[3]), row[4])
