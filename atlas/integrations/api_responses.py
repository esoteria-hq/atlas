"""Read decoded API responses within a fixed byte ceiling, closing oversized streams."""

from collections.abc import Mapping

import httpx

from atlas.authority import check_research
from atlas.integrations.errors import ProviderError


async def bounded_request(
    http: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    params: httpx.QueryParams | None,
    headers: Mapping[str, str],
    content: bytes | None,
    maximum: int,
) -> httpx.Response:
    """Return the complete bounded response or fail without returning partial JSON.

    Decoded bytes count toward the ceiling. Headers describing compressed bytes are removed
    from the materialized response to prevent a second decompression. No redirects are followed.
    """
    check_research()
    async with http.stream(
        method, url, params=params, headers=headers, content=content, follow_redirects=False
    ) as response:
        if response.is_redirect:
            raise ProviderError(
                "failed",
                "The provider redirected this request. Atlas did not follow it.",
                uncertain=method not in {"GET", "HEAD"},
            )
        body = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=65536):
            if len(body) + len(chunk) > maximum:
                raise ProviderError(
                    "failed",
                    "The provider response exceeded this operation's byte limit. "
                    "Request a smaller page.",
                    uncertain=method not in {"GET", "HEAD"},
                )
            body.extend(chunk)
        kept = {
            k: v
            for k, v in response.headers.items()
            if k not in {"content-encoding", "content-length"}
        }
        return httpx.Response(
            response.status_code, headers=kept, content=bytes(body), request=response.request
        )
