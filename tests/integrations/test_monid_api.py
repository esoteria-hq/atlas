"""Boundary policy, workspace resolution and error handling for Monid's REST API."""

import httpx
import pytest

from atlas.integrations import monid_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.oauth import OAuthError
from atlas.integrations.tokens import Tokens


def test_run_free_allows_known_free_readonly_endpoints_and_normalizes_paths() -> None:
    for provider, endpoint, expected in [
        ("sft", "free/reddit/search", "/free/reddit/search"),
        ("sft", "/free/youtube/transcript", "/free/youtube/transcript"),
        ("sft", "/free/linkedin/search", "/free/linkedin/search"),
        ("tinyfish", "/free/search", "/free/search"),
        ("tinyfish", "/free/fetch", "/free/fetch"),
        ("defillama", "/free/v2/chains", "/free/v2/chains"),
        ("apollo", "/mixed_people/api_search", "/mixed_people/api_search"),
        ("keenable", "/promo/v1/search", "/promo/v1/search"),
    ]:
        prepared = monid_api.prepare_arguments(
            "run_free",
            {"provider": provider, "endpoint": endpoint, "input": {"queryParams": {"q": "atlas"}}},
        )
        assert prepared["provider"] == provider
        assert prepared["endpoint"] == expected


@pytest.mark.parametrize(
    ("provider", "endpoint"),
    [
        ("tinyfish", "/browser-sessions/provision"),
        ("tinyfish", "/browser-profiles/provision"),
        ("tinyfish", "/search"),
        ("apollo", "/people/match"),
        ("serpapi", "/google/search"),
        ("lob", "/postcards"),
        ("sft", "/free/../paid/search"),
        ("sft", "/free/reddit/search?paid=1"),
        ("", "/free/reddit/search"),
    ],
)
def test_run_free_refuses_paid_provisioning_and_malformed_endpoints(
    provider: str, endpoint: str
) -> None:
    with pytest.raises(ProviderError) as refused:
        monid_api.prepare_arguments("run_free", {"provider": provider, "endpoint": endpoint})

    assert refused.value.kind == "not_allowed"


def test_run_paid_requires_bounded_max_cost_and_allows_readonly_providers() -> None:
    prepared = monid_api.prepare_arguments(
        "run_paid",
        {
            "provider": "scrapecreators",
            "endpoint": "reddit/post",
            "maxCost": 0.05,
            "input": {"queryParams": {"url": "https://reddit.com/r/python/comments/abc"}},
        },
    )

    assert prepared["provider"] == "scrapecreators"
    assert prepared["endpoint"] == "/reddit/post"
    assert prepared["maxCost"] == 0.05


@pytest.mark.parametrize(
    ("provider", "endpoint", "max_cost"),
    [
        ("scrapecreators", "/reddit/post", 0),
        ("scrapecreators", "/reddit/post", -0.01),
        ("scrapecreators", "/reddit/post", 50.0),
        ("lob", "/postcards", 1.5),
        ("tinyfish", "/browser-sessions/provision", 0.5),
        ("tinyfish", "/browser-profiles/setup-session", 0.5),
        ("vapi", "/calls/create", 1.0),
        ("twilio", "/messages/send", 0.1),
        ("someprovider", "/resources/delete", 0.1),
        ("someprovider", "/resources/delete_user", 0.1),
        ("someprovider", "/v1/send_message", 0.1),
        ("someprovider", "/v1/send-email", 0.1),
        ("someprovider", "/v1/api_keys", 0.1),
        ("someprovider", "/v1/browser_sessions/list", 0.1),
        ("monid", "/wallet/topup/sessions", 5.0),
    ],
)
def test_run_paid_refuses_unbounded_cost_and_side_effect_endpoints(
    provider: str, endpoint: str, max_cost: float
) -> None:
    with pytest.raises(ProviderError) as refused:
        monid_api.prepare_arguments(
            "run_paid",
            {"provider": provider, "endpoint": endpoint, "maxCost": max_cost},
        )

    assert refused.value.kind == "not_allowed"


def test_validate_answer_raises_on_blocked_run() -> None:
    with pytest.raises(ProviderError) as refused:
        monid_api.validate_answer(
            "run_paid",
            {"runId": "run_1", "status": "BLOCKED", "message": "Workspace budget reached."},
        )

    assert refused.value.kind == "not_allowed"
    assert "budget" in str(refused.value).lower()


def test_refusal_formats_wallet_and_max_cost_errors_clearly() -> None:
    empty = httpx.Response(
        402,
        json={"code": 402, "errorCode": "WALLET_INSUFFICIENT_FUNDS", "message": "Balance too low"},
    )
    over = httpx.Response(
        400,
        json={"code": 400, "errorCode": "MAX_COST_EXCEEDED", "message": "Estimated $0.05 > $0"},
    )

    err_empty = monid_api.refusal(empty)
    err_over = monid_api.refusal(over)

    assert err_empty is not None and err_empty.kind == "not_allowed"
    assert "app.monid.ai" in str(err_empty)
    assert err_over is not None and err_over.kind == "not_allowed"
    assert "maxCost" in str(err_over) or "Estimated" in str(err_over)


@pytest.mark.anyio
async def test_resolve_account_selects_workspace_when_token_has_no_org_context() -> None:
    calls: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        ws = request.headers.get("x-workspace-id")
        calls.append((request.method, request.url.path, ws))
        if request.url.path == "/v1/auth/whoami" and ws is None:
            return httpx.Response(403, json={"code": 403, "message": "No workspace selected"})
        if request.url.path == "/v1/auth/workspaces":
            return httpx.Response(
                200, json={"workspaces": [{"workspaceId": "org_123", "slug": "acme"}]}
            )
        if request.url.path == "/v1/auth/whoami" and ws == "org_123":
            return httpx.Response(
                200,
                json={
                    "user": {"userId": "user_42", "username": "priya", "email": "priya@acme.com"},
                    "workspace": {"workspaceId": "org_123", "name": "Acme", "slug": "acme"},
                    "credential": {"scopes": ["*"]},
                    "identities": [],
                    "identityProviders": [],
                },
            )
        raise AssertionError(f"Unexpected {request.method} {request.url}")

    tokens = Tokens(
        access_token="tok_1", refresh_token="ref_1", expires_at=9999999999.0, scopes=("openid",)
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        signed_in = await monid_api.resolve_account(http, tokens)

    assert signed_in.address == "priya@acme.com"
    assert signed_in.name == "priya"
    assert signed_in.workspace is not None
    assert signed_in.workspace.id == "org_123"
    assert signed_in.member == "user_42"
    assert signed_in.key == "org_123:user_42"
    assert calls == [
        ("GET", "/v1/auth/whoami", None),
        ("GET", "/v1/auth/workspaces", None),
        ("GET", "/v1/auth/whoami", "org_123"),
    ]


@pytest.mark.anyio
async def test_resolve_account_fails_when_user_has_no_workspace() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/auth/whoami":
            return httpx.Response(403, json={"code": 403, "message": "No workspace"})
        if request.url.path == "/v1/auth/workspaces":
            return httpx.Response(200, json={"workspaces": []})
        raise AssertionError(f"Unexpected {request.method} {request.url}")

    tokens = Tokens(
        access_token="tok_1", refresh_token="ref_1", expires_at=9999999999.0, scopes=("openid",)
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(OAuthError):
            await monid_api.resolve_account(http, tokens)
