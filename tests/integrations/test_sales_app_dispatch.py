"""Generic sales clients enforce access even without a tool caller, and sanitize directory reads."""

import httpx
import pytest

from atlas.apps import app_named
from atlas.integrations import api_apps, mcp_apps
from atlas.integrations.errors import ProviderError


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("provider", "action"),
    [
        ("copper", "deleteOpportunity"),
        ("copper", "createCustomFieldDefinition"),
        ("tomba", "getKeys"),
        ("nutshell", "createInvoiceFromQuote"),
    ],
)
async def test_rest_sales_client_refuses_excluded_operations(provider: str, action: str) -> None:
    app = app_named(provider)
    assert app
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: pytest.fail("nothing sent"))
    ) as http:
        with pytest.raises(ProviderError, match="sales access"):
            await api_apps.run(app, http, "key", action, {})


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("provider", "action", "arguments"),
    [
        ("close", "create_workflow", {}),
        ("attio", "update-list", {"list_id": "l", "visibility": "public"}),
        ("folk", "folk_update_group", {"id": "g", "members": ["u"]}),
        ("hunter", "Create-API-Key", {}),
    ],
)
async def test_mcp_sales_client_refuses_admin_and_bundled_permissions(
    provider: str, action: str, arguments: dict[str, object]
) -> None:
    app = app_named(provider)
    assert app
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: pytest.fail("nothing sent"))
    ) as http:
        with pytest.raises(ProviderError, match="sales access"):
            await mcp_apps.run(app, http, "key", action, arguments)


@pytest.mark.anyio
async def test_owner_directory_is_callable_without_exposing_credentials() -> None:
    app = app_named("copper")
    assert app
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: (
                sent.append(request)
                or httpx.Response(
                    200,
                    json=[{"id": 1, "name": "Rep", "apiKey": "private", "nextPageToken": "next"}],
                )
            )
        )
    ) as http:
        answer = await api_apps.run(app, http, "key", "listUsers", {})
    assert answer == {"items": [{"id": 1, "name": "Rep", "nextPageToken": "next"}]}
    assert sent[0].method == "POST"
    assert sent[0].url.path.endswith("/users/search")


@pytest.mark.anyio
async def test_relationship_removal_keeps_the_underlying_record() -> None:
    app = app_named("copper")
    assert app
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(200, json={})
        )
    ) as http:
        await api_apps.run(
            app,
            http,
            "key",
            "unrelateRecord",
            {"entity": "people", "entity_id": "1", "resource": {"type": "company", "id": 2}},
        )
    assert len(sent) == 1
    assert sent[0].method == "DELETE"
    assert sent[0].url.path.endswith("/people/1/related")
