"""The engine's guard judges addresses as the browser service and the desktop's Mac route do:
exactly the shared examples in `cloud_computer/tests/public_addresses.json`."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from atlas.integrations.public_address import NotPublic, PublicOnly, host_refusal, is_public

_EXAMPLES = json.loads(
    (Path(__file__).parents[2] / "cloud_computer/tests/public_addresses.json").read_text()
)
_TWINS = (
    "change atlas/integrations/public_address.py with cloud_computer/public_address.py and"
    " desktop/src/main/mac-route/public-address.ts: all three pass public_addresses.json"
)


@pytest.mark.parametrize("address", [each["address"] for each in _EXAMPLES["public"]])
def test_a_public_address_is_taken(address: str) -> None:
    assert is_public(address), _TWINS


@pytest.mark.parametrize("address", [each["address"] for each in _EXAMPLES["refused"]])
def test_a_private_reserved_or_wrapped_address_is_refused(address: str) -> None:
    assert not is_public(address), _TWINS


@pytest.mark.parametrize(
    "address", ["64:ff9b::a00:5", "64:ff9b::7f00:1", "64:ff9b::808:808", "64:ff9b:1::a00:5"]
)
def test_a_nat64_address_is_refused_whatever_it_carries(address: str) -> None:
    assert not is_public(address)
    assert host_refusal(f"[{address}]") is not None


@pytest.mark.parametrize("answer", ["64:ff9b::a00:5", "64:ff9b:1::7f00:1"])
def test_a_name_answering_a_nat64_address_is_refused_before_anything_is_sent(answer: str) -> None:
    sent: list[httpx.Request] = []

    async def look_up(host: str, port: int) -> list[str]:
        return [answer]

    async def fetch() -> None:
        reached = httpx.MockTransport(lambda request: sent.append(request) or httpx.Response(200))
        async with httpx.AsyncClient(transport=PublicOnly(reached, look_up=look_up)) as client:
            await client.get("https://nat64.example/")

    with pytest.raises(NotPublic):
        asyncio.run(fetch())
    assert sent == []
