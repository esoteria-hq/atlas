"""Backup subscription, per-subscription usage-limit cooldowns, and time-bounded explicit approval
for falling back from exhausted $0 subscriptions to a saved paid API key."""

import sqlite3
from dataclasses import dataclass
from typing import cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from atlas.credential_values import remember
from atlas.store import model_keys
from atlas.store.db import transaction
from atlas.store.model_keys import (
    KeyRefused,
    SignIn,
    SignInFolder,
    Subscription,
    SubscriptionName,
    checked_model,
    checked_sign_in,
)
from atlas.store.vault import sealing_key

# Cooldown duration when a plan hits its usage limit without reporting `resets_at`.
DEFAULT_COOLDOWN_SECONDS = 30 * 60.0
_NONCE = 12
_TOKEN_BOUND = b"claude-subscription-token"


@dataclass(frozen=True)
class Cooldown:
    """An active rate/usage-limit cooldown for one subscription."""

    name: SubscriptionName
    limited_at: float
    resets_at: float | None
    reason: str

    def effective_reset(self) -> float:
        return (
            self.resets_at
            if self.resets_at is not None
            else self.limited_at + DEFAULT_COOLDOWN_SECONDS
        )


@dataclass(frozen=True)
class SubscriptionSpec:
    """Checked parameters for saving a primary or backup subscription."""

    name: SubscriptionName
    token: SecretStr | None = None
    sign_in: SignInFolder | None = None
    version: str | None = None
    model: str | None = None


@dataclass(frozen=True)
class PaidFallback:
    """Explicit user approval to use a saved paid API key until `until_at`."""

    approved_at: float
    until_at: float


def _row_to_subscription(row: tuple[object, ...]) -> Subscription | None:
    raw_name = row[0]
    if raw_name not in ("claude", "chatgpt"):
        return None
    name: SubscriptionName = raw_name
    sign_in: SignIn = "token" if row[2] is not None else "atlas" if row[4] else "program"
    return Subscription(
        name,
        float(cast(float, row[1])),
        sign_in=sign_in,
        version=cast(str | None, row[3]),
        model=cast(str | None, row[5]),
    )


def backup(database: sqlite3.Connection) -> Subscription | None:
    """The optional backup subscription, or None when only one (or no) subscription is saved."""
    row = database.execute(
        "SELECT name, chosen_at, token, version, atlas_sign_in, model FROM subscription_backup"
    ).fetchone()
    return _row_to_subscription(row) if row is not None else None


def save_backup(
    database: sqlite3.Connection,
    spec: SubscriptionSpec,
    *,
    now: float,
) -> Subscription:
    """Save a backup subscription beside the primary. Refuses when no primary exists or when
    `spec.name` matches the primary."""
    name = spec.name
    primary = model_keys.subscription(database)
    if primary is None:
        raise KeyRefused("Connect a primary subscription before adding a backup.")
    if primary.name == name:
        raise KeyRefused("Choose the other subscription as your backup.")
    if spec.token is not None and name != "claude":
        raise KeyRefused("Only a Claude subscription takes a sign-in token.")
    token = checked_sign_in(spec.token, spec.sign_in)
    clean_model = checked_model(spec.model)
    version = spec.version if name == "chatgpt" else None
    plain = token.get_secret_value() if token is not None else None
    sealed = model_keys.seal_subscription_token(database, plain) if plain is not None else None
    keep = token is None and spec.sign_in is None
    atlas = 1 if spec.sign_in == "atlas" else 0
    with transaction(database):
        database.execute("DELETE FROM subscription_cooldown WHERE name = ?", (name,))
        database.execute(
            "INSERT INTO subscription_backup"
            " (id, name, chosen_at, token, version, atlas_sign_in, model)"
            " VALUES (1, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name,"
            " chosen_at = excluded.chosen_at, version = excluded.version,"
            " model = excluded.model,"
            " token = CASE WHEN ? AND subscription_backup.name = excluded.name"
            " THEN subscription_backup.token ELSE excluded.token END,"
            " atlas_sign_in = CASE WHEN ? AND subscription_backup.name = excluded.name"
            " THEN subscription_backup.atlas_sign_in ELSE excluded.atlas_sign_in END",
            (name, now, sealed, version, atlas, clean_model, keep, keep),
        )
    if plain is not None:
        remember(plain)
    saved = backup(database)
    assert saved is not None
    return saved


def remove_backup(database: sqlite3.Connection) -> bool:
    """Remove any backup subscription and its cooldown."""
    with transaction(database):
        existing = backup(database)
        if existing is not None:
            database.execute("DELETE FROM subscription_cooldown WHERE name = ?", (existing.name,))
        return database.execute("DELETE FROM subscription_backup").rowcount > 0


