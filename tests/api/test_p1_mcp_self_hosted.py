"""Self-hosted Atlas unlocks localhost/LAN custom MCP servers and the hosted MCP catalog."""

import asyncio

import httpx
import pytest

from atlas import paths
from atlas.integrations.custom_mcp import endpoint
from atlas.integrations.public_address import LocalOrPublic, NotPublic
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_custom_mcp import Server
from tests.api.test_ws_custom_mcp import custom_rpc as custom_rpc
from tests.api.test_ws_custom_mcp import server as server


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080/mcp",
        "http://localhost:3000/mcp",
        "http://192.168.1.20:8080/mcp",
        "https://10.0.0.5/mcp",
        "http://100.64.0.2:9000/mcp",
    ],
)
def test_self_hosted_allows_localhost_lan_and_tailscale_endpoints(url: str) -> None:
    assert endpoint(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data",
        "https://169.254.169.254/mcp",
        "http://[fe80::1]/mcp",
        "http://[64:ff9b::169.254.169.254]/mcp",
        "http://[64:ff9b:1::169.254.169.254]/mcp",
        "http://[::169.254.169.254]/mcp",
        "http://240.0.0.1/mcp",
        "http://0.0.0.0:8080/mcp",
        "http://user:pass@127.0.0.1:8080/mcp",
        "http://127.0.0.1:8080/mcp?api_key=secret",
    ],
)
def test_self_hosted_still_refuses_metadata_and_credential_urls(
    custom_rpc: Rpc, server: Server, url: str
) -> None:
    with pytest.raises(RpcError):
        custom_rpc.call("mcp.start", {"name": "Blocked", "url": url, "auth": "anonymous"})
    assert server.requests == []


def test_self_hosted_connects_localhost_http_mcp_end_to_end(
    custom_rpc: Rpc, server: Server
) -> None:
    started = custom_rpc.call(
        "mcp.start",
        {"name": "Local MCP", "url": "http://127.0.0.1:8080/mcp", "auth": "anonymous"},
    )
    assert started["ready"] is True
    saved = custom_rpc.call(
        "mcp.connect",
        {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]},
    )["connection"]
    assert saved["url"] == "http://127.0.0.1:8080/mcp"
    assert saved["state"] == "connected"
    assert len(server.requests) >= 1


def test_self_hosted_offers_all_catalog_presets_by_default_and_honors_disabled(
    custom_rpc: Rpc,
) -> None:
    catalog = custom_rpc.call("mcp.catalog")["presets"]
    assert len(catalog) == 218
    assert all(p["offered"] is True and p["problem"] is None for p in catalog)

    paths.config_file().write_text("hosted_mcp:\n  disabled: [sentry]\n")
    after = {p["id"]: p for p in custom_rpc.call("mcp.catalog")["presets"]}
    assert after["sentry"]["offered"] is False
    assert after["gong"]["offered"] is True


def test_local_or_public_transport_blocks_metadata_dns_and_allows_localhost() -> None:
    reached: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        reached.append(str(request.url))
        return httpx.Response(200, text="ok")

    async def fake_lookup(host: str, _port: int) -> list[str]:
        if host == "evil.local":
            return ["169.254.169.254"]
        if host == "nat64-meta.local":
            return ["64:ff9b::169.254.169.254"]
        if host == "home.local":
            return ["192.168.1.50"]
        return ["127.0.0.1"]

    async def exercise() -> None:
        transport = LocalOrPublic(httpx.MockTransport(handler), look_up=fake_lookup)
        async with httpx.AsyncClient(transport=transport) as client:
            ok = await client.get("http://127.0.0.1:8080/mcp")
            assert ok.status_code == 200
            lan = await client.get("http://home.local:8080/mcp")
            assert lan.status_code == 200
            with pytest.raises(NotPublic):
                await client.get("http://169.254.169.254/mcp")
            with pytest.raises(NotPublic):
                await client.get("http://[64:ff9b::169.254.169.254]/mcp")
            with pytest.raises(NotPublic):
                await client.get("http://evil.local/mcp")
            with pytest.raises(NotPublic):
                await client.get("http://nat64-meta.local/mcp")

    asyncio.run(exercise())
    assert reached == ["http://127.0.0.1:8080/mcp", "http://home.local:8080/mcp"]
