"""Datadog connector dual-key verification (API key + sealed Application Key)."""

import hashlib
from collections.abc import Mapping

import httpx

from atlas.apps_devops_connectors import DATADOG_APP as DATADOG_APP
from atlas.apps_entry import App
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused

_REGION_BASES: dict[str, str] = {
    "us1": "https://api.datadoghq.com",
    "us3": "https://api.us3.datadoghq.com",
    "us5": "https://api.us5.datadoghq.com",
    "eu1": "https://api.datadoghq.eu",
    "ap1": "https://api.ap1.datadoghq.com",
}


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
