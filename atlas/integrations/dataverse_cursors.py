"""Dataverse continuation URLs remain private and opaque cursors cannot rewrite their query."""

import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from atlas import paths
from atlas.integrations.errors import ProviderError


@dataclass(frozen=True)
class _Page:
    home: Path
    resource: str
    query: str
    url: str
    expires: float


_PAGES: dict[str, _Page] = {}


def keep(url: object, resource: str, query: str) -> str:
    """Keep a provider-issued page for thirty minutes; restart requires repeating the query."""
    if not isinstance(url, str) or len(url) > 32768:
        raise ProviderError("failed", "Dataverse returned an invalid continuation.")
    parts, expected = urlsplit(url), urlsplit(resource)
    params = parse_qs(parts.query)
    if (
        parts.scheme != expected.scheme
        or parts.netloc != expected.netloc
        or parts.path != expected.path
        or parts.fragment
        or not params.get("$skiptoken")
    ):
        raise ProviderError(
            "not_allowed", "The continuation is outside this Dataverse account or table."
        )
    now = time.monotonic()  # real clock: how long a continuation stays valid
    for key in [key for key, page in _PAGES.items() if page.expires < now]:
        del _PAGES[key]
    if len(_PAGES) >= 1024:
        del _PAGES[next(iter(_PAGES))]
    cursor = secrets.token_urlsafe(24)
    _PAGES[cursor] = _Page(paths.credentials_dir(), resource, query, url, now + 1800)
    return cursor


def resolve(cursor: str, resource: str, query: str) -> str:
    """Return only a retained provider URL for the original profile, account and query."""
    page = _PAGES.get(cursor)
    if (
        page is None
        or page.home != paths.credentials_dir()
        or page.resource != resource
        or page.query != query
        or page.expires < time.monotonic()  # real clock: how long a continuation stays valid
    ):
        raise ProviderError(
            "failed",
            "The Dataverse cursor is invalid or expired. Repeat the original query"
            " and use its returned cursor.",
        )
    return page.url
