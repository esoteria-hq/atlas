"""The user's own model key and the Plan the gateway named, which together say whose key the
profile's model calls go out on (`use`), and the user's choice to run their chats on a subscription
of their own instead, their Claude plan or their ChatGPT plan, with the sign-in token
`claude setup-token` gave when they pasted one for Claude
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md). The key
and the token are sealed with the Vault's key and bound to its
provider, as `cloud_secrets` are, so the database and its copies keep only ciphertext; it leaves
here only through `opened`, for the model's client, and is masked in everything Atlas shows the
model or keeps (`credential_values.remember`). The model never sees it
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
from atlas.credential_values import remember
from atlas.model_providers import (
    AddressRefused,
    PromptSize,
    Provider,
    ProviderName,
    ServerModel,
    provider,
    server_address,
)
from atlas.store.db import transaction
from atlas.store.vault import sealing_key

# The Plan the gateway names (`bearer.named_plan`): Atlas's model key included, or the user's own.
type PlanKey = RunsOn
# Whose key the profile's model calls go out on, or why they can't go out.
type ModelUse = Literal["atlas-key", "own-key", "needs-key", "key-refused"]
# The user's own subscriptions a chat can run on: their Claude plan through Claude Code, or their
# ChatGPT plan through Codex.
type SubscriptionName = Literal["claude", "chatgpt"]

# The shortest key saved: masking passes over anything shorter (`credential_values`).
LEAST_KEY = 8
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
    """The user's own key as anyone but the model's client may know it: never the key."""

    provider: ProviderName
    model: str
    saved_at: float
    # When the provider last refused it, and its words; None while it works.
    refused_at: float | None = None
    refused_said: str | None = None
    # The user's own model server, as its check found it; None for a provider's key.
    server: ServerModel | None = None


@dataclass(frozen=True)
class Subscription:
    """The user's chats run on their `name` subscription: since `chosen_at`; for Claude signed in
    with a token from `claude setup-token` they pasted, or with Claude Code's own sign-in; for
    ChatGPT on the version of Codex the check found, when it said."""

    name: SubscriptionName
    chosen_at: float
    token: bool
    version: str | None = None


@dataclass(frozen=True)
class OpenedKey:
    own: OwnKey
    key: SecretStr


def atlas_stands_in(plan: PlanKey | None, *, atlas_key: bool) -> bool:
    """Whether a call may go out on Atlas's key when the user's can't take it: on Atlas's Plan;
    with no gateway naming one (the user's own engine, self-hosted or a developer's) only while
    `atlas_key`, the key file holding a key for the profile's model; never on the own-key Plan."""
    return plan == "atlas-key" or (plan is None and atlas_key)


def use(plan: PlanKey | None, own: OwnKey | None, *, atlas_key: bool) -> ModelUse:
    """Whose key calls go out on: the user's while it works; else Atlas's where it stands in
    (`atlas_stands_in`); else none, so a missing or refused key stops them."""
    working = own is not None and own.refused_at is None
    if working:
        return "own-key"
    if not atlas_stands_in(plan, atlas_key=atlas_key):
        return "needs-key" if own is None else "key-refused"
    return "atlas-key"


# Said where Atlas is hosted and the user picks their own model server.
RUN_IT_YOURSELF = (
    "Your own model works on Atlas you run yourself. Choose a provider's key here instead."
)


def takes(chosen: Provider) -> bool:
    """Whether this Atlas offers, keeps and calls a key for `chosen`: the user's own model server
    only on an Atlas they run themselves, since on Esoteria's server the address they type would
    reach Esoteria's own network."""
    return chosen.base_url is not None or config.self_hosted()


def checked(provider_name: str, model: str, key: SecretStr) -> tuple[Provider, str, SecretStr]:
    """The provider, and the model and key as typed without the spaces around them, as they are
    checked with the provider and kept. Raises KeyRefused, in the user's words, for a provider
    Atlas doesn't take (here, `takes`), no model, one too long or holding a control character (a
    line break, a tab), or a key of the wrong size. A model server may take no key: an empty one
    is kept."""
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
) -> OwnKey:
    """Keep `key` for `provider_name`'s `model` in place of any key before, working; for the
    user's own model server, with what its check found (`server`). Raises KeyRefused as `checked`
    does, for a model server without `server` or a provider with one, and VaultUnavailable."""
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
        # A key saved is what the user's chats run on from now: off the subscription.
        database.execute("DELETE FROM model_subscription")
        database.execute(
            "INSERT INTO own_model_key"
            " (id, provider, model, sealed, saved_at, address, window_tokens, acts, sees)"
            " VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET provider = excluded.provider,"
            " model = excluded.model, sealed = excluded.sealed, saved_at = excluded.saved_at,"
            " refused_at = NULL, refused_said = NULL, address = excluded.address,"
            " window_tokens = excluded.window_tokens, acts = excluded.acts, sees = excluded.sees",
            (
                chosen.name,
                model,
                sealed,
                now,
                server.address if server else None,
                server.window if server else None,
                server.acts if server else None,
                server.sees if server else None,
            ),
        )
    remember(plain)
    return OwnKey(chosen.name, model, now, server=server)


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


def prompt_size(database: sqlite3.Connection) -> PromptSize:
    """What the user's chat sends up front on the model its calls go out on: the saved key's
    provider's (`Provider.prompt`) while the key works and no subscription runs the chats, else
    the full prompt, as on Atlas's own model."""
    own = saved(database)
    if own is None or own.refused_at is not None or subscription(database) is not None:
        return "full"
    chosen = provider(own.provider)
    return chosen.prompt if chosen else "full"


