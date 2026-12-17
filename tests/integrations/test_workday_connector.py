"""Tests for the strictly read-only Workday REST API connector, catalogue, and SSRF validation."""

from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.apps_workplace_connectors import WORKDAY_APP, WORKPLACE_CONNECTOR_APPS
from atlas.integrations import api_apps, workday_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

TOKEN = "wd_bearer_secret_token_zyx987654"
HOST = "wd2-impl-services1.workday.com"
TENANT = "acme_prod"
SETTINGS = {"host": HOST, "tenant": TENANT}

EXPECTED_READS = (
    "get_current_worker",
    "list_workers",
    "get_worker",
    "list_time_off_entries",
    "list_organizations",
    "list_job_requisitions",
)


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_workday_app_metadata_catalogue_strictly_readonly() -> None:
    assert WORKDAY_APP in WORKPLACE_CONNECTOR_APPS
    assert WORKDAY_APP.id == "workday"
    assert WORKDAY_APP.name == "Workday"
    assert WORKDAY_APP.shelf == "automation"
    assert WORKDAY_APP.connects_by == "key"
    assert WORKDAY_APP.may_change is None
    assert WORKDAY_APP.changes == ()
    assert WORKDAY_APP.seen_by_others == ()
    assert WORKDAY_APP.only_listed is True
    assert WORKDAY_APP.key_help is not None
    assert WORKDAY_APP.key_check == KeyCheck("get_current_worker", account=("id",))

    assert isinstance(WORKDAY_APP.route, ApiRoute)
    assert WORKDAY_APP.route.base == "https://workday.com"
    assert WORKDAY_APP.route.hosts == ("workday.com", "myworkday.com")
    assert WORKDAY_APP.route.auth == "bearer"
    assert WORKDAY_APP.route.response_bytes == 2 * 1024 * 1024
    assert {
        "access_token",
        "refresh_token",
        "token",
        "authorization",
        "ssn",
        "national_id",
    }.issubset(set(WORKDAY_APP.route.withheld))

    settings_by_id = {s.id: s for s in WORKDAY_APP.settings}
    assert set(settings_by_id) == {"host", "tenant"}
    for setting_id in ("host", "tenant"):
        assert settings_by_id[setting_id].identity is True
        assert settings_by_id[setting_id].secret is False
        assert settings_by_id[setting_id].asked == "with_key"

    actions = api_apps.actions(WORKDAY_APP)
    methods = api_apps.methods(WORKDAY_APP)
    assert set(methods) == set(EXPECTED_READS)
    assert {action.id for action in actions} == set(EXPECTED_READS)
    assert set(WORKDAY_APP.free) == set(EXPECTED_READS)

    for action_id in EXPECTED_READS:
        method = methods[action_id]
        assert method.reads is True, action_id
        assert method.http_method == "GET", action_id
        assert how_it_runs(WORKDAY_APP, action_id) == "reads", action_id
        assert api_apps.has_input_schema(WORKDAY_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    assert how_it_runs(WORKDAY_APP, "update_worker") == "never"
    assert how_it_runs(WORKDAY_APP, "request_time_off") == "never"

    for capped_op in (
        "list_workers",
        "list_time_off_entries",
        "list_organizations",
        "list_job_requisitions",
    ):
        schema = methods[capped_op].input_schema
        assert schema is not None
        assert capped(WORKDAY_APP, capped_op, {"limit": 500}, schema["properties"]) == {
            "limit": 100
        }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("wd2-impl-services1.workday.com", "wd2-impl-services1.workday.com"),
        ("  WD5-SERVICES1.MYWORKDAY.COM  ", "wd5-services1.myworkday.com"),
        ("a.workday.com", "a.workday.com"),
        ("a1.myworkday.com", "a1.myworkday.com"),
    ],
)
def test_validate_host_accepts_valid_workday_hosts(raw: str, expected: str) -> None:
    assert workday_api.validate_host(raw) == expected


