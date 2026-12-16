"""Tests for the Google Ads REST connector, GAQL guard, approval gates, and catalogue."""

import json
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute
from atlas.apps_growth_connectors import GOOGLE_ADS_APP
from atlas.integrations import api_apps, google_ads_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools import connector_actions
from atlas.tools.app_rules import how_it_runs

pytestmark = pytest.mark.anyio

GADS_TOKEN = "ya29.test_gads_secret_access_token"
GADS_DEV_TOKEN = "dev_tok_secret_value_98765"
GADS_CREDS = (GADS_TOKEN, GADS_DEV_TOKEN)
BASE_SETTINGS = {"customer_id": "123-456-7890", "login_customer_id": "999-888-7777"}


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_google_ads_app_catalogue_and_approval_gates() -> None:
    assert GOOGLE_ADS_APP.connects_by == "key"
    assert GOOGLE_ADS_APP.only_listed is True
    assert isinstance(GOOGLE_ADS_APP.route, ApiRoute)
    assert GOOGLE_ADS_APP.route.bound_secret_headers == {"developer-token": "developer_token"}

    settings_by_id = {s.id: s for s in GOOGLE_ADS_APP.settings}
    assert settings_by_id["developer_token"].secret is True
    assert settings_by_id["customer_id"].identity is True

    reads = {
        "list_accessible_customers",
        "get_customer",
        "search_campaigns",
        "get_campaign_metrics",
        "search_ad_groups",
        "search_keywords",
        "search_gaql",
    }
    writes = {"pause_campaign", "enable_campaign", "update_campaign_budget"}
    methods = api_apps.methods(GOOGLE_ADS_APP)
    assert set(methods) == reads | writes
    assert {a.id for a in api_apps.actions(GOOGLE_ADS_APP)} == reads | writes
    assert set(GOOGLE_ADS_APP.free) == reads
    assert set(GOOGLE_ADS_APP.changes) == writes
    assert set(GOOGLE_ADS_APP.seen_by_others) == writes

    for op in reads:
        assert methods[op].reads is True
        assert how_it_runs(GOOGLE_ADS_APP, op) == "reads"
        schema = methods[op].input_schema
        assert schema is not None and schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(schema)
    for op in writes:
        assert methods[op].reads is False
        assert how_it_runs(GOOGLE_ADS_APP, op) == "changes"
        row = connector_actions.app_action(GOOGLE_ADS_APP, op, methods[op].about)
        assert row is not None and row.effect == "sends"
        schema = methods[op].input_schema
        assert schema is not None and schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(schema)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("123-456-7890", "1234567890"),
        ("1234567890", "1234567890"),
        (" 987-654-3210 ", "9876543210"),
    ],
)
def test_google_ads_customer_id_normalization(raw: str, expected: str) -> None:
    assert google_ads_api.normalize_customer_id(raw) == expected


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "12345",
        "12345678901",
        "123-456-789a",
        "../1234567890",
        "1234567890/campaigns",
        "https://evil.com/1234567890",
        "123--456-7890",
    ],
)
async def test_google_ads_rejects_invalid_customer_ids(bad_id: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await google_ads_api.send(http, GADS_CREDS, "get_customer", {}, {"customer_id": bad_id})
        assert exc.value.kind == "needs_reconnect"

        if bad_id:
            with pytest.raises(ProviderError) as login_exc:
                await google_ads_api.send(
                    http,
                    GADS_CREDS,
                    "get_customer",
                    {},
                    {"customer_id": "123-456-7890", "login_customer_id": bad_id},
                )
            assert login_exc.value.kind == "needs_reconnect"
    assert called is False


@pytest.mark.parametrize(
    "bad_query",
    [
        "",
        "UPDATE campaign SET status = 'PAUSED'",
        "DELETE FROM campaign",
        "INSERT INTO campaign VALUES (1)",
        "DROP TABLE campaign",
        "MUTATE campaign SET status = 'PAUSED'",
        "SELECT campaign.id FROM campaign; DELETE FROM campaign",
        "SELECT campaign.id FROM campaign -- comment",
        "SELECT campaign.id FROM campaign /* block */",
        "SELECT campaign.id FROM campaign UNION SELECT customer.id FROM customer",
        "SELECT campaign.id",
    ],
)
async def test_google_ads_gaql_rejects_non_readonly_or_injected_queries(bad_query: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await google_ads_api.send(
                http,
                GADS_CREDS,
                "search_gaql",
                {"query": bad_query},
                {"customer_id": "123-456-7890"},
            )
    assert exc.value.kind == "not_allowed"
    assert called is False


async def test_google_ads_read_operations_and_check_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/v18/customers:listAccessibleCustomers":
            return httpx.Response(200, json={"resourceNames": ["customers/1234567890"]})
        if request.url.path == "/v18/customers/1234567890/googleAds:search":
            query = json.loads(request.content.decode())["query"]
            if "FROM customer" in query:
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {"customer": {"id": "1234567890", "descriptiveName": "Acme Ads"}}
                        ]
                    },
                )
            return httpx.Response(200, json={"results": [{"ok": True, "query": query}]})
        raise AssertionError(f"Unexpected {request.method} {request.url}")

    async with _mock_client(handler) as http:
        account = await google_ads_api.check_key(
            GOOGLE_ADS_APP, http, GADS_TOKEN, BASE_SETTINGS, {"developer_token": GADS_DEV_TOKEN}
        )
        assert account == KeyAccount(key="1234567890", name="Acme Ads")
        assert (
            await google_ads_api.send(
                http, GADS_CREDS, "list_accessible_customers", {}, BASE_SETTINGS
            )
        ).json()["resourceNames"] == ["customers/1234567890"]
        assert (
            await google_ads_api.send(
                http,
                GADS_CREDS,
                "search_campaigns",
                {"status": "ENABLED", "limit": 20},
                BASE_SETTINGS,
            )
        ).status_code == 200
        assert (
            await google_ads_api.send(
                http,
                GADS_CREDS,
                "get_campaign_metrics",
                {"campaign_id": "555", "date_range": "LAST_7_DAYS"},
                BASE_SETTINGS,
            )
        ).status_code == 200
        assert (
            await google_ads_api.send(
                http, GADS_CREDS, "search_ad_groups", {"campaign_id": "555"}, BASE_SETTINGS
            )
        ).status_code == 200
        assert (
            await google_ads_api.send(
                http, GADS_CREDS, "search_keywords", {"ad_group_id": "666"}, BASE_SETTINGS
            )
        ).status_code == 200
        gaql = (
            "SELECT campaign.id, campaign.name FROM campaign"
            " WHERE campaign.name = 'Drop Summer Sale' LIMIT 10"
        )
        assert (
            await google_ads_api.send(
                http, GADS_CREDS, "search_gaql", {"query": gaql}, BASE_SETTINGS
            )
        ).status_code == 200

    for req in seen:
        assert req.headers["authorization"] == f"Bearer {GADS_TOKEN}"
        assert req.headers["developer-token"] == GADS_DEV_TOKEN
        assert req.headers["login-customer-id"] == "9998887777"


