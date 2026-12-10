"""HTTP whose socket connects only to a validated public IP, retaining the origin for TLS."""

import asyncio
import zlib
from collections.abc import AsyncIterator, Iterable
from typing import Any, Protocol, cast

import brotli  # pyright: ignore[reportMissingTypeStubs] - brotli ships no type stubs
import httpcore
import httpx
import zstandard

from atlas.authority import check_research
from atlas.integrations.public_address import LookUp, NotPublic, host_refusal, is_public, look_up

_ACCEPT_ENCODING = "gzip, deflate, br, zstd"
_SUPPORTED_ENCODINGS = frozenset({"gzip", "deflate", "br", "zstd"})
_WIRE_OVERHEAD = 4096
_CHUNK_CAP = 65536
_LIMIT_MESSAGE = "The server's response exceeds Atlas's size limit."
_BROTLI_ERROR: type[Exception] = cast(Any, brotli).error


class _SizeExceeded(Exception):
    pass


class _DecodeError(Exception):
    pass


class _Decoder(Protocol):
    def feed(self, chunk: bytes) -> list[bytes]: ...

    def finish(self) -> list[bytes]: ...


class _ZlibDecoder:
    def __init__(self, *, most_bytes: int, gzip_format: bool) -> None:
        self._most_bytes = most_bytes
        self._gzip = gzip_format
        self._size = 0
        self._started = False
        self._decomp = zlib.decompressobj(16 + zlib.MAX_WBITS if gzip_format else zlib.MAX_WBITS)

    def feed(self, chunk: bytes) -> list[bytes]:
        if not chunk:
            return []
        remaining = self._most_bytes - self._size
        try:
            data = self._decomp.decompress(chunk, remaining + 1)
        except zlib.error as error:
            if not self._gzip and not self._started:
                self._decomp = zlib.decompressobj(-zlib.MAX_WBITS)
                self._started = True
                try:
                    data = self._decomp.decompress(chunk, remaining + 1)
                except zlib.error as retry_error:
                    raise _DecodeError from retry_error
            else:
                raise _DecodeError from error
        self._started = True
        self._size += len(data)
        if self._size > self._most_bytes or self._decomp.unconsumed_tail:
            raise _SizeExceeded
        return [data] if data else []

    def finish(self) -> list[bytes]:
        if not self._started:
            return []
        remaining = self._most_bytes - self._size
        try:
            tail = self._decomp.flush(remaining + 1)
        except zlib.error as error:
            raise _DecodeError from error
        self._size += len(tail)
        if self._size > self._most_bytes:
            raise _SizeExceeded
        if self._gzip and not self._decomp.eof:
            raise _DecodeError
        return [tail] if tail else []


class _BrotliDecoder:
    def __init__(self, *, most_bytes: int) -> None:
        self._most_bytes = most_bytes
        self._size = 0
        self._started = False
        self._decomp: Any = brotli.Decompressor()  # pyright: ignore[reportUnknownMemberType] - brotli ships no type stubs

    def feed(self, chunk: bytes) -> list[bytes]:
        if not chunk:
            return []
        self._started = True
        chunks: list[bytes] = []
        pending = chunk
        try:
            while True:
                limit = min(_CHUNK_CAP, self._most_bytes - self._size + 1)
                out = cast(bytes, self._decomp.process(pending, output_buffer_limit=limit))
                pending = b""
                if out:
                    self._size += len(out)
                    if self._size > self._most_bytes:
                        raise _SizeExceeded
                    chunks.append(out)
                if self._decomp.is_finished() or (not out and self._decomp.can_accept_more_data()):
                    break
        except _BROTLI_ERROR as error:
            raise _DecodeError from error
        return chunks

    def finish(self) -> list[bytes]:
        if self._started and not self._decomp.is_finished():
            raise _DecodeError
        return []


