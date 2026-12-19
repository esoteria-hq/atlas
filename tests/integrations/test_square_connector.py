"""Tests for the Square Connect v2 connector, catalogue, validation, approval gates, and skill."""

import json
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_commerce_social_connectors import COMMERCE_SOCIAL_CONNECTOR_APPS, SQUARE_APP
from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.integrations import api_apps, square_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.skills import catalog
from atlas.tools import connector_actions
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

TOKEN = "EAAA_test_square_secret_token_987654321"
PROD_SETTINGS = {"environment": "production"}
SANDBOX_SETTINGS = {"environment": "sandbox"}

EXPECTED_READS = (
    "list_locations",
    "get_location",
    "list_payments",
    "search_orders",
    "list_catalog_items",
    "list_customers",
    "list_invoices",
)
EXPECTED_WRITES = (
    "create_invoice",
    "create_payment_link",
    "update_catalog_item",
)


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_square_app_metadata_catalogue_and_approval_gates() -> None:
    assert SQUARE_APP in COMMERCE_SOCIAL_CONNECTOR_APPS
    assert SQUARE_APP.id == "square"
    assert SQUARE_APP.name == "Square"
    assert SQUARE_APP.shelf == "automation"
    assert SQUARE_APP.connects_by == "key"
    assert SQUARE_APP.only_listed is True
    assert SQUARE_APP.key_help is not None
    assert SQUARE_APP.key_check == KeyCheck("list_locations", account=("locations.0.id",))

    assert isinstance(SQUARE_APP.route, ApiRoute)
    assert SQUARE_APP.route.base == "https://connect.squareup.com/v2"
    assert SQUARE_APP.route.hosts == ("connect.squareup.com", "connect.squareupsandbox.com")
    assert SQUARE_APP.route.auth == "bearer"
    assert SQUARE_APP.route.response_bytes == 2 * 1024 * 1024
    assert set(SQUARE_APP.route.withheld) >= {"access_token", "token", "authorization"}

    settings_by_id = {s.id: s for s in SQUARE_APP.settings}
    assert set(settings_by_id) == {"environment"}
    env_setting = settings_by_id["environment"]
    assert env_setting.kind == "choice"
    assert env_setting.default == "production"
    assert env_setting.asked == "with_key"
    assert env_setting.identity is True
    assert env_setting.choices == (
        ("production", "Production (connect.squareup.com)"),
        ("sandbox", "Sandbox (connect.squareupsandbox.com)"),
    )

    actions = api_apps.actions(SQUARE_APP)
    methods = api_apps.methods(SQUARE_APP)
    assert set(methods) == set(EXPECTED_READS) | set(EXPECTED_WRITES)
    assert {action.id for action in actions} == set(EXPECTED_READS) | set(EXPECTED_WRITES)
    assert set(SQUARE_APP.free) == set(EXPECTED_READS)
    assert set(SQUARE_APP.changes) == set(EXPECTED_WRITES)
    assert set(SQUARE_APP.seen_by_others) == set(EXPECTED_WRITES)

    for action_id in EXPECTED_READS:
        method = methods[action_id]
        assert method.reads is True, action_id
        assert method.http_method != "DELETE", action_id
        assert how_it_runs(SQUARE_APP, action_id) == "reads", action_id
        assert api_apps.has_input_schema(SQUARE_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    for action_id in EXPECTED_WRITES:
        method = methods[action_id]
        assert method.reads is False, action_id
        assert method.http_method != "DELETE", action_id
        assert how_it_runs(SQUARE_APP, action_id) == "changes", action_id
        row = connector_actions.app_action(SQUARE_APP, action_id, method.about)
        assert row is not None and row.effect == "sends", action_id
        assert api_apps.has_input_schema(SQUARE_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    assert how_it_runs(SQUARE_APP, "delete_catalog_object") == "never"

    for capped_action in ("list_payments", "search_orders", "list_customers", "list_invoices"):
        schema = methods[capped_action].input_schema
        assert schema is not None
        assert capped(SQUARE_APP, capped_action, {"limit": 500}, schema["properties"]) == {
            "limit": 100
        }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("production", ("production", "connect.squareup.com")),
        ("  SANDBOX  ", ("sandbox", "connect.squareupsandbox.com")),
    ],
)
def test_validate_environment_accepts_known_environments(
    raw: str, expected: tuple[str, str]
) -> None:
    assert square_api.validate_environment(raw) == expected


