"""HTTP request gzip decompression and negotiated response compression (zstd, br, gzip).

Decompresses `Content-Encoding: gzip` requests safely within a strict byte limit before the route
runs, and negotiates `Accept-Encoding` (`zstd`, `br`, `gzip`) on compressible HTTP responses while
never buffering `text/event-stream` or recompressing already-compressed media types.
"""

from __future__ import annotations

import zlib
from collections.abc import Callable
from typing import Any, Literal, Protocol, cast

import anyio.lowlevel
import anyio.to_thread
import brotli  # pyright: ignore[reportMissingTypeStubs] - brotli C extension ships without stubs
import zstandard
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

type ResponseEncoding = Literal["zstd", "br", "gzip"]

DEFAULT_MINIMUM_SIZE = 500
DEFAULT_MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024
DEFAULT_THREAD_MINIMUM_SIZE = 128 * 1024

_PREFERRED_ENCODINGS: tuple[ResponseEncoding, ...] = ("zstd", "br", "gzip")
_GZIP_LEVEL = 6
_BROTLI_QUALITY = 4
_ZSTD_LEVEL = 3

_EXCLUDED_MEDIA_TYPES = frozenset(
    {
        "text/event-stream",
        "application/gzip",
        "application/x-gzip",
        "application/zip",
        "application/zstd",
        "application/x-bzip2",
        "application/x-xz",
        "application/x-7z-compressed",
        "application/pdf",
        "application/epub+zip",
        "application/java-archive",
        "application/octet-stream",
        "font/woff",
        "font/woff2",
        "image/avif",
        "image/bmp",
        "image/gif",
        "image/heic",
        "image/heif",
        "image/jpeg",
        "image/png",
        "image/webp",
    }
)
_EXCLUDED_PREFIXES = (
    "audio/",
    "video/",
    "application/vnd.openxmlformats-officedocument.",
)

_limiter_var: anyio.lowlevel.RunVar[anyio.CapacityLimiter] = anyio.lowlevel.RunVar(
    "_http_compression_capacity_limiter"
)


def _capacity_limiter() -> anyio.CapacityLimiter:
    try:
        return _limiter_var.get()
    except LookupError:
        limiter = anyio.CapacityLimiter(40)
        _limiter_var.set(limiter)
        return limiter


class _PayloadTooLarge(Exception):
    """Raised when a gzipped request expands beyond the configured byte limit."""


class _StreamEncoder(Protocol):
    def encode(self, data: bytes, *, final: bool) -> bytes: ...


class _BrotliCompressor(Protocol):
    def process(self, data: bytes) -> bytes: ...
    def flush(self) -> bytes: ...
    def finish(self) -> bytes: ...


class _GzipStreamEncoder:
    def __init__(self) -> None:
        self._compressor = zlib.compressobj(_GZIP_LEVEL, zlib.DEFLATED, 16 + zlib.MAX_WBITS)

    def encode(self, data: bytes, *, final: bool) -> bytes:
        compressed = self._compressor.compress(data)
        if final:
            return compressed + self._compressor.flush()
        return compressed + self._compressor.flush(zlib.Z_SYNC_FLUSH)


class _BrotliStreamEncoder:
    def __init__(self) -> None:
        factory = cast(
            Callable[..., _BrotliCompressor],
            brotli.Compressor,  # pyright: ignore[reportUnknownMemberType] - brotli ships without stubs
        )
        self._compressor = factory(quality=_BROTLI_QUALITY)

    def encode(self, data: bytes, *, final: bool) -> bytes:
        compressed = self._compressor.process(data)
        if final:
            return compressed + self._compressor.finish()
        return compressed + self._compressor.flush()


class _ZstdStreamEncoder:
    def __init__(self) -> None:
        self._compressor = zstandard.ZstdCompressor(level=_ZSTD_LEVEL).compressobj()

    def encode(self, data: bytes, *, final: bool) -> bytes:
        compressed = self._compressor.compress(data)
        if final:
            return compressed + self._compressor.flush()
        return compressed + self._compressor.flush(zstandard.COMPRESSOBJ_FLUSH_BLOCK)


def _make_stream_encoder(encoding: ResponseEncoding) -> _StreamEncoder:
    if encoding == "zstd":
        return _ZstdStreamEncoder()
    if encoding == "br":
        return _BrotliStreamEncoder()
    return _GzipStreamEncoder()