def opened(database: sqlite3.Connection) -> OpenedKey | None:
    """The saved key, for the model's client alone; None when there is none, or it won't open
    (sealed under another Vault key: the user saves it again). Raises VaultUnavailable."""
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


def kept(database: sqlite3.Connection, provider_name: str, address: str | None) -> SecretStr:
    """The key saved before, for a save that changes only the model: the same provider's, and for
    the user's own model server only at the address it was saved for, so it never goes to
    another unasked. Raises KeyRefused, in the user's words, for a provider this Atlas doesn't
    take (`takes`) or when there is none to keep (none saved, another provider's, or one that
    won't open), and VaultUnavailable."""
    chosen = provider(provider_name)
    if chosen is not None and not takes(chosen):
        raise KeyRefused(RUN_IT_YOURSELF)
    shown = chosen.shown if chosen else provider_name
    saved_key = opened(database)
    if saved_key is None or saved_key.own.provider != provider_name:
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
    """The provider refused the key saved at `saved_at`, in `said`; a key saved since stays
    working."""
    with transaction(database):
        database.execute(
            "UPDATE own_model_key SET refused_at = ?, refused_said = ? WHERE saved_at = ?",
            (now, said, saved_at),
        )


def remove(database: sqlite3.Connection) -> bool:
    """Forget the user's key; whether there was one. Calls go out on Atlas's key again, unless
    the Plan is the own-key one."""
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
    """The Plan the gateway last named; None for a profile never told (a Mac with no gateway)."""
    row = database.execute("SELECT plan FROM model_plan").fetchone()
    return cast(PlanKey, row[0]) if row and row[0] in ("atlas-key", "own-key") else None


def held_on_users_key(database: sqlite3.Connection, *, atlas_key: bool) -> bool:
    """Whether a model nobody can call is the user's to fix, in Settings › Model: where Atlas's
    key can't stand in (`atlas_stands_in`), what holds the model is the user's key or plan
    (missing, refused, out of credit or unopenable)."""
    return not atlas_stands_in(plan(database), atlas_key=atlas_key)


def choose_subscription(
    database: sqlite3.Connection,
    name: SubscriptionName,
    token: SecretStr | None = None,
    *,
    version: str | None = None,
    now: float,
) -> Subscription:
    """Run the user's chats on their `name` subscription from `now`, in place of any other. For
    Claude, signed in with `token` from `claude setup-token` (kept sealed) or, with None, with the
    token saved before or Claude Code's own sign-in; choosing ChatGPT forgets that token and keeps
    the `version` of Codex the check found. Raises KeyRefused for a token that isn't one or one
    given for ChatGPT, and VaultUnavailable."""
    if token is not None and name != "claude":
        raise KeyRefused("Only a Claude subscription takes a sign-in token.")
    version = version if name == "chatgpt" else None
    plain = checked_token(token).get_secret_value() if token is not None else None
    sealed = _sealed_token(sealing_key(database), plain) if plain is not None else None
    with transaction(database):
        database.execute(
            "INSERT INTO model_subscription (id, name, chosen_at, token, version)"
            " VALUES (1, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name,"
            " chosen_at = excluded.chosen_at, version = excluded.version,"
            " token = CASE WHEN model_subscription.name = excluded.name"
            " THEN coalesce(excluded.token, model_subscription.token) ELSE excluded.token END",
            (name, now, sealed, version),
        )
    if plain is not None:
        remember(plain)
    chosen = subscription(database)
    assert chosen is not None
    return chosen


def checked_token(token: SecretStr) -> SecretStr:
    """The token as pasted without the spaces around it. Raises KeyRefused, in the user's words,
    for one of the wrong size or holding a space."""
    plain = token.get_secret_value().strip()
    if len(plain) < LEAST_TOKEN or len(plain) > MOST_KEY or any(c.isspace() for c in plain):
        raise KeyRefused(
            "That doesn't look like a token from `claude setup-token`. Copy the whole token it"
            " prints, on one line."
        )
    return SecretStr(plain)


def subscription(database: sqlite3.Connection) -> Subscription | None:
    """The user's choice to run their chats on a subscription of theirs; None when they haven't
    made it in Settings › Model."""
    row = database.execute(
        "SELECT name, chosen_at, token, version FROM model_subscription"
    ).fetchone()
    if row is None or row[0] not in ("claude", "chatgpt"):
        return None
    name = cast(SubscriptionName, row[0])
    return Subscription(name, float(row[1]), token=row[2] is not None, version=row[3])


def subscription_token(database: sqlite3.Connection) -> SecretStr | None:
    """The sign-in token the user pasted, for their Claude Code alone; None when there is none or
    it won't open (sealed under another Vault key: the user pastes it again). Raises
    VaultUnavailable."""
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
    """Run the user's chats on a key again, forgetting any token; whether they were on a
    subscription."""
    with transaction(database):
        return database.execute("DELETE FROM model_subscription").rowcount > 0


def _seal(key: bytes, provider_name: str, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _bound(provider_name))


def _sealed_token(key: bytes, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _TOKEN_BOUND)


def _bound(provider_name: str) -> bytes:
    return f"own-model-key:{provider_name}".encode()
