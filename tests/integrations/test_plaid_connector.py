"""Tests for the strictly read-only Plaid connector and catalogue."""

import json
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.apps_finance_analytics_connectors import FINANCE_ANALYTICS_CONNECTOR_APPS, PLAID_APP
from atlas.integrations import api_apps, plaid_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools.app_rules import how_it_runs

pytestmark = pytest.mark.anyio

PLAID_ACCESS_TOKEN = "access-sandbox-secret-token-123456"
PLAID_SECRET = "plaid_secret_key_abcdef987654"
PLAID_CLIENT_ID = "plaid_client_id_0123456789"
PLAID_CREDS = (PLAID_ACCESS_TOKEN, PLAID_SECRET)
BASE_SETTINGS = {"client_id": PLAID_CLIENT_ID, "environment": "sandbox"}


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_plaid_app_and_catalogue_strictly_readonly() -> None:
    assert PLAID_APP in FINANCE_ANALYTICS_CONNECTOR_APPS
    assert PLAID_APP.id == "plaid"
    assert PLAID_APP.shelf == "automation"
    assert PLAID_APP.connects_by == "key"
    assert PLAID_APP.only_listed is True
    assert PLAID_APP.may_change is None
    assert PLAID_APP.changes == ()
    assert PLAID_APP.key_check == KeyCheck("get_item", account=("item.item_id",))
    assert isinstance(PLAID_APP.route, ApiRoute)
    assert PLAID_APP.route.hosts == (
        "production.plaid.com",
        "sandbox.plaid.com",
        "development.plaid.com",
    )
    assert set(PLAID_APP.route.withheld) >= {
        "access_token",
        "secret",
        "client_secret",
        "token",
        "account_number",
        "routing",
    }

    settings_by_id = {s.id: s for s in PLAID_APP.settings}
    assert settings_by_id["client_id"].identity is True
    assert settings_by_id["plaid_secret"].secret is True
    assert settings_by_id["environment"].identity is True
    assert settings_by_id["environment"].default == "production"

    expected = {
        "get_item",
        "get_accounts",
        "get_balances",
        "list_transactions",
        "get_investments_holdings",
        "list_investment_transactions",
        "get_liabilities",
    }
    methods = api_apps.methods(PLAID_APP)
    assert set(methods) == expected
    assert {a.id for a in api_apps.actions(PLAID_APP)} == expected
    assert set(PLAID_APP.free) == expected
    for op in expected:
        assert methods[op].reads is True, op
        assert how_it_runs(PLAID_APP, op) == "reads", op
        assert api_apps.has_input_schema(PLAID_APP, op), op
        schema = methods[op].input_schema
        assert schema is not None and schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(schema)
    assert how_it_runs(PLAID_APP, "create_transfer") == "never"
    assert how_it_runs(PLAID_APP, "remove_item") == "never"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", "production"),
        ("production", "production"),
        ("SANDBOX", "sandbox"),
        ("  Development ", "development"),
    ],
)
def test_plaid_environment_normalization(raw: str, expected: str) -> None:
    assert plaid_api.normalize_environment(raw) == expected