@pytest.mark.parametrize(
    "bad_env",
    [
        "",
        "   ",
        "staging",
        "https://connect.squareup.com",
        "connect.squareup.com",
        "production\r\nX-Inject: 1",
        "../sandbox",
        "169.254.169.254",
    ],
)
async def test_ssrf_invalid_environment_rejected_before_network(bad_env: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"locations": [{"id": "L1"}]})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await square_api.send(http, TOKEN, "list_locations", {}, {"environment": bad_env})
        assert exc.value.kind == "needs_reconnect"

        with pytest.raises(KeyRefused):
            await square_api.check_key(SQUARE_APP, http, TOKEN, {"environment": bad_env})

    assert called is False


async def test_square_read_operations_route_to_production_and_sandbox() -> None:
    seen: list[httpx.Request] = []
    routes: dict[tuple[str, str], dict[str, Any]] = {
        ("GET", "/v2/locations"): {"locations": [{"id": "LOC_MAIN", "name": "Main Store"}]},
        ("GET", "/v2/locations/LOC_MAIN"): {"location": {"id": "LOC_MAIN", "currency": "USD"}},
        ("GET", "/v2/payments"): {"payments": [{"id": "PAY_1", "status": "COMPLETED"}]},
        ("POST", "/v2/orders/search"): {"orders": [{"id": "ORD_1", "state": "OPEN"}]},
        ("GET", "/v2/catalog/list"): {"objects": [{"id": "ITEM_1", "type": "ITEM"}]},
        ("GET", "/v2/customers"): {"customers": [{"id": "CUST_1", "given_name": "Ada"}]},
        ("GET", "/v2/invoices"): {"invoices": [{"id": "INV_1", "status": "UNPAID"}]},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = routes.get((request.method, request.url.path))
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    async with _mock_client(handler) as http:
        assert (await square_api.send(http, TOKEN, "list_locations", {}, PROD_SETTINGS)).json()[
            "locations"
        ][0]["id"] == "LOC_MAIN"
        assert (
            await square_api.send(
                http, TOKEN, "get_location", {"location_id": "LOC_MAIN"}, SANDBOX_SETTINGS
            )
        ).json()["location"]["id"] == "LOC_MAIN"
        assert (
            await square_api.send(
                http,
                TOKEN,
                "list_payments",
                {"location_id": "LOC_MAIN", "last_4": "4242", "limit": 20},
                PROD_SETTINGS,
            )
        ).json()["payments"][0]["id"] == "PAY_1"
        assert (
            await square_api.send(
                http,
                TOKEN,
                "search_orders",
                {"location_ids": ["LOC_MAIN"], "limit": 10, "return_entries": True},
                PROD_SETTINGS,
            )
        ).json()["orders"][0]["id"] == "ORD_1"
        assert (
            await square_api.send(
                http, TOKEN, "list_catalog_items", {"types": "ITEM,CATEGORY"}, PROD_SETTINGS
            )
        ).json()["objects"][0]["id"] == "ITEM_1"
        assert (
            await square_api.send(
                http, TOKEN, "list_customers", {"limit": 15, "count": True}, PROD_SETTINGS
            )
        ).json()["customers"][0]["id"] == "CUST_1"
        assert (
            await square_api.send(
                http,
                TOKEN,
                "list_invoices",
                {"location_id": "LOC_MAIN", "limit": 10},
                PROD_SETTINGS,
            )
        ).json()["invoices"][0]["id"] == "INV_1"

    assert len(seen) == 7
    assert seen[0].url.host == "connect.squareup.com"
    assert seen[1].url.host == "connect.squareupsandbox.com"
    for req in seen:
        assert req.url.scheme == "https"
        assert req.headers["authorization"] == f"Bearer {TOKEN}"
        assert req.headers["square-version"] == "2025-01-23"


async def test_square_write_operations_send_expected_payloads() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST" and request.url.path == "/v2/invoices":
            return httpx.Response(200, json={"invoice": {"id": "INV_99", "status": "DRAFT"}})
        if request.method == "POST" and request.url.path == "/v2/online-checkout/payment-links":
            return httpx.Response(
                200, json={"payment_link": {"id": "PL_99", "url": "https://square.link/u/abc"}}
            )
        if request.method == "POST" and request.url.path == "/v2/catalog/object":
            return httpx.Response(200, json={"catalog_object": {"id": "ITEM_1", "version": 4}})
        raise AssertionError(f"Unexpected {request.method} {request.url}")

    async with _mock_client(handler) as http:
        inv_resp = await square_api.send(
            http,
            TOKEN,
            "create_invoice",
            {
                "idempotency_key": "idem-inv-1",
                "invoice": {
                    "location_id": "LOC_MAIN",
                    "order_id": "ORD_1",
                    "delivery_method": "EMAIL",
                },
            },
            PROD_SETTINGS,
        )
        assert inv_resp.json()["invoice"]["id"] == "INV_99"

        link_resp = await square_api.send(
            http,
            TOKEN,
            "create_payment_link",
            {
                "quick_pay": {
                    "name": "Consulting Deposit",
                    "location_id": "LOC_MAIN",
                    "price_money": {"amount": 25000, "currency": "USD"},
                },
                "description": "Deposit link",
            },
            SANDBOX_SETTINGS,
        )
        assert link_resp.json()["payment_link"]["id"] == "PL_99"

        cat_resp = await square_api.send(
            http,
            TOKEN,
            "update_catalog_item",
            {
                "object_id": "ITEM_1",
                "version": 3,
                "item_data": {"name": "Espresso Blend", "description": "Updated roast"},
                "present_at_all_locations": True,
            },
            PROD_SETTINGS,
        )
        assert cat_resp.json()["catalog_object"]["version"] == 4

    assert [req.method for req in seen] == ["POST", "POST", "POST"]
    assert seen[1].url.host == "connect.squareupsandbox.com"

    inv_body = json.loads(seen[0].content.decode())
    assert inv_body["idempotency_key"] == "idem-inv-1"
    assert inv_body["invoice"]["location_id"] == "LOC_MAIN"

    link_body = json.loads(seen[1].content.decode())
    assert link_body["idempotency_key"]
    assert link_body["quick_pay"]["price_money"] == {"amount": 25000, "currency": "USD"}

    cat_body = json.loads(seen[2].content.decode())
    assert cat_body["idempotency_key"]
    assert cat_body["object"] == {
        "type": "ITEM",
        "id": "ITEM_1",
        "version": 3,
        "item_data": {"name": "Espresso Blend", "description": "Updated roast"},
        "present_at_all_locations": True,
    }


@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        ("get_location", {"location_id": "../payments"}),
        ("get_location", {"location_id": "LOC_1?foo=bar"}),
        ("get_location", {"location_id": "LOC_1\nX-Bad: 1"}),
        ("search_orders", {"location_ids": ["../locations"]}),
        ("list_invoices", {"location_id": "LOC/../../etc"}),
        ("list_payments", {"last_4": "12ab"}),
        ("list_catalog_items", {"types": "item;DROP"}),
        ("create_invoice", {"invoice": {"location_id": "../evil"}}),
        ("create_payment_link", {}),
        ("update_catalog_item", {"object_id": "../bad", "version": 1, "item_data": {}}),
    ],
)
async def test_square_rejects_traversal_and_malformed_inputs_before_network(
    action: str, arguments: dict[str, Any]
) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await square_api.send(http, TOKEN, action, arguments, PROD_SETTINGS)
        assert exc.value.kind == "failed"

        with pytest.raises(ProviderError) as unknown:
            await square_api.send(http, TOKEN, "delete_invoice", {}, PROD_SETTINGS)
        assert unknown.value.kind == "not_allowed"

    assert called is False


