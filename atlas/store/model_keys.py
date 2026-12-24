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
    AddressRefused,
    PromptSize,
    Provider,
    ProviderName,
    ServerModel,
    provider,
    server_address,
)
from atlas.store.background_models import (
    BackgroundInherit as BackgroundInherit,
)
from atlas.store.background_models import (
    BackgroundModel as BackgroundModel,
)
from atlas.store.background_models import (
    BackgroundModelMode as BackgroundModelMode,
)
from atlas.store.background_models import (
    BackgroundProvider as BackgroundProvider,
)
from atlas.store.background_models import (
    BackgroundProviderSpec as BackgroundProviderSpec,
)
from atlas.store.background_models import (
    BackgroundSubscription as BackgroundSubscription,
)
from atlas.store.background_models import (
    has_working_background as has_working_background,
)
from atlas.store.background_models import (
    opened_background as opened_background,
)
from atlas.store.background_models import (
    refused_background as refused_background,
)
from atlas.store.background_models import (
    remove_background as remove_background,
)
from atlas.store.background_models import (
    save_background_inherit as save_background_inherit,
)
from atlas.store.background_models import (
    save_background_provider as save_background_provider,
)
from atlas.store.background_models import (
    save_background_subscription as save_background_subscription,
)
from atlas.store.background_models import (
    saved_background as saved_background,
)
from atlas.store.background_models import (
    saved_background_setting as saved_background_setting,
)
from atlas.store.db import transaction
from atlas.store.forgetting import Forgetting, Phase, Step
from atlas.store.subagent_models import (
    SubagentModel as SubagentModel,
)
from atlas.store.subagent_models import (
    SubagentModelMode as SubagentModelMode,
)
from atlas.store.subagent_models import (
    SubagentProvider as SubagentProvider,
)
from atlas.store.subagent_models import (
    SubagentProviderSpec as SubagentProviderSpec,
)
from atlas.store.subagent_models import (
    SubagentSubscription as SubagentSubscription,
)
from atlas.store.subagent_models import (
    checked_effort as checked_effort,
)
from atlas.store.subagent_models import (
    checked_subscription_model as checked_subscription_model,
)
from atlas.store.subagent_models import (
    has_working_subagent_provider as has_working_subagent_provider,
)
from atlas.store.subagent_models import (
    opened_subagent as opened_subagent,
)
from atlas.store.subagent_models import (
    refused_subagent as refused_subagent,
)
from atlas.store.subagent_models import (
    remove_subagent as remove_subagent,
)
from atlas.store.subagent_models import (
    save_subagent_provider as save_subagent_provider,
)
from atlas.store.subagent_models import (
    save_subagent_subscription as save_subagent_subscription,
)
from atlas.store.subagent_models import (
    saved_subagent as saved_subagent,
)
from atlas.store.vault import sealing_key

type PlanKey = RunsOn
type ModelUse = Literal["atlas-key", "own-key", "needs-key", "key-refused"]
type SubscriptionName = Literal["claude", "chatgpt"]
type ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max", "ultra"]
EFFORTS: tuple[ReasoningEffort, ...] = ("low", "medium", "high", "xhigh", "max", "ultra")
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
    return chosen.base_url is not None or config.capabilities().unrestricted_model_providers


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
            database.execute("DELETE FROM subscription_backup")
            database.execute("DELETE FROM subscription_cooldown")
            database.execute("DELETE FROM subscription_paid_fallback")
            database.execute("DELETE FROM subagent_model WHERE mode = 'subscription'")
            database.execute("DELETE FROM background_model_key WHERE mode = 'subscription'")
        _upsert_own_key(database, chosen.name, model, sealed, now, server)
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
    effort: str | None = None,
) -> OwnKey:
    """Save a dedicated provider model for background runs (routines, wake-ups, rounds, memory
    upkeep) without affecting the primary chat model or active subscription."""
    saved_bg = save_background_provider(
        database,
        BackgroundProviderSpec(provider_name, model, key, effort=effort, server=server),
        now=now,
    )
    return OwnKey(saved_bg.provider, saved_bg.model, saved_bg.saved_at, server=saved_bg.server)


