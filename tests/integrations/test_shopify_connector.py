"""Tests for the Shopify Admin API connector, catalogue, SSRF validation, and approval gates."""

from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.apps_growth_connectors import GROWTH_CONNECTOR_APPS, SHOPIFY_APP
from atlas.integrations import api_apps, shopify_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools import connector_actions
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

TOKEN = "shpat_test_secret_token_1234567890"
SHOP = "acme-store.myshopify.com"
SETTINGS = {"shop_domain": SHOP}

EXPECTED_READS = (
    "get_shop",
    "list_orders",
    "get_order",
    "list_products",
    "get_product",
    "list_customers",
    "get_customer",
    "list_inventory_levels",
    "list_locations",
    "list_collections",
)
EXPECTED_WRITES = (
    "create_draft_order",
    "update_product",
    "cancel_order",
)


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_shopify_app_metadata_catalogue_and_approval_gates() -> None:
    assert SHOPIFY_APP in GROWTH_CONNECTOR_APPS
    assert SHOPIFY_APP.id == "shopify"
    assert SHOPIFY_APP.name == "Shopify"
    assert SHOPIFY_APP.shelf == "outreach"
    assert SHOPIFY_APP.connects_by == "key"
    assert SHOPIFY_APP.only_listed is True
    assert SHOPIFY_APP.key_help is not None
    assert SHOPIFY_APP.key_check == KeyCheck("get_shop", account=("shop.id",))

    assert isinstance(SHOPIFY_APP.route, ApiRoute)
    assert SHOPIFY_APP.route.response_bytes == 2 * 1024 * 1024
    assert "access_token" in SHOPIFY_APP.route.withheld

    settings_by_id = {s.id: s for s in SHOPIFY_APP.settings}
    assert set(settings_by_id) == {"shop_domain"}
    assert settings_by_id["shop_domain"].identity is True
    assert settings_by_id["shop_domain"].secret is False
    assert settings_by_id["shop_domain"].asked == "with_key"

    actions = api_apps.actions(SHOPIFY_APP)
    methods = api_apps.methods(SHOPIFY_APP)
    assert set(methods) == set(EXPECTED_READS) | set(EXPECTED_WRITES)
    assert {action.id for action in actions} == set(EXPECTED_READS) | set(EXPECTED_WRITES)
    assert set(SHOPIFY_APP.free) == set(EXPECTED_READS)
    assert set(SHOPIFY_APP.changes) == set(EXPECTED_WRITES)
    assert set(SHOPIFY_APP.seen_by_others) == set(EXPECTED_WRITES)

    for action_id in EXPECTED_READS:
        method = methods[action_id]
        assert method.reads is True, action_id
        assert method.http_method != "DELETE", action_id
        assert how_it_runs(SHOPIFY_APP, action_id) == "reads", action_id
        assert api_apps.has_input_schema(SHOPIFY_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    for action_id in EXPECTED_WRITES:
        method = methods[action_id]
        assert method.reads is False, action_id
        assert method.http_method != "DELETE", action_id
        assert how_it_runs(SHOPIFY_APP, action_id) == "changes", action_id
        row = connector_actions.app_action(SHOPIFY_APP, action_id, method.about)
        assert row is not None and row.effect == "sends", action_id
        assert api_apps.has_input_schema(SHOPIFY_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    assert how_it_runs(SHOPIFY_APP, "delete_product") == "never"

    order_props = methods["list_orders"].input_schema
    assert order_props is not None
    assert capped(SHOPIFY_APP, "list_orders", {"limit": 500}, order_props["properties"]) == {
        "limit": 250
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("acme-store.myshopify.com", "acme-store.myshopify.com"),
        ("  ACME-Store-2.MYSHOPIFY.COM  ", "acme-store-2.myshopify.com"),
        ("a.myshopify.com", "a.myshopify.com"),
        ("a1.myshopify.com", "a1.myshopify.com"),
    ],
)
def test_validate_shop_domain_accepts_valid_domains(raw: str, expected: str) -> None:
    assert shopify_api.validate_shop_domain(raw) == expected


@pytest.mark.parametrize(
    "bad_domain",
    [
        "",
        "   ",
        "https://acme-store.myshopify.com",
        "http://acme-store.myshopify.com",
        "acme-store.myshopify.com/admin",
        "acme-store.myshopify.com:443",
        "acme-store.myshopify.com?foo=1",
        "acme-store.myshopify.com#frag",
        "sub.acme-store.myshopify.com",
        "evil.com",
        "myshopify.com",
        ".myshopify.com",
        "-acme.myshopify.com",
        "acme-.myshopify.com",
        "acme@evil.com.myshopify.com",
        "169.254.169.254",
        "acme_store.myshopify.com",
        "a" * 64 + ".myshopify.com",
        "acme.myshopify.com\r\nX-Inject: 1",
    ],
)
async def test_ssrf_invalid_shop_domain_rejected_before_network(bad_domain: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"shop": {"id": 1}})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await shopify_api.send(http, TOKEN, "get_shop", {}, {"shop_domain": bad_domain})
        assert exc.value.kind == "needs_reconnect"

        with pytest.raises(KeyRefused):
            await shopify_api.check_key(SHOPIFY_APP, http, TOKEN, {"shop_domain": bad_domain})

    assert called is False