async def test_google_ads_write_operations_send_mutate_payloads() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/v18/customers/1234567890/campaigns:mutate":
            return httpx.Response(
                200, json={"results": [{"resourceName": "customers/1234567890/campaigns/555"}]}
            )
        if request.url.path == "/v18/customers/1234567890/campaignBudgets:mutate":
            return httpx.Response(
                200,
                json={"results": [{"resourceName": "customers/1234567890/campaignBudgets/777"}]},
            )
        raise AssertionError(f"Unexpected {request.method} {request.url}")

    async with _mock_client(handler) as http:
        assert (
            await google_ads_api.send(
                http, GADS_CREDS, "pause_campaign", {"campaign_id": "555"}, BASE_SETTINGS
            )
        ).status_code == 200
        assert (
            await google_ads_api.send(
                http, GADS_CREDS, "enable_campaign", {"campaign_id": "555"}, BASE_SETTINGS
            )
        ).status_code == 200
        assert (
            await google_ads_api.send(
                http,
                GADS_CREDS,
                "update_campaign_budget",
                {"budget_id": "777", "amount_micros": 50_000_000},
                BASE_SETTINGS,
            )
        ).status_code == 200

    assert json.loads(seen[0].content.decode())["operations"][0]["update"]["status"] == "PAUSED"
    assert json.loads(seen[1].content.decode())["operations"][0]["update"]["status"] == "ENABLED"
    assert (
        json.loads(seen[2].content.decode())["operations"][0]["update"]["amountMicros"]
        == "50000000"
    )


@pytest.mark.parametrize(
    ("status", "expected_kind"),
    [(401, "token_refused"), (403, "not_allowed"), (404, "not_found"), (429, "rate_limited")],
)
async def test_google_ads_error_mapping_and_secret_redaction(
    status: int, expected_kind: str
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status,
            json={"error": {"message": f"Denied {GADS_TOKEN} / {GADS_DEV_TOKEN}"}},
        )

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await google_ads_api.send(
                http, GADS_CREDS, "get_customer", {}, {"customer_id": "1234567890"}
            )
    assert exc.value.kind == expected_kind
    assert GADS_TOKEN not in str(exc.value)
    assert GADS_DEV_TOKEN not in str(exc.value)
    assert GADS_TOKEN not in exc.value.said
    assert GADS_DEV_TOKEN not in exc.value.said


async def test_google_ads_requires_developer_token_from_secrets() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await google_ads_api.send(
                http, (GADS_TOKEN, ""), "get_customer", {}, {"customer_id": "1234567890"}
            )
        assert exc.value.kind == "needs_reconnect"

        with pytest.raises(KeyRefused):
            await google_ads_api.check_key(
                GOOGLE_ADS_APP,
                http,
                GADS_TOKEN,
                {"customer_id": "1234567890", "developer_token": "ignored-in-settings"},
                {},
            )
