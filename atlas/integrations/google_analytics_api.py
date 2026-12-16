"""Strictly read-only Google Analytics 4 (GA4) connector supporting Bearer or Service Account."""

import base64
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlencode, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from atlas.apps_entry import App
from atlas.apps_growth_connectors import GOOGLE_ANALYTICS_APP as GOOGLE_ANALYTICS_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, dict[str, str | int], Json | None]
type _RequestBuilder = Callable[[Json, str], _BuiltRequest]

__all__ = ["GOOGLE_ANALYTICS_APP", "check_key", "normalize_property_id", "send"]

_DATA_BASE = "https://analyticsdata.googleapis.com"
_ADMIN_BASE = "https://analyticsadmin.googleapis.com"
_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
_ALLOWED_HOSTS: frozenset[str] = frozenset(
    {"analyticsdata.googleapis.com", "analyticsadmin.googleapis.com"}
)
_GA_SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_PROPERTY_ID = re.compile(r"^(?:properties/)?(\d{1,20})$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_REPORT_FIELDS = (
    "dateRanges",
    "metrics",
    "dimensions",
    "dimensionFilter",
    "metricFilter",
    "orderBys",
    "limit",
    "offset",
    "currencyCode",
    "keepEmptyRows",
    "returnPropertyQuota",
)
_REALTIME_FIELDS = (
    "metrics",
    "dimensions",
    "dimensionFilter",
    "metricFilter",
    "orderBys",
    "limit",
    "minuteRanges",
    "returnPropertyQuota",
)


@dataclass(frozen=True)
class _ServiceAccount:
    client_email: str
    private_key_pem: str
    private_key_id: str | None


