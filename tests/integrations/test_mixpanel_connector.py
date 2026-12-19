"""Tests for the strictly read-only Mixpanel Query API connector and catalogue."""

import base64
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.apps_finance_analytics_connectors import FINANCE_ANALYTICS_CONNECTOR_APPS, MIXPANEL_APP
from atlas.integrations import api_apps, mixpanel_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools.app_rules import how_it_runs

pytestmark = pytest.mark.anyio

MP_SECRET = "mp_svc_secret_9876543210abcdef"
MP_USERNAME = "atlas-reader.12345.mp-service-account"
MP_PROJECT_ID = "24681012"
BASE_SETTINGS = {
    "project_id": MP_PROJECT_ID,
    "service_account_username": MP_USERNAME,
    "region": "us",
}


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_mixpanel_app_and_catalogue_strictly_readonly() -> None:
    assert MIXPANEL_APP in FINANCE_ANALYTICS_CONNECTOR_APPS
    assert MIXPANEL_APP.id == "mixpanel"
    assert MIXPANEL_APP.shelf == "automation"
    assert MIXPANEL_APP.connects_by == "key"
    assert MIXPANEL_APP.only_listed is True
    assert MIXPANEL_APP.may_change is None
    assert MIXPANEL_APP.changes == ()
    assert MIXPANEL_APP.key_check == KeyCheck("list_top_events", account=("project_id",))
    assert isinstance(MIXPANEL_APP.route, ApiRoute)
    assert MIXPANEL_APP.route.auth == "basic"
    assert MIXPANEL_APP.route.login == "service_account_username"
    assert MIXPANEL_APP.route.hosts == ("mixpanel.com", "eu.mixpanel.com", "in.mixpanel.com")
    assert set(MIXPANEL_APP.route.withheld) >= {
        "authorization",
        "secret",
        "service_account_secret",
        "token",
    }

    settings_by_id = {s.id: s for s in MIXPANEL_APP.settings}
    assert settings_by_id["project_id"].identity is True
    assert settings_by_id["service_account_username"].identity is True
    assert settings_by_id["region"].default == "us"

    expected = {
        "list_top_events",
        "query_segmentation",
        "list_funnels",
        "query_funnel",
        "query_retention",
        "query_insights",
    }
    methods = api_apps.methods(MIXPANEL_APP)
    assert set(methods) == expected
    assert {a.id for a in api_apps.actions(MIXPANEL_APP)} == expected
    assert set(MIXPANEL_APP.free) == expected
    for op in expected:
        assert methods[op].reads is True, op
        assert how_it_runs(MIXPANEL_APP, op) == "reads", op
        assert api_apps.has_input_schema(MIXPANEL_APP, op), op
        schema = methods[op].input_schema
        assert schema is not None and schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(schema)
    assert how_it_runs(MIXPANEL_APP, "track_event") == "never"
    assert how_it_runs(MIXPANEL_APP, "delete_profile") == "never"


@pytest.mark.parametrize(
    ("region", "expected_host"),
    [
        ("us", "mixpanel.com"),
        ("eu", "eu.mixpanel.com"),
        ("in", "in.mixpanel.com"),
    ],
)
async def test_mixpanel_routes_by_region_and_sends_basic_auth(
    region: str, expected_host: str
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"events": [], "type": "general"})

    expected_b64 = base64.b64encode(f"{MP_USERNAME}:{MP_SECRET}".encode()).decode("ascii")
    settings = {**BASE_SETTINGS, "region": region}
    async with _mock_client(handler) as http:
        resp = await mixpanel_api.send(http, MP_SECRET, "list_top_events", {"limit": 10}, settings)
    assert resp.status_code == 200
    assert len(seen) == 1
    assert seen[0].url.host == expected_host
    assert seen[0].url.path == "/api/query/events/top"
    assert seen[0].url.params["project_id"] == MP_PROJECT_ID
    assert seen[0].url.params["limit"] == "10"
    assert seen[0].headers["authorization"] == f"Basic {expected_b64}"


@pytest.mark.parametrize(
    "bad_settings",
    [
        {"project_id": "", "service_account_username": MP_USERNAME, "region": "us"},
        {"project_id": "abc123", "service_account_username": MP_USERNAME, "region": "us"},
        {"project_id": "0", "service_account_username": MP_USERNAME, "region": "us"},
        {"project_id": "../123", "service_account_username": MP_USERNAME, "region": "us"},
        {"project_id": "123\r\n", "service_account_username": MP_USERNAME, "region": "us"},
        {"project_id": MP_PROJECT_ID, "service_account_username": "", "region": "us"},
        {"project_id": MP_PROJECT_ID, "service_account_username": "user:injected", "region": "us"},
        {"project_id": MP_PROJECT_ID, "service_account_username": "user\nname", "region": "us"},
        {"project_id": MP_PROJECT_ID, "service_account_username": "../user", "region": "us"},
        {"project_id": MP_PROJECT_ID, "service_account_username": MP_USERNAME, "region": "ap"},
        {"project_id": MP_PROJECT_ID, "service_account_username": MP_USERNAME, "region": "us\n"},
    ],
)
async def test_mixpanel_rejects_invalid_settings_before_network(
    bad_settings: dict[str, str],
) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await mixpanel_api.send(http, MP_SECRET, "list_top_events", {}, bad_settings)
        assert exc.value.kind == "needs_reconnect"
        with pytest.raises(KeyRefused):
            await mixpanel_api.check_key(MIXPANEL_APP, http, MP_SECRET, bad_settings)
    assert called is False


