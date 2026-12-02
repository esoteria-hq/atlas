"""Bound API responses before decoding provider-controlled JSON into memory."""

import httpx

from atlas.integrations.errors import ProviderError


async def response(http: httpx.AsyncClient, request: httpx.Request) -> httpx.Response:
    """Read at most ten MiB, closing the response on cancellation, refusal and overflow."""
    answer = await http.send(request, stream=True, follow_redirects=False)
    try:
        content = bytearray()
        async for chunk in answer.aiter_bytes():
            if len(content) + len(chunk) > 10 * 1024 * 1024:
                raise ProviderError("failed", "Provider response exceeds Atlas's size limit.")
            content.extend(chunk)
        return httpx.Response(
            answer.status_code,
            headers={
                k: v
                for k, v in answer.headers.items()
                if k not in ("content-encoding", "content-length")
            },
            content=bytes(content),
            request=request,
        )
    finally:
        await answer.aclose()
