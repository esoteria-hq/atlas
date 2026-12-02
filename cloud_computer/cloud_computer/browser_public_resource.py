"""Credential-free raw-document reads through the browser's guarded route, independent of CSP."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager

import aiohttp

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser_errors import NotAllowed
from cloud_computer.browser_resource_lifetime import owned_read


class PublicResourceStream:
    def __init__(self, response: aiohttp.ClientResponse, total: int) -> None:
        self._response, self._total = response, total

    async def read(self, validate: Callable[[], None]) -> tuple[bytes, bool, int]:
        try:
            data = await owned_read(self._response.content.read(65536), validate)
        except aiohttp.ClientError:
            raise NotAllowed("Public resource transfer was incomplete.") from None
        return data, not data, self._total


@asynccontextmanager
async def public_resource_stream(
    proxy_port: int, url: str, limit: int, validate: Callable[[], None]
) -> AsyncGenerator[PublicResourceStream]:
    """Use only the already checked URL; never send cookies, follow redirects or inherit proxies."""
    client = aiohttp.ClientSession(
        cookie_jar=aiohttp.DummyCookieJar(),
        trust_env=False,
        auto_decompress=False,
        timeout=aiohttp.ClientTimeout(total=20),
    )
    response: aiohttp.ClientResponse | None = None
    try:
        try:
            response = await owned_read(
                client.get(
                    url,
                    proxy=f"http://127.0.0.1:{proxy_port}",
                    allow_redirects=False,
                    headers={"Accept-Encoding": "identity"},
                ),
                validate,
            )
        except aiohttp.ClientError:
            raise NotAllowed("The public resource could not be retrieved.") from None
        if not 200 <= response.status < 300 or response.content_type in {
            "text/html",
            "application/xhtml+xml",
        }:
            raise NotAllowed("The public resource refused or did not return a raw file.")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise NotAllowed("The public resource did not return uncompressed file bytes.")
        total = response.content_length or 0
        if total < 0 or total > limit:
            raise NotAllowed("The public resource exceeded its byte limit.")
        validate()
        yield PublicResourceStream(response, total)
    finally:

        async def close() -> None:
            if response is not None:
                response.close()
            async with asyncio.timeout(1):
                await client.close()

        await finish_cleanup(close())
