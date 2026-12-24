"""Cross-connector tests for Growth & Commerce export, byte caps, redirects, and refusal."""

from typing import Any

import httpx
import pytest

from atlas.apps_growth_connectors import GROWTH_CONNECTOR_APPS
from atlas.integrations import google_ads_api, google_analytics_api, meta_ads_api
from atlas.integrations.errors import ProviderError

pytestmark = pytest.mark.anyio

GA_TOKEN = "ya29.test_ga4_secret_access_token"
GADS_CREDS = ("ya29.test_gads_secret_access_token", "dev_tok_secret_value_98765")
META_TOKEN = "EAAB_test_meta_secret_token_99999"


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_growth_connector_apps_export_order() -> None:
    assert tuple(app.id for app in GROWTH_CONNECTOR_APPS) == (
        "shopify",
        "google_analytics",
        "google_search_console",
        "google_ads",
        "meta_ads",
    )


async def test_growth_connectors_enforce_2mb_response_cap() -> None:
    oversized = b'{"data":"' + (b"x" * (2 * 1024 * 1024 + 64)) + b'"}'

    def big_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized, headers={"content-type": "application/json"})

    async with _mock_client(big_handler) as http:
        with pytest.raises(ProviderError, match="byte limit"):
            await google_analytics_api.send(
                http, GA_TOKEN, "get_property", {}, {"property_id": "123"}
            )
        with pytest.raises(ProviderError, match="byte limit"):
            await google_ads_api.send(
                http, GADS_CREDS, "get_customer", {}, {"customer_id": "1234567890"}
            )
        with pytest.raises(ProviderError, match="byte limit"):
            await meta_ads_api.send(
                http, META_TOKEN, "get_ad_account", {}, {"ad_account_id": "act_123"}
            )


async def test_growth_connectors_block_redirects_and_unknown_actions() -> None:
    def redirect_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    async with _mock_client(redirect_handler) as http:
        with pytest.raises(ProviderError, match="redirected"):
            await google_analytics_api.send(
                http, GA_TOKEN, "get_property", {}, {"property_id": "123"}
            )
        with pytest.raises(ProviderError, match="redirected"):
            await meta_ads_api.send(
                http, META_TOKEN, "get_ad_account", {}, {"ad_account_id": "act_123"}
            )

        with pytest.raises(ProviderError) as ga_unknown:
            await google_analytics_api.send(
                http, GA_TOKEN, "delete_property", {}, {"property_id": "123"}
            )
        assert ga_unknown.value.kind == "not_allowed"

        with pytest.raises(ProviderError) as gads_unknown:
            await google_ads_api.send(
                http,
                GADS_CREDS,
                "delete_campaign",
                {"campaign_id": "111"},
                {"customer_id": "1234567890"},
            )
        assert gads_unknown.value.kind == "not_allowed"

        with pytest.raises(ProviderError) as meta_unknown:
            await meta_ads_api.send(
                http,
                META_TOKEN,
                "delete_campaign",
                {"campaign_id": "111"},
                {"ad_account_id": "act_123"},
            )
        assert meta_unknown.value.kind == "not_allowed"
