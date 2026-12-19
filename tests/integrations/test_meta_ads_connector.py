"""Tests for the Meta Marketing API connector, ID normalization, approval gates, and catalogue."""

import json
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_growth_connectors import META_ADS_APP
from atlas.integrations import api_apps, meta_ads_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools import connector_actions
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

META_TOKEN = "EAAB_test_meta_secret_token_99999"


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_meta_ads_app_catalogue_and_approval_gates() -> None:
    assert META_ADS_APP.connects_by == "key"
    assert META_ADS_APP.only_listed is True

    reads = {
        "get_ad_account",
        "list_campaigns",
        "list_ad_sets",
        "list_ads",
        "get_insights",
        "list_custom_audiences",
    }
    writes = {"pause_campaign", "enable_campaign", "update_campaign_budget"}
    methods = api_apps.methods(META_ADS_APP)
    assert set(methods) == reads | writes
    assert {a.id for a in api_apps.actions(META_ADS_APP)} == reads | writes
    assert set(META_ADS_APP.free) == reads
    assert set(META_ADS_APP.changes) == writes
    assert set(META_ADS_APP.seen_by_others) == writes

    for op in reads:
        assert methods[op].reads is True
        assert how_it_runs(META_ADS_APP, op) == "reads"
        schema = methods[op].input_schema
        assert schema is not None and schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(schema)
    for op in writes:
        assert methods[op].reads is False
        assert how_it_runs(META_ADS_APP, op) == "changes"
        row = connector_actions.app_action(META_ADS_APP, op, methods[op].about)
        assert row is not None and row.effect == "sends"
        schema = methods[op].input_schema
        assert schema is not None and schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(schema)

    camp_schema = methods["list_campaigns"].input_schema
    assert camp_schema is not None
    assert capped(META_ADS_APP, "list_campaigns", {"limit": 500}, camp_schema["properties"]) == {
        "limit": 100
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("act_123456789", "act_123456789"),
        ("123456789", "act_123456789"),
        ("  act_42  ", "act_42"),
    ],
)
def test_meta_ads_ad_account_id_normalization(raw: str, expected: str) -> None:
    assert meta_ads_api.normalize_ad_account_id(raw) == expected


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "act_",
        "act_abc",
        "../act_123",
        "act_123/campaigns",
        "https://evil.com/act_123",
        "act_123?access_token=x",
        "ACT_123",
    ],
)
async def test_meta_ads_rejects_invalid_ad_account_id(bad_id: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await meta_ads_api.send(
                http, META_TOKEN, "get_ad_account", {}, {"ad_account_id": bad_id}
            )
        assert exc.value.kind == "needs_reconnect"
        with pytest.raises(KeyRefused):
            await meta_ads_api.check_key(META_ADS_APP, http, META_TOKEN, {"ad_account_id": bad_id})
    assert called is False


async def test_meta_ads_reads_writes_and_check_key() -> None:
    seen: list[httpx.Request] = []
    routes: dict[tuple[str, str], dict[str, Any]] = {
        ("GET", "/v21.0/act_123456789"): {"id": "act_123456789", "name": "Acme Meta Ads"},
        ("GET", "/v21.0/act_123456789/campaigns"): {"data": [{"id": "111", "status": "ACTIVE"}]},
        ("GET", "/v21.0/act_123456789/adsets"): {"data": [{"id": "222"}]},
        ("GET", "/v21.0/act_123456789/ads"): {"data": [{"id": "333"}]},
        ("GET", "/v21.0/act_123456789/insights"): {"data": [{"spend": "42.50", "clicks": "120"}]},
        ("GET", "/v21.0/act_123456789/customaudiences"): {
            "data": [{"id": "444", "name": "VIP Buyers"}]
        },
        ("POST", "/v21.0/111"): {"success": True},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = routes.get((request.method, request.url.path))
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    settings = {"ad_account_id": "123456789"}
    async with _mock_client(handler) as http:
        account = await meta_ads_api.check_key(META_ADS_APP, http, META_TOKEN, settings)
        assert account == KeyAccount(key="act_123456789", name="Acme Meta Ads")
        assert (
            await meta_ads_api.send(http, META_TOKEN, "list_campaigns", {"limit": 25}, settings)
        ).json()["data"][0]["id"] == "111"
        assert (await meta_ads_api.send(http, META_TOKEN, "list_ad_sets", {}, settings)).json()[
            "data"
        ][0]["id"] == "222"
        assert (await meta_ads_api.send(http, META_TOKEN, "list_ads", {}, settings)).json()["data"][
            0
        ]["id"] == "333"
        assert (
            await meta_ads_api.send(
                http, META_TOKEN, "get_insights", {"date_preset": "last_7d"}, settings
            )
        ).json()["data"][0]["spend"] == "42.50"
        assert (
            await meta_ads_api.send(http, META_TOKEN, "list_custom_audiences", {}, settings)
        ).json()["data"][0]["id"] == "444"
        assert (
            await meta_ads_api.send(
                http, META_TOKEN, "pause_campaign", {"campaign_id": "111"}, settings
            )
        ).json()["success"] is True
        assert (
            await meta_ads_api.send(
                http, META_TOKEN, "enable_campaign", {"campaign_id": "111"}, settings
            )
        ).json()["success"] is True
        assert (
            await meta_ads_api.send(
                http,
                META_TOKEN,
                "update_campaign_budget",
                {"campaign_id": "111", "daily_budget": 5000},
                settings,
            )
        ).json()["success"] is True

    for req in seen:
        assert req.url.host == "graph.facebook.com"
        assert req.headers["authorization"] == f"Bearer {META_TOKEN}"
        assert "access_token" not in str(req.url)

    assert json.loads(seen[-3].content.decode()) == {"status": "PAUSED"}
    assert json.loads(seen[-2].content.decode()) == {"status": "ACTIVE"}
    assert json.loads(seen[-1].content.decode()) == {"daily_budget": 5000}


@pytest.mark.parametrize(
    ("status", "body", "expected_kind"),
    [
        (401, {"error": {"message": f"Invalid {META_TOKEN}", "code": 190}}, "token_refused"),
        (400, {"error": {"message": f"Expired {META_TOKEN}", "code": 190}}, "token_refused"),
        (403, {"error": {"message": "Permission denied", "code": 200}}, "not_allowed"),
        (404, {"error": {"message": "Not found"}}, "not_found"),
        (429, {"error": {"message": "Too many calls", "code": 17}}, "rate_limited"),
        (400, {"error": {"message": "App limit reached", "code": 4}}, "rate_limited"),
    ],
)
async def test_meta_ads_error_mapping_and_redaction(
    status: int, body: dict[str, Any], expected_kind: str
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await meta_ads_api.send(
                http, META_TOKEN, "get_ad_account", {}, {"ad_account_id": "act_123456789"}
            )
    assert exc.value.kind == expected_kind
    assert META_TOKEN not in str(exc.value)
    assert META_TOKEN not in exc.value.said
