"""Where this profile's Traces are copied: Esoteria's own Langfuse, from config.yaml, and its
project's keys, from the key file
(docs/adr/2026-10-17-traces-stay-in-the-profile-and-copy-to-a-private-langfuse.md)."""

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

from atlas import config, paths
from atlas.release import release, release_build

logger = logging.getLogger(__name__)

# Langfuse's rule for an environment's name; it reserves those starting `langfuse`.
_ENVIRONMENT = re.compile(r"(?!langfuse)[a-z0-9_-]{1,40}")


@dataclass(frozen=True)
class LangfuseSettings:
    address: str
    public_key: str
    secret_key: str
    # Which runs these are, filed apart in Langfuse, and the Atlas they ran.
    environment: str = "development"
    release: str = field(default_factory=release)


def langfuse_settings(config_file: Path | None = None) -> LangfuseSettings | None:
    """config.yaml's `langfuse: {address: ...}` (this profile's, or `config_file`, another's an
    Admin reads) with LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY from the key file; None (no
    copying) unless all three are set. The environment is config's `environment`, else
    `production` on a server release and `development` anywhere else; one Langfuse cannot file
    is None too, logged, so the Traces wait until it is fixed."""
    path = config_file or paths.config_file()
    document = (
        cast(dict[str, Any], yaml.safe_load(path.read_text()) or {}) if path.is_file() else {}
    )
    section = cast(dict[str, Any], document.get("langfuse") or {})
    address = section.get("address")
    public_key = config.secret("LANGFUSE_PUBLIC_KEY")
    secret_key = config.secret("LANGFUSE_SECRET_KEY")
    if not isinstance(address, str) or not address or not public_key or not secret_key:
        return None
    environment = section.get("environment") or ("production" if release_build() else "development")
    if not isinstance(environment, str) or not _ENVIRONMENT.fullmatch(environment):
        logger.warning(
            "langfuse.environment %r is not a name Langfuse files (lower-case letters, digits,"
            " - and _, at most 40, not starting langfuse); no Traces are copied until it is",
            environment,
        )
        return None
    return LangfuseSettings(address.rstrip("/"), public_key, secret_key, environment)


def save_address(address: str) -> None:
    """Make `address` this profile's Langfuse in config.yaml, keeping the section's other settings
    and every other line; ValueError unless it is an http(s) address."""
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+/?", address):
        raise ValueError(f"{address!r} isn't an address such as 'http://10.0.1.23:3000'.")
    path = paths.config_file()
    document = (
        cast(dict[str, Any], yaml.safe_load(path.read_text()) or {}) if path.is_file() else {}
    )
    section = cast(dict[str, Any], document.get("langfuse") or {})
    config.save_line("langfuse", json.dumps({**section, "address": address.rstrip("/")}))