def _upsert_own_key(
    database: sqlite3.Connection,
    provider_name: ProviderName,
    model: str,
    sealed: bytes,
    now: float,
    server: ServerModel | None,
) -> None:
    database.execute(
        "INSERT INTO own_model_key"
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


def saved(database: sqlite3.Connection) -> OwnKey | None:
    row = database.execute(
        "SELECT provider, model, saved_at, refused_at, refused_said, address, window_tokens,"
        " acts, sees FROM own_model_key"
    ).fetchone()
    if row is None or (chosen := provider(str(row[0]))) is None or not takes(chosen):
        return None
    if chosen.base_url is None and row[5] is None:
        return None
    server = None if row[5] is None else ServerModel(row[5], row[6], bool(row[7]), bool(row[8]))
    return OwnKey(
        cast(ProviderName, row[0]), str(row[1]), float(row[2]), row[3], row[4], server=server
    )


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


def opened(database: sqlite3.Connection) -> OpenedKey | None:
    """For the model's client alone; None when there is none, or it won't open (sealed under
    another Vault key). Raises VaultUnavailable."""
    own = saved(database)
    if own is None:
        return None
    row = database.execute("SELECT sealed FROM own_model_key").fetchone()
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


def remove(database: sqlite3.Connection) -> bool:
    """Whether there was a key."""
    with transaction(database):
        return database.execute("DELETE FROM own_model_key").rowcount > 0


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
            "DELETE FROM background_model_key WHERE mode = 'subscription' AND subscription != ?",
            (name,),
        )
        backup_row = database.execute(
            "SELECT token, atlas_sign_in FROM subscription_backup WHERE name = ?", (name,)
        ).fetchone()
        if backup_row is not None:
            if keep and sealed is None and backup_row[0] is not None:
                sealed = bytes(backup_row[0])
            if keep and not atlas and backup_row[1]:
                atlas = int(backup_row[1])
            database.execute("DELETE FROM subscription_backup WHERE name = ?", (name,))
        database.execute("DELETE FROM subscription_cooldown WHERE name = ?", (name,))
        database.execute("DELETE FROM subscription_paid_fallback")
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
        forgetting.database.execute(
            "DELETE FROM subscription_backup WHERE atlas_sign_in = 1 AND name != ?", (in_config,)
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


def can_draw(database: sqlite3.Connection) -> bool:
    """Whether the model that runs the profile's chats can draw a picture in code. Every one Atlas
    reaches through a plan or a provider can. One on the user's own server is small and slow enough
    to be sent the slim prompt: it would take many minutes to draw something nobody would keep."""
    return prompt_size(database) == "full"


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


def seal_subscription_token(database: sqlite3.Connection, plain: str) -> bytes:
    """Seal a Claude `setup-token` with the profile's Vault key."""
    return _sealed_token(sealing_key(database), plain)


def leave_subscription(
    database: sqlite3.Connection, *, name: SubscriptionName | None = None
) -> bool:
    """Forgets any token; whether a matching subscription was removed. When `name` matches the
    primary and a backup exists, promotes the backup to primary."""
    with transaction(database):
        if name is None:
            database.execute("DELETE FROM subagent_model WHERE mode = 'subscription'")
            database.execute("DELETE FROM background_model_key WHERE mode = 'subscription'")
            database.execute("DELETE FROM subscription_backup")
            database.execute("DELETE FROM subscription_cooldown")
            database.execute("DELETE FROM subscription_paid_fallback")
            return database.execute("DELETE FROM model_subscription").rowcount > 0
        back = database.execute(
            "SELECT name, chosen_at, token, version, atlas_sign_in, model FROM subscription_backup"
        ).fetchone()
        if back is not None and back[0] == name:
            database.execute("DELETE FROM subscription_backup")
            database.execute("DELETE FROM subscription_cooldown WHERE name = ?", (name,))
            return True
        prim = database.execute("SELECT name FROM model_subscription").fetchone()
        if prim is None or prim[0] != name:
            return False
        database.execute("DELETE FROM subscription_cooldown WHERE name = ?", (name,))
        if back is not None:
            database.execute(
                "DELETE FROM subagent_model WHERE mode = 'subscription' AND subscription = ?",
                (name,),
            )
            database.execute(
                "DELETE FROM background_model_key WHERE mode = 'subscription' AND subscription = ?",
                (name,),
            )
            database.execute(
                "UPDATE model_subscription"
                " SET name = ?, chosen_at = ?, token = ?, version = ?, atlas_sign_in = ?, model = ?"
                " WHERE id = 1",
                (back[0], back[1], back[2], back[3], back[4], back[5]),
            )
            database.execute("DELETE FROM subscription_backup")
            return True
        database.execute("DELETE FROM subagent_model WHERE mode = 'subscription'")
        database.execute("DELETE FROM background_model_key WHERE mode = 'subscription'")
        database.execute("DELETE FROM subscription_paid_fallback")
        return database.execute("DELETE FROM model_subscription").rowcount > 0


def effort(database: sqlite3.Connection) -> ReasoningEffort | None:
    """The user's chosen reasoning effort for chats and background runs, or None for the default."""
    row = database.execute("SELECT effort FROM model_effort WHERE id = 1").fetchone()
    if row is None or row[0] not in EFFORTS:
        return None
    return cast(ReasoningEffort, row[0])


def set_effort(database: sqlite3.Connection, value: str, *, now: float) -> ReasoningEffort:
    """Save the user's chosen reasoning effort for chats and background runs."""
    cleaned = value.strip().lower()
    if cleaned not in EFFORTS:
        raise KeyRefused("Choose Low, Medium, High, XHigh, Max, or Ultra effort.")
    chosen: ReasoningEffort = cleaned
    with transaction(database):
        database.execute(
            "INSERT INTO model_effort (id, effort, updated_at) VALUES (1, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET effort = excluded.effort,"
            " updated_at = excluded.updated_at",
            (chosen, now),
        )
    return chosen


_MEDIUM_PROMOTED_TO_HIGH = frozenset({"deepseek", "kimi"})


def default_effort() -> ReasoningEffort:
    """The default reasoning effort for chats from models.yaml."""
    configured = config.language_model().effort.run
    if configured in ("none", "minimal", "low"):
        return "low"
    if configured in EFFORTS:
        return configured
    return "high"


def default_slot_effort(
    slot: Literal["background_run", "subagent_run"],
    *,
    model: str | None = None,
    provider_name: ProviderName | None = None,
) -> ReasoningEffort:
    """Default reasoning effort for background runs or non-clone subagents: reads models.yaml
    `effort.<slot>` (with any per-model override for `model`), and steps `medium` down to `low` on
    DeepSeek/Kimi where `medium` maps to `high`."""
    efforts = config.efforts_for(model)
    configured = getattr(efforts, slot)
    if configured == "medium" and provider_name in _MEDIUM_PROMOTED_TO_HIGH:
        return "low"
    if configured in ("none", "minimal", "low"):
        return "low"
    if configured in EFFORTS:
        return configured
    return "medium"


def _seal(key: bytes, provider_name: str, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _bound(provider_name))


def _sealed_token(key: bytes, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _TOKEN_BOUND)


def _bound(provider_name: str) -> bytes:
    return f"own-model-key:{provider_name}".encode()
