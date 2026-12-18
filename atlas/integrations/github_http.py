"""Bounded GitHub REST requests; provider failures never reveal tokens or response bodies. A rate
limit is `rate_limited` with how long GitHub asks Atlas to wait, never lost access."""

import hashlib
import json
from typing import Any
from urllib.parse import urlsplit

import httpx

from atlas.integrations.errors import ProviderError, provider_error, retry_after, said_in

# How long GitHub asks Atlas to wait after a secondary limit that names no time, in seconds
# (docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api).
_SECONDARY_WAIT = 60.0
_ETAG_CACHE_MAX = 256
_ETAG_MAX_BYTES = 2 * 1024 * 1024
_STRIPPED_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding"})
_ETAG_CACHE: dict[tuple[str, str], tuple[str, bytes]] = {}


def _cache_key(token: str, path: str) -> tuple[str, str]:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:16], path


async def _read_bounded(received: httpx.Response) -> httpx.Response:
    content = bytearray()
    async for chunk in received.aiter_bytes():
        if len(content) + len(chunk) > 70_000_000:
            raise ProviderError("failed", "The GitHub response exceeded its byte bound.")
        content.extend(chunk)
    clean_headers = {
        k: v for k, v in received.headers.items() if k.lower() not in _STRIPPED_HEADERS
    }
    return httpx.Response(
        received.status_code,
        content=bytes(content),
        headers=clean_headers,
        request=received.request,
    )


def _store_etag(key: tuple[str, str] | None, response: httpx.Response) -> None:
    if (
        key is None
        or response.status_code != 200
        or len(response.content) > _ETAG_MAX_BYTES
        or not (etag := response.headers.get("etag"))
    ):
        return
    _ETAG_CACHE.pop(key, None)
    _ETAG_CACHE[key] = (etag, response.content)
    while len(_ETAG_CACHE) > _ETAG_CACHE_MAX:
        del _ETAG_CACHE[next(iter(_ETAG_CACHE))]


def sso_authorize_url(headers: httpx.Headers) -> str | None:
    """Return the validated `https://github.com/...` SAML SSO authorize URL from `X-GitHub-SSO`,
    or None when the header is absent, has no `url=` parameter, or points elsewhere."""
    raw = headers.get("x-github-sso")
    if not isinstance(raw, str) or not raw:
        return None
    for part in raw.split(";"):
        key, sep, value = part.partition("=")
        if not sep or key.strip().lower() != "url":
            continue
        candidate = value.strip().strip('"').strip("'")
        if not candidate or any(ch.isspace() or ord(ch) < 32 for ch in candidate):
            return None
        parts = urlsplit(candidate)
        if (
            parts.scheme == "https"
            and parts.netloc.lower() == "github.com"
            and parts.path.startswith("/")
            and len(parts.path) > 1
        ):
            return candidate
        return None
    return None


def _raise_for_error(method: str, response: httpx.Response, now: float) -> None:
    if method != "GET" and response.status_code >= 500:
        raise ProviderError("failed", "GitHub did not confirm this write. Reconcile its outcome.")
    if not response.is_error:
        return
    if (limited := _rate_limited(response, now)) is not None:
        raise limited
    if response.status_code == 403:
        if (sso_url := sso_authorize_url(response.headers)) is not None:
            raise ProviderError(
                "not_allowed",
                "This GitHub organization requires SAML SSO authorization."
                f" Authorize Atlas at {sso_url} and try again.",
                status=403,
            )
        raise ProviderError(
            "not_allowed", "GitHub access was removed or permissions are insufficient."
        )
    raise provider_error("GitHub", response)


async def request(
    http: httpx.AsyncClient,
    token: str,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    now: float,
) -> Any:
    """GitHub's answer to one REST request at `now` (seconds since the epoch). Raises
    ProviderError."""
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    key = _cache_key(token, path) if method == "GET" else None
    cached = _ETAG_CACHE.get(key) if key is not None else None
    if cached is not None:
        headers["If-None-Match"] = cached[0]
    try:
        async with http.stream(
            method,
            "https://api.github.com" + path,
            json=body,
            headers=headers,
        ) as received:
            if received.status_code == 304 and key is not None and cached is not None:
                _ETAG_CACHE.pop(key, None)
                _ETAG_CACHE[key] = cached
                return json.loads(cached[1]) if cached[1] else {}
            response = await _read_bounded(received)
    except httpx.HTTPError as error:
        raise ProviderError("failed", "GitHub did not confirm the request.") from error
    _raise_for_error(method, response, now)
    parsed: Any = response.json() if response.content else {}
    _store_etag(key, response)
    return parsed


def _rate_limited(response: httpx.Response, now: float) -> ProviderError | None:
    """The wait a refusal over GitHub's primary or secondary rate limit asks for, as GitHub
    documents it: 403 or 429 with `retry-after`, else `x-ratelimit-remaining: 0` until
    `x-ratelimit-reset`, else a minute; None for any other refusal."""
    headers = response.headers
    used_up = headers.get("x-ratelimit-remaining") == "0"
    secondary = "secondary rate limit" in said_in(response).lower()
    if response.status_code not in (403, 429):
        return None
    if response.status_code == 403 and not (used_up or secondary or "retry-after" in headers):
        return None
    wait = retry_after(response)
    if wait is None and used_up:
        reset = headers.get("x-ratelimit-reset", "")
        wait = max(0.0, float(reset) - now) if reset.isdigit() else None
    if used_up and not secondary:
        words = "GitHub allows this account no more requests for now."
    else:
        words = "GitHub says Atlas is asking too often."
    return ProviderError(
        "rate_limited",
        words,
        retry_after=_SECONDARY_WAIT if wait is None else wait,
        wait_reason="it limits how often Atlas may ask",
        status=response.status_code,
    )
