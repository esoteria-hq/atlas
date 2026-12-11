"""Pending OAuth sign-in flows kept across restarts, keyed only by each state's SHA-256."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from typing import cast

from atlas.store.db import transaction


@dataclass(frozen=True)
class SignInFlow:
    provider: str
    verifier: str
    redirect_uri: str
    started_at: float
    expires_at: float
    # The user's own address, for an app at it, and the settings the connection keeps.
    at: str | None = None
    settings: dict[str, str] = field(default_factory=dict[str, str])
    # The SHA-256 of the admin link that started it; None for the user's own sign-in.
    admin_link: str | None = None


def digest_of(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def save_flow(database: sqlite3.Connection, state: str, flow: SignInFlow) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO sign_in_flows"
            " (state_sha256, provider, verifier, redirect_uri, started_at, expires_at, at,"
            " settings_json, admin_link)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                digest_of(state),
                flow.provider,
                flow.verifier,
                flow.redirect_uri,
                flow.started_at,
                flow.expires_at,
                flow.at,
                json.dumps(flow.settings),
                flow.admin_link,
            ),
        )


def consume_flow(database: sqlite3.Connection, state: str, *, now: float) -> SignInFlow | None:
    """Atomically reads and deletes the flow for `state`; None if missing or expired."""
    digest = digest_of(state)
    with transaction(database):
        row = database.execute(
            "SELECT provider, verifier, redirect_uri, started_at, expires_at, at,"
            " settings_json, admin_link"
            " FROM sign_in_flows WHERE state_sha256 = ?",
            (digest,),
        ).fetchone()
        if row is None:
            return None
        database.execute("DELETE FROM sign_in_flows WHERE state_sha256 = ?", (digest,))
    provider, verifier, redirect_uri, started_at, expires_at, at, settings_json, admin_link = row
    if expires_at < now:
        return None
    raw_settings: object = json.loads(settings_json)
    settings = (
        {str(k): str(v) for k, v in cast(dict[object, object], raw_settings).items()}
        if isinstance(raw_settings, dict)
        else {}
    )
    return SignInFlow(
        provider=provider,
        verifier=verifier,
        redirect_uri=redirect_uri,
        started_at=started_at,
        expires_at=expires_at,
        at=at,
        settings=settings,
        admin_link=admin_link,
    )


def prune_expired_flows(database: sqlite3.Connection, *, now: float) -> int:
    """Deletes expired sign-in flows and returns how many were removed."""
    with transaction(database):
        deleted = database.execute("DELETE FROM sign_in_flows WHERE expires_at < ?", (now,))
    return deleted.rowcount