@pytest.mark.parametrize(
    "bad_host",
    [
        "",
        "   ",
        "https://wd2-impl-services1.workday.com",
        "http://wd2-impl-services1.workday.com",
        "wd2-impl-services1.workday.com/ccx",
        "wd2-impl-services1.workday.com:443",
        "wd2-impl-services1.workday.com?foo=1",
        "wd2-impl-services1.workday.com#frag",
        "sub.wd2-impl-services1.workday.com",
        "workday.com",
        "myworkday.com",
        ".workday.com",
        "-wd2.workday.com",
        "wd2-.workday.com",
        "wd2_impl.workday.com",
        "evil.com",
        "wd2.notworkday.com",
        "wd2@evil.com.workday.com",
        "169.254.169.254",
        "a" * 64 + ".workday.com",
        "wd2.workday.com\r\nX-Inject: 1",
    ],
)
async def test_ssrf_invalid_workday_host_rejected_before_network(bad_host: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"id": "w_1"})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await workday_api.send(
                http, TOKEN, "get_current_worker", {}, {"host": bad_host, "tenant": TENANT}
            )
        assert exc.value.kind == "needs_reconnect"

        with pytest.raises(KeyRefused):
            await workday_api.check_key(
                WORKDAY_APP, http, TOKEN, {"host": bad_host, "tenant": TENANT}
            )

    assert called is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("acme_prod", "acme_prod"),
        ("  Acme-Sandbox-1  ", "Acme-Sandbox-1"),
        ("A", "A"),
    ],
)
def test_validate_tenant_accepts_valid_slugs(raw: str, expected: str) -> None:
    assert workday_api.validate_tenant(raw) == expected


@pytest.mark.parametrize(
    "bad_tenant",
    [
        "",
        "   ",
        "../other",
        "acme/evil",
        "acme?foo=1",
        "acme#frag",
        "-acme",
        "_acme",
        "acme.corp",
        "acme prod",
        "a" * 65,
        "acme\r\nX-Inject: 1",
    ],
)
async def test_workday_rejects_invalid_tenant_before_network(bad_tenant: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"id": "w_1"})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await workday_api.send(
                http, TOKEN, "get_current_worker", {}, {"host": HOST, "tenant": bad_tenant}
            )
        assert exc.value.kind == "needs_reconnect"

        with pytest.raises(KeyRefused):
            await workday_api.check_key(
                WORKDAY_APP, http, TOKEN, {"host": HOST, "tenant": bad_tenant}
            )

    assert called is False


