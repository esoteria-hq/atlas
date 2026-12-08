"""Self-hosted webhook routing configuration (direct HTTPS origin or outbound WebSocket relay)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, cast
from urllib.parse import urlsplit

from atlas import config, paths
from atlas.config_file import load as load_yaml
from atlas.config_file import section
from atlas.credential_values import remember
from atlas.integrations import tokens

type WebhookMode = Literal["auto", "direct", "relay", "off"]
type EffectiveWebhookMode = Literal["direct", "relay", "off"]

RELAY_TOKEN_FILE = "webhook_relay.json"
_VALID_MODES = frozenset({"auto", "direct", "relay", "off"})
_ROUTE_HEX = re.compile(r"^[0-9a-f]{32}$")


@dataclass(frozen=True)
class WebhookSettings:
    mode: WebhookMode = "auto"
    public_url: str | None = None
    relay_url: str | None = None
    relay_token: str | None = None
    gmail_topic: str | None = None
    gmail_service_account: str | None = None
    gmail_route: str | None = None
    slack_route: str | None = None


def valid_https_origin(value: str | None) -> str | None:
    """Return a normalized `https://host[:port]` origin (no path, query, fragment or userinfo)."""
    if not value:
        return None
    trimmed = value.strip().rstrip("/")
    parsed = urlsplit(trimmed)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        return None
    return trimmed


def valid_relay_url(value: str | None) -> str | None:
    """Return a normalized `ws://` or `wss://` relay endpoint URL with no userinfo or fragment."""
    if not value:
        return None
    trimmed = value.strip()
    parsed = urlsplit(trimmed)
    if (
        parsed.scheme not in {"ws", "wss"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        return None
    return trimmed


def _valid_route(value: str | None) -> str | None:
    if not value:
        return None
    trimmed = value.strip().lower()
    return trimmed if _ROUTE_HEX.fullmatch(trimmed) else None


def _str(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _sealed_relay_token() -> str | None:
    path = paths.credentials_dir() / RELAY_TOKEN_FILE
    if not path.is_file():
        return None
    try:
        stored = tokens.read_private(path)
    except (FileNotFoundError, OSError, ValueError):
        return None
    if not isinstance(stored, dict):
        return None
    key = cast(dict[str, object], stored).get("key")
    if isinstance(key, str) and key.strip():
        remember(key.strip())
        return key.strip()
    return None


def effective_mode(settings: WebhookSettings) -> EffectiveWebhookMode:
    """Which self-hosted webhook transport is active given `settings`."""
    if settings.mode == "off":
        return "off"
    if settings.mode == "direct" or (settings.mode == "auto" and settings.public_url):
        return "direct" if settings.public_url else "off"
    if (
        settings.mode == "relay"
        or (settings.mode == "auto" and settings.relay_url and settings.relay_token)
    ) and (settings.relay_url and settings.relay_token):
        return "relay"
    return "off"


def save_settings(
    *,
    mode: WebhookMode,
    public_url: str | None,
    relay_url: str | None,
    relay_token: str | None = None,
    clear_relay_token: bool = False,
) -> WebhookSettings:
    """Validate and save self-hosted webhook settings. Non-secret fields go to `config.yaml`;
    `relay_token` is sealed in `credentials/webhook_relay.json` via `write_private`."""
    normalized_mode = str(mode).strip().lower()
    if normalized_mode not in _VALID_MODES:
        raise ValueError("Choose auto, direct, relay, or off for webhooks.")

    pub = _str(public_url)
    if pub is not None:
        pub = valid_https_origin(pub)
        if pub is None:
            raise ValueError(
                "Enter an https:// address with no path, such as https://atlas.example.com."
            )

    rel = _str(relay_url)
    if rel is not None:
        rel = valid_relay_url(rel)
        if rel is None:
            raise ValueError(
                "Enter a wss:// or ws:// relay address, such as wss://relay.example.com/ws/relay."
            )

    existing = dict(section(load_yaml(paths.config_file()), "webhooks"))
    existing.pop("relay_token", None)
    existing["mode"] = normalized_mode
    if pub is not None:
        existing["public_url"] = pub
    else:
        existing.pop("public_url", None)
    if rel is not None:
        existing["relay_url"] = rel
    else:
        existing.pop("relay_url", None)

    token_path = paths.credentials_dir() / RELAY_TOKEN_FILE
    cleaned_token = _str(relay_token)
    if clear_relay_token:
        token_path.unlink(missing_ok=True)
    elif cleaned_token is not None:
        remember(cleaned_token)
        tokens.write_private(token_path, {"key": cleaned_token})

    config.save_value("webhooks", existing)
    return load()


def load() -> WebhookSettings:
    """Read self-hosted webhook settings from profile `config.yaml` (`webhooks:`) and secrets."""
    raw_section = section(load_yaml(paths.config_file()), "webhooks")
    raw_mode = raw_section.get("mode", "auto")
    if raw_mode is False:
        mode: WebhookMode = "off"
    elif isinstance(raw_mode, str) and raw_mode.strip().lower() in _VALID_MODES:
        mode = cast(WebhookMode, raw_mode.strip().lower())
    else:
        mode = "auto"

    public_url = valid_https_origin(
        _str(raw_section.get("public_url")) or config.secret("ATLAS_PUBLIC_URL")
    )
    relay_url = valid_relay_url(
        _str(raw_section.get("relay_url")) or config.secret("ATLAS_WEBHOOK_RELAY_URL")
    )
    relay_token = (
        _sealed_relay_token()
        or config.secret("ATLAS_WEBHOOK_RELAY_TOKEN")
        or _str(raw_section.get("relay_token"))
    )
    gmail_topic = _str(raw_section.get("gmail_topic")) or config.secret("ATLAS_GMAIL_PUBSUB_TOPIC")
    gmail_sa = _str(raw_section.get("gmail_service_account")) or config.secret(
        "ATLAS_GMAIL_PUBSUB_SERVICE_ACCOUNT"
    )
    gmail_route = _valid_route(
        _str(raw_section.get("gmail_route")) or config.secret("ATLAS_GMAIL_ROUTE")
    )
    slack_route = _valid_route(
        _str(raw_section.get("slack_route")) or config.secret("ATLAS_SLACK_ROUTE")
    )
    return WebhookSettings(
        mode=mode,
        public_url=public_url,
        relay_url=relay_url,
        relay_token=relay_token,
        gmail_topic=gmail_topic,
        gmail_service_account=gmail_sa,
        gmail_route=gmail_route,
        slack_route=slack_route,
    )
