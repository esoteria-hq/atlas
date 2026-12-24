"""Strictly read-only Google Search Console connector supporting Bearer or Service Account."""

import base64
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote, urlencode, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from atlas.apps_entry import App
from atlas.apps_growth_connectors import GOOGLE_SEARCH_CONSOLE_APP as GOOGLE_SEARCH_CONSOLE_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, dict[str, str | int], Json | None]
type _RequestBuilder = Callable[[Json, str], _BuiltRequest]

__all__ = ["GOOGLE_SEARCH_CONSOLE_APP", "check_key", "normalize_site_url", "send"]

_API_BASE = "https://searchconsole.googleapis.com"
_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
_ALLOWED_HOSTS: frozenset[str] = frozenset({"searchconsole.googleapis.com"})
_GSC_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_ROW_LIMIT = 25_000
_CONTROL_OR_SPACE = re.compile(r"[\x00-\x20\x7f]")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_DOMAIN = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)

_ANALYTICS_FIELDS = (
    "startDate",
    "endDate",
    "dimensions",
    "type",
    "dimensionFilterGroups",
    "aggregationType",
    "rowLimit",
    "startRow",
    "dataState",
)


@dataclass(frozen=True)
class _ServiceAccount:
    client_email: str
    private_key_pem: str
    private_key_id: str | None


def normalize_site_url(raw: str) -> str:
    """Validate and normalize a Search Console property (`sc-domain:example.com` or URL-prefix)."""
    candidate = raw.strip()
    if not candidate or _CONTROL_OR_SPACE.search(candidate):
        raise _invalid_site_error()
    if candidate.lower().startswith("sc-domain:"):
        domain = candidate[len("sc-domain:") :].lower()
        if not _DOMAIN.fullmatch(domain):
            raise _invalid_site_error()
        return f"sc-domain:{domain}"
    parts = urlsplit(candidate)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or not _DOMAIN.fullmatch(parts.hostname.lower())
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or ".." in parts.path.split("/")
    ):
        raise _invalid_site_error()
    return candidate


def _invalid_site_error() -> ProviderError:
    return ProviderError(
        "needs_reconnect",
        "Enter a valid Google Search Console property"
        " (for example https://example.com/ or sc-domain:example.com).",
    )


def _validate_http_url(raw: object, field: str) -> str:
    if not isinstance(raw, str):
        raise ProviderError("failed", f"{field} must be an http or https URL.")
    candidate = raw.strip()
    if not candidate or _CONTROL_OR_SPACE.search(candidate):
        raise ProviderError("failed", f"{field} must be an http or https URL.")
    parts = urlsplit(candidate)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or not _DOMAIN.fullmatch(parts.hostname.lower())
        or parts.username is not None
        or parts.password is not None
        or ".." in parts.path.split("/")
    ):
        raise ProviderError("failed", f"{field} must be a valid http or https URL.")
    return candidate


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Run one read-only Google Search Console API operation with strict site validation."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError(
            "not_allowed",
            f"This Google Search Console operation is not supported: {action}.",
        )

    site_url = _effective_site_url(action, arguments, settings)
    bearer, secret_values = await _resolve_bearer(http, access_token)
    http_method, url, params, body = builder(arguments, site_url)
    _check_destination_url(url)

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
    """Verify the Search Console Bearer token or Service Account JSON via `list_sites`."""
    del app, secrets
    raw_site = settings.get("site_url", "").strip()
    configured_site = ""
    if raw_site:
        try:
            configured_site = normalize_site_url(raw_site)
        except ProviderError as error:
            raise KeyRefused(str(error)) from error

    try:
        response = await send(http, key, "list_sites", {}, settings)
    except ProviderError as error:
        raise _key_refusal(error) from error
    except httpx.HTTPError as error:
        raise KeyRefused(
            "Google Search Console did not answer. Nothing was stored; try again."
        ) from error

    return _account_from_sites(response, configured_site)


def _account_from_sites(response: httpx.Response, configured_site: str) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Google Search Console returned an unreadable sites response.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Google Search Console returned an unreadable sites response.")
    if configured_site:
        return KeyAccount(key=configured_site, name=configured_site)
    entries = cast(Json, payload).get("siteEntry")
    if isinstance(entries, list):
        for entry in cast(list[object], entries):
            if isinstance(entry, dict):
                site = cast(Json, entry).get("siteUrl")
                if isinstance(site, str) and site.strip():
                    return KeyAccount(key=site.strip(), name=site.strip())
    return KeyAccount(key="search_console", name="Google Search Console")


def _effective_site_url(action: str, arguments: Json, settings: Mapping[str, str] | None) -> str:
    if action == "list_sites":
        return ""
    raw_site = arguments.get("siteUrl")
    if raw_site is not None:
        return normalize_site_url(str(raw_site))
    return normalize_site_url((settings or {}).get("site_url", ""))


def _check_destination_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in _ALLOWED_HOSTS or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not a Google Search Console API host; Atlas sent nothing.",
        )


def _list_sites(_arguments: Json, _site_url: str) -> _BuiltRequest:
    return "GET", f"{_API_BASE}/webmasters/v3/sites", {}, None


def _get_site(_arguments: Json, site_url: str) -> _BuiltRequest:
    encoded = quote(site_url, safe="")
    return "GET", f"{_API_BASE}/webmasters/v3/sites/{encoded}", {}, None


