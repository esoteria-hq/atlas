"""Datadog connector definition and dual-key verification (API key + sealed Application Key)."""

import hashlib
from collections.abc import Mapping

import httpx

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused

_REGION_BASES: dict[str, str] = {
    "us1": "https://api.datadoghq.com",
    "us3": "https://api.us3.datadoghq.com",
    "us5": "https://api.us5.datadoghq.com",
    "eu1": "https://api.datadoghq.eu",
    "ap1": "https://api.ap1.datadoghq.com",
}

DATADOG_APP = App(
    id="datadog",
    name="Datadog",
    what="Monitors, logs, metrics, dashboards, SLOs, and incidents",
    shelf="code",
    route=ApiRoute(
        base="https://api.datadoghq.com",
        hosts=(
            "api.datadoghq.com",
            "api.us3.datadoghq.com",
            "api.us5.datadoghq.com",
            "api.datadoghq.eu",
            "api.ap1.datadoghq.com",
        ),
        region_bases=_REGION_BASES,
        auth="dd_api_key",
        bound_secret_headers={"DD-APPLICATION-KEY": "application_key"},
        response_bytes=2 * 1024 * 1024,
        withheld=("api_key", "application_key", "key"),
    ),
    connects_by="key",
    reads="your Datadog monitors, logs, metrics, dashboards, incidents, SLOs, and service catalog",
    may_change="Monitor mutes and Datadog incidents you ask Atlas to change, only on your yes",
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In Datadog, open Organization Settings, then API Keys, and copy an API key. "
            "Create an Application Key in Organization Settings -> Application Keys with read "
            "scopes for monitors, logs, metrics, and incidents, and choose your Datadog site."
        ),
        link="https://docs.datadoghq.com/account_management/api-app-keys/",
    ),
    settings=(
        AppSetting(
            "region",
            "Datadog site",
            "Your Datadog site region (US1, US3, US5, EU1, or AP1).",
            "choice",
            "with_key",
            default="us1",
            choices=(
                ("us1", "US1 (datadoghq.com)"),
                ("us3", "US3 (us3.datadoghq.com)"),
                ("us5", "US5 (us5.datadoghq.com)"),
                ("eu1", "EU1 (datadoghq.eu)"),
                ("ap1", "AP1 (ap1.datadoghq.com)"),
            ),
            identity=True,
        ),
        AppSetting(
            "application_key",
            "Application Key",
            "Create an Application Key in Organization Settings -> Application Keys with read "
            "scopes for monitors, logs, metrics, and incidents.",
            "text",
            "with_key",
            secret=True,
        ),
    ),
    key_check=KeyCheck("validate_keys"),
    free=(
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
    ),
    changes=(
        "mute_monitor",
        "unmute_monitor",
        "create_incident",
        "update_incident",
    ),
    caps=(
        Cap("list_monitors", "page_size", 100),
        Cap("list_slos", "limit", 100),
    ),
    only_listed=True,
)


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str],
) -> KeyAccount:
    """Verify both the Datadog API key and sealed Application Key against the selected site."""
    from atlas.integrations import api_apps

    region = settings.get("region", "us1").strip().lower() or "us1"
    if region not in _REGION_BASES:
        raise KeyRefused(
            "Choose a valid Datadog site region (US1, US3, US5, EU1, or AP1) and try again."
        )
    app_key = secrets.get("application_key", "").strip()
    if not app_key:
        raise KeyRefused(
            "Paste your Datadog Application Key alongside your API key, then try again."
        )

    effective_settings = {**settings, "region": region}
    effective_secrets = {**secrets, "application_key": app_key}

    try:
        validation = await api_apps.run(
            app, http, key, "validate_keys", {}, effective_settings, effective_secrets
        )
    except ProviderError as error:
        raise _api_key_refusal(region, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused("Datadog did not answer. Nothing was stored; try again.") from error

    if validation.get("valid") is not True:
        raise KeyRefused(
            f"Datadog rejected that API key for {region.upper()}. "
            "Check the key and Datadog site, then try again."
        )

    # /api/v1/validate only checks DD-API-KEY, so probe monitors to verify DD-APPLICATION-KEY.
    try:
        await api_apps.run(
            app,
            http,
            key,
            "list_monitors",
            {"page_size": 1},
            effective_settings,
            effective_secrets,
        )
    except ProviderError as error:
        raise _app_key_refusal(error) from error
    except httpx.HTTPError as error:
        raise KeyRefused(
            "Datadog did not answer while verifying your Application Key. "
            "Nothing was stored; try again."
        ) from error

    key_id = hashlib.sha256(key.strip().encode()).hexdigest()
    fingerprint = hashlib.sha256(f"{region}:{key_id}".encode()).hexdigest()[:12]
    return KeyAccount(
        key=f"{region}:{fingerprint}",
        name=f"Datadog ({region.upper()})",
    )


def _api_key_refusal(region: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Datadog rejected that API key for {region.upper()}. "
            "Check the key and Datadog site, then try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Datadog is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Datadog could not verify that API key: {error}")


def _app_key_refusal(error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            "Datadog accepted your API key, but rejected the Application Key. "
            "Check that the Application Key is valid and has read scopes, then try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Datadog is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Datadog could not verify your Application Key: {error}")
