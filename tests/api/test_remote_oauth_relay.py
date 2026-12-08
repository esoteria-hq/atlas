"""Remote OAuth relay for user own-app connectors and Custom MCP OAuth over LAN/Tailscale HTTP."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from atlas.api.contracts.custom_mcp import McpStartParams
from atlas.api.custom_mcp import HostedMcp
from atlas.api.sign_ins import return_address
from atlas.integrations import own_apps
from atlas.integrations.own_apps import OwnApp
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from tests.fakes.clock import MovableClock


def test_own_app_return_address_uses_relay_on_plain_http_only() -> None:
    own_apps.save(OwnApp(provider="notion", client_id="cid-1", client_secret="sec-1"))
    providers = Providers()

    relayed = return_address(providers, "notion", "http://100.64.0.9:8700", relay_port=8701)
    assert relayed.address == "http://localhost:8701/oauth/callback"

    https = return_address(providers, "notion", "https://atlas.example.com", relay_port=8701)
    assert https.address == "https://atlas.example.com/oauth/callback"

    direct = return_address(providers, "notion", "http://127.0.0.1:8700", relay_port=None)
    assert direct.address == "http://localhost:8700/oauth/callback"


@pytest.mark.anyio
async def test_custom_mcp_oauth_uses_relay_on_plain_http_and_keeps_https() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/mcp":
            return httpx.Response(401)
        if request.url.path == "/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(
                200,
                json={"authorization_servers": ["https://auth.example"]},
            )
        if request.url.path == "/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://auth.example",
                    "authorization_endpoint": "https://auth.example/authorize",
                    "token_endpoint": "https://auth.example/token",
                    "registration_endpoint": "https://auth.example/register",
                    "code_challenge_methods_supported": ["S256"],
                },
            )
        if request.url.path == "/register":
            return httpx.Response(201, json={"client_id": "mcp-client-1"})
        return httpx.Response(404)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    db = connect()
    clock = MovableClock(datetime(2026, 12, 8, tzinfo=UTC))
    try:
        mcp = HostedMcp(db, Providers(custom_http=http), clock, "test")
        relayed = await mcp.start(
            McpStartParams(
                name="Remote MCP",
                url="https://tools.example/mcp",
                auth="oauth",
                relay_port=8701,
            ),
            now=clock().timestamp(),
            public_url="http://100.64.0.9:8700",
        )
        assert relayed.authorization_url is not None
        redirect = parse_qs(urlsplit(relayed.authorization_url).query)["redirect_uri"][0]
        assert redirect == "http://localhost:8701/oauth/callback"

        https = await mcp.start(
            McpStartParams(
                name="Remote HTTPS MCP",
                url="https://tools.example/mcp",
                auth="oauth",
                relay_port=8701,
            ),
            now=clock().timestamp() + 1.0,
            public_url="https://atlas.example.com",
        )
        assert https.authorization_url is not None
        https_redirect = parse_qs(urlsplit(https.authorization_url).query)["redirect_uri"][0]
        assert https_redirect == "https://atlas.example.com/oauth/callback"
    finally:
        await http.aclose()
        db.close()
