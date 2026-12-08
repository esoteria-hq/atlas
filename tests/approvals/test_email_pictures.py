"""An email's pictures from the web are fetched only from the public address their name was
checked at, up to the pictures' own size limit."""

import asyncio

import httpx
import pytest

from atlas.approvals.email_original import picture_transport
from tests.test_public_network import Network

MEGABYTE = 1024 * 1024


def _picture(size: int) -> bytes:
    head = f"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\nContent-Length: {size}\r\n\r\n"
    return head.encode() + b"x" * size


def test_a_picture_whose_name_turns_private_after_the_check_never_opens_a_socket() -> None:
    network = Network(_picture(10))
    lookups = 0

    async def rebinding(host: str, port: int) -> list[str]:
        nonlocal lookups
        lookups += 1
        return ["93.184.216.34"] if lookups == 1 else ["127.0.0.1"]

    async def fetch() -> None:
        transport = picture_transport(network=network, look_up=rebinding)
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(httpx.TransportError):
                await client.get("https://pictures.example/logo.png")

    asyncio.run(fetch())
    assert network.hosts == []


@pytest.mark.parametrize(("size", "comes"), [(int(2.5 * MEGABYTE), True), (4 * MEGABYTE, False)])
def test_a_picture_comes_through_up_to_three_megabytes(size: int, comes: bool) -> None:
    network = Network(_picture(size))

    async def public(host: str, port: int) -> list[str]:
        return ["93.184.216.34"]

    async def fetch() -> int | None:
        transport = picture_transport(network=network, look_up=public)
        async with httpx.AsyncClient(transport=transport) as client:
            try:
                return len((await client.get("https://pictures.example/logo.png")).content)
            except httpx.ReadError:
                return None

    assert asyncio.run(fetch()) == (size if comes else None)
    assert network.hosts == ["93.184.216.34"]
