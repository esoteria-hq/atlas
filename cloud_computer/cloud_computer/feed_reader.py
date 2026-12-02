"""A fresh anonymous connection for each checked redirect, bounded before XML parsing."""

import asyncio
import zlib
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urljoin
from xml.etree.ElementTree import ParseError

import httpcore

from cloud_computer.contracts import FeedPage, FeedReadRequest
from cloud_computer.feed_network import FeedNetwork, public_url
from cloud_computer.feed_xml import parse

LIMIT = 2 * 1024 * 1024


def validator(value: str | None) -> str | None:
    if value is not None and (len(value) > 1024 or any(ord(c) < 32 or ord(c) > 126 for c in value)):
        raise ValueError("A feed validator is not a safe bounded header.")
    return value


async def read(
    request: FeedReadRequest, network: FeedNetwork, check: Callable[[], None]
) -> FeedPage:
    url = public_url(request.url)
    headers = {
        "accept": "application/atom+xml,application/rss+xml,application/xml,text/xml",
        "accept-encoding": "identity",
        "user-agent": "Atlas-Public-Feeds/1.0",
    }
    for name, value in (
        ("if-none-match", request.etag),
        ("if-modified-since", request.last_modified),
    ):
        if checked := validator(value):
            headers[name] = checked
    observed = datetime.now(UTC).isoformat()
    async with asyncio.timeout(15):
        for redirects in range(4):
            check()
            async with (
                httpcore.AsyncConnectionPool(
                    network_backend=network,
                    retries=0,
                    max_connections=1,
                    max_keepalive_connections=0,
                ) as pool,
                pool.stream(
                    "GET",
                    url,
                    headers=list(headers.items()),
                    extensions={"timeout": {"connect": 15, "read": 15, "write": 15, "pool": 15}},
                ) as response,
            ):
                response_headers = {
                    k.decode("ascii").lower(): v.decode("ascii") for k, v in response.headers
                }
                if response.status in {301, 302, 303, 307, 308}:
                    if redirects == 3 or not response_headers.get("location"):
                        raise ValueError("The feed exceeded its public redirect limit.")
                    url = public_url(urljoin(url, response_headers["location"]))
                    # Validators are private to their exact feed; never forward to a new target.
                    headers.pop("if-none-match", None)
                    headers.pop("if-modified-since", None)
                    continue
                etag = validator(response_headers.get("etag"))
                modified = validator(response_headers.get("last-modified"))
                if response.status == 304:
                    if not headers.get("if-none-match") and not headers.get("if-modified-since"):
                        raise ValueError("Unsolicited 304 cannot establish an unchanged feed.")
                    return FeedPage(
                        url=url,
                        unchanged=True,
                        observed_at=observed,
                        etag=etag or request.etag,
                        last_modified=modified or request.last_modified,
                    )
                if response.status != 200:
                    raise ValueError(
                        "The public feed refused this read (" + str(response.status) + ")."
                    )
                body = await decoded(response)
                result = parse(body, url, observed)
                if url == request.url:
                    result.etag, result.last_modified = etag, modified
                return result
    raise ValueError("The feed could not be read.")


async def decoded(response: httpcore.Response) -> bytes:
    encoding = next(
        (
            v.decode("ascii").lower()
            for k, v in response.headers
            if k.lower() == b"content-encoding"
        ),
        "identity",
    )
    if encoding not in {"identity", "gzip"}:
        raise ValueError("The feed uses an unsupported compression format.")
    decompress = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
    body = bytearray()
    transferred = 0
    async for chunk in response.aiter_stream():
        transferred += len(chunk)
        if transferred > LIMIT:
            raise ValueError("The feed exceeds its transfer limit.")
        data = decompress.decompress(chunk, LIMIT + 1 - len(body)) if decompress else chunk
        body.extend(data)
        if len(body) > LIMIT or decompress and decompress.unconsumed_tail:
            raise ValueError("The feed exceeds 2 MiB after decompression.")
    if decompress and (not decompress.eof or decompress.unused_data):
        raise ValueError("The feed has incomplete or concatenated gzip data.")
    return bytes(body)


ERRORS = (
    ValueError,
    UnicodeError,
    ParseError,
    zlib.error,
    TimeoutError,
    httpcore.NetworkError,
    httpcore.TimeoutException,
    httpcore.ProtocolError,
    OSError,
)
