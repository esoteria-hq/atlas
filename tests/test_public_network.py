import asyncio
from collections.abc import Iterable
from typing import Any

import httpcore
import httpx
import pytest

from atlas.authority import AuthorityChanged, guarded
from atlas.integrations.public_address import PublicOnly
from atlas.integrations.public_network import PublicTransport
from tests.waits import HANG_GUARD


class Network(httpcore.AsyncMockBackend):
    def __init__(self, response: bytes | None = None) -> None:
        super().__init__([response or b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"])
        self.hosts: list[str] = []

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109 - httpcore backend contract.
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        self.hosts.append(host)
        return await super().connect_tcp(host, port, timeout, local_address, socket_options)


def test_public_connection_uses_the_validated_ip_instead_of_resolving_the_name_again() -> None:
    network = Network()
    looked_up: list[str] = []
    tls_names: list[str] = []

    async def trace(event: str, info: dict[str, Any]) -> None:
        if event == "connection.start_tls.started":
            tls_names.append(info["server_hostname"])

    async def resolve(host: str, port: int) -> list[str]:
        looked_up.append(host)
        return ["1.1.1.1"]

    async def request() -> None:
        transport = PublicTransport(network=network, look_up=resolve)
        async with httpx.AsyncClient(transport=PublicOnly(transport, look_up=resolve)) as client:
            answer = await client.get("https://tools.example/mcp", extensions={"trace": trace})
            assert answer.text == "ok"
            assert answer.request.url.host == "tools.example"

    asyncio.run(request())
    assert network.hosts == ["1.1.1.1"]
    assert tls_names == ["tools.example"]
    assert set(looked_up) == {"tools.example"}


def test_rebinding_to_a_private_ip_never_opens_a_socket() -> None:
    network = Network()
    lookups = 0

    async def resolve(host: str, port: int) -> list[str]:
        nonlocal lookups
        lookups += 1
        return ["1.1.1.1"] if lookups == 1 else ["169.254.169.254"]

    async def request() -> None:
        transport = PublicTransport(network=network, look_up=resolve)
        async with httpx.AsyncClient(transport=PublicOnly(transport, look_up=resolve)) as client:
            with pytest.raises(httpx.TransportError):
                await client.get("https://tools.example/mcp")

    asyncio.run(request())
    assert network.hosts == []


def test_a_stalled_socket_lookup_respects_the_connect_timeout() -> None:
    network = Network()

    async def resolve(host: str, port: int) -> list[str]:
        await asyncio.Event().wait()
        return []

    async def request() -> None:
        transport = PublicTransport(network=network, look_up=resolve)
        async with httpx.AsyncClient(transport=transport, timeout=0.01) as client:
            with pytest.raises(httpx.ConnectTimeout):
                await asyncio.wait_for(client.get("https://tools.example/mcp"), HANG_GUARD)

    asyncio.run(request())
    assert network.hosts == []


@pytest.mark.parametrize("header", ["Content-Encoding", "content-encoding", "CONTENT-ENCODING"])
def test_compressed_responses_are_refused_before_the_client_can_expand_them(header: str) -> None:
    import gzip

    compressed = gzip.compress(b"x" * (3 * 1024 * 1024))
    network = Network(
        (f"HTTP/1.1 200 OK\r\n{header}: gzip\r\nContent-Length: {len(compressed)}\r\n\r\n").encode()
        + compressed
    )

    async def resolve(host: str, port: int) -> list[str]:
        return ["1.1.1.1"]

    async def request() -> None:
        transport = PublicTransport(network=network, look_up=resolve)
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(httpx.ReadError, match="uncompressed"):
                await client.get("https://tools.example/mcp")

    asyncio.run(request())


def test_an_incomplete_http_body_uses_the_transport_error_contract() -> None:
    network = Network(b"HTTP/1.1 200 OK\r\nContent-Length: 20\r\n\r\nok")

    async def resolve(host: str, port: int) -> list[str]:
        return ["1.1.1.1"]

    async def request() -> None:
        transport = PublicTransport(network=network, look_up=resolve)
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(httpx.ReadError):
                await client.get("https://tools.example/mcp")

    asyncio.run(request())


@pytest.mark.parametrize("first_failure", ["refused", "timeout"])
def test_public_connection_falls_back_to_other_validated_addresses(first_failure: str) -> None:
    class FailingFirst(Network):
        async def connect_tcp(
            self,
            host: str,
            port: int,
            timeout: float | None = None,  # noqa: ASYNC109 - httpcore backend contract.
            local_address: str | None = None,
            socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
        ) -> httpcore.AsyncNetworkStream:
            if host == "2606:4700:4700::1111":
                self.hosts.append(host)
                if first_failure == "timeout":
                    await asyncio.Event().wait()
                raise httpcore.ConnectError("IPv6 route unavailable")
            return await super().connect_tcp(host, port, timeout, local_address, socket_options)

    network = FailingFirst()

    async def resolve(host: str, port: int) -> list[str]:
        return ["2606:4700:4700::1111", "1.1.1.1"]

    async def request() -> None:
        async with httpx.AsyncClient(
            transport=PublicTransport(network=network, look_up=resolve), timeout=0.1
        ) as client:
            assert (await client.get("https://tools.example/mcp")).text == "ok"

    asyncio.run(request())
    assert network.hosts == ["2606:4700:4700::1111", "1.1.1.1"]


@pytest.mark.parametrize("phase", ["outer_dns", "socket_dns", "tls"])
def test_revoked_authority_during_connection_setup_never_sends_http_bytes(phase: str) -> None:
    writes: list[bytes] = []
    allowed = True
    lookups = 0

    class Stream(httpcore.AsyncMockStream):
        async def write(
            self,
            buffer: bytes,
            timeout: float | None = None,  # noqa: ASYNC109 - httpcore's stream contract takes it.
        ) -> None:
            writes.append(buffer)
            await super().write(buffer, timeout)

    class RecordingNetwork(Network):
        async def connect_tcp(
            self,
            host: str,
            port: int,
            timeout: float | None = None,  # noqa: ASYNC109 - httpcore backend contract.
            local_address: str | None = None,
            socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
        ) -> httpcore.AsyncNetworkStream:
            self.hosts.append(host)
            return Stream([b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"])

    network = RecordingNetwork()

    async def resolve(host: str, port: int) -> list[str]:
        nonlocal allowed, lookups
        lookups += 1
        await asyncio.sleep(0)
        if (phase == "outer_dns" and lookups == 1) or (phase == "socket_dns" and lookups == 2):
            allowed = False
        return ["1.1.1.1"]

    async def trace(event: str, info: dict[str, Any]) -> None:
        nonlocal allowed
        if phase == "tls" and event == "connection.start_tls.complete":
            allowed = False

    def check() -> None:
        if not allowed:
            raise AuthorityChanged("The user stopped or changed this action.")

    async def request() -> None:
        transport = PublicOnly(PublicTransport(network=network, look_up=resolve), look_up=resolve)
        async with httpx.AsyncClient(transport=transport) as client:
            with guarded(check), pytest.raises(AuthorityChanged):
                await client.post(
                    "https://tools.example/mcp",
                    json={"method": "tools/call"},
                    extensions={"trace": trace},
                )

    asyncio.run(request())
    assert writes == []