def normalize_property_id(raw: str) -> str:
    """Validate and normalize a GA4 property ID (`123456789` or `properties/123456789`)."""
    candidate = raw.strip()
    match = _PROPERTY_ID.fullmatch(candidate)
    if not match or _CONTROL_CHARS.search(candidate):
        raise ProviderError(
            "needs_reconnect",
            "Enter a valid numeric GA4 Property ID"
            " (for example 123456789 or properties/123456789).",
        )
    return match[1]


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Run one read-only GA4 Data or Admin API operation with strict property ID validation."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError(
            "not_allowed", f"This Google Analytics operation is not supported: {action}."
        )

    prop_id = _effective_property_id(action, arguments, settings)
    bearer, secret_values = await _resolve_bearer(http, access_token)
    http_method, url, params, body = builder(arguments, prop_id)

    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in _ALLOWED_HOSTS or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not a Google Analytics API host; Atlas sent nothing.",
        )

    headers = {"Authorization": f"Bearer {bearer}", "Accept": "application/json"}
    content: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        content = json.dumps(body).encode("utf-8")

    response = await api_responses.bounded_request(
        http,
        http_method,
        url,
        params=httpx.QueryParams(params) if params else None,
        headers=headers,
        content=content,
        maximum=_MAX_RESPONSE_BYTES,
    )
    if response.is_error:
        raise _error_from_response(response, secret_values=secret_values)
    return response


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify the GA4 Bearer token or Service Account JSON against the configured property."""
    del app, secrets
    try:
        prop_id = normalize_property_id(settings.get("property_id", ""))
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    try:
        response = await send(http, key, "get_property", {}, {**settings, "property_id": prop_id})
    except ProviderError as error:
        raise _key_refusal(prop_id, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused(
            "Google Analytics did not answer. Nothing was stored; try again."
        ) from error

    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Google Analytics returned an unreadable property response.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Google Analytics returned an unreadable property response.")
    display_name = cast(Json, payload).get("displayName")
    return KeyAccount(
        key=f"properties/{prop_id}",
        name=(
            display_name.strip()
            if isinstance(display_name, str) and display_name.strip()
            else f"GA4 {prop_id}"
        ),
    )


def _effective_property_id(action: str, arguments: Json, settings: Mapping[str, str] | None) -> str:
    raw_prop = arguments.get("property_id")
    if raw_prop is not None:
        return normalize_property_id(str(raw_prop))
    if action == "list_account_summaries":
        return ""
    return normalize_property_id((settings or {}).get("property_id", ""))


def _list_account_summaries(arguments: Json, _prop_id: str) -> _BuiltRequest:
    return "GET", f"{_ADMIN_BASE}/v1beta/accountSummaries", _paging_query(arguments), None


def _get_property(_arguments: Json, prop_id: str) -> _BuiltRequest:
    return "GET", f"{_ADMIN_BASE}/v1beta/properties/{prop_id}", {}, None


def _get_metadata(_arguments: Json, prop_id: str) -> _BuiltRequest:
    return "GET", f"{_DATA_BASE}/v1beta/properties/{prop_id}/metadata", {}, None


def _list_key_events(arguments: Json, prop_id: str) -> _BuiltRequest:
    return (
        "GET",
        f"{_ADMIN_BASE}/v1beta/properties/{prop_id}/keyEvents",
        _paging_query(arguments),
        None,
    )


def _run_report(arguments: Json, prop_id: str) -> _BuiltRequest:
    return (
        "POST",
        f"{_DATA_BASE}/v1beta/properties/{prop_id}:runReport",
        {},
        _report_body(arguments, _REPORT_FIELDS),
    )


def _run_realtime_report(arguments: Json, prop_id: str) -> _BuiltRequest:
    return (
        "POST",
        f"{_DATA_BASE}/v1beta/properties/{prop_id}:runRealtimeReport",
        {},
        _report_body(arguments, _REALTIME_FIELDS),
    )


_BUILDERS: dict[str, _RequestBuilder] = {
    "list_account_summaries": _list_account_summaries,
    "get_property": _get_property,
    "run_report": _run_report,
    "run_realtime_report": _run_realtime_report,
    "get_metadata": _get_metadata,
    "list_key_events": _list_key_events,
}


def _paging_query(arguments: Json) -> dict[str, str | int]:
    query: dict[str, str | int] = {}
    if arguments.get("pageSize") is not None:
        raw_size = arguments["pageSize"]
        if (
            isinstance(raw_size, bool)
            or not isinstance(raw_size, int)
            or not (1 <= raw_size <= 200)
        ):
            raise ProviderError("failed", "pageSize must be an integer between 1 and 200.")
        query["pageSize"] = raw_size
    if arguments.get("pageToken") is not None:
        token = str(arguments["pageToken"])
        if _CONTROL_CHARS.search(token):
            raise ProviderError("failed", "Invalid pageToken.")
        query["pageToken"] = token
    return query


def _report_body(arguments: Json, allowed_fields: tuple[str, ...]) -> Json:
    return {field: arguments[field] for field in allowed_fields if arguments.get(field) is not None}


async def _resolve_bearer(
    http: httpx.AsyncClient, raw_credential: str
) -> tuple[str, tuple[str, ...]]:
    trimmed = raw_credential.strip()
    if not trimmed:
        raise ProviderError(
            "needs_reconnect",
            "Connect Google Analytics again with a valid Bearer token or Service Account JSON.",
        )
    if not trimmed.startswith("{"):
        if _CONTROL_CHARS.search(trimmed):
            raise ProviderError(
                "needs_reconnect",
                "Connect Google Analytics again with a valid Bearer access token.",
            )
        return trimmed, (trimmed,)
    return await _exchange_service_account(http, trimmed)


def _parse_service_account(sa_json: str) -> _ServiceAccount:
    try:
        parsed: object = json.loads(sa_json)
    except ValueError as error:
        raise ProviderError(
            "needs_reconnect", "Google Analytics Service Account credential is not valid JSON."
        ) from error
    if not isinstance(parsed, dict):
        raise ProviderError(
            "needs_reconnect", "Google Analytics Service Account credential must be a JSON object."
        )
    data = cast(Json, parsed)
    if data.get("type") != "service_account":
        raise ProviderError(
            "needs_reconnect", "Google Analytics JSON credential must have type='service_account'."
        )
    client_email = data.get("client_email")
    private_key_pem = data.get("private_key")
    if not isinstance(client_email, str) or not client_email.strip():
        raise ProviderError("needs_reconnect", "Service Account JSON is missing client_email.")
    if not isinstance(private_key_pem, str) or not private_key_pem.strip():
        raise ProviderError("needs_reconnect", "Service Account JSON is missing private_key.")
    if (data.get("token_uri") or _OAUTH_TOKEN_URL) != _OAUTH_TOKEN_URL:
        raise ProviderError(
            "needs_reconnect",
            "Service Account token_uri must be https://oauth2.googleapis.com/token.",
        )
    key_id = data.get("private_key_id")
    return _ServiceAccount(
        client_email=client_email.strip(),
        private_key_pem=private_key_pem,
        private_key_id=key_id if isinstance(key_id, str) else None,
    )


def _parse_oauth_token(response: httpx.Response) -> str:
    try:
        token_payload: object = response.json()
    except ValueError as error:
        raise ProviderError("failed", "Google OAuth returned an invalid token response.") from error
    if not isinstance(token_payload, dict):
        raise ProviderError("failed", "Google OAuth returned an invalid token response.")
    minted = cast(Json, token_payload).get("access_token")
    if not isinstance(minted, str) or not minted.strip() or _CONTROL_CHARS.search(minted):
        raise ProviderError("token_refused", "Google OAuth did not return an access token.")
    return minted.strip()


async def _exchange_service_account(
    http: httpx.AsyncClient, sa_json: str
) -> tuple[str, tuple[str, ...]]:
    account = _parse_service_account(sa_json)
    assertion = _sign_jwt(account)
    form = urlencode(
        {
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        }
    ).encode("utf-8")
    response = await api_responses.bounded_request(
        http,
        "POST",
        _OAUTH_TOKEN_URL,
        params=None,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        content=form,
        maximum=256 * 1024,
    )
    secret_values = (sa_json, account.private_key_pem, assertion)
    if response.is_error:
        raise _error_from_response(response, secret_values=secret_values)
    minted = _parse_oauth_token(response)
    return minted, (*secret_values, minted)


def _sign_jwt(account: _ServiceAccount) -> str:
    try:
        loaded = serialization.load_pem_private_key(
            account.private_key_pem.encode("utf-8"), password=None
        )
    except ValueError as error:
        raise ProviderError(
            "needs_reconnect",
            "Service Account private_key is not a valid PEM RSA private key.",
        ) from error
    if not isinstance(loaded, rsa.RSAPrivateKey):
        raise ProviderError(
            "needs_reconnect",
            "Service Account private_key must be an RSA private key.",
        )
    now = int(time.time())  # noqa: TID251 - OAuth2 JWT iat/exp requires current Unix epoch
    header: Json = {"alg": "RS256", "typ": "JWT"}
    if account.private_key_id:
        header["kid"] = account.private_key_id
    claims: Json = {
        "iss": account.client_email,
        "scope": _GA_SCOPE,
        "aud": _OAUTH_TOKEN_URL,
        "iat": now,
        "exp": now + 3600,
    }
    signing_input = f"{_b64url(header)}.{_b64url(claims)}".encode("ascii")
    signature = loaded.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input.decode('ascii')}.{_b64url_bytes(signature)}"


def _b64url(obj: Json) -> str:
    raw = json.dumps(obj, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _b64url_bytes(raw)


def _b64url_bytes(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _scrub(text: str, secret_values: tuple[str, ...]) -> str:
    cleaned = text
    for secret in secret_values:
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return redact(cleaned)


def _error_from_response(
    response: httpx.Response, *, secret_values: tuple[str, ...]
) -> ProviderError:
    status = response.status_code
    said = _scrub(said_in(response), secret_values)
    words = (
        f"Google Analytics said: {said}"
        if said
        else f"Google Analytics answered with an error ({status})."
    )
    if status == 401:
        return ProviderError(
            "token_refused",
            "Google Analytics no longer accepts these credentials.",
            status=status,
            said=said,
        )
    if busy(response):
        asking = "Google Analytics says Atlas is asking too often." + (
            f" It said: {said}" if said else ""
        )
        return ProviderError(
            "rate_limited",
            asking,
            retry_after=retry_after(response),
            status=status,
            said=said,
        )
    if status == 403:
        return ProviderError("not_allowed", words, status=status, said=said)
    if status == 404:
        return ProviderError("not_found", words, status=status, said=said)
    return ProviderError("failed", words, status=status, said=said)


def _key_refusal(prop_id: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Google Analytics rejected those credentials for property {prop_id}."
            " Check your token or Service Account Viewer access, then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            f"Google Analytics could not find property {prop_id}."
            " Check your numeric Property ID and try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused(
            "Google Analytics is busy just now. Nothing was stored; try again in a minute."
        )
    return KeyRefused(f"Google Analytics could not verify those credentials: {error}")
