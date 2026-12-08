"""The keys a user brings to a provider from Settings (Speech's cloud services, and Search's): each
kept under the provider's own name in the profile's key file (`atlas.key_file`), which fills the
engine's environment as it starts. A key is read from the file first, so one pasted since the
engine started is used at once, then from the environment, where the installer or the service may
have put it. Every value read or saved is remembered as a secret, so the logs redact it."""

import os
import re
from typing import Literal

from atlas import config, key_file
from atlas.credential_values import remember

# Where a key in use came from: pasted in Settings (the key file) or given to the engine's
# service (its environment).
type KeyFrom = Literal["key_file", "environment"]

LEAST_KEY = 8
MOST_KEY = 4096
_NAME = re.compile(r"[A-Z][A-Z0-9_]*_API_KEY")
_ONE_WORD = re.compile(r"\S+")
_SHELL_META = frozenset("\"'`$;|&()<>\\#")


class KeyRefused(ValueError):
    """The key can't be kept as typed; the message says why, in the user's words."""


def value(name: str) -> str | None:
    """The key `name` names: the key file's line, else the engine's environment; None with
    neither."""
    written = key_file.values({name}).get(name) or None
    remember(written)
    return written or config.secret(name)


def where(name: str) -> KeyFrom | None:
    """Where the key `name` names is read from now; None when there is none."""
    if key_file.values({name}).get(name):
        return "key_file"
    return "environment" if config.secret(name) else None


def checked(typed: str) -> str:
    """`typed` without the spaces around it. Raises KeyRefused when it can't be a key."""
    key = typed.strip()
    if not key:
        raise KeyRefused("Paste a key first.")
    if not _ONE_WORD.fullmatch(key):
        raise KeyRefused("A key has no spaces or line breaks.")
    if any(ch in _SHELL_META for ch in key):
        raise KeyRefused("That key contains characters an API key cannot have.")
    if len(key) < LEAST_KEY:
        raise KeyRefused("That key is too short to be a real key.")
    if len(key) > MOST_KEY:
        raise KeyRefused("That is too long to be a key.")
    return key


def save(name: str, typed: str) -> None:
    """Keep `typed` (`checked`) as the key `name` names, in place of any before. Raises
    KeyRefused before anything is written, and ValueError for a name that isn't a provider
    key's."""
    _provider_key(name)
    key = checked(typed)
    remember(key)
    previous = key_file.values({name}).get(name)
    key_file.replace({name}, {name: key})
    if previous is not None and os.environ.get(name) == previous:
        os.environ[name] = key


def remove(name: str) -> None:
    """The key file without the key `name` names; running it again changes nothing. If the engine
    started with that same value loaded from the key file, clear it from the process environment
    too so removal takes effect without a restart."""
    _provider_key(name)
    previous = key_file.values({name}).get(name)
    key_file.replace({name}, {})
    if previous is not None and os.environ.get(name) == previous:
        os.environ.pop(name, None)


def _provider_key(name: str) -> None:
    if not _NAME.fullmatch(name):
        raise ValueError(f"{name!r} is not a provider key's name")
