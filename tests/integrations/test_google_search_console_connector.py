"""Tests for the read-only Google Search Console connector and catalogue."""

import json
from typing import Any, cast
from urllib.parse import quote

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.apps_growth_connectors import GOOGLE_SEARCH_CONSOLE_APP
from atlas.integrations import api_apps, google_search_console_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools.app_rules import how_it_runs

pytestmark = pytest.mark.anyio

GSC_TOKEN = "ya29.test_gsc_secret_access_token"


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
            "project_id": "atlas-gsc-test",
            "private_key_id": "gsc-key-123",
            "private_key": pem,
            "client_email": "gsc-reader@atlas-gsc-test.iam.gserviceaccount.com",
            "token_uri": token_uri,
        }
    )


def test_gsc_app_and_catalogue_strictly_readonly() -> None:
    assert GOOGLE_SEARCH_CONSOLE_APP.id == "google_search_console"
    assert GOOGLE_SEARCH_CONSOLE_APP.connects_by == "key"
    assert GOOGLE_SEARCH_CONSOLE_APP.only_listed is True
    assert GOOGLE_SEARCH_CONSOLE_APP.may_change is None
    assert GOOGLE_SEARCH_CONSOLE_APP.changes == ()
    assert isinstance(GOOGLE_SEARCH_CONSOLE_APP.route, ApiRoute)
    assert GOOGLE_SEARCH_CONSOLE_APP.route.hosts == ("searchconsole.googleapis.com",)
    assert GOOGLE_SEARCH_CONSOLE_APP.key_check == KeyCheck("list_sites", account=())

    expected = {
        "list_sites",
        "get_site",
        "query_search_analytics",
        "list_sitemaps",
        "get_sitemap",
        "inspect_url",
    }
    methods = api_apps.methods(GOOGLE_SEARCH_CONSOLE_APP)
    assert set(methods) == expected
    assert {a.id for a in api_apps.actions(GOOGLE_SEARCH_CONSOLE_APP)} == expected
    assert set(GOOGLE_SEARCH_CONSOLE_APP.free) == expected
    for op in expected:
        assert methods[op].reads is True, op
        assert how_it_runs(GOOGLE_SEARCH_CONSOLE_APP, op) == "reads", op
        assert api_apps.has_input_schema(GOOGLE_SEARCH_CONSOLE_APP, op), op
        schema = methods[op].input_schema
        assert schema is not None and schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(schema)
    assert how_it_runs(GOOGLE_SEARCH_CONSOLE_APP, "delete_site") == "never"
    assert how_it_runs(GOOGLE_SEARCH_CONSOLE_APP, "submit_sitemap") == "never"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("sc-domain:example.com", "sc-domain:example.com"),
        ("  SC-DOMAIN:Sub.Example.COM  ", "sc-domain:sub.example.com"),
        ("https://example.com/", "https://example.com/"),
        ("https://example.com/blog/", "https://example.com/blog/"),
        ("http://legacy.example.org/", "http://legacy.example.org/"),
    ],
)
def test_gsc_site_url_normalization(raw: str, expected: str) -> None:
    assert google_search_console_api.normalize_site_url(raw) == expected


@pytest.mark.parametrize(
    "bad_site",
    [
        "",
        "   ",
        "example.com",
        "ftp://example.com/",
        "sc-domain:",
        "sc-domain:example.com/path",
        "sc-domain:https://example.com",
        "https://user:pass@example.com/",
        "https://example.com/?q=1",
        "https://example.com/#frag",
        "https://example.com/../secret",
        "https://example.com/\r\nX-Inject: 1",
        "javascript:alert(1)",
    ],
)
async def test_gsc_rejects_invalid_site_url_before_network(bad_site: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError):
            await google_search_console_api.send(
                http, GSC_TOKEN, "get_site", {}, {"site_url": bad_site}
            )
        if bad_site.strip():
            with pytest.raises(KeyRefused):
                await google_search_console_api.check_key(
                    GOOGLE_SEARCH_CONSOLE_APP, http, GSC_TOKEN, {"site_url": bad_site}
                )
    assert called is False


