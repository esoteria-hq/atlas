"""Where this profile's Traces are copied: the user's own Langfuse, off until they set it up. Its
address is in config.yaml and its project's two keys in the profile's key file, both read again
at each copy, so switching it on or off needs no restart
(docs/adr/2026-12-03-a-self-hosted-atlas-copies-traces-only-to-the-users-own-langfuse.md)."""

import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

from atlas import config, paths
from atlas.credential_values import remember
from atlas.release import release, release_build

logger = logging.getLogger(__name__)

# Langfuse's rule for an environment's name; it reserves those starting `langfuse`.
_ENVIRONMENT = re.compile(r"(?!langfuse)[a-z0-9_-]{1,40}")
_ADDRESS = re.compile(r"https?://[A-Za-z0-9.\-\[\]:]+/?")
# Langfuse's keys, narrowed to what a shell reading the key file takes as written.
_PUBLIC_KEY = re.compile(r"pk-lf-[A-Za-z0-9_-]+")
_SECRET_KEY = re.compile(r"sk-lf-[A-Za-z0-9_-]+")
_KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


@dataclass(frozen=True)
class LangfuseSettings:
    address: str
    public_key: str
    secret_key: str
    # Which runs these are, filed apart in Langfuse, and the Atlas they ran.
    environment: str = "development"
    release: str = field(default_factory=release)


def langfuse_settings(config_file: Path | None = None) -> LangfuseSettings | None:
    """config.yaml's `langfuse: {address: ...}` (this profile's, or `config_file`, another
    profile's) with LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY from the key file beside it,
    else from the environment; None (no copying) unless all three are set. The environment is
    config's `environment`, else `production` on a release and `development` anywhere else; one
    Langfuse cannot file is None too, logged, so the Traces wait until it is fixed."""
    path = config_file or paths.config_file()
    section = _section(path)
    address = section.get("address")
    if not isinstance(address, str) or not address:
        return None
    written = _key_file_values(paths.key_file(path.parent))
    public_key, secret_key = (written.get(name) or config.secret(name) for name in _KEYS)
    if not public_key or not secret_key:
        return None
    remember(public_key)
    remember(secret_key)
    environment = section.get("environment") or ("production" if release_build() else "development")
    if not isinstance(environment, str) or not _ENVIRONMENT.fullmatch(environment):
        logger.warning(
            "langfuse.environment %r is not a name Langfuse files (lower-case letters, digits,"
            " - and _, at most 40, not starting langfuse); no Traces are copied until it is",
            environment,
        )
        return None
    return LangfuseSettings(address.rstrip("/"), public_key, secret_key, environment)


def switch_on(address: str, public_key: str, secret_key: str) -> None:
    """Copy this profile's Traces to the Langfuse at `address`: the address in config.yaml,
    keeping the section's other settings, and the two keys in the key file (0600) in place of
    any before, every other line kept as written. ValueError, before anything is written, unless
    `address` is an http(s) address and the keys are a Langfuse public key then secret key."""
    if not _ADDRESS.fullmatch(address):
        raise ValueError(f"{address!r} isn't an address such as 'https://cloud.langfuse.com'.")
    if not _PUBLIC_KEY.fullmatch(public_key) or not _SECRET_KEY.fullmatch(secret_key):
        raise ValueError(
            "the keys aren't a Langfuse project's: its public key (pk-lf-...) on the first line, "
            "its secret key (sk-lf-...) on the second."
        )
    section = _section(paths.config_file())
    config.save_line("langfuse", json.dumps({**section, "address": address.rstrip("/")}))
    _save_keys(f"LANGFUSE_PUBLIC_KEY={public_key}\nLANGFUSE_SECRET_KEY={secret_key}\n")


def switch_off() -> None:
    """Copy nothing more: the address leaves config.yaml and the keys the key file, every other
    setting and line kept. Running it again changes nothing."""
    section = _section(paths.config_file())
    if "address" in section:
        rest = {name: value for name, value in section.items() if name != "address"}
        config.save_line("langfuse", json.dumps(rest))
    _save_keys("")


def _section(path: Path) -> dict[str, Any]:
    document = (
        cast(dict[str, Any], yaml.safe_load(path.read_text()) or {}) if path.is_file() else {}
    )
    return cast(dict[str, Any], document.get("langfuse") or {})


def _key_file_values(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return {}
    pairs = (line.partition("=") for line in lines)
    return {name: value for name, equals, value in pairs if equals and name in _KEYS}


def _save_keys(langfuse_lines: str) -> None:
    """The key file with its Langfuse lines replaced by `langfuse_lines`, replaced whole and
    readable by the profile's own user only; unchanged, it isn't written."""
    path = paths.key_file()
    before = path.read_bytes() if path.is_file() else b""
    kept = [
        line
        for line in before.splitlines(keepends=True)
        if line.partition(b"=")[0].decode(errors="replace") not in _KEYS
    ]
    if langfuse_lines and kept and not kept[-1].endswith(b"\n"):
        kept[-1] += b"\n"
    after = b"".join(kept) + langfuse_lines.encode()
    if after == before:
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(after)
        file.flush()
        os.fsync(file.fileno())
    os.replace(staged, path)
