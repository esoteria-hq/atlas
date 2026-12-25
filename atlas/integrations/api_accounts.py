"""Verify product assets that a single generic key-identity read cannot establish."""

from collections.abc import Awaitable, Callable, Mapping
from typing import Any, cast

import httpx

from atlas.apps import App
from atlas.integrations import (
    api_apps,
    aws_api,
    bigquery_api,
    box_api,
    datadog_api,
    google_ads_api,
    google_analytics_api,
    google_search_console_api,
    instagram_api,
    mail_knowledge_api,
    meta_ads_api,
    mixpanel_api,
    plaid_api,
    shopify_api,
    snowflake_api,
    square_api,
    twilio_messaging,
    whatsapp_messaging,
    workday_api,
    zoom_api,
)
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused


async def bright_data(
    app: App, http: httpx.AsyncClient, key: str, settings: Mapping[str, str]
) -> KeyAccount:
    """Bind the returned customer and an active zone of the selected product without a scrape."""
    try:
        status = await api_apps.run(app, http, key, "get_account", {}, settings)
        customer = status.get("customer")
        if (
            not isinstance(customer, str)
            or not customer
            or len(customer) > 200
            or status.get("status") != "active"
            or status.get("can_make_requests") is not True
        ):
            raise KeyRefused(
                "Bright Data did not verify an active account able to make requests. "
                "Check its status and key permissions."
            )
        zones = await api_apps.run(app, http, key, "list_zones", {}, settings)
        match = [
            zone
            for item in zones.get("items", [])
            if isinstance(item, dict)
            and (zone := cast(dict[str, Any], item))
            and zone.get("name") == settings.get("zone")
            and zone.get("type") == settings.get("product")
            and zone.get("status") == "active"
        ]
        if len(match) != 1:
            raise KeyRefused(
                "Bright Data did not verify that active zone and product. Nothing was stored."
            )
        return KeyAccount(
            f"{status['customer']}:{settings['product']}:{settings['zone']}",
            f"{status['customer']} · {settings['zone']}",
        )
    except (ProviderError, httpx.HTTPError) as error:
        raise KeyRefused(
            f"Atlas could not verify the Bright Data account and zone: {error}"
        ) from error


type Check = Callable[[App, httpx.AsyncClient, str, Mapping[str, str]], Awaitable[KeyAccount]]
type SecretCheck = Callable[
    [App, httpx.AsyncClient, str, Mapping[str, str], Mapping[str, str]], Awaitable[KeyAccount]
]
CUSTOM_CHECKS: dict[str, Check] = {
    "bright_data": bright_data,
    "twilio": twilio_messaging.check_key,
    "glean": mail_knowledge_api.check_glean,
    "whatsapp_business": whatsapp_messaging.check_key,
}
CUSTOM_SECRET_CHECKS: dict[str, SecretCheck] = {
    "datadog": datadog_api.check_key,
    "aws": aws_api.check_key,
    "bigquery": bigquery_api.check_key,
    "snowflake": snowflake_api.check_key,
    "shopify": shopify_api.check_key,
    "google_analytics": google_analytics_api.check_key,
    "google_search_console": google_search_console_api.check_key,
    "google_ads": google_ads_api.check_key,
    "meta_ads": meta_ads_api.check_key,
    "square": square_api.check_key,
    "instagram": instagram_api.check_key,
    "plaid": plaid_api.check_key,
    "mixpanel": mixpanel_api.check_key,
    "box": box_api.check_key,
    "zoom": zoom_api.check_key,
    "workday": workday_api.check_key,
}
