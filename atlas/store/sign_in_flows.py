"""Pending OAuth sign-in flows kept across restarts, keyed only by each state's SHA-256."""

import base64
import binascii
import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass, field
from typing import cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from atlas.sign_in_return import SignInClient
from atlas.store.db import transaction

_NONCE = 12


def _flow_key(state: str) -> bytes:
    return hashlib.sha256(b"atlas-sign-in-flow:" + state.encode()).digest()


def _seal_verifier(state: str, digest: str, verifier: str) -> str:
    nonce = os.urandom(_NONCE)
    ciphertext = AESGCM(_flow_key(state)).encrypt(nonce, verifier.encode(), digest.encode())
    return base64.b64encode(nonce + ciphertext).decode("ascii")


def _unseal_verifier(state: str, digest: str, stored: str) -> str | None:
    try:
        raw = base64.b64decode(stored.encode("ascii"))
        if len(raw) <= _NONCE:
            return None
        return (
            AESGCM(_flow_key(state)).decrypt(raw[:_NONCE], raw[_NONCE:], digest.encode()).decode()
        )
    except (ValueError, InvalidTag, binascii.Error):
        return None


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
    client: SignInClient = "desktop"


def _normalize_client(value: object) -> SignInClient:
    if value == "web":
        return "web"
    if value == "website":
        return "website"
    return "desktop"


def digest_of(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def save_flow(database: sqlite3.Connection, state: str, flow: SignInFlow) -> None:
    digest = digest_of(state)
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO sign_in_flows"
            " (state_sha256, provider, verifier, redirect_uri, started_at, expires_at, at,"
            " settings_json, admin_link, client)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                digest,
                flow.provider,
                _seal_verifier(state, digest, flow.verifier),
                flow.redirect_uri,
                flow.started_at,
                flow.expires_at,
                flow.at,
                json.dumps(flow.settings),
                flow.admin_link,
                flow.client,
            ),
        )


def consume_flow(database: sqlite3.Connection, state: str, *, now: float) -> SignInFlow | None:
    """Atomically reads and deletes the flow for `state`; None if missing or expired."""
    digest = digest_of(state)
    with transaction(database):
        row = database.execute(
            "SELECT provider, verifier, redirect_uri, started_at, expires_at, at,"
            " settings_json, admin_link, client"
            " FROM sign_in_flows WHERE state_sha256 = ?",
            (digest,),
        ).fetchone()
        if row is None:
            return None
        database.execute("DELETE FROM sign_in_flows WHERE state_sha256 = ?", (digest,))
    (
        provider,
        sealed_verifier,
        redirect_uri,
        started_at,
        expires_at,
        at,
        settings_json,
        admin_link,
        raw_client,
    ) = row
    if expires_at < now:
        return None
    verifier = _unseal_verifier(state, digest, sealed_verifier)
    if verifier is None:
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
        client=_normalize_client(raw_client),
    )


def flow_waits(database: sqlite3.Connection, provider: str, *, now: float) -> bool:
    """Whether a sign-in with `provider` is still waiting for the user's browser to come back."""
    row = database.execute(
        "SELECT 1 FROM sign_in_flows WHERE provider = ? AND expires_at >= ? LIMIT 1",
        (provider, now),
    ).fetchone()
    return row is not None


def drop_flows(database: sqlite3.Connection, provider: str) -> None:
    """Ends every waiting sign-in with `provider`: a browser coming back from one finds it gone."""
    with transaction(database):
        database.execute("DELETE FROM sign_in_flows WHERE provider = ?", (provider,))


def prune_expired_flows(database: sqlite3.Connection, *, now: float) -> int:
    """Deletes expired sign-in flows and returns how many were removed."""
    with transaction(database):
        deleted = database.execute("DELETE FROM sign_in_flows WHERE expires_at < ?", (now,))
    return deleted.rowcount