async def test_shopify_read_operations_route_with_access_token_header() -> None:
    seen: list[httpx.Request] = []
    routes: dict[str, dict[str, Any]] = {
        "/admin/api/2025-01/shop.json": {
            "shop": {"id": 42, "name": "Acme Shop", "email": "ops@acme.com"}
        },
        "/admin/api/2025-01/orders.json": {"orders": [{"id": 1001, "total_price": "99.00"}]},
        "/admin/api/2025-01/orders/1001.json": {"order": {"id": 1001}},
        "/admin/api/2025-01/products.json": {"products": [{"id": 2001, "title": "Widget"}]},
        "/admin/api/2025-01/products/2001.json": {"product": {"id": 2001, "title": "Widget"}},
        "/admin/api/2025-01/customers.json": {"customers": [{"id": 3001}]},
        "/admin/api/2025-01/customers/3001.json": {"customer": {"id": 3001}},
        "/admin/api/2025-01/inventory_levels.json": {"inventory_levels": [{"available": 12}]},
        "/admin/api/2025-01/locations.json": {"locations": [{"id": 5001, "name": "Warehouse"}]},
        "/admin/api/2025-01/custom_collections.json": {"custom_collections": [{"id": 6001}]},
        "/admin/api/2025-01/smart_collections.json": {"smart_collections": [{"id": 6002}]},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = routes.get(request.url.path)
        if payload is None:
            raise AssertionError(f"Unexpected path {request.url}")
        return httpx.Response(200, json=payload)

    async with _mock_client(handler) as http:
        assert (await shopify_api.send(http, TOKEN, "get_shop", {}, SETTINGS)).json()["shop"][
            "id"
        ] == 42
        assert (
            await shopify_api.send(
                http, TOKEN, "list_orders", {"status": "any", "limit": 25}, SETTINGS
            )
        ).json()["orders"][0]["id"] == 1001
        assert (
            await shopify_api.send(http, TOKEN, "get_order", {"order_id": 1001}, SETTINGS)
        ).json()["order"]["id"] == 1001
        assert (
            await shopify_api.send(http, TOKEN, "list_products", {"status": "active"}, SETTINGS)
        ).json()["products"][0]["id"] == 2001
        assert (
            await shopify_api.send(http, TOKEN, "get_product", {"product_id": "2001"}, SETTINGS)
        ).json()["product"]["id"] == 2001
        assert (
            await shopify_api.send(http, TOKEN, "list_customers", {"limit": 10}, SETTINGS)
        ).json()["customers"][0]["id"] == 3001
        assert (
            await shopify_api.send(http, TOKEN, "get_customer", {"customer_id": 3001}, SETTINGS)
        ).json()["customer"]["id"] == 3001
        assert (
            await shopify_api.send(
                http,
                TOKEN,
                "list_inventory_levels",
                {"location_ids": "5001"},
                SETTINGS,
            )
        ).json()["inventory_levels"][0]["available"] == 12
        assert (await shopify_api.send(http, TOKEN, "list_locations", {}, SETTINGS)).json()[
            "locations"
        ][0]["id"] == 5001
        assert (await shopify_api.send(http, TOKEN, "list_collections", {}, SETTINGS)).json()[
            "custom_collections"
        ][0]["id"] == 6001
        assert (
            await shopify_api.send(
                http, TOKEN, "list_collections", {"collection_type": "smart"}, SETTINGS
            )
        ).json()["smart_collections"][0]["id"] == 6002

    assert len(seen) == 11
    for req in seen:
        assert req.url.scheme == "https"
        assert req.url.host == SHOP
        assert req.headers["x-shopify-access-token"] == TOKEN


async def test_shopify_write_operations_send_expected_methods_and_payloads() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST" and request.url.path.endswith("/draft_orders.json"):
            return httpx.Response(201, json={"draft_order": {"id": 9001, "status": "open"}})
        if request.method == "PUT" and request.url.path.endswith("/products/2001.json"):
            return httpx.Response(200, json={"product": {"id": 2001, "title": "Updated Widget"}})
        if request.method == "POST" and request.url.path.endswith("/orders/1001/cancel.json"):
            return httpx.Response(200, json={"order": {"id": 1001, "cancelled_at": "2026-04-01"}})
        raise AssertionError(f"Unexpected {request.method} {request.url}")

    async with _mock_client(handler) as http:
        draft_resp = await shopify_api.send(
            http,
            TOKEN,
            "create_draft_order",
            {"draft_order": {"line_items": [{"title": "Widget", "price": "20.00", "quantity": 1}]}},
            SETTINGS,
        )
        assert draft_resp.json()["draft_order"]["id"] == 9001

        upd_resp = await shopify_api.send(
            http,
            TOKEN,
            "update_product",
            {"product_id": 2001, "product": {"title": "Updated Widget"}},
            SETTINGS,
        )
        assert upd_resp.json()["product"]["title"] == "Updated Widget"

        cancel_resp = await shopify_api.send(
            http,
            TOKEN,
            "cancel_order",
            {"order_id": 1001, "reason": "customer", "email": True},
            SETTINGS,
        )
        assert cancel_resp.json()["order"]["id"] == 1001

    assert [req.method for req in seen] == ["POST", "PUT", "POST"]


async def test_shopify_rejects_bad_ids_and_unknown_actions() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as bad_id:
            await shopify_api.send(http, TOKEN, "get_order", {"order_id": "../shop"}, SETTINGS)
        assert bad_id.value.kind == "failed"

        with pytest.raises(ProviderError) as unknown:
            await shopify_api.send(http, TOKEN, "delete_order", {"order_id": 1001}, SETTINGS)
        assert unknown.value.kind == "not_allowed"

    assert called is False


async def test_shopify_check_key_succeeds_and_refuses_bad_token() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL(f"https://{SHOP}/admin/api/2025-01/shop.json")
        return httpx.Response(
            200,
            json={
                "shop": {
                    "id": 998877,
                    "name": "Acme Commerce",
                    "myshopify_domain": SHOP,
                    "email": "founder@acme.com",
                }
            },
        )

    async with _mock_client(ok_handler) as http:
        account = await shopify_api.check_key(
            SHOPIFY_APP, http, TOKEN, {"shop_domain": "ACME-STORE.myshopify.com"}
        )

    assert account == KeyAccount(
        key=f"{SHOP}:998877",
        name="Acme Commerce",
        address="founder@acme.com",
    )

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"errors": f"Invalid API key {TOKEN}"})

    async with _mock_client(bad_handler) as http:
        with pytest.raises(KeyRefused) as refused:
            await shopify_api.check_key(SHOPIFY_APP, http, TOKEN, SETTINGS)
    assert TOKEN not in str(refused.value)


@pytest.mark.parametrize(
    ("status", "expected_kind"),
    [
        (401, "token_refused"),
        (403, "not_allowed"),
        (404, "not_found"),
        (429, "rate_limited"),
    ],
)
async def test_shopify_error_mapping_and_token_redaction(status: int, expected_kind: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        headers = {"Retry-After": "12"} if status == 429 else {}
        return httpx.Response(
            status,
            headers=headers,
            json={"errors": f"Shopify refused token {TOKEN}"},
        )

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await shopify_api.send(http, TOKEN, "get_shop", {}, SETTINGS)

    assert exc.value.kind == expected_kind
    assert exc.value.status == status
    assert TOKEN not in str(exc.value)
    assert TOKEN not in exc.value.said
    if status == 429:
        assert exc.value.retry_after == 12.0


async def test_shopify_response_exceeding_2mb_is_rejected() -> None:
    oversized = b'{"orders":"' + (b"x" * (2 * 1024 * 1024 + 64)) + b'"}'

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized, headers={"content-type": "application/json"})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError, match="byte limit"):
            await shopify_api.send(http, TOKEN, "list_orders", {}, SETTINGS)
