"""Dedicated model configuration for interactive subagents: either a faster model on the active
Claude or ChatGPT subscription or any API provider or local model server."""

import secrets
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from atlas.credential_values import remember
from atlas.model_providers import PROVIDERS, ProviderName, ServerModel, provider
from atlas.store.db import transaction
from atlas.store.vault import sealing_key

if TYPE_CHECKING:
    from atlas.store.model_keys import OpenedKey

type SubagentModelMode = Literal["subscription", "provider"]
type SubscriptionName = Literal["claude", "chatgpt"]
type ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max", "ultra"]

EFFORTS: tuple[ReasoningEffort, ...] = ("low", "medium", "high", "xhigh", "max", "ultra")
_CLAUDE_ALIASES = frozenset({"haiku", "sonnet", "opus"})
_CHATGPT_PREFIXES = ("gpt-", "o1", "o3", "o4", "codex")
_NONCE = 12


@dataclass(frozen=True)
class SubagentSubscription:
    """Dedicated model running on the user's active Claude or ChatGPT subscription."""

    subscription: SubscriptionName
    model: str
    saved_at: float
    effort: ReasoningEffort | None = None
    mode: Literal["subscription"] = "subscription"


@dataclass(frozen=True)
class SubagentProvider:
    """Dedicated API provider or local model server for interactive subagents. Never the key."""

    provider: ProviderName
    model: str
    saved_at: float
    refused_at: float | None = None
    refused_said: str | None = None
    server: ServerModel | None = None
    effort: ReasoningEffort | None = None
    mode: Literal["provider"] = "provider"


type SubagentModel = SubagentSubscription | SubagentProvider


@dataclass(frozen=True)
class SubagentProviderSpec:
    """Validated inputs for saving a provider-mode subagent model."""

    provider: str
    model: str
    key: SecretStr
    effort: str | None = None
    server: ServerModel | None = None


def checked_effort(value: str | None) -> ReasoningEffort | None:
    """Validate an optional reasoning effort."""
    from atlas.store.model_keys import KeyRefused

    if value is None:
        return None
    cleaned = value.strip().lower()
    if cleaned not in EFFORTS:
        raise KeyRefused("Choose Low, Medium, High, XHigh, Max, or Ultra effort.")
    return cleaned


def checked_subscription_model(subscription_name: SubscriptionName, model: str) -> str:
    """Validate a model chosen to run on a Claude or ChatGPT subscription."""
    from atlas.store.model_keys import KeyRefused, checked_model

    clean = checked_model(model)
    if clean is None:
        raise KeyRefused("Choose a model.")
    lowered = clean.lower()
    if subscription_name == "claude":
        if (
            lowered.startswith("claude-")
            or lowered in _CLAUDE_ALIASES
            or clean in PROVIDERS["anthropic"].models
        ):
            return clean
        raise KeyRefused(
            "Your Claude subscription only runs Claude models (such as claude-haiku-5-5 or"
            " claude-sonnet-5-5). Choose an API provider or local server to run another model."
        )
    if lowered.startswith(_CHATGPT_PREFIXES) or clean in PROVIDERS["openai"].models:
        return clean
    raise KeyRefused(
        "Your ChatGPT subscription only runs ChatGPT and Codex models (such as gpt-6.2-sol or"
        " gpt-5.6-luna). Choose an API provider or local server to run another model."
    )