def swap(database: sqlite3.Connection, *, now: float) -> tuple[Subscription, Subscription] | None:
    """Atomically swap primary (`model_subscription`) and backup (`subscription_backup`). Returns
    `(new_primary, new_backup)` or None when no backup exists."""
    with transaction(database):
        prim = database.execute(
            "SELECT name, chosen_at, token, version, atlas_sign_in, model FROM model_subscription"
        ).fetchone()
        back = database.execute(
            "SELECT name, chosen_at, token, version, atlas_sign_in, model FROM subscription_backup"
        ).fetchone()
        if prim is None or back is None:
            return None
        database.execute(
            "UPDATE model_subscription"
            " SET name = ?, chosen_at = ?, token = ?, version = ?, atlas_sign_in = ?, model = ?"
            " WHERE id = 1",
            (back[0], now, back[2], back[3], back[4], back[5]),
        )
        database.execute(
            "UPDATE subscription_backup"
            " SET name = ?, chosen_at = ?, token = ?, version = ?, atlas_sign_in = ?, model = ?"
            " WHERE id = 1",
            (prim[0], prim[1], prim[2], prim[3], prim[4], prim[5]),
        )
    new_primary = model_keys.subscription(database)
    new_backup = backup(database)
    assert new_primary is not None and new_backup is not None
    return new_primary, new_backup


def subscription_for(database: sqlite3.Connection, name: SubscriptionName) -> Subscription | None:
    """The saved subscription record for `name`, whether it is primary or backup."""
    primary = model_keys.subscription(database)
    if primary is not None and primary.name == name:
        return primary
    secondary = backup(database)
    if secondary is not None and secondary.name == name:
        return secondary
    return None


def token_for(database: sqlite3.Connection, name: SubscriptionName) -> SecretStr | None:
    """The opened Claude `setup-token` for `name` from whichever slot holds it."""
    if name != "claude":
        return None
    for table in ("model_subscription", "subscription_backup"):
        row = database.execute(f"SELECT token FROM {table} WHERE name = 'claude'").fetchone()
        if row is not None and row[0] is not None:
            blob = bytes(row[0])
            try:
                plain = (
                    AESGCM(sealing_key(database))
                    .decrypt(blob[:_NONCE], blob[_NONCE:], _TOKEN_BOUND)
                    .decode()
                )
            except (InvalidTag, ValueError):
                return None
            remember(plain)
            return SecretStr(plain)
    return None


def record_cooldown(
    database: sqlite3.Connection,
    name: SubscriptionName,
    *,
    now: float,
    resets_at: float | None,
    reason: str,
) -> Cooldown:
    """Record a usage-limit cooldown for `name`."""
    with transaction(database):
        database.execute(
            "INSERT INTO subscription_cooldown (name, limited_at, resets_at, reason)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT (name) DO UPDATE SET limited_at = excluded.limited_at,"
            " resets_at = excluded.resets_at, reason = excluded.reason",
            (name, now, resets_at, reason),
        )
    return Cooldown(name, now, resets_at, reason)


def clear_cooldown(database: sqlite3.Connection, name: SubscriptionName) -> None:
    """Clear any recorded cooldown for `name`."""
    with transaction(database):
        database.execute("DELETE FROM subscription_cooldown WHERE name = ?", (name,))


def active_cooldown(
    database: sqlite3.Connection, name: SubscriptionName, *, now: float
) -> Cooldown | None:
    """The active cooldown for `name` at `now`, or None once expired."""
    row = database.execute(
        "SELECT name, limited_at, resets_at, reason FROM subscription_cooldown WHERE name = ?",
        (name,),
    ).fetchone()
    if row is None or row[0] not in ("claude", "chatgpt"):
        return None
    cooldown = Cooldown(
        cast(SubscriptionName, row[0]),
        float(row[1]),
        float(row[2]) if row[2] is not None else None,
        str(row[3]),
    )
    return cooldown if now < cooldown.effective_reset() else None


def active_cooldowns(
    database: sqlite3.Connection, *, now: float
) -> dict[SubscriptionName, Cooldown]:
    """All currently active subscription cooldowns at `now`."""
    rows = database.execute(
        "SELECT name, limited_at, resets_at, reason FROM subscription_cooldown"
    ).fetchall()
    result: dict[SubscriptionName, Cooldown] = {}
    for row in rows:
        if row[0] not in ("claude", "chatgpt"):
            continue
        cooldown = Cooldown(
            cast(SubscriptionName, row[0]),
            float(row[1]),
            float(row[2]) if row[2] is not None else None,
            str(row[3]),
        )
        if now < cooldown.effective_reset():
            result[cooldown.name] = cooldown
    return result


def approve_paid_fallback(
    database: sqlite3.Connection, *, now: float, until_at: float
) -> PaidFallback:
    """Record explicit user consent to fall back to the saved paid API key until `until_at`."""
    with transaction(database):
        database.execute(
            "INSERT INTO subscription_paid_fallback (id, approved_at, until_at)"
            " VALUES (1, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET approved_at = excluded.approved_at,"
            " until_at = excluded.until_at",
            (now, until_at),
        )
    return PaidFallback(now, until_at)


def clear_paid_fallback(database: sqlite3.Connection) -> None:
    """Revoke paid API-key fallback approval."""
    with transaction(database):
        database.execute("DELETE FROM subscription_paid_fallback")


def active_paid_fallback(database: sqlite3.Connection, *, now: float) -> PaidFallback | None:
    """The active explicit paid-key fallback approval at `now`, or None when absent or expired."""
    row = database.execute(
        "SELECT approved_at, until_at FROM subscription_paid_fallback WHERE id = 1"
    ).fetchone()
    if row is None:
        return None
    approved = PaidFallback(float(row[0]), float(row[1]))
    return approved if now < approved.until_at else None
