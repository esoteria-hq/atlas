"""Tests for the read-only Google Analytics 4 (GA4) connector and catalogue."""

import json
from typing import Any, cast

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jsonschema import Draft202012Validator

from atlas.apps_entry import KeyCheck
from atlas.apps_growth_connectors import GOOGLE_ANALYTICS_APP
from atlas.integrations import api_apps, google_analytics_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools.app_rules import how_it_runs

pytestmark = pytest.mark.anyio

GA_TOKEN = "ya29.test_ga4_secret_access_token"


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _service_account_json(token_uri: str = "https://oauth2.googleapis.com/token") -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    return json.dumps(
        {
            "type": "service_account",
            "project_id": "atlas-analytics-test",
            "private_key_id": "key-123",
            "private_key": pem,
            "client_email": "ga4-reader@atlas-analytics-test.iam.gserviceaccount.com",
            "token_uri": token_uri,
        }
    )


def test_ga4_app_and_catalogue_strictly_readonly() -> None:
    assert GOOGLE_ANALYTICS_APP.connects_by == "key"
    assert GOOGLE_ANALYTICS_APP.only_listed is True
    assert GOOGLE_ANALYTICS_APP.may_change is None
    assert GOOGLE_ANALYTICS_APP.changes == ()
    assert GOOGLE_ANALYTICS_APP.key_check == KeyCheck("get_property", account=("name",))

    expected = {
        "list_account_summaries",
        "get_property",
        "run_report",
        "run_realtime_report",
        "get_metadata",
        "list_key_events",
    }
    methods = api_apps.methods(GOOGLE_ANALYTICS_APP)
    assert set(methods) == expected
    assert {a.id for a in api_apps.actions(GOOGLE_ANALYTICS_APP)} == expected
    assert set(GOOGLE_ANALYTICS_APP.free) == expected
    for op in expected:
        assert methods[op].reads is True, op
        assert how_it_runs(GOOGLE_ANALYTICS_APP, op) == "reads", op
        assert api_apps.has_input_schema(GOOGLE_ANALYTICS_APP, op), op
        schema = methods[op].input_schema
        assert schema is not None and schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(schema)
    assert how_it_runs(GOOGLE_ANALYTICS_APP, "delete_property") == "never"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("123456789", "123456789"),
        ("properties/123456789", "123456789"),
        ("  properties/42  ", "42"),
    ],
)
def test_ga4_property_id_normalization(raw: str, expected: str) -> None:
    assert google_analytics_api.normalize_property_id(raw) == expected


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "   ",
        "properties/",
        "properties/abc",
        "../properties/123",
        "123/extra",
        "123?foo=bar",
        "https://evil.com/123",
        "-12345",
        "properties/123/keyEvents",
    ],
)
async def test_ga4_rejects_invalid_property_id_before_network(bad_id: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError):
            await google_analytics_api.send(
                http, GA_TOKEN, "get_property", {}, {"property_id": bad_id}
            )
        with pytest.raises(KeyRefused):
            await google_analytics_api.check_key(
                GOOGLE_ANALYTICS_APP, http, GA_TOKEN, {"property_id": bad_id}
            )
    assert called is False


async def test_ga4_all_read_operations_and_check_key() -> None:
    seen: list[httpx.Request] = []
    routes: dict[tuple[str, str], dict[str, Any]] = {
        ("analyticsadmin.googleapis.com", "/v1beta/accountSummaries"): {
            "accountSummaries": [{"name": "accountSummaries/1"}]
        },
        ("analyticsadmin.googleapis.com", "/v1beta/properties/123456"): {
            "name": "properties/123456",
            "displayName": "Marketing Site",
        },
        ("analyticsadmin.googleapis.com", "/v1beta/properties/123456/keyEvents"): {
            "keyEvents": [{"eventName": "purchase"}]
        },
        ("analyticsdata.googleapis.com", "/v1beta/properties/123456:runReport"): {
            "rowCount": 2,
            "rows": [],
        },
        ("analyticsdata.googleapis.com", "/v1beta/properties/123456:runRealtimeReport"): {
            "rowCount": 1,
            "rows": [],
        },
        ("analyticsdata.googleapis.com", "/v1beta/properties/123456/metadata"): {
            "dimensions": [],
            "metrics": [],
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = routes.get((request.url.host, request.url.path))
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    settings = {"property_id": "properties/123456"}
    async with _mock_client(handler) as http:
        account = await google_analytics_api.check_key(
            GOOGLE_ANALYTICS_APP, http, GA_TOKEN, settings
        )
        assert account == KeyAccount(key="properties/123456", name="Marketing Site")
        assert (
            await google_analytics_api.send(http, GA_TOKEN, "list_account_summaries", {}, settings)
        ).json()["accountSummaries"][0]["name"] == "accountSummaries/1"
        assert (
            await google_analytics_api.send(
                http,
                GA_TOKEN,
                "run_report",
                {
                    "dateRanges": [{"startDate": "7daysAgo", "endDate": "today"}],
                    "metrics": [{"name": "activeUsers"}],
                },
                settings,
            )
        ).json()["rowCount"] == 2
        assert (
            await google_analytics_api.send(
                http,
                GA_TOKEN,
                "run_realtime_report",
                {"metrics": [{"name": "activeUsers"}]},
                settings,
            )
        ).json()["rowCount"] == 1
        assert (
            await google_analytics_api.send(http, GA_TOKEN, "get_metadata", {}, settings)
        ).status_code == 200
        assert (
            await google_analytics_api.send(http, GA_TOKEN, "list_key_events", {}, settings)
        ).json()["keyEvents"][0]["eventName"] == "purchase"

    for req in seen:
        assert req.headers["authorization"] == f"Bearer {GA_TOKEN}"


async def test_ga4_service_account_json_exchanges_token_and_rejects_evil_token_uri() -> None:
    sa_json = _service_account_json()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url == httpx.URL("https://oauth2.googleapis.com/token"):
            return httpx.Response(
                200, json={"access_token": "minted_ga4_bearer", "expires_in": 3600}
            )
        if request.url == httpx.URL("https://analyticsadmin.googleapis.com/v1beta/properties/999"):
            assert request.headers["authorization"] == "Bearer minted_ga4_bearer"
            return httpx.Response(200, json={"name": "properties/999", "displayName": "SA Site"})
        raise AssertionError(f"Unexpected {request.url}")

    async with _mock_client(handler) as http:
        resp = await google_analytics_api.send(
            http, sa_json, "get_property", {}, {"property_id": "999"}
        )
    assert resp.json()["displayName"] == "SA Site"
    assert len(seen) == 2

    evil_sa = _service_account_json(token_uri="https://evil.example.com/steal")
    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await google_analytics_api.send(
                http, evil_sa, "get_property", {}, {"property_id": "999"}
            )
    assert exc.value.kind == "needs_reconnect"


@pytest.mark.parametrize(
    ("status", "expected_kind"),
    [(401, "token_refused"), (403, "not_allowed"), (404, "not_found"), (429, "rate_limited")],
)
async def test_ga4_error_mapping_and_redaction(status: int, expected_kind: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": f"Bad token {GA_TOKEN}"}})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await google_analytics_api.send(
                http, GA_TOKEN, "get_property", {}, {"property_id": "123456"}
            )
    assert exc.value.kind == expected_kind
    assert GA_TOKEN not in str(exc.value)
    assert GA_TOKEN not in exc.value.said
