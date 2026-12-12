"""End-to-end checks for Okta, Gusto, DocuSign, X MCP, and LinkedIn Publish connectors."""

from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from atlas import apps
from atlas.api.app import create_app
from atlas.integrations import api_apps, api_tenants, mcp_apps, mcp_sign_in
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import providers_from_config
from atlas.tools.app_rules import how_it_runs
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


def test_okta_validates_tenant_origin_and_sends_ssws_auth() -> None:
    okta = apps.app_named("okta")
    assert okta is not None and isinstance(okta.route, apps.ApiRoute)

    assert api_tenants.origin(okta.route, {"domain": "https://acme.okta.com"}) == (
        "https://acme.okta.com"
    )
    assert api_tenants.origin(okta.route, {"domain": "https://acme-dev.oktapreview.com/"}) == (
        "https://acme-dev.oktapreview.com"
    )
    for bad in (
        "https://evil.example.com",
        "http://acme.okta.com",
        "https://acme.okta.com/api/v1",
        "https://a.b.okta.com",
        "https://acme.okta.com:8443",
    ):
        with pytest.raises(ProviderError) as exc:
            api_tenants.origin(okta.route, {"domain": bad})
        assert exc.value.kind == "not_allowed"

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/v1/users/me":
            return httpx.Response(200, json={"id": "00u123", "profile": {"email": "ops@acme.com"}})
        if request.url.path == "/api/v1/users":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "00u456",
                        "status": "ACTIVE",
                        "lastLogin": None,
                        "profile": {"email": "idle@acme.com"},
                    }
                ],
            )
        return httpx.Response(404)

    async def drive() -> tuple[Json, Json]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            me = await api_apps.run(
                okta,
                http,
                "okta-token-secret",
                "get_current_user",
                {},
                settings={"domain": "https://acme.okta.com"},
            )
            users = await api_apps.run(
                okta,
                http,
                "okta-token-secret",
                "list_users",
                {"limit": 10},
                settings={"domain": "https://acme.okta.com"},
            )
            return me, users

    import asyncio

    me, users = asyncio.run(drive())
    assert me["id"] == "00u123"
    assert users["items"][0]["lastLogin"] is None
    assert len(seen) == 2
    assert seen[0].url == httpx.URL("https://acme.okta.com/api/v1/users/me")
    assert seen[0].headers["authorization"] == "SSWS okta-token-secret"
    assert seen[1].url == httpx.URL("https://acme.okta.com/api/v1/users?limit=10")


@pytest.mark.anyio
async def test_x_mcp_public_pkce_client_offers_with_id_only_and_omits_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    x_app = apps.app_named("x")
    assert x_app is not None

    monkeypatch.delenv("ATLAS_X_CLIENT_ID", raising=False)
    providers = providers_from_config()
    assert not providers.signs_in("x")
    await providers.aclose()

    monkeypatch.setenv("ATLAS_X_CLIENT_ID", "x-public-client-123")
    providers = providers_from_config()
    assert providers.signs_in("x")
    oauth = providers.get("x")
    assert oauth is not None
    assert oauth.app.client_id == "x-public-client-123"
    assert oauth.app.client_secret == ""
    await providers.aclose()

    token_forms: list[dict[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/oauth-protected-resource":
            return httpx.Response(
                200,
                json={
                    "resource": "https://api.x.com/mcp",
                    "authorization_servers": ["https://api.x.com"],
                },
            )
        if request.url.path == "/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://api.x.com",
                    "authorization_endpoint": "https://x.com/i/oauth2/authorize",
                    "token_endpoint": "https://api.x.com/2/oauth2/token",
                },
            )
        if request.url.path == "/2/oauth2/token":
            token_forms.append(parse_qs(request.content.decode()))
            return httpx.Response(
                200,
                json={
                    "access_token": "x-access",
                    "refresh_token": "x-refresh",
                    "expires_in": 7200,
                    "scope": "tweet.read tweet.write users.read offline.access",
                },
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        app_cfg = mcp_apps.oauth_app(x_app, "x-public-client-123", "")
        url = await mcp_apps.consent_url(
            app_cfg,
            http,
            redirect_uri="http://127.0.0.1:8700/oauth/callback",
            state="state-1",
            challenge="challenge-1",
        )
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        assert parsed.netloc == "x.com"
        assert query["client_id"] == ["x-public-client-123"]
        assert "tweet.write" in query["scope"][0]

        tokens = await mcp_apps.exchange_code(
            app_cfg,
            http,
            code="code-1",
            verifier="verifier-1",
            redirect_uri="http://127.0.0.1:8700/oauth/callback",
            now=1000.0,
        )
        assert tokens.access_token == "x-access"
        assert len(token_forms) == 1
        assert token_forms[0]["client_id"] == ["x-public-client-123"]
        assert "client_secret" not in token_forms[0]
        mcp_sign_in.forget_registrations("x")


def test_gusto_docusign_and_linkedin_publish_offer_and_approval_gates(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_DOCUSIGN_CLIENT_ID", raising=False)
    monkeypatch.delenv("ATLAS_DOCUSIGN_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("ATLAS_LINKEDIN_CLIENT_ID", raising=False)
    monkeypatch.delenv("ATLAS_LINKEDIN_CLIENT_SECRET", raising=False)

    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        listed = {c["id"]: c for c in Rpc(socket).call("connector.list")["connectors"]}
        assert listed["okta"]["offered"] is True
        assert listed["gusto"]["offered"] is True
        assert listed["docusign"]["offered"] is False
        assert listed["linkedin_publish"]["offered"] is False

    linkedin = apps.app_named("linkedin_publish")
    assert linkedin is not None and isinstance(linkedin.route, apps.ApiRoute)
    assert how_it_runs(linkedin, "get_me") == "reads"
    assert how_it_runs(linkedin, "list_organizations") == "reads"
    assert how_it_runs(linkedin, "create_post") == "changes"
    assert "create_post" in linkedin.seen_by_others
    assert linkedin.route.headers["X-Restli-Protocol-Version"] == "2.0.0"