def _query_search_analytics(arguments: Json, site_url: str) -> _BuiltRequest:
    body = _analytics_body(arguments)
    encoded = quote(site_url, safe="")
    return "POST", f"{_API_BASE}/webmasters/v3/sites/{encoded}/searchAnalytics/query", {}, body


def _list_sitemaps(arguments: Json, site_url: str) -> _BuiltRequest:
    query: dict[str, str | int] = {}
    if arguments.get("sitemapIndex") is not None:
        query["sitemapIndex"] = _validate_http_url(arguments["sitemapIndex"], "sitemapIndex")
    encoded = quote(site_url, safe="")
    return "GET", f"{_API_BASE}/webmasters/v3/sites/{encoded}/sitemaps", query, None


def _get_sitemap(arguments: Json, site_url: str) -> _BuiltRequest:
    feedpath = _validate_http_url(arguments.get("feedpath"), "feedpath")
    encoded_site = quote(site_url, safe="")
    encoded_feed = quote(feedpath, safe="")
    return (
        "GET",
        f"{_API_BASE}/webmasters/v3/sites/{encoded_site}/sitemaps/{encoded_feed}",
        {},
        None,
    )


def _inspect_url(arguments: Json, site_url: str) -> _BuiltRequest:
    inspection_url = _validate_http_url(arguments.get("inspectionUrl"), "inspectionUrl")
    body: Json = {"inspectionUrl": inspection_url, "siteUrl": site_url}
    if arguments.get("languageCode") is not None:
        lang = str(arguments["languageCode"]).strip()
        if not lang or _CONTROL_CHARS.search(lang):
            raise ProviderError("failed", "languageCode must be a valid BCP-47 language tag.")
        body["languageCode"] = lang
    return "POST", f"{_API_BASE}/v1/urlInspection/index:inspect", {}, body


_BUILDERS: dict[str, _RequestBuilder] = {
    "list_sites": _list_sites,
    "get_site": _get_site,
    "query_search_analytics": _query_search_analytics,
    "list_sitemaps": _list_sitemaps,
    "get_sitemap": _get_sitemap,
    "inspect_url": _inspect_url,
}


def _analytics_body(arguments: Json) -> Json:
    body = {
        field: arguments[field] for field in _ANALYTICS_FIELDS if arguments.get(field) is not None
    }
    for date_field in ("startDate", "endDate"):
        raw = body.get(date_field)
        if not isinstance(raw, str) or not raw.strip() or _CONTROL_CHARS.search(raw):
            raise ProviderError("failed", f"{date_field} is required in YYYY-MM-DD format.")
    if "rowLimit" in body:
        limit = body["rowLimit"]
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not (1 <= limit <= _MAX_ROW_LIMIT)
        ):
            raise ProviderError(
                "failed", f"rowLimit must be an integer between 1 and {_MAX_ROW_LIMIT}."
            )
    if "startRow" in body:
        start_row = body["startRow"]
        if isinstance(start_row, bool) or not isinstance(start_row, int) or start_row < 0:
            raise ProviderError("failed", "startRow must be a non-negative integer.")
    return body


async def _resolve_bearer(
    http: httpx.AsyncClient, raw_credential: str
) -> tuple[str, tuple[str, ...]]:
    trimmed = raw_credential.strip()
    if not trimmed:
        raise ProviderError(
            "needs_reconnect",
            "Connect Google Search Console again with a valid Bearer token"
            " or Service Account JSON.",
        )
    if not trimmed.startswith("{"):
        if _CONTROL_CHARS.search(trimmed):
            raise ProviderError(
                "needs_reconnect",
                "Connect Google Search Console again with a valid Bearer access token.",
            )
        return trimmed, (trimmed,)
    return await _exchange_service_account(http, trimmed)


def _parse_service_account(sa_json: str) -> _ServiceAccount:
    data = _load_service_account_object(sa_json)
    if data.get("type") != "service_account":
        raise ProviderError(
            "needs_reconnect",
            "Google Search Console JSON credential must have type='service_account'.",
        )
    client_email = _require_sa_string(data, "client_email")
    private_key_pem = _require_sa_string(data, "private_key")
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


def _load_service_account_object(sa_json: str) -> Json:
    try:
        parsed: object = json.loads(sa_json)
    except ValueError as error:
        raise ProviderError(
            "needs_reconnect",
            "Google Search Console Service Account credential is not valid JSON.",
        ) from error
    if not isinstance(parsed, dict):
        raise ProviderError(
            "needs_reconnect",
            "Google Search Console Service Account credential must be a JSON object.",
        )
    return cast(Json, parsed)


def _require_sa_string(data: Json, field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ProviderError("needs_reconnect", f"Service Account JSON is missing {field}.")
    return value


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
        "scope": _GSC_SCOPE,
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
        f"Google Search Console said: {said}"
        if said
        else f"Google Search Console answered with an error ({status})."
    )
    if status == 401:
        return ProviderError(
            "token_refused",
            "Google Search Console no longer accepts these credentials.",
            status=status,
            said=said,
        )
    if busy(response):
        asking = "Google Search Console says Atlas is asking too often." + (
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


def _key_refusal(error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            "Google Search Console rejected those credentials."
            " Check your token or Service Account access, then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            "Google Search Console could not find that property. Check your site URL and try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused(
            "Google Search Console is busy just now. Nothing was stored; try again in a minute."
        )
    return KeyRefused(f"Google Search Console could not verify those credentials: {error}")
