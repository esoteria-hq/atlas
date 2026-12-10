"""The user's own model key and the Plan the gateway named, which together say whose key the
profile's model calls go out on, and the user's choice to run their chats on a subscription of
their own (docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md).
The model never sees the key
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md)."""

import secrets
import sqlite3
import unicodedata
from dataclasses import dataclass
from typing import Literal, cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from atlas import config
from atlas.bearer import RunsOn
from atlas.credential_values import SHORTEST_MASKED, remember
from atlas.model_providers import (
    PROVIDERS,
    AddressRefused,
    PromptSize,
    Provider,
    ProviderName,
    ServerModel,
    provider,
    server_address,
)
from atlas.store.db import transaction
from atlas.store.forgetting import Forgetting, Phase, Step
from atlas.store.vault import sealing_key

type PlanKey = RunsOn
type ModelUse = Literal["atlas-key", "own-key", "needs-key", "key-refused"]
type SubscriptionName = Literal["claude", "chatgpt"]
type SubagentModelMode = Literal["subscription", "provider"]
type ReasoningEffort = Literal["low", "medium", "high", "max"]
EFFORTS: tuple[ReasoningEffort, ...] = ("low", "medium", "high", "max")
_CLAUDE_ALIASES = frozenset({"haiku", "sonnet", "opus"})
_OPENAI_PREFIXES = ("gpt-", "o1", "o3", "o4", "codex")
# Where the chosen plan's program signs in from: its own folder, the login the user's terminal
# uses too, or Atlas's own folder for it (`paths.plan_sign_in_dir`), an account for Atlas alone.
type SignInFolder = Literal["program", "atlas"]
# How the chosen plan signs in: from a folder, or for Claude with a token `claude setup-token` gave.
type SignIn = SignInFolder | Literal["token"]

LEAST_KEY = SHORTEST_MASKED
MOST_KEY = 4096
MOST_MODEL = 200
# The shortest token kept from `claude setup-token`, which prints one of over a hundred characters.
LEAST_TOKEN = 20
_NONCE = 12
_TOKEN_BOUND = b"claude-subscription-token"


class KeyRefused(ValueError):
    """The key can't be saved as given; the message says why, in the user's words."""


@dataclass(frozen=True)
class OwnKey:
    provider: ProviderName
    model: str
    saved_at: float
    # None while it works.
    refused_at: float | None = None
    refused_said: str | None = None
    # The user's own model server, as its check found it; None for a provider's key.
    server: ServerModel | None = None


@dataclass(frozen=True)
class Subscription:
    name: SubscriptionName
    chosen_at: float
    sign_in: SignIn
    version: str | None = None
    model: str | None = None


@dataclass(frozen=True)
class OpenedKey:
    own: OwnKey
    key: SecretStr


@dataclass(frozen=True)
class SubagentModel:
    """Dedicated model configured for interactive subagents: either a faster model on the active
    Claude or ChatGPT subscription (`mode == 'subscription'`) or any API provider / local server
    (`mode == 'provider'`). Never the key."""

    mode: SubagentModelMode
    model: str
    saved_at: float
    subscription: SubscriptionName | None = None
    provider: ProviderName | None = None
    refused_at: float | None = None
    refused_said: str | None = None
    server: ServerModel | None = None
    effort: ReasoningEffort | None = None


def atlas_stands_in(plan: PlanKey | None, *, atlas_key: bool) -> bool:
    """On Atlas's Plan; with no gateway naming one, only while `atlas_key`; never on the own-key
    Plan."""
    return plan == "atlas-key" or (plan is None and atlas_key)


def use(plan: PlanKey | None, own: OwnKey | None, *, atlas_key: bool) -> ModelUse:
    """The user's key while it works; else Atlas's where it stands in; else none, so a missing or
    refused key stops calls."""
    working = own is not None and own.refused_at is None
    if working:
        return "own-key"
    if not atlas_stands_in(plan, atlas_key=atlas_key):
        return "needs-key" if own is None else "key-refused"
    return "atlas-key"


RUN_IT_YOURSELF = (
    "Your own model works on Atlas you run yourself. Choose a provider's key here instead."
)


def takes(chosen: Provider) -> bool:
    return chosen.base_url is not None or config.self_hosted()


