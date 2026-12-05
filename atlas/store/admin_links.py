"""Admin links a user sends their finance admin to connect a finance app, kept only as each
link's SHA-256."""

import hashlib
import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class AdminLink:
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
    """None once expired or connected."""
    row = database.execute(
        "SELECT token_sha256, provider, return_address, expires_at FROM admin_links"
        " WHERE token_sha256 = ? AND used_at IS NULL AND expires_at > ?",
        (digest, now),
    ).fetchone()
    return None if row is None else AdminLink(*row)


def use_admin_link(database: sqlite3.Connection, digest: str, *, now: float) -> bool:
    """Marks it connected, once: False when it already had."""
    with transaction(database):
        used = database.execute(
            "UPDATE admin_links SET used_at = ? WHERE token_sha256 = ? AND used_at IS NULL",
            (now, digest),
        )
    return used.rowcount == 1
