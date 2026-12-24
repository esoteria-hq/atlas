"""Dedicated model and effort configuration for background runs (routines, wake-ups, hourly
rounds, memory upkeep): inherit the primary model with explicit effort, run a faster model on the
active Claude or ChatGPT subscription, or use any API provider or local model server."""

import secrets
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from atlas.credential_values import remember
from atlas.model_providers import ProviderName, ServerModel, provider
from atlas.store.db import transaction
from atlas.store.subagent_models import (
    EFFORTS,
    ReasoningEffort,
    SubscriptionName,
    checked_effort,
    checked_subscription_model,
)
from atlas.store.vault import sealing_key

if TYPE_CHECKING:
    from atlas.store.model_keys import OpenedKey, OwnKey

type BackgroundModelMode = Literal["inherit", "subscription", "provider"]
_NONCE = 12


@dataclass(frozen=True)
class BackgroundInherit:
    """Background runs stay on the primary model with an explicit reasoning effort."""

    saved_at: float
    effort: ReasoningEffort | None = None
    mode: Literal["inherit"] = "inherit"


@dataclass(frozen=True)
class BackgroundSubscription:
    """Dedicated model running on the user's active Claude or ChatGPT subscription."""

    subscription: SubscriptionName
    model: str
    saved_at: float
    effort: ReasoningEffort | None = None
    mode: Literal["subscription"] = "subscription"


@dataclass(frozen=True)
class BackgroundProvider:
    """Dedicated API provider or local model server for background runs. Never the key."""

    provider: ProviderName
    model: str
    saved_at: float
    refused_at: float | None = None
    refused_said: str | None = None
    server: ServerModel | None = None
    effort: ReasoningEffort | None = None
    mode: Literal["provider"] = "provider"


type BackgroundModel = BackgroundInherit | BackgroundSubscription | BackgroundProvider


@dataclass(frozen=True)
class BackgroundProviderSpec:
    """Validated inputs for saving a provider-mode background model."""

    provider: str
    model: str
    key: SecretStr
    effort: str | None = None
    server: ServerModel | None = None


def save_background_inherit(
    database: sqlite3.Connection,
    *,
    effort: str | None = None,
    now: float,
) -> BackgroundInherit:
    """Save an explicit reasoning effort for background runs while inheriting the primary model."""
    clean_effort = checked_effort(effort)
    with transaction(database):
        database.execute(
            "INSERT INTO background_model_key"
            " (id, mode, subscription, provider, model, sealed, saved_at, refused_at,"
            " refused_said, address, window_tokens, acts, sees, effort)"
            " VALUES (1, 'inherit', NULL, NULL, NULL, NULL, ?, NULL, NULL, NULL, NULL, NULL, NULL,"
            " ?)"
            " ON CONFLICT (id) DO UPDATE SET mode = excluded.mode, subscription = NULL,"
            " provider = NULL, model = NULL, sealed = NULL, saved_at = excluded.saved_at,"
            " refused_at = NULL, refused_said = NULL, address = NULL, window_tokens = NULL,"
            " acts = NULL, sees = NULL, effort = excluded.effort",
            (now, clean_effort),
        )
    return BackgroundInherit(saved_at=now, effort=clean_effort)


def save_background_subscription(
    database: sqlite3.Connection,
    subscription_name: SubscriptionName,
    model: str,
    *,
    effort: str | None = None,
    now: float,
) -> BackgroundSubscription:
    """Save a dedicated model on the user's Claude or ChatGPT subscription for background runs."""
    clean_model = checked_subscription_model(subscription_name, model)
    clean_effort = checked_effort(effort)
    with transaction(database):
        database.execute(
            "INSERT INTO background_model_key"
            " (id, mode, subscription, provider, model, sealed, saved_at, refused_at,"
            " refused_said, address, window_tokens, acts, sees, effort)"
            " VALUES (1, 'subscription', ?, NULL, ?, NULL, ?, NULL, NULL, NULL, NULL, NULL, NULL,"
            " ?)"
            " ON CONFLICT (id) DO UPDATE SET mode = excluded.mode,"
            " subscription = excluded.subscription, provider = NULL, model = excluded.model,"
            " sealed = NULL, saved_at = excluded.saved_at, refused_at = NULL,"
            " refused_said = NULL, address = NULL, window_tokens = NULL, acts = NULL,"
            " sees = NULL, effort = excluded.effort",
            (subscription_name, clean_model, now, clean_effort),
        )
    return BackgroundSubscription(
        subscription=subscription_name,
        model=clean_model,
        saved_at=now,
        effort=clean_effort,
    )