def checked(provider_name: str, model: str, key: SecretStr) -> tuple[Provider, str, SecretStr]:
    """Raises KeyRefused, in the user's words, for a provider Atlas doesn't take, no model, one too
    long or holding a control character, or a key of the wrong size. A model server may take an
    empty key."""
    chosen = provider(provider_name)
    if chosen is None:
        raise KeyRefused(f"Atlas doesn't take a key for {provider_name}.")
    if not takes(chosen):
        raise KeyRefused(RUN_IT_YOURSELF)
    plain, model = key.get_secret_value().strip(), model.strip()
    if not model:
        raise KeyRefused("Choose a model.")
    if len(model) > MOST_MODEL:
        raise KeyRefused(f"That model name is too long: use at most {MOST_MODEL} characters.")
    if any(unicodedata.category(c).startswith("C") for c in model):
        raise KeyRefused(
            "A model name can't hold a line break or tab. Type it on one line, as your provider"
            " names it."
        )
    keyless = chosen.base_url is None and not plain
    if not keyless and (
        len(plain) < LEAST_KEY or len(plain) > MOST_KEY or any(c.isspace() for c in plain)
    ):
        raise KeyRefused(f"That doesn't look like a key from {chosen.shown}.")
    return chosen, model, SecretStr(plain)


def save(
    database: sqlite3.Connection,
    provider_name: str,
    model: str,
    key: SecretStr,
    *,
    now: float,
    server: ServerModel | None = None,
    keep_subscription: bool = False,
) -> OwnKey:
    """Replaces any key before. Raises KeyRefused as `checked` does, for a model server without
    `server` or a provider with one, and VaultUnavailable. Clears any active subscription unless
    `keep_subscription` is true (so a subscription user can keep a companion API key for coding
    jobs, pictures, and reruns)."""
    chosen, model, key = checked(provider_name, model, key)
    if chosen.base_url is None and server is None:
        raise KeyRefused(
            "Type the address of your model server, such as http://localhost:11434 for Ollama."
        )
    if chosen.base_url is not None and server is not None:
        raise KeyRefused(f"{chosen.shown} takes no address: Atlas knows where it is.")
    plain = key.get_secret_value()
    sealed = _seal(sealing_key(database), chosen.name, plain)
    with transaction(database):
        if not keep_subscription:
            database.execute("DELETE FROM model_subscription")
            database.execute("DELETE FROM subagent_model WHERE mode = 'subscription'")
        _upsert_key_row(database, "own_model_key", chosen.name, model, sealed, now, server)
    remember(plain)
    return OwnKey(chosen.name, model, now, server=server)


def save_background(
    database: sqlite3.Connection,
    provider_name: str,
    model: str,
    key: SecretStr,
    *,
    now: float,
    server: ServerModel | None = None,
) -> OwnKey:
    """Save a dedicated model for background runs (routines, wake-ups, rounds, memory upkeep)
    without affecting the primary chat model or active subscription."""
    chosen, model, key = checked(provider_name, model, key)
    if chosen.base_url is None and server is None:
        raise KeyRefused(
            "Type the address of your model server, such as http://localhost:11434 for Ollama."
        )
    if chosen.base_url is not None and server is not None:
        raise KeyRefused(f"{chosen.shown} takes no address: Atlas knows where it is.")
    plain = key.get_secret_value()
    sealed = _seal(sealing_key(database), chosen.name, plain)
    with transaction(database):
        _upsert_key_row(database, "background_model_key", chosen.name, model, sealed, now, server)
    remember(plain)
    return OwnKey(chosen.name, model, now, server=server)


def _upsert_key_row(
    database: sqlite3.Connection,
    table: Literal["own_model_key", "background_model_key"],
    provider_name: ProviderName,
    model: str,
    sealed: bytes,
    now: float,
    server: ServerModel | None,
) -> None:
    database.execute(
        f"INSERT INTO {table}"
        " (id, provider, model, sealed, saved_at, address, window_tokens, acts, sees)"
        " VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (id) DO UPDATE SET provider = excluded.provider,"
        " model = excluded.model, sealed = excluded.sealed, saved_at = excluded.saved_at,"
        " refused_at = NULL, refused_said = NULL, address = excluded.address,"
        " window_tokens = excluded.window_tokens, acts = excluded.acts, sees = excluded.sees",
        (
            provider_name,
            model,
            sealed,
            now,
            server.address if server else None,
            server.window if server else None,
            server.acts if server else None,
            server.sees if server else None,
        ),
    )