def save_subagent_subscription(
    database: sqlite3.Connection,
    subscription_name: SubscriptionName,
    model: str,
    *,
    effort: str | None = None,
    now: float,
) -> SubagentSubscription:
    """Save a dedicated model on the user's Claude or ChatGPT subscription for subagents."""
    clean_model = checked_subscription_model(subscription_name, model)
    clean_effort = checked_effort(effort)
    with transaction(database):
        database.execute(
            "INSERT INTO subagent_model"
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
    return SubagentSubscription(
        subscription=subscription_name,
        model=clean_model,
        saved_at=now,
        effort=clean_effort,
    )


def save_subagent_provider(
    database: sqlite3.Connection,
    spec: SubagentProviderSpec,
    *,
    now: float,
) -> SubagentProvider:
    """Save a dedicated API provider or local model server for interactive subagents."""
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
            "INSERT INTO subagent_model"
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
    return SubagentProvider(
        provider=chosen.name,
        model=clean_model,
        saved_at=now,
        server=server,
        effort=clean_effort,
    )


def _provider_from_row(
    row: tuple[object, ...], effort_val: ReasoningEffort | None
) -> SubagentProvider | None:
    from atlas.store.model_keys import takes

    if row[2] is None:
        return None
    chosen = provider(str(row[2]))
    if chosen is None or not takes(chosen) or (chosen.base_url is None and row[7] is None):
        return None
    server = (
        None
        if row[7] is None
        else ServerModel(str(row[7]), int(cast(int, row[8])), bool(row[9]), bool(row[10]))
    )
    return SubagentProvider(
        provider=chosen.name,
        model=str(row[3]),
        saved_at=float(cast(float, row[4])),
        refused_at=cast(float | None, row[5]),
        refused_said=cast(str | None, row[6]),
        server=server,
        effort=effort_val,
    )


def saved_subagent(database: sqlite3.Connection) -> SubagentModel | None:
    """The dedicated subagent model configured in Settings, or None."""
    row = database.execute(
        "SELECT mode, subscription, provider, model, saved_at, refused_at, refused_said,"
        " address, window_tokens, acts, sees, effort FROM subagent_model"
    ).fetchone()
    if row is None:
        return None
    effort_val = cast(ReasoningEffort, row[11]) if row[11] in EFFORTS else None
    if row[0] == "subscription":
        if row[1] not in ("claude", "chatgpt"):
            return None
        return SubagentSubscription(
            subscription=cast(SubscriptionName, row[1]),
            model=str(row[3]),
            saved_at=float(row[4]),
            effort=effort_val,
        )
    if row[0] != "provider":
        return None
    return _provider_from_row(row, effort_val)


def has_working_subagent_provider(database: sqlite3.Connection) -> bool:
    sub = saved_subagent(database)
    return sub is not None and sub.mode == "provider" and sub.refused_at is None


def opened_subagent(database: sqlite3.Connection) -> "OpenedKey | None":
    """Open the sealed API key for a provider-mode subagent model, or None."""
    from atlas.store.model_keys import OpenedKey, OwnKey

    sub = saved_subagent(database)
    if sub is None or sub.mode != "provider":
        return None
    row = database.execute("SELECT sealed FROM subagent_model").fetchone()
    if row is None or row[0] is None:
        return None
    try:
        blob = bytes(row[0])
        plain = (
            AESGCM(sealing_key(database))
            .decrypt(blob[:_NONCE], blob[_NONCE:], _bound(sub.provider))
            .decode()
        )
    except (InvalidTag, ValueError, TypeError):
        return None
    remember(plain)
    own = OwnKey(
        sub.provider,
        sub.model,
        sub.saved_at,
        refused_at=sub.refused_at,
        refused_said=sub.refused_said,
        server=sub.server,
    )
    return OpenedKey(own, SecretStr(plain))


def refused_subagent(
    database: sqlite3.Connection, said: str, *, now: float, saved_at: float
) -> None:
    """Mark a refused subagent provider key unless a newer one was saved."""
    with transaction(database):
        database.execute(
            "UPDATE subagent_model SET refused_at = ?, refused_said = ?"
            " WHERE mode = 'provider' AND saved_at = ?",
            (now, said, saved_at),
        )


def remove_subagent(database: sqlite3.Connection) -> bool:
    """Whether there was a dedicated subagent model."""
    with transaction(database):
        return database.execute("DELETE FROM subagent_model").rowcount > 0


def _seal(key: bytes, provider_name: str, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _bound(provider_name))


def _bound(provider_name: str) -> bytes:
    return f"own-model-key:{provider_name}".encode()
