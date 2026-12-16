"""Tests for the Datadog connector catalogue, regional routing, sealed headers, and key check."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas.apps_entry import ApiRoute
from atlas.integrations import api_apps
from atlas.integrations.datadog_api import DATADOG_APP, check_key
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyRefused
from atlas.tools.app_rules import capped, how_it_runs

type Json = dict[str, Any]

EXPECTED_READ_ACTIONS = frozenset(
    {
        "validate_keys",
        "list_monitors",
        "get_monitor",
        "search_logs",
        "query_metrics",
        "list_dashboards",
        "get_dashboard",
        "list_incidents",
        "get_incident",
        "list_slos",
        "list_services",
    }
)
EXPECTED_WRITE_ACTIONS = frozenset(
    {
        "mute_monitor",
        "unmute_monitor",
        "create_incident",
        "update_incident",
    }
)
EXPECTED_REGIONS = {
    "us1": "api.datadoghq.com",
    "us3": "api.us3.datadoghq.com",
    "us5": "api.us5.datadoghq.com",
    "eu1": "api.datadoghq.eu",
    "ap1": "api.ap1.datadoghq.com",
}


def test_catalogue_schema_and_action_policy() -> None:
    actions = api_apps.actions(DATADOG_APP)
    by_id = {action.id: action for action in actions}
    methods = api_apps.methods(DATADOG_APP)

    assert len(actions) == 15
    assert set(by_id) == EXPECTED_READ_ACTIONS | EXPECTED_WRITE_ACTIONS

    for action_id, action in by_id.items():
        assert api_apps.has_input_schema(DATADOG_APP, action_id), action_id
        assert action.input_schema.get("type") == "object", action_id
        assert action.input_schema.get("additionalProperties") is False, action_id

    assert set(DATADOG_APP.free) == EXPECTED_READ_ACTIONS
    assert set(DATADOG_APP.changes) == EXPECTED_WRITE_ACTIONS
    assert set(DATADOG_APP.free).isdisjoint(EXPECTED_WRITE_ACTIONS)

    for action_id in EXPECTED_READ_ACTIONS:
        assert methods[action_id].reads is True, action_id
        assert how_it_runs(DATADOG_APP, action_id) == "reads", action_id

    for action_id in EXPECTED_WRITE_ACTIONS:
        assert methods[action_id].reads is False, action_id
        assert how_it_runs(DATADOG_APP, action_id) == "changes", action_id

    assert how_it_runs(DATADOG_APP, "delete_monitor") == "never"

    monitor_props = by_id["list_monitors"].input_schema["properties"]
    assert capped(DATADOG_APP, "list_monitors", {"page_size": 500}, monitor_props) == {
        "page_size": 100
    }
    slo_props = by_id["list_slos"].input_schema["properties"]
    assert capped(DATADOG_APP, "list_slos", {}, slo_props) == {"limit": 100}


def test_app_settings_keep_application_key_sealed() -> None:
    assert isinstance(DATADOG_APP.route, ApiRoute)
    assert DATADOG_APP.id == "datadog"
    assert DATADOG_APP.shelf == "code"
    assert DATADOG_APP.connects_by == "key"
    assert DATADOG_APP.route.auth == "dd_api_key"
    assert DATADOG_APP.route.bound_secret_headers == {"DD-APPLICATION-KEY": "application_key"}
    assert DATADOG_APP.only_listed is True

    settings_by_id = {setting.id: setting for setting in DATADOG_APP.settings}
    assert settings_by_id["region"].identity is True
    assert settings_by_id["region"].secret is False
    assert settings_by_id["region"].default == "us1"
    assert {choice[0] for choice in settings_by_id["region"].choices} == set(EXPECTED_REGIONS)

    assert settings_by_id["application_key"].secret is True
    assert settings_by_id["application_key"].asked == "with_key"


@pytest.mark.anyio
@pytest.mark.parametrize(("region", "expected_host"), list(EXPECTED_REGIONS.items()))
async def test_regional_routing_and_sealed_headers(region: str, expected_host: str) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"valid": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        answer = await api_apps.run(
            DATADOG_APP,
            http,
            "dd-api-secret-value",
            "validate_keys",
            {},
            settings={"region": region},
            secrets={"application_key": "dd-app-secret-value"},
        )

    assert answer == {"valid": True}
    assert len(seen) == 1
    assert seen[0].url == httpx.URL(f"https://{expected_host}/api/v1/validate")
    assert seen[0].headers["dd-api-key"] == "dd-api-secret-value"
    assert seen[0].headers["dd-application-key"] == "dd-app-secret-value"


@pytest.mark.anyio
async def test_missing_application_key_refused_without_sending() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"valid": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await api_apps.run(
                DATADOG_APP,
                http,
                "dd-api-secret-value",
                "list_monitors",
                {},
                settings={"region": "us1"},
                secrets={},
            )

    assert exc.value.kind == "needs_reconnect"
    assert called is False


@pytest.mark.anyio
async def test_unknown_region_refused_without_sending() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await api_apps.run(
                DATADOG_APP,
                http,
                "dd-api-secret-value",
                "validate_keys",
                {},
                settings={"region": "gov1"},
                secrets={"application_key": "dd-app-secret-value"},
            )

    assert exc.value.kind == "needs_reconnect"
    assert called is False


@pytest.mark.anyio
async def test_withheld_secret_fields_are_stripped() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": 42,
                "name": "High latency",
                "api_key": "leak-1",
                "application_key": "leak-2",
                "key": "leak-3",
                "nested": {
                    "keep": "ok",
                    "api_key": "leak-nested",
                    "items": [{"key": "leak-item", "title": "SLO"}],
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        answer = await api_apps.run(
            DATADOG_APP,
            http,
            "dd-api-key",
            "get_monitor",
            {"monitor_id": 42},
            settings={"region": "eu1"},
            secrets={"application_key": "dd-app-key"},
        )

    assert answer == {
        "id": 42,
        "name": "High latency",
        "nested": {"keep": "ok", "items": [{"title": "SLO"}]},
    }


@pytest.mark.anyio
async def test_check_key_succeeds_and_returns_non_secret_deterministic_account() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/v1/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/api/v1/monitor":
            return httpx.Response(200, json=[{"id": 1, "name": "CPU"}])
        return httpx.Response(404)

    raw_api_key = "dd-raw-api-key-supersecret"
    raw_app_key = "dd-raw-app-key-supersecret"
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        first = await check_key(
            DATADOG_APP,
            http,
            raw_api_key,
            {"region": "eu1"},
            {"application_key": raw_app_key},
        )
        second = await check_key(
            DATADOG_APP,
            http,
            raw_api_key,
            {"region": "eu1"},
            {"application_key": raw_app_key},
        )

    assert first == second
    assert first.name == "Datadog (EU1)"
    assert first.key.startswith("eu1:")
    assert raw_api_key not in first.key
    assert raw_app_key not in first.key
    assert len(first.key.split(":", 1)[1]) >= 8

    assert [req.url for req in seen[:2]] == [
        httpx.URL("https://api.datadoghq.eu/api/v1/validate"),
        httpx.URL("https://api.datadoghq.eu/api/v1/monitor?page_size=1"),
    ]
    for req in seen[:2]:
        assert req.headers["dd-api-key"] == raw_api_key
        assert req.headers["dd-application-key"] == raw_app_key


@pytest.mark.anyio
async def test_check_key_refuses_bad_api_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/validate":
            return httpx.Response(403, json={"errors": ["Forbidden"]})
        return httpx.Response(200, json=[])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(KeyRefused, match="API key"):
            await check_key(
                DATADOG_APP,
                http,
                "bad-api-key",
                {"region": "us1"},
                {"application_key": "valid-app-key"},
            )


@pytest.mark.anyio
async def test_check_key_refuses_invalid_flag_from_validate() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"valid": False})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(KeyRefused, match="API key"):
            await check_key(
                DATADOG_APP,
                http,
                "bad-api-key",
                {"region": "us3"},
                {"application_key": "valid-app-key"},
            )


@pytest.mark.anyio
async def test_check_key_refuses_bad_application_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/api/v1/monitor":
            return httpx.Response(403, json={"errors": ["Invalid application key"]})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(KeyRefused, match="Application Key"):
            await check_key(
                DATADOG_APP,
                http,
                "good-api-key",
                {"region": "us5"},
                {"application_key": "bad-app-key"},
            )


@pytest.mark.anyio
async def test_check_key_refuses_missing_application_key_without_http() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"valid": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(KeyRefused, match="Application Key"):
            await check_key(DATADOG_APP, http, "good-api-key", {"region": "ap1"}, {})

    assert called is False


@pytest.mark.anyio
async def test_check_key_refuses_invalid_region_and_http_error() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={"valid": True}))
    ) as http:
        with pytest.raises(KeyRefused, match="Datadog site region"):
            await check_key(
                DATADOG_APP,
                http,
                "good-api-key",
                {"region": "mars1"},
                {"application_key": "good-app-key"},
            )

    def fail_transport(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_transport)) as http:
        with pytest.raises(KeyRefused, match="did not answer"):
            await check_key(
                DATADOG_APP,
                http,
                "good-api-key",
                {"region": "us1"},
                {"application_key": "good-app-key"},
            )


@pytest.mark.anyio
async def test_read_operations_encode_query_and_json_bodies() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await api_apps.run(
            DATADOG_APP,
            http,
            "k1",
            "search_logs",
            {
                "filter": {"query": "service:api status:error", "from": "now-15m", "to": "now"},
                "sort": "-timestamp",
                "page": {"limit": 25},
            },
            settings={"region": "us1"},
            secrets={"application_key": "a1"},
        )
        await api_apps.run(
            DATADOG_APP,
            http,
            "k1",
            "list_incidents",
            {"page": {"size": 10, "offset": 20}},
            settings={"region": "us1"},
            secrets={"application_key": "a1"},
        )
        await api_apps.run(
            DATADOG_APP,
            http,
            "k1",
            "query_metrics",
            {"from": 1700000000, "to": 1700003600, "query": "avg:system.cpu.user{*}"},
            settings={"region": "us3"},
            secrets={"application_key": "a1"},
        )

    assert seen[0].method == "POST"
    assert seen[0].url == httpx.URL("https://api.datadoghq.com/api/v2/logs/events/search")
    assert json.loads(seen[0].content) == {
        "filter": {"query": "service:api status:error", "from": "now-15m", "to": "now"},
        "sort": "-timestamp",
        "page": {"limit": 25},
    }
    assert seen[1].method == "GET"
    assert seen[1].url == httpx.URL(
        "https://api.datadoghq.com/api/v2/incidents?page%5Bsize%5D=10&page%5Boffset%5D=20"
    )
    assert seen[2].method == "GET"
    assert seen[2].url.host == "api.us3.datadoghq.com"
    assert seen[2].url.path == "/api/v1/query"
    assert seen[2].url.params["from"] == "1700000000"
    assert seen[2].url.params["to"] == "1700003600"
    assert seen[2].url.params["query"] == "avg:system.cpu.user{*}"


@pytest.mark.anyio
async def test_write_operations_encode_path_and_json_bodies() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await api_apps.run(
            DATADOG_APP,
            http,
            "k1",
            "mute_monitor",
            {"monitor_id": 99, "scope": "host:web-1", "end": 1800000000},
            settings={"region": "us1"},
            secrets={"application_key": "a1"},
        )
        await api_apps.run(
            DATADOG_APP,
            http,
            "k1",
            "update_incident",
            {
                "incident_id": "inc-123",
                "data": {
                    "id": "inc-123",
                    "type": "incidents",
                    "attributes": {"title": "Mitigated API latency"},
                },
            },
            settings={"region": "us1"},
            secrets={"application_key": "a1"},
        )
        await api_apps.run(
            DATADOG_APP,
            http,
            "k1",
            "create_incident",
            {
                "data": {
                    "type": "incidents",
                    "attributes": {"title": "Checkout 5xx spike", "customer_impacted": True},
                }
            },
            settings={"region": "us3"},
            secrets={"application_key": "a1"},
        )
        await api_apps.run(
            DATADOG_APP,
            http,
            "k1",
            "unmute_monitor",
            {"monitor_id": 99, "all_scopes": True},
            settings={"region": "us3"},
            secrets={"application_key": "a1"},
        )

    assert seen[0].method == "POST"
    assert seen[0].url == httpx.URL("https://api.datadoghq.com/api/v1/monitor/99/mute")
    assert json.loads(seen[0].content) == {"scope": "host:web-1", "end": 1800000000}
    assert seen[1].method == "PATCH"
    assert seen[1].url == httpx.URL("https://api.datadoghq.com/api/v2/incidents/inc-123")
    assert json.loads(seen[1].content) == {
        "data": {
            "id": "inc-123",
            "type": "incidents",
            "attributes": {"title": "Mitigated API latency"},
        }
    }
    assert seen[2].method == "POST"
    assert seen[2].url == httpx.URL("https://api.us3.datadoghq.com/api/v2/incidents")
    assert json.loads(seen[2].content) == {
        "data": {
            "type": "incidents",
            "attributes": {"title": "Checkout 5xx spike", "customer_impacted": True},
        }
    }
    assert seen[3].method == "POST"
    assert seen[3].url == httpx.URL("https://api.us3.datadoghq.com/api/v1/monitor/99/unmute")
    assert json.loads(seen[3].content) == {"all_scopes": True}


@pytest.mark.anyio
async def test_schema_rejects_unknown_argument() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await api_apps.run(
                DATADOG_APP,
                http,
                "k1",
                "validate_keys",
                {"unexpected": True},
                settings={"region": "us1"},
                secrets={"application_key": "a1"},
            )

    assert exc.value.kind == "failed"
    assert called is False


def test_using_datadog_skill_present_and_well_formed() -> None:
    skill_path = Path(__file__).resolve().parents[2] / "skills" / "using-datadog" / "SKILL.md"
    text = skill_path.read_text(encoding="utf-8")
    assert "name: using-datadog" in text
    assert "requires_tools: [SearchAppActions, RunAppAction]" in text
    for region in ("us1", "us3", "us5", "eu1", "ap1"):
        assert region in text.lower()