def _saved_from(
    database: sqlite3.Connection, table: Literal["own_model_key", "background_model_key"]
) -> OwnKey | None:
    row = database.execute(
        f"SELECT provider, model, saved_at, refused_at, refused_said, address, window_tokens,"
        f" acts, sees FROM {table}"
    ).fetchone()
    if row is None or (chosen := provider(str(row[0]))) is None or not takes(chosen):
        return None
    if chosen.base_url is None and row[5] is None:
        return None
    server = None if row[5] is None else ServerModel(row[5], row[6], bool(row[7]), bool(row[8]))
    return OwnKey(
        cast(ProviderName, row[0]), str(row[1]), float(row[2]), row[3], row[4], server=server
    )


def saved(database: sqlite3.Connection) -> OwnKey | None:
    return _saved_from(database, "own_model_key")


def saved_background(database: sqlite3.Connection) -> OwnKey | None:
    return _saved_from(database, "background_model_key")


def has_working_background(database: sqlite3.Connection) -> bool:
    bg = saved_background(database)
    return bg is not None and bg.refused_at is None


def prompt_size(
    database: sqlite3.Connection, *, background: bool = False, subagent: bool = False
) -> PromptSize:
    """The active key's provider prompt size: for subagents or background runs, prefers their
    dedicated working provider if configured, otherwise follows the primary model/subscription."""
    if subagent:
        sub = saved_subagent(database)
        if sub is not None and sub.mode == "provider" and sub.refused_at is None and sub.provider:
            chosen = provider(sub.provider)
            return chosen.prompt if chosen else "full"
    if background:
        bg = saved_background(database)
        if bg is not None and bg.refused_at is None:
            chosen = provider(bg.provider)
            return chosen.prompt if chosen else "full"
    own = saved(database)
    if own is None or own.refused_at is not None or subscription(database) is not None:
        return "full"
    chosen = provider(own.provider)
    return chosen.prompt if chosen else "full"


def _opened_from(
    database: sqlite3.Connection, table: Literal["own_model_key", "background_model_key"]
) -> OpenedKey | None:
    own = _saved_from(database, table)
    if own is None:
        return None
    row = database.execute(f"SELECT sealed FROM {table}").fetchone()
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


def opened(database: sqlite3.Connection) -> OpenedKey | None:
    """For the model's client alone; None when there is none, or it won't open (sealed under
    another Vault key). Raises VaultUnavailable."""
    return _opened_from(database, "own_model_key")


def opened_background(database: sqlite3.Connection) -> OpenedKey | None:
    """Open the sealed background model key, if one is saved and readable."""
    return _opened_from(database, "background_model_key")


def kept(
    database: sqlite3.Connection,
    provider_name: str,
    address: str | None,
    *,
    background: bool = False,
    subagent: bool = False,
) -> SecretStr:
    """The same provider's key saved before, and for the user's own model server only at the
    address it was saved for. For background and subagent slots, also falls back to the primary
    saved key when the provider matches so users can pick a cheaper model on the same key without
    re-pasting it. Raises KeyRefused, in the user's words, for a provider this Atlas doesn't take
    or when there is none to keep, and VaultUnavailable."""
    chosen = provider(provider_name)
    if chosen is not None and not takes(chosen):
        raise KeyRefused(RUN_IT_YOURSELF)
    shown = chosen.shown if chosen else provider_name
    candidates: list[OpenedKey | None] = []
    if subagent:
        candidates.append(opened_subagent(database))
        candidates.append(opened(database))
    elif background:
        candidates.append(opened_background(database))
        candidates.append(opened(database))
    else:
        candidates.append(opened(database))
    saved_key = next(
        (each for each in candidates if each is not None and each.own.provider == provider_name),
        None,
    )
    if saved_key is None:
        raise KeyRefused(f"Paste your {shown} key.")
    server = saved_key.own.server
    if server is not None and not _same_server(server.address, address or ""):
        raise KeyRefused(
            "Type the key again for this address. Atlas sends a saved key only to the address it"
            " was saved for."
        )
    return saved_key.key


