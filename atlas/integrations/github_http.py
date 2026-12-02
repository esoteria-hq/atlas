"""Bounded GitHub REST requests; provider failures never reveal tokens or response bodies. A rate
limit is `rate_limited` with how long GitHub asks Atlas to wait, never lost access."""

from typing import Any

import httpx

from atlas.integrations.errors import ProviderError, provider_error, retry_after, said_in

# How long GitHub asks Atlas to wait after a secondary limit that names no time, in seconds
# (docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api).
_SECONDARY_WAIT = 60.0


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
    try:
        async with http.stream(
            method,
            "https://api.github.com" + path,
            json=body,
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        ) as received:
            content = bytearray()
            async for chunk in received.aiter_bytes():
                if len(content) + len(chunk) > 70_000_000:
                    raise ProviderError("failed", "The GitHub response exceeded its byte bound.")
                content.extend(chunk)
            response = httpx.Response(
                received.status_code,
                content=bytes(content),
                headers=received.headers,
                request=received.request,
            )
    except httpx.HTTPError as error:
        raise ProviderError("failed", "GitHub did not confirm the request.") from error
    if method != "GET" and response.status_code >= 500:
        raise ProviderError("failed", "GitHub did not confirm this write. Reconcile its outcome.")
    if response.is_error:
        if (limited := _rate_limited(response, now)) is not None:
            raise limited
        if response.status_code == 403:
            raise ProviderError(
                "not_allowed", "GitHub access was removed or permissions are insufficient."
            )
        raise provider_error("GitHub", response)
    if len(response.content) > 70_000_000:
        raise ProviderError("failed", "The GitHub response exceeded its byte bound.")
    return response.json() if response.content else {}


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
