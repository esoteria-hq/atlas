"""Bounded JSON reads from selected research API hosts without redirect or error-body leaks."""

import asyncio
import json
from collections.abc import Mapping
from typing import Any, cast

import httpx

from atlas.authority import check_research
from atlas.integrations.errors import ProviderError, retry_after


async def read_json(
    http: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, str | int] | None = None,
    headers: dict[str, str] | None = None,
    refusals: Mapping[str, ProviderError] | None = None,
) -> Any:
    """Read at most 2 MiB of decoded JSON; refuse redirects and sanitize transport failures."""
    check_research()
    try:
        async with (
            asyncio.timeout(15),
            http.stream(
                "GET", url, params=params, headers=headers, follow_redirects=False, timeout=15
            ) as response,
        ):
            if response.status_code != 200 and refusals:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 2 * 1024 * 1024:
                        raise ValueError("Oversized provider error.")
                raw: Any = json.loads(body)
                error: Any = (
                    cast(dict[str, Any], raw).get("error", {}) if isinstance(raw, dict) else {}
                )
                if isinstance(error, dict):
                    entries = cast(dict[str, Any], error).get("errors", [])
                    if isinstance(entries, list):
                        for entry in cast(list[Any], entries):
                            if isinstance(entry, dict):
                                reason = cast(dict[str, Any], entry).get("reason")
                                if isinstance(reason, str) and reason in refusals:
                                    raise refusals[reason]
            if response.status_code == 401:
                raise ProviderError(
                    "needs_reconnect", "The research provider refused this key.", status=401
                )
            if response.status_code == 429:
                raise ProviderError(
                    "rate_limited",
                    "Research quota or request pace reached; check the provider.",
                    retry_after=retry_after(response),
                    status=429,
                )
            if response.status_code != 200:
                raise ProviderError(
                    "failed",
                    f"Research provider refused this read ({response.status_code}); "
                    "check access, credits or quota.",
                    status=response.status_code,
                )
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > 2 * 1024 * 1024:
                    raise ProviderError(
                        "failed", "Research provider returned more than the read limit."
                    )
            return json.loads(body) if body.strip() else {}
    except (httpx.HTTPError, ValueError, TimeoutError):
        raise ProviderError(
            "failed", "Research provider did not return readable data; try again later."
        ) from None