def _same_server(kept_at: str, typed: str) -> bool:
    try:
        url = server_address(typed).url
    except AddressRefused:
        return False
    return url.removesuffix("/v1") == kept_at.removesuffix("/v1")


def refused(database: sqlite3.Connection, said: str, *, now: float, saved_at: float) -> None:
    """A key saved since `saved_at` stays working."""
    with transaction(database):
        database.execute(
            "UPDATE own_model_key SET refused_at = ?, refused_said = ? WHERE saved_at = ?",
            (now, said, saved_at),
        )


def refused_background(
    database: sqlite3.Connection, said: str, *, now: float, saved_at: float
) -> None:
    """Mark a refused background model key unless a newer one was saved."""
    with transaction(database):
        database.execute(
            "UPDATE background_model_key SET refused_at = ?, refused_said = ? WHERE saved_at = ?",
            (now, said, saved_at),
        )


def remove(database: sqlite3.Connection) -> bool:
    """Whether there was a key."""
    with transaction(database):
        return database.execute("DELETE FROM own_model_key").rowcount > 0


def remove_background(database: sqlite3.Connection) -> bool:
    """Whether there was a dedicated background model key."""
    with transaction(database):
        return database.execute("DELETE FROM background_model_key").rowcount > 0


def checked_effort(value: str | None) -> ReasoningEffort | None:
    """Validate an optional reasoning effort."""
    if value is None:
        return None
    cleaned = value.strip().lower()
    if cleaned not in EFFORTS:
        raise KeyRefused("Choose Low, Medium, High, or Max effort.")
    return cast(ReasoningEffort, cleaned)


def checked_subscription_model(subscription_name: SubscriptionName, model: str) -> str:
    """Validate a model chosen to run on a Claude or ChatGPT subscription: Claude subscriptions
    only run Claude models and ChatGPT subscriptions only run OpenAI/Codex models."""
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
    if lowered.startswith(_OPENAI_PREFIXES) or clean in PROVIDERS["openai"].models:
        return clean
    raise KeyRefused(
        "Your ChatGPT subscription only runs OpenAI and Codex models (such as gpt-6.2-sol or"
        " gpt-5.6-luna). Choose an API provider or local server to run another model."
    )


def save_subagent_subscription(
    database: sqlite3.Connection,
    subscription_name: SubscriptionName,
    model: str,
    *,
    effort: str | None = None,
    now: float,
) -> SubagentModel:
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
    return SubagentModel(
        mode="subscription",
        subscription=subscription_name,
        model=clean_model,
        saved_at=now,
        effort=clean_effort,
    )


def save_subagent_provider(
    database: sqlite3.Connection,
    provider_name: str,
    model: str,
    key: SecretStr,
    *,
    effort: str | None = None,
    now: float,
    server: ServerModel | None = None,
) -> SubagentModel:
    """Save a dedicated API provider or local model server for interactive subagents."""
    chosen, clean_model, clean_key = checked(provider_name, model, key)
    clean_effort = checked_effort(effort)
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
    return SubagentModel(
        mode="provider",
        provider=chosen.name,
        model=clean_model,
        saved_at=now,
        server=server,
        effort=clean_effort,
    )


def saved_subagent(database: sqlite3.Connection) -> SubagentModel | None:
    """The dedicated subagent model configured in Settings, or None."""
    row = database.execute(
        "SELECT mode, subscription, provider, model, saved_at, refused_at, refused_said,"
        " address, window_tokens, acts, sees, effort FROM subagent_model"
    ).fetchone()
    if row is None:
        return None
    mode = row[0]
    effort_val = cast(ReasoningEffort, row[11]) if row[11] in EFFORTS else None
    if mode == "subscription":
        if row[1] not in ("claude", "chatgpt"):
            return None
        return SubagentModel(
            mode="subscription",
            subscription=cast(SubscriptionName, row[1]),
            model=str(row[3]),
            saved_at=float(row[4]),
            effort=effort_val,
        )
    if mode != "provider" or row[2] is None:
        return None
    chosen = provider(str(row[2]))
    if chosen is None or not takes(chosen):
        return None
    if chosen.base_url is None and row[7] is None:
        return None
    server = None if row[7] is None else ServerModel(row[7], row[8], bool(row[9]), bool(row[10]))
    return SubagentModel(
        mode="provider",
        provider=chosen.name,
        model=str(row[3]),
        saved_at=float(row[4]),
        refused_at=row[5],
        refused_said=row[6],
        server=server,
        effort=effort_val,
    )


