"""Outbound HTTP request body compression and longer keep-alive for LLM API transports.

Compresses large JSON POST bodies (`>= 1024` bytes) with zstd for OpenAI's Responses API and
gzip for Anthropic's Messages API, falling back once uncompressed and disabling compression on
that transport instance if a proxy or gateway rejects compressed bodies with HTTP 400 or 415.
"""

import gzip
import threading
from typing import Literal
from urllib.parse import urlsplit

import httpx2
import zstandard

from atlas.harness.kept_connections import let_go_when_stale

type Encoding = Literal["zstd", "gzip"]

MIN_COMPRESS_BYTES = 1024
ZSTD_LEVEL = 3
GZIP_LEVEL = 6
KEEPALIVE_EXPIRY_SECONDS = 60.0
LLM_LIMITS = httpx2.Limits(
    max_connections=100,
    max_keepalive_connections=20,
    keepalive_expiry=KEEPALIVE_EXPIRY_SECONDS,
)
# A Responses API call keeps its connection for the next step of the same turn, not the next
# message: less than the 5 s after which many model servers (uvicorn, Node, llama-server) close an
# idle one, so a call isn't sent on one as it closes.
RESPONSES_LIMITS = httpx2.Limits(
    max_connections=100, max_keepalive_connections=20, keepalive_expiry=4.0
)

_OPENAI_HOST = "api.openai.com"
_ANTHROPIC_HOST = "api.anthropic.com"


def encoding_for_url(base_url: str, *, wire: str) -> Encoding | None:
    """The outbound request compression encoding safe for `base_url` on `wire`, or None."""
    host = (urlsplit(base_url).hostname or "").lower()
    if wire == "responses" and host == _OPENAI_HOST:
        return "zstd"
    if wire == "messages" and host == _ANTHROPIC_HOST:
        return "gzip"
    return None


_zstd_local = threading.local()


def _zstd_compressor() -> zstandard.ZstdCompressor:
    compressor: zstandard.ZstdCompressor | None = getattr(_zstd_local, "compressor", None)
    if compressor is None:
        compressor = zstandard.ZstdCompressor(level=ZSTD_LEVEL)
        _zstd_local.compressor = compressor
    return compressor


def _compress(raw: bytes, encoding: Encoding) -> bytes:
    if encoding == "zstd":
        return _zstd_compressor().compress(raw)
    return gzip.compress(raw, compresslevel=GZIP_LEVEL)


def _compressible(request: httpx2.Request) -> bool:
    if request.method.upper() != "POST":
        return False
    if "content-encoding" in request.headers:
        return False
    content_type = request.headers.get("content-type", "").lower()
    return content_type.startswith("application/json")


class CompressingTransport(httpx2.AsyncBaseTransport):
    """Wraps an `httpx2.AsyncBaseTransport`, compressing large JSON POST bodies and falling back
    automatically if an intermediary refuses compressed payloads with HTTP 400 or 415."""

    def __init__(
        self,
        inner: httpx2.AsyncBaseTransport,
        *,
        encoding: Encoding,
        min_bytes: int = MIN_COMPRESS_BYTES,
    ) -> None:
        self._inner = inner
        self._encoding: Encoding = encoding
        self._min_bytes = min_bytes
        self._disabled = False
        self._confirmed = False

    @property
    def compression_enabled(self) -> bool:
        """Whether this transport still compresses eligible outbound requests."""
        return not self._disabled

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if self._disabled or not _compressible(request):
            return await self._inner.handle_async_request(request)
        raw = await request.aread()
        if len(raw) < self._min_bytes:
            return await self._inner.handle_async_request(request)
        compressed = _compress(raw, self._encoding)
        if len(compressed) >= len(raw):
            return await self._inner.handle_async_request(request)
        headers = httpx2.Headers(request.headers)
        headers["content-encoding"] = self._encoding
        headers["content-length"] = str(len(compressed))
        headers.pop("transfer-encoding", None)
        sent = httpx2.Request(
            request.method,
            request.url,
            headers=headers,
            content=compressed,
            extensions=request.extensions,
        )
        response = await self._inner.handle_async_request(sent)
        if response.status_code == 415 or (response.status_code == 400 and not self._confirmed):
            await response.aclose()
            self._disabled = True
            return await self._inner.handle_async_request(request)
        if response.status_code < 400:
            self._confirmed = True
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()


def llm_http_client(
    *,
    base_url: str,
    wire: str,
    timeout: httpx2.Timeout,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> httpx2.AsyncClient:
    """Persistent `httpx2.AsyncClient` for an LLM endpoint, with keep-alive and outbound request
    compression when supported by `base_url` on `wire`."""
    encoding = encoding_for_url(base_url, wire=wire)
    limits = RESPONSES_LIMITS if wire == "responses" else LLM_LIMITS
    inner = transport
    if encoding is not None:
        inner = transport if transport is not None else httpx2.AsyncHTTPTransport(limits=limits)
        transport = CompressingTransport(inner, encoding=encoding)
    client = httpx2.AsyncClient(
        transport=transport, timeout=timeout, limits=limits, follow_redirects=True
    )
    if wire == "responses":
        let_go_when_stale(client, inner)
    return client