async def test_square_check_key_succeeds_and_refuses_bad_token() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://connect.squareupsandbox.com/v2/locations")
        return httpx.Response(
            200,
            json={
                "locations": [
                    {
                        "id": "L_SANDBOX_1",
                        "name": "Downtown",
                        "business_name": "Acme Coffee Co.",
                        "business_email": "billing@acmecoffee.example",
                    }
                ]
            },
        )

    async with _mock_client(ok_handler) as http:
        account = await square_api.check_key(SQUARE_APP, http, TOKEN, SANDBOX_SETTINGS)

    assert account == KeyAccount(
        key="sandbox:L_SANDBOX_1",
        name="Acme Coffee Co.",
        address="billing@acmecoffee.example",
    )

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"errors": [{"code": "UNAUTHORIZED", "detail": f"Invalid token {TOKEN}"}]},
        )

    async with _mock_client(bad_handler) as http:
        with pytest.raises(KeyRefused) as refused:
            await square_api.check_key(SQUARE_APP, http, TOKEN, PROD_SETTINGS)
    assert TOKEN not in str(refused.value)

    def empty_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"locations": []})

    async with _mock_client(empty_handler) as http:
        with pytest.raises(KeyRefused, match="locations"):
            await square_api.check_key(SQUARE_APP, http, TOKEN, PROD_SETTINGS)


