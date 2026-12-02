"""Secrets for the cloud computer's commands: an API key or token the user saved under a name, which
every command of every task gets as an environment variable (`$NAME`), as Grok Bot's box secrets
do. Each is sealed with the Vault's key and bound to its name, so the database and its copies keep
only ciphertext, and opens and stays shut with the Vault (`store.vault.sealing_key`). The machine
keeps none: each command's request carries them (`environment`). Once saved or opened a value is
masked in everything Atlas shows the model or keeps (`credential_values.remember`); only names
leave here otherwise. Grok Bot's limits hold: a variable's name, none the runtime uses, at most
100, 32 KiB each and 96 KiB together; and Atlas's own: at least 8 characters, so masking catches
it, and no NUL, which the cloud computer refuses
(docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md)."""

import logging
import re
import secrets
import sqlite3
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from atlas.credential_values import remember
from atlas.store.db import transaction
from atlas.store.vault import sealing_key

logger = logging.getLogger(__name__)

MOST_SECRETS = 100
# The shortest value saved: masking (`credential_values.remember`) passes over anything shorter, so
# a shorter one printed by a command would reach the model as it is.
LEAST_VALUE = 8
MOST_VALUE = 32 * 1024
MOST_TOGETHER = 96 * 1024
# The variable listing every saved secret's name, as Grok Bot's box sets its own.
NAMES_VARIABLE = "ATLAS_SECRET_NAMES"
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
# What the cloud computer's runtime sets itself; the cloud computer refuses them too.
RESERVED = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "TERM",
        "PWD",
        "DISPLAY",
        "LANG",
        "TZ",
        "BROWSER",
        "GH_CONFIG_DIR",
        "GLAB_CONFIG_DIR",
        "NPM_CONFIG_USERCONFIG",
        "GH_PAGER",
        "GH_BROWSER",
        "GH_EDITOR",
        "GLAB_PAGER",
        "GLAB_BROWSER",
        "GLAB_EDITOR",
        NAMES_VARIABLE,
    }
)
RESERVED_PREFIXES = ("LD_", "XDG_", "BASH_", "DBUS_", "ATLAS_", "npm_config_")
_PROXIES = frozenset({"http_proxy", "https_proxy", "no_proxy", "pip_index_url"})
_NONCE = 12


class SecretRefused(ValueError):
    """The secret can't be saved under that name or at that size; the message says why."""


@dataclass(frozen=True)
class SavedSecret:
    """A saved secret as anyone but the commands may know it: its name and when it was saved."""

    name: str
    created_at: float
    updated_at: float


def refusal(name: str) -> str | None:
    """Why `name` can't hold a secret, in words for the user, or None when it can."""
    if not _NAME.fullmatch(name):
        return f"{name} isn't a name a command's variable can have: letters, digits and _."
    if (
        name in RESERVED
        or name.startswith(RESERVED_PREFIXES)
        or name.lower() in _PROXIES
        or "CURSOR_SANDBOX" in name.upper()
    ):
        return f"{name} is set by the cloud computer itself: choose another name."
    return None


def save(database: sqlite3.Connection, name: str, value: SecretStr, *, now: float) -> SavedSecret:
    """Save `value` under `name`, replacing a secret of that name. Raises SecretRefused and
    VaultUnavailable."""
    if (why := refusal(name)) is not None:
        raise SecretRefused(why)
    plain = value.get_secret_value()
    if not plain:
        raise SecretRefused("A secret needs a value.")
    if len(plain) < LEAST_VALUE:
        raise SecretRefused(
            f"{name} is too short: a secret needs at least {LEAST_VALUE} characters, so Atlas can"
            " hide it wherever a command prints it."
        )
    if "\0" in plain:
        raise SecretRefused(f"{name} holds a NUL character, which no command's variable can carry.")
    size = len(plain.encode())
    if size > MOST_VALUE:
        raise SecretRefused(f"{name} is too long: a secret holds at most 32 KiB.")
    key = sealing_key(database)
    with transaction(database):
        held = environment(database, key=key)
        held.pop(name, None)
        if len(held) >= MOST_SECRETS:
            raise SecretRefused(f"Atlas holds {MOST_SECRETS} secrets already: delete one first.")
        if (
            sum(len(k) + len(v.encode()) for k, v in held.items()) + len(name) + size
            > MOST_TOGETHER
        ):
            raise SecretRefused("The secrets together would pass 96 KiB: delete one first.")
        row = database.execute(
            "SELECT created_at FROM cloud_secrets WHERE name = ?", (name,)
        ).fetchone()
        created = float(row[0]) if row else now
        database.execute(
            "INSERT INTO cloud_secrets (name, sealed, created_at, updated_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(name) DO UPDATE SET sealed = excluded.sealed,"
            " updated_at = excluded.updated_at",
            (name, _seal(key, name, plain), created, now),
        )
    remember(plain)
    return SavedSecret(name, created, now)


def listing(database: sqlite3.Connection) -> list[SavedSecret]:
    """Every saved secret's name, alphabetical; no value."""
    return [
        SavedSecret(str(name), float(created), float(updated))
        for name, created, updated in database.execute(
            "SELECT name, created_at, updated_at FROM cloud_secrets ORDER BY name"
        )
    ]


def environment(database: sqlite3.Connection, *, key: bytes | None = None) -> dict[str, str]:
    """Every saved secret that opens, by name, for a command's environment; each is remembered
    for masking. A secret that won't open (sealed under another key) is left out, and so is one
    saved before the length and NUL rules, which the cloud computer would refuse with every
    command: logged by name, for the user to save again. Raises VaultUnavailable."""
    key = key or sealing_key(database)
    opened: dict[str, str] = {}
    together = 0
    for name, sealed in database.execute("SELECT name, sealed FROM cloud_secrets ORDER BY name"):
        try:
            blob = bytes(sealed)
            raw = AESGCM(key).decrypt(blob[:_NONCE], blob[_NONCE:], _bound(str(name)))
            value = raw.decode()
        except (InvalidTag, ValueError, TypeError):
            continue
        size = len(name) + len(raw)
        if (
            refusal(name)
            or len(value) < LEAST_VALUE
            or "\0" in value
            or len(raw) > MOST_VALUE
            or len(opened) >= MOST_SECRETS
            or together + size > MOST_TOGETHER
        ):
            logger.warning("secret %s is left out of commands: save it again", name)
            continue
        together += size
        remember(value)
        opened[str(name)] = value
    return opened


def delete(database: sqlite3.Connection, name: str) -> bool:
    """Delete the secret `name`; whether there was one. No later command gets it."""
    with transaction(database):
        gone = database.execute("DELETE FROM cloud_secrets WHERE name = ?", (name,)).rowcount
    return gone > 0


def _seal(key: bytes, name: str, value: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(key).encrypt(nonce, value.encode(), _bound(name))


def _bound(name: str) -> bytes:
    return f"cloud-secret:{name}".encode()