async def test_gsc_all_read_operations_and_url_encoding() -> None:
    seen: list[httpx.Request] = []
    site_url = "https://example.com/"
    encoded_site = quote(site_url, safe="")
    domain_site = "sc-domain:example.com"
    encoded_domain = quote(domain_site, safe="")
    feedpath = "https://example.com/sitemap.xml"
    encoded_feed = quote(feedpath, safe="")

    routes: dict[tuple[str, str], dict[str, Any]] = {
        ("GET", "/webmasters/v3/sites"): {
            "siteEntry": [{"siteUrl": site_url, "permissionLevel": "siteOwner"}]
        },
        ("GET", f"/webmasters/v3/sites/{encoded_site}"): {
            "siteUrl": site_url,
            "permissionLevel": "siteOwner",
        },
        ("POST", f"/webmasters/v3/sites/{encoded_domain}/searchAnalytics/query"): {
            "rows": [{"keys": ["atlas"], "clicks": 42, "impressions": 400}]
        },
        ("GET", f"/webmasters/v3/sites/{encoded_site}/sitemaps"): {"sitemap": [{"path": feedpath}]},
        ("GET", f"/webmasters/v3/sites/{encoded_site}/sitemaps/{encoded_feed}"): {
            "path": feedpath,
            "isPending": False,
        },
        ("POST", "/v1/urlInspection/index:inspect"): {
            "inspectionResult": {"indexStatusResult": {"verdict": "PASS"}}
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.url.host == "searchconsole.googleapis.com"
        raw_path = request.url.raw_path.decode("ascii").split("?", 1)[0]
        payload = routes.get((request.method, raw_path))
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {raw_path} ({request.url})")
        return httpx.Response(200, json=payload)

    settings = {"site_url": site_url}
    async with _mock_client(handler) as http:
        account = await google_search_console_api.check_key(
            GOOGLE_SEARCH_CONSOLE_APP, http, GSC_TOKEN, {}
        )
        assert account == KeyAccount(key=site_url, name=site_url)

        listed = await google_search_console_api.send(http, GSC_TOKEN, "list_sites", {}, {})
        assert listed.json()["siteEntry"][0]["siteUrl"] == site_url

        site = await google_search_console_api.send(http, GSC_TOKEN, "get_site", {}, settings)
        assert site.json()["permissionLevel"] == "siteOwner"

        analytics = await google_search_console_api.send(
            http,
            GSC_TOKEN,
            "query_search_analytics",
            {
                "siteUrl": domain_site,
                "startDate": "2026-12-01",
                "endDate": "2026-12-20",
                "dimensions": ["query"],
                "rowLimit": 100,
            },
            settings,
        )
        assert analytics.json()["rows"][0]["clicks"] == 42

        sitemaps = await google_search_console_api.send(
            http, GSC_TOKEN, "list_sitemaps", {}, settings
        )
        assert sitemaps.json()["sitemap"][0]["path"] == feedpath

        sitemap = await google_search_console_api.send(
            http, GSC_TOKEN, "get_sitemap", {"feedpath": feedpath}, settings
        )
        assert sitemap.json()["isPending"] is False

        inspected = await google_search_console_api.send(
            http,
            GSC_TOKEN,
            "inspect_url",
            {"inspectionUrl": "https://example.com/pricing", "languageCode": "en-US"},
            settings,
        )
        assert inspected.json()["inspectionResult"]["indexStatusResult"]["verdict"] == "PASS"

    for req in seen:
        assert req.headers["authorization"] == f"Bearer {GSC_TOKEN}"


async def test_gsc_enforces_row_limit_and_rejects_unlisted_action() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("No network call expected for invalid arguments")

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as over_limit:
            await google_search_console_api.send(
                http,
                GSC_TOKEN,
                "query_search_analytics",
                {"startDate": "2026-12-01", "endDate": "2026-12-20", "rowLimit": 25001},
                {"site_url": "sc-domain:example.com"},
            )
        assert over_limit.value.kind == "failed"

        with pytest.raises(ProviderError) as unlisted:
            await google_search_console_api.send(
                http, GSC_TOKEN, "delete_site", {}, {"site_url": "sc-domain:example.com"}
            )
        assert unlisted.value.kind == "not_allowed"


async def test_gsc_service_account_json_exchanges_token_and_rejects_evil_token_uri() -> None:
    sa_json = _service_account_json()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url == httpx.URL("https://oauth2.googleapis.com/token"):
            return httpx.Response(
                200, json={"access_token": "minted_gsc_bearer", "expires_in": 3600}
            )
        if request.url == httpx.URL("https://searchconsole.googleapis.com/webmasters/v3/sites"):
            assert request.headers["authorization"] == "Bearer minted_gsc_bearer"
            return httpx.Response(200, json={"siteEntry": []})
        raise AssertionError(f"Unexpected {request.url}")

    async with _mock_client(handler) as http:
        resp = await google_search_console_api.send(http, sa_json, "list_sites", {}, {})
    assert resp.json() == {"siteEntry": []}
    assert len(seen) == 2

    evil_sa = _service_account_json(token_uri="https://evil.example.com/steal")
    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await google_search_console_api.send(http, evil_sa, "list_sites", {}, {})
    assert exc.value.kind == "needs_reconnect"


@pytest.mark.parametrize(
    ("status", "expected_kind"),
    [(401, "token_refused"), (403, "not_allowed"), (404, "not_found"), (429, "rate_limited")],
)
async def test_gsc_error_mapping_and_redaction(status: int, expected_kind: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": f"Bad token {GSC_TOKEN}"}})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await google_search_console_api.send(http, GSC_TOKEN, "list_sites", {}, {})
    assert exc.value.kind == expected_kind
    assert GSC_TOKEN not in str(exc.value)
    assert GSC_TOKEN not in exc.value.said