class _BoundedSink:
    def __init__(self, most_bytes: int) -> None:
        self._most_bytes = most_bytes
        self.total = 0
        self.chunks: list[bytes] = []

    def write(self, data: bytes | bytearray | memoryview) -> int:
        size = len(data)
        self.total += size
        if self.total > self._most_bytes:
            raise _SizeExceeded
        if size:
            self.chunks.append(bytes(data))
        return size


class _ZstdDecoder:
    def __init__(self, *, most_bytes: int) -> None:
        self._sink = _BoundedSink(most_bytes)
        self._writer: Any = zstandard.ZstdDecompressor().stream_writer(
            cast(Any, self._sink), write_size=32768
        )
        self._started = False

    def feed(self, chunk: bytes) -> list[bytes]:
        if not chunk:
            return []
        self._started = True
        self._sink.chunks.clear()
        try:
            self._writer.write(chunk)
        except zstandard.ZstdError as error:
            raise _DecodeError from error
        return list(self._sink.chunks)

    def finish(self) -> list[bytes]:
        if not self._started:
            return []
        self._sink.chunks.clear()
        try:
            self._writer.flush()
        except zstandard.ZstdError as error:
            raise _DecodeError from error
        return list(self._sink.chunks)


def _content_encoding(headers: list[tuple[bytes, bytes]]) -> str | None:
    codings: list[str] = []
    for name, value in headers:
        if name.lower() != b"content-encoding":
            continue
        for part in value.decode("latin-1").split(","):
            coding = part.strip().lower()
            if coding and coding != "identity":
                codings.append(coding)
    if not codings:
        return None
    if len(codings) > 1 or codings[0] not in _SUPPORTED_ENCODINGS:
        raise httpx.ReadError("The server used an unsupported content encoding.")
    return codings[0]


def _decoder(encoding: str, most_bytes: int) -> _Decoder:
    if encoding == "gzip":
        return _ZlibDecoder(most_bytes=most_bytes, gzip_format=True)
    if encoding == "deflate":
        return _ZlibDecoder(most_bytes=most_bytes, gzip_format=False)
    if encoding == "br":
        return _BrotliDecoder(most_bytes=most_bytes)
    return _ZstdDecoder(most_bytes=most_bytes)


class PublicNetwork(httpcore.AsyncNetworkBackend):
    def __init__(self, network: httpcore.AsyncNetworkBackend, resolve: LookUp) -> None:
        self._network, self._resolve = network, resolve

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109 - httpcore backend contract.
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        refusal = host_refusal(host)
        if refusal:
            raise NotPublic(refusal)
        try:
            async with asyncio.timeout(timeout) as budget:
                addresses = list(dict.fromkeys(await self._resolve(host, port)))
                if not addresses or not all(is_public(address) for address in addresses):
                    raise NotPublic("The server resolves to a private or reserved address.")
                failure: Exception | None = None
                for index, address in enumerate(addresses):
                    check_research()
                    deadline = budget.when()
                    # real clock: what is left of the connection's time limit
                    remaining = deadline - asyncio.get_running_loop().time() if deadline else None
                    attempt = (
                        remaining / (len(addresses) - index) if remaining is not None else None
                    )
                    try:
                        async with asyncio.timeout(attempt):
                            return await self._network.connect_tcp(
                                address, port, attempt, local_address, socket_options
                            )
                    except TimeoutError:
                        failure = httpcore.ConnectTimeout("The public address did not answer.")
                    except (httpcore.ConnectError, httpcore.ConnectTimeout, OSError) as error:
                        failure = error
                assert failure is not None
                raise failure
        except TimeoutError as error:
            raise httpcore.ConnectTimeout("The server's connection timed out.") from error

    async def sleep(self, seconds: float) -> None:
        await self._network.sleep(seconds)


