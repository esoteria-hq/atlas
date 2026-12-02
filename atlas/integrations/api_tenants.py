"""Validate supported vendor tenant origins before any private credential is sent."""

import re
from collections.abc import Mapping
from urllib.parse import urlsplit

from atlas.apps import ApiRoute
from atlas.integrations.errors import ProviderError


def origin(route: ApiRoute, settings: Mapping[str, str]) -> str:
    """Accept an exact supported Glean production origin with a single instance label."""
    typed = settings.get(route.tenant_setting, "").strip()
    if not re.fullmatch(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?-be\.glean\.com", typed):
        raise ProviderError(
            "not_allowed",
            "Enter the exact https://<instance>-be.glean.com tenant origin "
            "without a path, port or query.",
        )
    return typed


def base(route: ApiRoute, settings: Mapping[str, str]) -> str:
    """Keep the committed API path on the validated connection-specific origin."""
    return origin(route, settings) + urlsplit(route.base).path
