"""Bounded isolated-reader response evidence, independent of browser/site state."""

import ipaddress
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from atlas.integrations.public_address import is_public


class _Enclosure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=2048)
    media_type: str | None = Field(default=None, max_length=200)
    length: int | None = Field(default=None, ge=0)


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(max_length=2048)
    url: str | None = Field(default=None, max_length=2048)
    title: str = Field(max_length=1000)
    text: str = Field(max_length=8000)
    published_at: str | None = Field(default=None, max_length=100)
    updated_at: str | None = Field(default=None, max_length=100)
    enclosures: list[_Enclosure] = Field(default_factory=list[_Enclosure], max_length=20)


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=2048)
    title: str = Field(default="", max_length=1000)
    entries: list[Entry] = Field(default_factory=list[Entry], max_length=100)
    unchanged: bool = False
    truncated: bool = False
    observed_at: str = Field(max_length=100)
    etag: str | None = Field(default=None, max_length=1024)
    last_modified: str | None = Field(default=None, max_length=1024)


# A query string is part of many public feeds' addresses (YouTube's channel_id, Google News's
# q, WordPress's feed); one naming a key or token is a private feed.
SIGN_IN_WORDS = frozenset(
    {"token", "access_token", "auth", "key", "api_key", "apikey", "password", "secret", "sig"}
)


def public_url(value: str) -> str:
    parsed = urlsplit(value)
    if (
        len(value) > 2048
        or parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in {None, 443}
        or parsed.fragment
        or any(ord(c) <= 32 for c in value)
    ):
        raise ValueError("Use a public HTTPS feed address without a sign-in or a fragment.")
    if any(name.lower() in SIGN_IN_WORDS for name, _ in parse_qsl(parsed.query)):
        raise ValueError("Use a public feed: this address carries a key or token.")
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return value
    if not is_public(str(address)):
        raise ValueError("Private and metadata feed destinations are unavailable.")
    return value
