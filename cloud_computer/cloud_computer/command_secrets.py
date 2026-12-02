"""The user's secrets for commands, as one command's request carries them from the engine: each set
in that command's environment, with `ATLAS_SECRET_NAMES` naming them, as Grok Bot's box secrets
reach its commands. The machine keeps none at rest: a managed command's receipt leaves them out of
its fingerprint, and nothing logs them. A name the runtime sets itself, or one no variable can
have, is refused, as are Grok Bot's limits passed: 100 secrets, 32 KiB each, 96 KiB together,
and a value under 8 characters, which masking would miss
(docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md). The engine's
`store.cloud_secrets` holds the same rules. `hidden` keeps them out of what is saved to disk."""

import re
from collections.abc import Iterable

NAMES_VARIABLE = "ATLAS_SECRET_NAMES"
MOST_SECRETS = 100
LEAST_VALUE = 8
# What a secret's value becomes in text saved to disk, as the engine masks it.
HIDDEN = "[REDACTED]"
MOST_VALUE = 32 * 1024
MOST_TOGETHER = 96 * 1024
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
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


def checked(secrets: dict[str, str]) -> dict[str, str]:
    """`secrets` when every name and size may go in a command's environment; ValueError says why
    not."""
    if len(secrets) > MOST_SECRETS:
        raise ValueError(f"At most {MOST_SECRETS} secrets go with a command.")
    together = 0
    for name, value in secrets.items():
        if not _NAME.fullmatch(name):
            raise ValueError(f"{name} isn't a name a command's variable can have.")
        if (
            name in RESERVED
            or name.startswith(RESERVED_PREFIXES)
            or name.lower() in _PROXIES
            or "CURSOR_SANDBOX" in name.upper()
        ):
            raise ValueError(f"{name} is set by the cloud computer itself.")
        if len(value) < LEAST_VALUE:
            raise ValueError(
                f"{name} is too short: a secret needs at least {LEAST_VALUE} characters."
            )
        size = len(value.encode())
        if size > MOST_VALUE or "\0" in value:
            raise ValueError(f"{name} is too long or holds a NUL.")
        together += len(name) + size
    if together > MOST_TOGETHER:
        raise ValueError("The secrets together pass 96 KiB.")
    return secrets


def environment(secrets: dict[str, str] | None) -> dict[str, str]:
    """The variables `secrets` add to a command's environment: each by its name, and the names
    together; none for a command carrying none."""
    if not secrets:
        return {}
    return {**secrets, NAMES_VARIABLE: ",".join(sorted(secrets))}


def hidden(text: str, values: Iterable[str]) -> str:
    """`text` with each of the secrets' `values` replaced by `HIDDEN`, longest first so a value
    holding another is replaced whole."""
    for value in sorted(values, key=len, reverse=True):
        text = text.replace(value, HIDDEN)
    return text
