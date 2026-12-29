"""The engine's guard judges addresses as the browser service and the desktop's Mac route do:
exactly the shared examples in `cloud_computer/tests/public_addresses.json`."""

import asyncio
import json
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from atlas.api.routine_watches import WATCH_KINDS
from atlas.integrations.feed_types import public_url as feed_public_url
from atlas.integrations.public_address import (
    NotPublic,
    PublicOnly,
    host_refusal,
    is_local_or_public,
    is_public,
)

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


@pytest.mark.parametrize("address", ["64:ff9b::a00:5", "64:ff9b::7f00:1", "64:ff9b:1::5db8:d822"])
def test_nat64_of_a_private_address_or_a_local_use_prefix_is_refused(address: str) -> None:
    assert not is_public(address)
    assert host_refusal(f"[{address}]") is not None


@pytest.mark.parametrize("answer", ["64:ff9b::a00:5", "64:ff9b:1::7f00:1"])
def test_a_name_answering_nat64_of_a_private_address_is_refused_before_anything_is_sent(
    answer: str,
) -> None:
    sent: list[str] = []

    with pytest.raises(NotPublic):
        asyncio.run(_fetch(answer, sent))
    assert sent == []


def test_a_site_an_ipv6_only_networks_dns64_answers_for_is_reached() -> None:
    sent: list[str] = []

    asyncio.run(_fetch("64:ff9b::5db8:d822", sent))

    assert sent == ["https://ipv4-only.example/"]


async def _fetch(answer: str, sent: list[str]) -> None:
    async def look_up(host: str, port: int) -> list[str]:
        return [answer]

    def reached(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        return httpx.Response(200)

    transport = PublicOnly(httpx.MockTransport(reached), look_up=look_up)
    async with httpx.AsyncClient(transport=transport) as client:
        await client.get("https://ipv4-only.example/")


@pytest.mark.parametrize(
    "address",
    [
        "64:ff9b::169.254.169.254",
        "64:ff9b:1::169.254.169.254",
        "::169.254.169.254",
        "::127.0.0.1",
        "240.0.0.1",
        "::ffff:169.254.169.254",
        "2002:a9fe:a9fe::1",
    ],
)
def test_is_local_or_public_refuses_nat64_metadata_and_reserved_addresses(address: str) -> None:
    assert not is_local_or_public(address)


@pytest.mark.parametrize(
    "address",
    [
        "::1",
        "::ffff:127.0.0.1",
        "::ffff:192.168.1.1",
        "100.64.0.2",
        "fd7a:115c:a1e0::1",
        "64:ff9b::8.8.8.8",
    ],
)
def test_is_local_or_public_preserves_loopback_lan_tailscale_and_public_nat64(
    address: str,
) -> None:
    assert is_local_or_public(address)


@pytest.mark.parametrize(
    "url",
    [
        "https://[64:ff9b::169.254.169.254]/feed.xml",
        "https://[64:ff9b:1::169.254.169.254]/feed.xml",
        "https://[::169.254.169.254]/feed.xml",
        "https://192.88.99.1/feed.xml",
        "https://[3fff::1]/feed.xml",
        "https://[2002:a9fe:a9fe::1]/feed.xml",
    ],
)
def test_feed_public_url_rejects_nat64_and_non_public_ip_literals(url: str) -> None:
    with pytest.raises(ValueError):
        feed_public_url(url)


def test_feed_public_url_accepts_public_nat64_and_public_host() -> None:
    assert feed_public_url("https://[64:ff9b::8.8.8.8]/feed.xml") == (
        "https://[64:ff9b::8.8.8.8]/feed.xml"
    )
    assert feed_public_url("https://example.com/feed.xml") == "https://example.com/feed.xml"


@pytest.mark.parametrize(
    "url",
    [
        "https://[64:ff9b::169.254.169.254]/latest/meta-data",
        "https://[64:ff9b:1::169.254.169.254]/",
        "https://[::169.254.169.254]/",
        "https://[::127.0.0.1]/",
        "https://192.88.99.1/",
        "https://[2002:a9fe:a9fe::1]/",
    ],
)
def test_page_watch_rejects_nat64_and_non_public_ip_literals(url: str) -> None:
    with pytest.raises(ValueError, match="public HTTPS page"):
        WATCH_KINDS["page"].ready(cast(Any, None), {"kind": "page", "url": url})