def save_background_provider(
    database: sqlite3.Connection,
    spec: BackgroundProviderSpec,
    *,
    now: float,
) -> BackgroundProvider:
    """Save a dedicated API provider or local model server for background runs."""
    from atlas.store.model_keys import KeyRefused, checked

    chosen, clean_model, clean_key = checked(spec.provider, spec.model, spec.key)
    clean_effort = checked_effort(spec.effort)
    server = spec.server
    if chosen.base_url is None and server is None:
        raise KeyRefused(
            "Type the address of your model server, such as http://localhost:11434 for Ollama."
        )
    if chosen.base_url is not None and server is not None:
        raise KeyRefused(f"{chosen.shown} takes no address: Atlas knows where it is.")
    plain = clean_key.get_secret_value()
    sealed = _seal(sealing_key(database), chosen.name, plain)
    with transaction(database):
        database.execute(
            "INSERT INTO background_model_key"
            " (id, mode, subscription, provider, model, sealed, saved_at, refused_at,"
            " refused_said, address, window_tokens, acts, sees, effort)"
            " VALUES (1, 'provider', NULL, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET mode = excluded.mode, subscription = NULL,"
            " provider = excluded.provider, model = excluded.model, sealed = excluded.sealed,"
            " saved_at = excluded.saved_at, refused_at = NULL, refused_said = NULL,"
            " address = excluded.address, window_tokens = excluded.window_tokens,"
            " acts = excluded.acts, sees = excluded.sees, effort = excluded.effort",
            (
                chosen.name,
                clean_model,
                sealed,
                now,
                server.address if server else None,
                server.window if server else None,
                server.acts if server else None,
                server.sees if server else None,
                clean_effort,
            ),
        )
    remember(plain)
    return BackgroundProvider(
        provider=chosen.name,
        model=clean_model,
        saved_at=now,
        server=server,
        effort=clean_effort,
    )


def _provider_from_row(
    row: tuple[object, ...], effort_val: ReasoningEffort | None
) -> BackgroundProvider | None:
    from atlas.store.model_keys import takes

    if row[2] is None or row[3] is None:
        return None
    chosen = provider(str(row[2]))
    if chosen is None or not takes(chosen) or (chosen.base_url is None and row[7] is None):
        return None
    server = (
        None
        if row[7] is None
        else ServerModel(str(row[7]), int(cast(int, row[8])), bool(row[9]), bool(row[10]))
    )
    return BackgroundProvider(
        provider=chosen.name,
        model=str(row[3]),
        saved_at=float(cast(float, row[4])),
        refused_at=cast(float | None, row[5]),
        refused_said=cast(str | None, row[6]),
        server=server,
        effort=effort_val,
    )


def saved_background_setting(database: sqlite3.Connection) -> BackgroundModel | None:
    """The dedicated background model or effort setting configured in Settings, or None."""
    row = database.execute(
        "SELECT mode, subscription, provider, model, saved_at, refused_at, refused_said,"
        " address, window_tokens, acts, sees, effort FROM background_model_key"
    ).fetchone()
    if row is None:
        return None
    effort_val = cast(ReasoningEffort, row[11]) if row[11] in EFFORTS else None
    if row[0] == "inherit":
        return BackgroundInherit(saved_at=float(row[4]), effort=effort_val)
    if row[0] == "subscription":
        if row[1] not in ("claude", "chatgpt") or row[3] is None:
            return None
        return BackgroundSubscription(
            subscription=cast(SubscriptionName, row[1]),
            model=str(row[3]),
            saved_at=float(row[4]),
            effort=effort_val,
        )
    if row[0] != "provider":
        return None
    return _provider_from_row(row, effort_val)


def saved_background(database: sqlite3.Connection) -> "OwnKey | None":
    """The dedicated provider-mode background model key, or None when unset or not provider mode."""
    from atlas.store.model_keys import OwnKey

    bg = saved_background_setting(database)
    if bg is None or bg.mode != "provider":
        return None
    return OwnKey(
        bg.provider,
        bg.model,
        bg.saved_at,
        refused_at=bg.refused_at,
        refused_said=bg.refused_said,
        server=bg.server,
    )


def has_working_background(database: sqlite3.Connection) -> bool:
    bg = saved_background(database)
    return bg is not None and bg.refused_at is None


def opened_background(database: sqlite3.Connection) -> "OpenedKey | None":
    """Open the sealed background model key, if one is saved in provider mode and readable."""
    from atlas.store.model_keys import OpenedKey

    own = saved_background(database)
    if own is None:
        return None
    row = database.execute("SELECT sealed FROM background_model_key").fetchone()
    if row is None or row[0] is None:
        return None
    try:
        blob = bytes(row[0])
        plain = (
            AESGCM(sealing_key(database))
            .decrypt(blob[:_NONCE], blob[_NONCE:], _bound(own.provider))
            .decode()
        )
    except (InvalidTag, ValueError, TypeError):
        return None
    remember(plain)
    return OpenedKey(own, SecretStr(plain))


def refused_background(
    database: sqlite3.Connection, said: str, *, now: float, saved_at: float
) -> None:
    """Mark a refused background provider key unless a newer one was saved."""
    with transaction(database):
        database.execute(
            "UPDATE background_model_key SET refused_at = ?, refused_said = ?"
            " WHERE mode = 'provider' AND saved_at = ?",
            (now, said, saved_at),
        )


def remove_background(database: sqlite3.Connection) -> bool:
    """Whether there was a dedicated background model setting."""
    with transaction(database):
        return database.execute("DELETE FROM background_model_key").rowcount > 0


def _seal(key: bytes, provider_name: str, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _bound(provider_name))


def _bound(provider_name: str) -> bytes:
    return f"own-model-key:{provider_name}".encode()