async def test_workday_all_read_operations_route_to_validated_host_and_tenant() -> None:
    seen: list[httpx.Request] = []
    worker_id = "3aa5550b7fe348b98d7b5741afc65534"
    routes: dict[str, dict[str, Any]] = {
        f"/ccx/api/common/v1/{TENANT}/workers/me": {
            "id": worker_id,
            "descriptor": "Katherine Johnson",
            "primaryWorkEmail": "katherine@acme.com",
        },
        f"/ccx/api/common/v1/{TENANT}/workers": {
            "total": 1,
            "data": [{"id": worker_id, "descriptor": "Katherine Johnson"}],
        },
        f"/ccx/api/common/v1/{TENANT}/workers/{worker_id}": {
            "id": worker_id,
            "descriptor": "Katherine Johnson",
        },
        f"/ccx/api/absenceManagement/v1/{TENANT}/timeOffEntries": {
            "total": 1,
            "data": [{"id": "to_1", "date": "2026-05-01"}],
        },
        f"/ccx/api/absenceManagement/v1/{TENANT}/workers/{worker_id}/timeOffEntries": {
            "total": 1,
            "data": [{"id": "to_2", "date": "2026-05-02"}],
        },
        f"/ccx/api/staffing/v6/{TENANT}/organizations": {
            "total": 1,
            "data": [{"id": "org_1", "descriptor": "Engineering"}],
        },
        f"/ccx/api/recruiting/v3/{TENANT}/jobRequisitions": {
            "total": 1,
            "data": [{"id": "req_1", "descriptor": "Staff Engineer"}],
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = routes.get(request.url.path)
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    async with _mock_client(handler) as http:
        assert (await workday_api.send(http, TOKEN, "get_current_worker", {}, SETTINGS)).json()[
            "id"
        ] == worker_id
        assert (
            await workday_api.send(
                http, TOKEN, "list_workers", {"limit": 25, "search": "Katherine"}, SETTINGS
            )
        ).json()["data"][0]["id"] == worker_id
        assert (
            await workday_api.send(http, TOKEN, "get_worker", {"worker_id": worker_id}, SETTINGS)
        ).json()["descriptor"] == "Katherine Johnson"
        assert (
            await workday_api.send(
                http,
                TOKEN,
                "list_time_off_entries",
                {"from": "2026-05-01", "to": "2026-05-31", "limit": 50},
                SETTINGS,
            )
        ).json()["data"][0]["id"] == "to_1"
        assert (
            await workday_api.send(
                http,
                TOKEN,
                "list_time_off_entries",
                {"worker_id": worker_id, "limit": 10},
                SETTINGS,
            )
        ).json()["data"][0]["id"] == "to_2"
        assert (
            await workday_api.send(
                http, TOKEN, "list_organizations", {"search": "Eng", "limit": 20}, SETTINGS
            )
        ).json()["data"][0]["id"] == "org_1"
        assert (
            await workday_api.send(
                http, TOKEN, "list_job_requisitions", {"status": "Open", "limit": 15}, SETTINGS
            )
        ).json()["data"][0]["id"] == "req_1"

    assert len(seen) == 7
    for req in seen:
        assert req.method == "GET"
        assert req.url.scheme == "https"
        assert req.url.host == HOST
        assert req.headers["authorization"] == f"Bearer {TOKEN}"


async def test_workday_rejects_bad_worker_id_and_write_actions_before_network() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as bad_id:
            await workday_api.send(
                http, TOKEN, "get_worker", {"worker_id": "../other/workers"}, SETTINGS
            )
        assert bad_id.value.kind == "failed"

        with pytest.raises(ProviderError) as write_exc:
            await workday_api.send(http, TOKEN, "update_worker", {"worker_id": "w_1"}, SETTINGS)
        assert write_exc.value.kind == "not_allowed"

    assert called is False


async def test_workday_check_key_succeeds_and_refuses_bad_token() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL(
            f"https://wd5-services1.myworkday.com/ccx/api/common/v1/{TENANT}/workers/me"
        )
        return httpx.Response(
            200,
            json={
                "id": "wid_777",
                "descriptor": "Katherine Johnson",
                "primaryWorkEmail": "katherine@acme.com",
            },
        )

    async with _mock_client(ok_handler) as http:
        account = await workday_api.check_key(
            WORKDAY_APP,
            http,
            TOKEN,
            {"host": "WD5-SERVICES1.MYWORKDAY.COM", "tenant": TENANT},
        )
    assert account == KeyAccount(
        key=f"wd5-services1.myworkday.com:{TENANT}:wid_777",
        name="Katherine Johnson",
        address="katherine@acme.com",
    )

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": f"Invalid bearer token {TOKEN}"})

    async with _mock_client(bad_handler) as http:
        with pytest.raises(KeyRefused) as refused:
            await workday_api.check_key(WORKDAY_APP, http, TOKEN, SETTINGS)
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
async def test_workday_error_mapping_and_token_redaction(status: int, expected_kind: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        headers = {"Retry-After": "20"} if status == 429 else {}
        return httpx.Response(
            status,
            headers=headers,
            json={"errors": [{"error": f"Workday refused token {TOKEN}"}]},
        )

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await workday_api.send(http, TOKEN, "get_current_worker", {}, SETTINGS)

    assert exc.value.kind == expected_kind
    assert exc.value.status == status
    assert TOKEN not in str(exc.value)
    assert TOKEN not in exc.value.said
    if status == 429:
        assert exc.value.retry_after == 20.0


async def test_workday_response_exceeding_2mb_is_rejected() -> None:
    oversized = b'{"data":"' + (b"x" * (2 * 1024 * 1024 + 64)) + b'"}'

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized, headers={"content-type": "application/json"})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError, match="byte limit"):
            await workday_api.send(http, TOKEN, "list_workers", {}, SETTINGS)
