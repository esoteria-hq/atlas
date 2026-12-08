"""HTTP whose socket connects only to a validated public IP, retaining the origin for TLS."""

import asyncio
from collections.abc import AsyncIterator, Iterable
from typing import Any, cast

import httpcore
import httpx

from atlas.authority import check_research
from atlas.integrations.public_address import LookUp, NotPublic, host_refusal, is_public, look_up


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
    def __init__(self, response: httpcore.Response, most_bytes: int) -> None:
        self._response, self._most_bytes = response, most_bytes

    async def __aiter__(self) -> AsyncIterator[bytes]:
        size = 0
        try:
            async for chunk in self._response.aiter_stream():
                size += len(chunk)
                if size > self._most_bytes:
                    raise httpx.ReadError("The server's response exceeds Atlas's size limit.")
                yield chunk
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
        request.headers["Accept-Encoding"] = "identity"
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
        if any(
            name.lower() == b"content-encoding" and value.lower() not in {b"identity", b""}
            for name, value in response.headers
        ):
            await response.aclose()
            raise httpx.ReadError("The server ignored Atlas's uncompressed response requirement.")
        return httpx.Response(
            response.status,
            headers=response.headers,
            stream=_Stream(response, self._most_bytes),
            extensions=cast(dict[str, Any], response.extensions),  # pyright: ignore[reportUnknownMemberType] - httpcore types its extensions loosely
        )

    async def aclose(self) -> None:
        await self._pool.aclose()