def _compress_once(encoding: ResponseEncoding, body: bytes) -> bytes:
    if encoding == "zstd":
        return zstandard.ZstdCompressor(level=_ZSTD_LEVEL).compress(body)
    if encoding == "br":
        compress_fn = cast(
            Callable[..., bytes],
            brotli.compress,  # pyright: ignore[reportUnknownMemberType] - brotli ships without stubs
        )
        return compress_fn(body, quality=_BROTLI_QUALITY)
    compressor = zlib.compressobj(_GZIP_LEVEL, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    return compressor.compress(body) + compressor.flush()


def negotiate_encoding(accept_encoding: str) -> ResponseEncoding | None:
    """Pick the best supported content coding (`zstd`, `br`, `gzip`) from `Accept-Encoding`."""
    if not accept_encoding:
        return None
    qualities: dict[str, float] = {}
    wildcard: float | None = None
    for part in accept_encoding.split(","):
        token, *params = (piece.strip() for piece in part.split(";"))
        coding = token.lower()
        if not coding:
            continue
        if coding == "x-gzip":
            coding = "gzip"
        quality = _parse_quality(params)
        if coding == "*":
            wildcard = quality
        elif coding in _PREFERRED_ENCODINGS:
            qualities[coding] = max(qualities.get(coding, -1.0), quality)

    best_encoding: ResponseEncoding | None = None
    best_quality = 0.0
    for candidate in _PREFERRED_ENCODINGS:
        q = qualities.get(candidate, wildcard if wildcard is not None else 0.0)
        if q > best_quality:
            best_quality = q
            best_encoding = candidate
    return best_encoding


def _parse_quality(params: list[str]) -> float:
    for param in params:
        key, sep, raw = param.partition("=")
        if sep and key.strip().lower() == "q":
            try:
                value = float(raw.strip())
            except ValueError:
                return 0.0
            return value if 0.0 <= value <= 1.0 else 0.0
    return 1.0


def _is_excluded_media_type(content_type: str) -> bool:
    media_type = content_type.partition(";")[0].strip().lower()
    if not media_type:
        return False
    if media_type in _EXCLUDED_MEDIA_TYPES:
        return True
    return media_type.startswith(_EXCLUDED_PREFIXES)


def _weaken_etag(headers: MutableHeaders) -> None:
    etag = headers.get("etag")
    if etag and not etag.startswith("W/"):
        headers["ETag"] = f"W/{etag}"


def _decompress_chunk(
    decompressor: Any,
    data: bytes,
    out: bytearray,
    limit: int,
) -> Any:
    pending = data
    while pending:
        remaining = limit - len(out)
        piece = cast(bytes, decompressor.decompress(pending, remaining + 1))
        out.extend(piece)
        if len(out) > limit:
            raise _PayloadTooLarge
        if decompressor.eof:
            pending = cast(bytes, decompressor.unused_data)
            if pending:
                decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
        else:
            pending = cast(bytes, decompressor.unconsumed_tail)
            if pending:
                raise _PayloadTooLarge
    return decompressor


async def _read_gzip_body(receive: Receive, limit: int) -> bytes | None:
    """Stream-decompress a gzipped ASGI request body. Returns None if the client disconnected."""
    decompressor: Any = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = bytearray()
    saw_any = False
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return None
        if message["type"] != "http.request":
            continue
        chunk = cast(bytes, message.get("body", b""))
        if chunk:
            saw_any = True
            decompressor = _decompress_chunk(decompressor, chunk, out, limit)
        if not message.get("more_body", False):
            break
    tail = cast(bytes, decompressor.flush())
    if len(out) + len(tail) > limit:
        raise _PayloadTooLarge
    out.extend(tail)
    if not saw_any or not decompressor.eof:
        raise zlib.error("incomplete gzip stream")
    return bytes(out)


def _rewritten_scope(scope: Scope, decompressed_length: int) -> Scope:
    raw_headers = [
        (name, value)
        for name, value in scope.get("headers", ())
        if name.lower() not in (b"content-encoding", b"content-length")
    ]
    raw_headers.append((b"content-length", str(decompressed_length).encode("ascii")))
    return {**scope, "headers": raw_headers}


class _ResponseCompressor:
    """ASGI `send` wrapper applying negotiated compression without buffering excluded types."""

    def __init__(
        self,
        send: Send,
        encoding: ResponseEncoding | None,
        *,
        minimum_size: int,
        thread_minimum_size: int,
        skip_body: bool,
    ) -> None:
        self._send = send
        self._encoding: ResponseEncoding | None = encoding
        self._minimum_size = minimum_size
        self._thread_minimum_size = thread_minimum_size
        self._skip_body = skip_body
        self._initial_message: Message = {}
        self._started = False
        self._passthrough = False
        self._encoder: _StreamEncoder | None = None

    async def __call__(self, message: Message) -> None:
        message_type = message["type"]
        if message_type == "http.response.start":
            await self._on_start(message)
        elif message_type == "http.response.body":
            await self._on_body(message)
        else:
            if not self._started and self._initial_message:
                self._started = True
                await self._send(self._initial_message)
            self._passthrough = True
            await self._send(message)

    async def _on_start(self, message: Message) -> None:
        status = int(message.get("status", 200))
        headers = Headers(raw=message.get("headers", []))
        excluded = (
            self._skip_body
            or status < 200
            or status in (204, 206, 304)
            or "content-encoding" in headers
            or _is_excluded_media_type(headers.get("content-type", ""))
        )
        if excluded:
            self._passthrough = True
            self._started = True
            await self._send(message)
            return
        self._initial_message = message

    async def _on_body(self, message: Message) -> None:
        if self._passthrough:
            await self._send(message)
            return
        body = cast(bytes, message.get("body", b""))
        more_body = bool(message.get("more_body", False))
        if not self._started:
            await self._on_first_body(message, body, more_body=more_body)
            return
        if self._encoder is not None:
            message["body"] = await self._run_stream(body, final=not more_body)
        await self._send(message)

    async def _on_first_body(self, message: Message, body: bytes, *, more_body: bool) -> None:
        self._started = True
        if not more_body and len(body) < self._minimum_size:
            self._passthrough = True
            await self._send(self._initial_message)
            await self._send(message)
            return

        headers = MutableHeaders(raw=self._initial_message["headers"])
        headers.add_vary_header("Accept-Encoding")
        encoding = self._encoding
        if encoding is None:
            self._passthrough = True
            await self._send(self._initial_message)
            await self._send(message)
            return

        if not more_body:
            compressed = await self._run_once(encoding, body)
            if len(compressed) < len(body):
                headers["Content-Encoding"] = encoding
                headers["Content-Length"] = str(len(compressed))
                _weaken_etag(headers)
                message["body"] = compressed
            await self._send(self._initial_message)
            await self._send(message)
            return

        self._encoder = _make_stream_encoder(encoding)
        compressed = await self._run_stream(body, final=False)
        headers["Content-Encoding"] = encoding
        del headers["Content-Length"]
        _weaken_etag(headers)
        message["body"] = compressed
        await self._send(self._initial_message)
        await self._send(message)

    async def _run_once(self, encoding: ResponseEncoding, body: bytes) -> bytes:
        if len(body) >= self._thread_minimum_size:
            return await anyio.to_thread.run_sync(
                _compress_once, encoding, body, limiter=_capacity_limiter()
            )
        return _compress_once(encoding, body)

    async def _run_stream(self, body: bytes, *, final: bool) -> bytes:
        assert self._encoder is not None
        encoder = self._encoder
        if len(body) >= self._thread_minimum_size:
            return await anyio.to_thread.run_sync(
                lambda: encoder.encode(body, final=final), limiter=_capacity_limiter()
            )
        return encoder.encode(body, final=final)


class HttpCompressionMiddleware:
    """ASGI middleware for gzip request decompression and negotiated zstd/br/gzip responses."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        minimum_size: int = DEFAULT_MINIMUM_SIZE,
        max_decompressed_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES,
        thread_minimum_size: int = DEFAULT_THREAD_MINIMUM_SIZE,
    ) -> None:
        self.app = app
        self.minimum_size = minimum_size
        self.max_decompressed_bytes = max_decompressed_bytes
        self.thread_minimum_size = thread_minimum_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_encoding = headers.get("content-encoding", "").strip().lower()
        if content_encoding in ("gzip", "x-gzip"):
            try:
                decompressed = await _read_gzip_body(receive, self.max_decompressed_bytes)
            except _PayloadTooLarge:
                response = PlainTextResponse(
                    "Decompressed request body is too large.", status_code=413
                )
                await response(scope, receive, send)
                return
            except zlib.error:
                response = PlainTextResponse("Invalid gzip request body.", status_code=400)
                await response(scope, receive, send)
                return
            if decompressed is None:
                return
            scope = _rewritten_scope(scope, len(decompressed))
            delivered = False

            async def decompressed_receive() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": decompressed, "more_body": False}
                return await receive()

            receive = decompressed_receive

        encoding = negotiate_encoding(headers.get("accept-encoding", ""))
        compressor = _ResponseCompressor(
            send,
            encoding,
            minimum_size=self.minimum_size,
            thread_minimum_size=self.thread_minimum_size,
            skip_body=scope.get("method", "").upper() == "HEAD",
        )
        await self.app(scope, receive, compressor)
