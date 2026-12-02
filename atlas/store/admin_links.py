"""Admin links: the links a rep sends their finance admin to connect a finance app to this profile
(`atlas.api.admin_links`). Only each link's SHA-256 is stored, never the link."""

import hashlib
import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class AdminLink:
    # The link's SHA-256, which is how it is known after it is made.
    digest: str
    provider: str
    return_address: str
    expires_at: float


def digest_of(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def save_admin_link(
    database: sqlite3.Connection,
    token: str,
    *,
    provider: str,
    return_address: str,
    now: float,
    expires_at: float,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO admin_links (token_sha256, provider, return_address, made_at, expires_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (digest_of(token), provider, return_address, now, expires_at),
        )


def live_admin_link(database: sqlite3.Connection, digest: str, *, now: float) -> AdminLink | None:
    """The link with SHA-256 `digest` while it is unexpired and hasn't connected; else None."""
    row = database.execute(
        "SELECT token_sha256, provider, return_address, expires_at FROM admin_links"
        " WHERE token_sha256 = ? AND used_at IS NULL AND expires_at > ?",
        (digest, now),
    ).fetchone()
    return None if row is None else AdminLink(*row)


def use_admin_link(database: sqlite3.Connection, digest: str, *, now: float) -> bool:
    """Mark the link connected, once: False when it already had. A sign-in it started while it
    was live may finish after it expires; that sign-in's own 10 minutes are what bound it."""
    with transaction(database):
        used = database.execute(
            "UPDATE admin_links SET used_at = ? WHERE token_sha256 = ? AND used_at IS NULL",
            (now, digest),
        )
    return used.rowcount == 1