@pytest.mark.parametrize(
    "bad_env",
    ["staging", "https://evil.example.com", "production\r\n", "../sandbox", "local"],
)
async def test_plaid_rejects_invalid_environment_before_network(bad_env: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await plaid_api.send(
                http,
                PLAID_CREDS,
                "get_item",
                {},
                {"client_id": PLAID_CLIENT_ID, "environment": bad_env},
            )
        assert exc.value.kind == "needs_reconnect"
        with pytest.raises(KeyRefused):
            await plaid_api.check_key(
                PLAID_APP,
                http,
                PLAID_ACCESS_TOKEN,
                {"client_id": PLAID_CLIENT_ID, "environment": bad_env},
                {"plaid_secret": PLAID_SECRET},
            )
    assert called is False


@pytest.mark.parametrize(
    "bad_client_id",
    ["", "   ", "ab", "../etc/passwd", "client/id", "client?a=1", "bad\nid"],
)
async def test_plaid_rejects_invalid_client_id_before_network(bad_client_id: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await plaid_api.send(
                http,
                PLAID_CREDS,
                "get_item",
                {},
                {"client_id": bad_client_id, "environment": "sandbox"},
            )
        assert exc.value.kind == "needs_reconnect"
    assert called is False


async def test_plaid_requires_plaid_secret_from_secrets() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await plaid_api.send(http, (PLAID_ACCESS_TOKEN, ""), "get_item", {}, BASE_SETTINGS)
        assert exc.value.kind == "needs_reconnect"

        with pytest.raises(KeyRefused):
            await plaid_api.check_key(
                PLAID_APP,
                http,
                PLAID_ACCESS_TOKEN,
                {**BASE_SETTINGS, "plaid_secret": "ignored-in-settings"},
                {},
            )
    assert called is False


_PLAID_ROUTES: dict[str, dict[str, Any]] = {
    "/item/get": {
        "item": {"item_id": "item_abc123", "institution_name": "First Platypus Bank"},
        "request_id": "req-1",
    },
    "/accounts/get": {
        "accounts": [
            {
                "account_id": "acc_1",
                "name": "Checking",
                "account_number": "999988887777",
                "routing": "021000021",
            }
        ]
    },
    "/accounts/balance/get": {
        "accounts": [{"account_id": "acc_1", "balances": {"current": 4200.5}}]
    },
    "/transactions/get": {
        "transactions": [{"transaction_id": "tx_1", "amount": 12.34}],
        "total_transactions": 1,
    },
    "/investments/holdings/get": {
        "holdings": [{"account_id": "acc_inv", "quantity": 10}],
        "securities": [],
    },
    "/investments/transactions/get": {
        "investment_transactions": [{"investment_transaction_id": "inv_tx_1"}],
        "total_investment_transactions": 1,
    },
    "/liabilities/get": {"liabilities": {"credit": [{"account_id": "acc_cc"}]}},
}


async def test_plaid_all_read_operations_and_check_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.method == "POST"
        assert request.url.host == "sandbox.plaid.com"
        assert not request.url.query
        assert "authorization" not in {k.lower() for k in request.headers}
        body = json.loads(request.content.decode("utf-8"))
        assert body["client_id"] == PLAID_CLIENT_ID
        assert body["secret"] == PLAID_SECRET
        assert body["access_token"] == PLAID_ACCESS_TOKEN
        payload = _PLAID_ROUTES.get(request.url.path)
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    async with _mock_client(handler) as http:
        account = await plaid_api.check_key(
            PLAID_APP,
            http,
            PLAID_ACCESS_TOKEN,
            BASE_SETTINGS,
            {"plaid_secret": PLAID_SECRET},
        )
        assert account == KeyAccount(
            key="sandbox:item_abc123", name="Plaid (sandbox) · First Platypus Bank"
        )

        accounts_resp = await plaid_api.send(
            http, PLAID_CREDS, "get_accounts", {"account_ids": ["acc_1"]}, BASE_SETTINGS
        )
        acct = accounts_resp.json()["accounts"][0]
        assert acct["account_id"] == "acc_1"
        assert "account_number" not in acct
        assert "routing" not in acct

        assert (
            await plaid_api.send(
                http,
                PLAID_CREDS,
                "get_balances",
                {"account_ids": ["acc_1"], "min_last_updated_datetime": "2026-01-01T00:00:00Z"},
                BASE_SETTINGS,
            )
        ).json()["accounts"][0]["balances"]["current"] == 4200.5

        assert (
            await plaid_api.send(
                http,
                PLAID_CREDS,
                "list_transactions",
                {
                    "start_date": "2026-01-01",
                    "end_date": "2026-01-31",
                    "count": 50,
                    "offset": 0,
                    "include_personal_finance_category": True,
                },
                BASE_SETTINGS,
            )
        ).json()["total_transactions"] == 1

        assert (
            await plaid_api.send(http, PLAID_CREDS, "get_investments_holdings", {}, BASE_SETTINGS)
        ).json()["holdings"][0]["quantity"] == 10

        assert (
            await plaid_api.send(
                http,
                PLAID_CREDS,
                "list_investment_transactions",
                {"start_date": "2026-01-01", "end_date": "2026-01-31", "count": 25},
                BASE_SETTINGS,
            )
        ).json()["total_investment_transactions"] == 1

        assert (
            await plaid_api.send(http, PLAID_CREDS, "get_liabilities", {}, BASE_SETTINGS)
        ).json()["liabilities"]["credit"][0]["account_id"] == "acc_cc"

    assert len(seen) == 7


@pytest.mark.parametrize(
    "args",
    [
        {"start_date": "2026-02-01", "end_date": "2026-01-01"},
        {"start_date": "2026-13-01", "end_date": "2026-12-31"},
        {"start_date": "2026-01-01", "end_date": "2026-01-31", "count": 501},
        {"start_date": "2026-01-01", "end_date": "2026-01-31", "count": 0},
        {"start_date": "2026-01-01", "end_date": "2026-01-31", "account_ids": ["../bad"]},
    ],
)
async def test_plaid_rejects_invalid_arguments_before_network(args: dict[str, Any]) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await plaid_api.send(http, PLAID_CREDS, "list_transactions", args, BASE_SETTINGS)
        assert exc.value.kind == "failed"
    assert called is False


async def test_plaid_rejects_unlisted_action() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Should not reach network")

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await plaid_api.send(http, PLAID_CREDS, "create_transfer", {}, BASE_SETTINGS)
        assert exc.value.kind == "not_allowed"


@pytest.mark.parametrize(
    ("status", "body", "expected_kind"),
    [
        (
            400,
            {
                "error_type": "INVALID_INPUT",
                "error_code": "INVALID_ACCESS_TOKEN",
                "error_message": (f"Bad {PLAID_ACCESS_TOKEN} / {PLAID_SECRET} / {PLAID_CLIENT_ID}"),
            },
            "token_refused",
        ),
        (
            401,
            {
                "error_message": (
                    f"Unauthorized {PLAID_ACCESS_TOKEN} {PLAID_SECRET} {PLAID_CLIENT_ID}"
                )
            },
            "token_refused",
        ),
        (
            403,
            {"error_message": f"Forbidden {PLAID_SECRET} for {PLAID_CLIENT_ID}"},
            "not_allowed",
        ),
        (
            404,
            {"error_message": f"Not found {PLAID_ACCESS_TOKEN}"},
            "not_found",
        ),
        (
            429,
            {
                "error_type": "RATE_LIMIT_EXCEEDED",
                "error_message": f"Throttled {PLAID_CLIENT_ID}",
            },
            "rate_limited",
        ),
    ],
)
async def test_plaid_error_mapping_and_three_secret_redaction(
    status: int, body: dict[str, Any], expected_kind: str
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await plaid_api.send(http, PLAID_CREDS, "get_item", {}, BASE_SETTINGS)
    assert exc.value.kind == expected_kind
    for secret in (PLAID_ACCESS_TOKEN, PLAID_SECRET, PLAID_CLIENT_ID):
        assert secret not in str(exc.value)
        assert secret not in exc.value.said
