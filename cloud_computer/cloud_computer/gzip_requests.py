"""ASGI middleware that advertises and decompresses gzip-encoded HTTP request bodies."""

import zlib
from typing import Any

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

ACCEPT_GZIP_HEADER = "x-atlas-accept-gzip"
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024


class _GzipInvalid(Exception):
    pass


class _GzipTooLarge(Exception):
    pass


class AcceptGzipRequests:
    """Advertise gzip request support on HTTP responses and decompress `Content-Encoding: gzip`."""

    def __init__(self, app: ASGIApp, *, max_bytes: int = MAX_DECOMPRESSED_BYTES) -> None:
        self.app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def advertised(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message.get("headers", []),
                    (ACCEPT_GZIP_HEADER.encode(), b"1"),
                ]
            await send(message)

        if not _is_gzip_request(scope):
            await self.app(scope, receive, advertised)
            return

        try:
            body = await _read_gzip(receive, self._max_bytes)
        except _GzipInvalid as error:
            response = JSONResponse({"error": str(error)}, status_code=400)
            await response(scope, receive, advertised)
            return
        except _GzipTooLarge as error:
            response = JSONResponse({"error": str(error)}, status_code=413)
            await response(scope, receive, advertised)
            return

        headers = [
            (name, value)
            for name, value in scope.get("headers", [])
            if name.lower() not in (b"content-encoding", b"content-length")
        ]
        headers.append((b"content-length", str(len(body)).encode()))
        next_scope: Scope = {**scope, "headers": headers}
        delivered = False

        async def decompressed_receive() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(next_scope, decompressed_receive, advertised)


def _is_gzip_request(scope: Scope) -> bool:
    encodings = [
        value.decode("latin-1").strip().lower()
        for name, value in scope.get("headers", [])
        if name.lower() == b"content-encoding"
    ]
    return encodings == ["gzip"]


def _decompress_chunk(decompressor: Any, chunk: bytes, out: bytearray, max_bytes: int) -> None:
    remaining = max_bytes - len(out)
    try:
        piece = decompressor.decompress(chunk, remaining + 1)
    except zlib.error as error:
        raise _GzipInvalid("Invalid gzip request body.") from error
    out.extend(piece)
    if len(out) > max_bytes or decompressor.unconsumed_tail:
        raise _GzipTooLarge("Compressed request body exceeds size limit.")


def _finish_gzip(decompressor: Any, out: bytearray, max_bytes: int) -> bytes:
    try:
        tail = decompressor.flush()
    except zlib.error as error:
        raise _GzipInvalid("Invalid gzip request body.") from error
    out.extend(tail)
    if len(out) > max_bytes:
        raise _GzipTooLarge("Compressed request body exceeds size limit.")
    if not decompressor.eof:
        raise _GzipInvalid("Incomplete gzip request body.")
    return bytes(out)


async def _read_gzip(receive: Receive, max_bytes: int) -> bytes:
    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = bytearray()
    saw_data = False
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            break
        chunk = bytes(message.get("body", b""))
        if chunk:
            saw_data = True
            _decompress_chunk(decompressor, chunk, out, max_bytes)
        if not message.get("more_body", False):
            break
    if not saw_data:
        return b""
    return _finish_gzip(decompressor, out, max_bytes)


class CoalesceSmallResponses:
    """Collapse chunked responses smaller than `minimum_size` into one body message so
    `GZipMiddleware` leaves tiny replies wrapped by `BaseHTTPMiddleware` uncompressed."""

    def __init__(self, app: ASGIApp, *, minimum_size: int = 500) -> None:
        self.app = app
        self._minimum_size = minimum_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start: Message | None = None
        chunks: bytearray | None = None

        async def coalesced(message: Message) -> None:
            nonlocal start, chunks
            if message["type"] == "http.response.start":
                length = _content_length(message)
                if length is not None and length < self._minimum_size:
                    start = message
                    chunks = bytearray()
                    return
                await send(message)
                return
            if message["type"] == "http.response.body" and chunks is not None:
                chunks.extend(message.get("body", b""))
                if not message.get("more_body", False):
                    assert start is not None
                    await send(start)
                    await send(
                        {"type": "http.response.body", "body": bytes(chunks), "more_body": False}
                    )
                    start = None
                    chunks = None
                return
            await send(message)

        await self.app(scope, receive, coalesced)


def _content_length(message: Message) -> int | None:
    for name, value in message.get("headers", []):
        if name.lower() == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None