def has_working_subagent_provider(database: sqlite3.Connection) -> bool:
    sub = saved_subagent(database)
    return sub is not None and sub.mode == "provider" and sub.refused_at is None


def opened_subagent(database: sqlite3.Connection) -> OpenedKey | None:
    """Open the sealed API key for a provider-mode subagent model, or None."""
    sub = saved_subagent(database)
    if sub is None or sub.mode != "provider" or sub.provider is None:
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


def remember_plan(database: sqlite3.Connection, plan: PlanKey) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO model_plan (id, plan) VALUES (1, ?)"
            " ON CONFLICT (id) DO UPDATE SET plan = excluded.plan",
            (plan,),
        )


def plan(database: sqlite3.Connection) -> PlanKey | None:
    """None for a profile never told (a Mac with no gateway)."""
    row = database.execute("SELECT plan FROM model_plan").fetchone()
    return cast(PlanKey, row[0]) if row and row[0] in ("atlas-key", "own-key") else None


def held_on_users_key(database: sqlite3.Connection, *, atlas_key: bool) -> bool:
    """Whether a model nobody can call is the user's to fix: where Atlas's key can't stand in."""
    return not atlas_stands_in(plan(database), atlas_key=atlas_key)


def checked_model(model: str | None) -> str | None:
    """Validate an optional model name, returning None when blank."""
    if model is None:
        return None
    clean = model.strip()
    if not clean:
        return None
    if len(clean) > MOST_MODEL:
        raise KeyRefused(f"That model name is too long: use at most {MOST_MODEL} characters.")
    if any(unicodedata.category(c).startswith("C") for c in clean):
        raise KeyRefused(
            "A model name can't hold a line break or tab. Type it on one line, as your provider"
            " names it."
        )
    return clean


def choose_subscription(
    database: sqlite3.Connection,
    name: SubscriptionName,
    token: SecretStr | None = None,
    *,
    sign_in: SignInFolder | None = None,
    version: str | None = None,
    model: str | None = None,
    now: float,
) -> Subscription:
    """Replaces any other choice. For Claude, `token` (kept sealed) signs in on its own; else
    `sign_in` names the folder the program signs in from, forgetting any token; with neither, the
    sign-in saved before stays, else the program's own folder. Choosing ChatGPT keeps the `version`
    of Codex the check found. Raises KeyRefused for a token that isn't one, one given for ChatGPT or
    with a folder, and VaultUnavailable."""
    if token is not None and name != "claude":
        raise KeyRefused("Only a Claude subscription takes a sign-in token.")
    token = checked_sign_in(token, sign_in)
    clean_model = checked_model(model)
    version = version if name == "chatgpt" else None
    plain = token.get_secret_value() if token is not None else None
    sealed = _sealed_token(sealing_key(database), plain) if plain is not None else None
    # Keep how this subscription signed in before unless the user said how now.
    keep = token is None and sign_in is None
    atlas = 1 if sign_in == "atlas" else 0
    with transaction(database):
        database.execute(
            "DELETE FROM subagent_model WHERE mode = 'subscription' AND subscription != ?",
            (name,),
        )
        database.execute(
            "INSERT INTO model_subscription"
            " (id, name, chosen_at, token, version, atlas_sign_in, model)"
            " VALUES (1, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name,"
            " chosen_at = excluded.chosen_at, version = excluded.version,"
            " model = excluded.model,"
            " token = CASE WHEN ? AND model_subscription.name = excluded.name"
            " THEN model_subscription.token ELSE excluded.token END,"
            " atlas_sign_in = CASE WHEN ? AND model_subscription.name = excluded.name"
            " THEN model_subscription.atlas_sign_in ELSE excluded.atlas_sign_in END",
            (name, now, sealed, version, atlas, clean_model, keep, keep),
        )
    if plain is not None:
        remember(plain)
    chosen = subscription(database)
    assert chosen is not None
    return chosen


def checked_sign_in(token: SecretStr | None, sign_in: SignInFolder | None) -> SecretStr | None:
    """The token checked (`checked_token`), None with none. Raises KeyRefused for one given with a
    folder too: a pasted token signs Claude in on its own."""
    if token is None:
        return None
    if sign_in is not None:
        raise KeyRefused("A pasted token signs Claude in on its own: choose one or the other.")
    return checked_token(token)