class _Stream(httpx.AsyncByteStream):
    def __init__(
        self, response: httpcore.Response, most_bytes: int, encoding: str | None = None
    ) -> None:
        self._response = response
        self._most_bytes = most_bytes
        self._encoding = encoding

    async def _iter_decoded(self, decoder: _Decoder | None) -> AsyncIterator[bytes]:
        wire_limit = self._most_bytes + _WIRE_OVERHEAD if decoder else self._most_bytes
        wire_size = 0
        async for chunk in self._response.aiter_stream():
            wire_size += len(chunk)
            if wire_size > wire_limit:
                raise _SizeExceeded
            if decoder is None:
                yield chunk
            else:
                for piece in decoder.feed(chunk):
                    yield piece
        if decoder is not None and wire_size > 0:
            for piece in decoder.finish():
                yield piece

    async def __aiter__(self) -> AsyncIterator[bytes]:
        decoder = _decoder(self._encoding, self._most_bytes) if self._encoding else None
        try:
            async for piece in self._iter_decoded(decoder):
                yield piece
        except _SizeExceeded as error:
            raise httpx.ReadError(_LIMIT_MESSAGE) from error
        except _DecodeError as error:
            raise httpx.ReadError(
                "The server's compressed response could not be decoded."
            ) from error
        except httpcore.TimeoutException as error:
            raise httpx.ReadTimeout("The server did not answer in time.") from error
        except (httpcore.NetworkError, httpcore.ProtocolError) as error:
            raise httpx.ReadError("The server's connection failed.") from error

    async def aclose(self) -> None:
        await self._response.aclose()


class PublicTransport(httpx.AsyncBaseTransport):
    """Use the original origin for pooling and TLS, a validated literal IP for the socket; a
    response longer than `most_bytes` fails as it is read."""

    def __init__(
        self,
        *,
        network: httpcore.AsyncNetworkBackend | None = None,
        look_up: LookUp = look_up,
        most_bytes: int = 2 * 1024 * 1024,
    ) -> None:
        self._most_bytes = most_bytes
        self._pool = httpcore.AsyncConnectionPool(
            network_backend=PublicNetwork(
                network or cast(httpcore.AsyncNetworkBackend, httpcore.AnyIOBackend()), look_up
            )
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.scheme != "https":
            raise NotPublic("Atlas reaches hosted servers over HTTPS only.", request=request)
        request.headers["Accept-Encoding"] = _ACCEPT_ENCODING
        original_trace = request.extensions.get("trace")

        async def trace(event: str, info: dict[str, Any]) -> None:
            if original_trace is not None:
                await original_trace(event, info)
            if event in {"http11.send_request_headers.started", "http11.send_request_body.started"}:
                check_research()

        try:
            response = await self._pool.handle_async_request(
                httpcore.Request(
                    method=request.method,
                    url=httpcore.URL(
                        scheme=request.url.raw_scheme,
                        host=request.url.raw_host,
                        port=request.url.port,
                        target=request.url.raw_path,
                    ),
                    headers=request.headers.raw,
                    content=request.stream,
                    extensions={**request.extensions, "trace": trace},
                )
            )
        except httpcore.TimeoutException as error:
            raise httpx.ConnectTimeout(
                "The server did not answer in time.", request=request
            ) from error
        except (httpcore.NetworkError, httpcore.ProtocolError, OSError) as error:
            raise httpx.ConnectError("The server's connection failed.", request=request) from error
        try:
            encoding = _content_encoding(response.headers)
        except httpx.ReadError:
            await response.aclose()
            raise
        headers = (
            [
                (name, value)
                for name, value in response.headers
                if name.lower() not in {b"content-encoding", b"content-length"}
            ]
            if encoding
            else response.headers
        )
        return httpx.Response(
            response.status,
            headers=headers,
            stream=_Stream(response, self._most_bytes, encoding),
            extensions=cast(dict[str, Any], response.extensions),  # pyright: ignore[reportUnknownMemberType] - httpcore types its extensions loosely
        )

    async def aclose(self) -> None:
        await self._pool.aclose()