@pytest.mark.parametrize(
    ("status", "code", "expected_kind"),
    [
        (401, "UNAUTHORIZED", "token_refused"),
        (403, "INSUFFICIENT_SCOPES", "not_allowed"),
        (404, "NOT_FOUND", "not_found"),
        (429, "RATE_LIMITED", "rate_limited"),
        (500, "INTERNAL_SERVER_ERROR", "failed"),
    ],
)
async def test_square_error_mapping_and_token_redaction(
    status: int, code: str, expected_kind: str
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        headers = {"Retry-After": "9"} if status == 429 else {}
        return httpx.Response(
            status,
            headers=headers,
            json={"errors": [{"code": code, "detail": f"Square rejected {TOKEN}"}]},
        )

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await square_api.send(http, TOKEN, "list_locations", {}, PROD_SETTINGS)

    assert exc.value.kind == expected_kind
    assert exc.value.status == status
    assert TOKEN not in str(exc.value)
    assert TOKEN not in exc.value.said
    if status == 429:
        assert exc.value.retry_after == 9.0


async def test_square_response_byte_cap_and_redirect_refusal() -> None:
    oversized = b'{"payments":"' + (b"x" * (2 * 1024 * 1024 + 64)) + b'"}'

    def big_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized, headers={"content-type": "application/json"})

    async with _mock_client(big_handler) as http:
        with pytest.raises(ProviderError, match="byte limit"):
            await square_api.send(http, TOKEN, "list_payments", {}, PROD_SETTINGS)

    def redirect_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    async with _mock_client(redirect_handler) as http:
        with pytest.raises(ProviderError, match="redirected"):
            await square_api.send(http, TOKEN, "list_locations", {}, PROD_SETTINGS)


def test_using_square_skill_loads_cleanly() -> None:
    skills = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}
    assert "using-square" in skills
    skill = skills["using-square"]
    assert skill.problem is None
    assert skill.requires_tools == ("SearchAppActions", "RunAppAction")
    body = catalog.read_member(skill.directory, "SKILL.md").decode()
    workflows = catalog.read_member(skill.directory, "references/workflows.md").decode()
    assert 'app="square"' in body
    assert "create_invoice" in body and "create_payment_link" in workflows