def forget_plan_for_atlas(forgetting: Forgetting) -> None:
    """Forget everything takes a plan chosen on an account for Atlas alone, whose sign-in it signs
    out (`harness.plan_sign_outs`), so no chat runs on it again, and none moves to the account the
    user's terminal signs in to: the chats run on the user's own key or Atlas's AI, or Atlas asks
    again which AI to use. One config.yaml's `model:` line names stays, Atlas's own folder still
    chosen, which then says to sign in again
    (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md)."""
    in_config = str(config.setting("model")).removesuffix("-subscription")
    with transaction(forgetting.database):
        forgetting.database.execute(
            "DELETE FROM model_subscription WHERE atlas_sign_in = 1 AND name != ?", (in_config,)
        )


FORGETTING = (
    Step("a plan on an account for Atlas alone", Phase.AFTER_EVERY_RUN, forget_plan_for_atlas),
)


def checked_token(token: SecretStr) -> SecretStr:
    """Raises KeyRefused, in the user's words, for one of the wrong size or holding a space."""
    plain = token.get_secret_value().strip()
    if len(plain) < LEAST_TOKEN or len(plain) > MOST_KEY or any(c.isspace() for c in plain):
        raise KeyRefused(
            "That doesn't look like a token from `claude setup-token`. Copy the whole token it"
            " prints, on one line."
        )
    return SecretStr(plain)


def subscription(database: sqlite3.Connection) -> Subscription | None:
    """None when the user hasn't chosen a subscription."""
    row = database.execute(
        "SELECT name, chosen_at, token, version, atlas_sign_in, model FROM model_subscription"
    ).fetchone()
    if row is None or row[0] not in ("claude", "chatgpt"):
        return None
    name = cast(SubscriptionName, row[0])
    sign_in: SignIn = "token" if row[2] is not None else "atlas" if row[4] else "program"
    return Subscription(name, float(row[1]), sign_in=sign_in, version=row[3], model=row[5])


def subscription_token(database: sqlite3.Connection) -> SecretStr | None:
    """For the user's Claude Code alone; None when there is none or it won't open (sealed under
    another Vault key). Raises VaultUnavailable."""
    row = database.execute("SELECT token FROM model_subscription").fetchone()
    if row is None or row[0] is None:
        return None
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


def leave_subscription(database: sqlite3.Connection) -> bool:
    """Forgets any token; whether the user was on a subscription."""
    with transaction(database):
        database.execute("DELETE FROM subagent_model WHERE mode = 'subscription'")
        return database.execute("DELETE FROM model_subscription").rowcount > 0


def effort(database: sqlite3.Connection) -> ReasoningEffort | None:
    """The user's chosen reasoning effort for interactive chats, or None for the default."""
    row = database.execute("SELECT effort FROM model_effort WHERE id = 1").fetchone()
    if row is None or row[0] not in EFFORTS:
        return None
    return cast(ReasoningEffort, row[0])


def set_effort(database: sqlite3.Connection, value: str, *, now: float) -> ReasoningEffort:
    """Save the user's chosen reasoning effort for interactive chats."""
    cleaned = value.strip().lower()
    if cleaned not in EFFORTS:
        raise KeyRefused("Choose Low, Medium, High, or Max effort.")
    chosen: ReasoningEffort = cleaned
    with transaction(database):
        database.execute(
            "INSERT INTO model_effort (id, effort, updated_at) VALUES (1, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET effort = excluded.effort,"
            " updated_at = excluded.updated_at",
            (chosen, now),
        )
    return chosen


def default_effort() -> ReasoningEffort:
    """The default reasoning effort for interactive chats from models.yaml."""
    configured = config.language_model().effort.run
    if configured in ("none", "minimal", "low"):
        return "low"
    if configured == "medium":
        return "medium"
    if configured in ("xhigh", "max"):
        return "max"
    return "high"


def _seal(key: bytes, provider_name: str, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _bound(provider_name))


def _sealed_token(key: bytes, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _TOKEN_BOUND)


def _bound(provider_name: str) -> bytes:
    return f"own-model-key:{provider_name}".encode()