_MIXPANEL_ROUTES: dict[str, Any] = {
    "/api/query/events/top": {
        "events": [{"event": "Signup", "amount": 42}],
        "type": "general",
        "token": "should-be-stripped",
    },
    "/api/query/segmentation": {
        "data": {"series": ["2026-01-01"], "values": {"Signup": {"2026-01-01": 10}}}
    },
    "/api/query/funnels/list": [{"funnel_id": 77, "name": "Onboarding"}],
    "/api/query/funnels": {"meta": {"dates": ["2026-01-01"]}, "data": {}},
    "/api/query/retention": {"2026-01-01": {"first": 10, "counts": [10, 5]}},
    "/api/query/insights": {"computed_at": "2026-01-02T00:00:00Z", "series": {}},
}


async def test_mixpanel_all_read_operations_and_check_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.method == "GET"
        assert request.url.host == "mixpanel.com"
        assert request.url.params["project_id"] == MP_PROJECT_ID
        payload = _MIXPANEL_ROUTES.get(request.url.path)
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    async with _mock_client(handler) as http:
        account = await mixpanel_api.check_key(MIXPANEL_APP, http, MP_SECRET, BASE_SETTINGS)
        assert account == KeyAccount(
            key=f"us:{MP_PROJECT_ID}",
            name=f"Mixpanel {MP_PROJECT_ID} (US)",
            address=MP_USERNAME,
        )

        top = (
            await mixpanel_api.send(
                http, MP_SECRET, "list_top_events", {"type": "unique", "limit": 20}, BASE_SETTINGS
            )
        ).json()
        assert top["events"][0]["event"] == "Signup"
        assert "token" not in top

        seg = (
            await mixpanel_api.send(
                http,
                MP_SECRET,
                "query_segmentation",
                {
                    "event": "Signup",
                    "from_date": "2026-01-01",
                    "to_date": "2026-01-07",
                    "on": 'properties["plan"]',
                    "unit": "day",
                    "limit": 25,
                },
                BASE_SETTINGS,
            )
        ).json()
        assert seg["data"]["values"]["Signup"]["2026-01-01"] == 10

        funnels = (
            await mixpanel_api.send(http, MP_SECRET, "list_funnels", {}, BASE_SETTINGS)
        ).json()
        assert funnels[0]["funnel_id"] == 77

        assert (
            await mixpanel_api.send(
                http,
                MP_SECRET,
                "query_funnel",
                {
                    "funnel_id": 77,
                    "from_date": "2026-01-01",
                    "to_date": "2026-01-31",
                    "unit": "week",
                    "length": 14,
                    "length_unit": "day",
                },
                BASE_SETTINGS,
            )
        ).status_code == 200

        assert (
            await mixpanel_api.send(
                http,
                MP_SECRET,
                "query_retention",
                {
                    "from_date": "2026-01-01",
                    "to_date": "2026-01-31",
                    "retention_type": "birth",
                    "born_event": "Signup",
                    "event": "Session",
                    "unit": "day",
                    "interval_count": 7,
                },
                BASE_SETTINGS,
            )
        ).status_code == 200

        assert (
            await mixpanel_api.send(
                http, MP_SECRET, "query_insights", {"bookmark_id": 999111}, BASE_SETTINGS
            )
        ).status_code == 200

    assert len(seen) == 7


@pytest.mark.parametrize(
    ("action", "args"),
    [
        ("list_top_events", {"limit": 101}),
        ("list_top_events", {"type": "invalid"}),
        (
            "query_segmentation",
            {"event": "Signup", "from_date": "2026-02-01", "to_date": "2026-01-01"},
        ),
        (
            "query_segmentation",
            {"event": "Signup", "from_date": "2026/01/01", "to_date": "2026-01-10"},
        ),
        (
            "query_segmentation",
            {"event": "Bad\x00Event", "from_date": "2026-01-01", "to_date": "2026-01-10"},
        ),
        (
            "query_segmentation",
            {"event": "Signup", "from_date": "2026-01-01", "to_date": "2026-01-10", "limit": 250},
        ),
        (
            "query_funnel",
            {"funnel_id": 0, "from_date": "2026-01-01", "to_date": "2026-01-10"},
        ),
        ("query_insights", {"bookmark_id": "../123"}),
    ],
)
async def test_mixpanel_rejects_invalid_arguments_before_network(
    action: str, args: dict[str, Any]
) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await mixpanel_api.send(http, MP_SECRET, action, args, BASE_SETTINGS)
        assert exc.value.kind == "failed"
    assert called is False


@pytest.mark.parametrize(
    ("status", "expected_kind"),
    [(401, "token_refused"), (403, "not_allowed"), (404, "not_found"), (429, "rate_limited")],
)
async def test_mixpanel_error_mapping_and_secret_redaction(status: int, expected_kind: str) -> None:
    basic_token = base64.b64encode(f"{MP_USERNAME}:{MP_SECRET}".encode()).decode("ascii")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status, json={"error": f"Auth failed for {MP_SECRET} / Basic {basic_token}"}
        )

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await mixpanel_api.send(http, MP_SECRET, "list_top_events", {}, BASE_SETTINGS)
    assert exc.value.kind == expected_kind
    assert MP_SECRET not in str(exc.value)
    assert basic_token not in str(exc.value)
    assert MP_SECRET not in exc.value.said
    assert basic_token not in exc.value.said
