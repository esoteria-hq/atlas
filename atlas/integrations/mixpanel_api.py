"""Strictly read-only Mixpanel Query API connector with HTTP Basic service account auth."""

import base64
import re
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_entry import App
from atlas.apps_finance_analytics_connectors import MIXPANEL_APP as MIXPANEL_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, dict[str, str | int]]
type _RequestBuilder = Callable[[Json], _BuiltRequest]

__all__ = [
    "MIXPANEL_APP",
    "check_key",
    "normalize_project_id",
    "normalize_region",
    "normalize_username",
    "send",
]

_REGION_HOSTS: dict[str, str] = {
    "us": "mixpanel.com",
    "eu": "eu.mixpanel.com",
    "in": "in.mixpanel.com",
}
_ALLOWED_HOSTS: frozenset[str] = frozenset(_REGION_HOSTS.values())
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_LIMIT = 100
_MAX_INTERVAL = 366

_NUMERIC_ID_RE = re.compile(r"^\d{1,20}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_EVENT_TYPES = frozenset({"general", "unique", "average"})
_SEG_UNITS = frozenset({"minute", "hour", "day", "week", "month"})
_BUCKET_UNITS = frozenset({"day", "week", "month"})
_LENGTH_UNITS = frozenset({"second", "minute", "hour", "day"})
_RETENTION_TYPES = frozenset({"birth", "compounded"})
_WITHHELD_FIELDS: frozenset[str] = frozenset(
    {"authorization", "secret", "service_account_secret", "token"}
)


def normalize_project_id(raw: str) -> str:
    """Validate and normalize a positive numeric Mixpanel Project ID."""
    if _CONTROL_CHARS.search(raw):
        raise ProviderError(
            "needs_reconnect",
            "Connect Mixpanel again with a valid numeric Mixpanel Project ID.",
        )
    cleaned = raw.strip()
    if not _NUMERIC_ID_RE.fullmatch(cleaned) or int(cleaned) < 1:
        raise ProviderError(
            "needs_reconnect",
            "Connect Mixpanel again with a valid numeric Mixpanel Project ID.",
        )
    return cleaned


def normalize_region(raw: str) -> str:
    """Validate and normalize a Mixpanel data residency region (`us`, `eu`, or `in`)."""
    if _CONTROL_CHARS.search(raw):
        raise ProviderError(
            "needs_reconnect",
            "Choose a valid Mixpanel region (us, eu, or in).",
        )
    cleaned = raw.strip().lower() or "us"
    if cleaned not in _REGION_HOSTS:
        raise ProviderError(
            "needs_reconnect",
            "Choose a valid Mixpanel region (us, eu, or in).",
        )
    return cleaned


def normalize_username(raw: str) -> str:
    """Validate a Mixpanel Service Account username before building HTTP Basic auth."""
    cleaned = raw.strip()
    if (
        not cleaned
        or len(cleaned) > 256
        or _CONTROL_CHARS.search(cleaned)
        or any(ch.isspace() for ch in cleaned)
        or ":" in cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
    ):
        raise ProviderError(
            "needs_reconnect",
            "Connect Mixpanel again with a valid Service Account Username.",
        )
    return cleaned


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Run one strictly read-only Mixpanel Query API operation using HTTP Basic auth."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Mixpanel operation is not supported: {action}.")

    eff_settings = settings or {}
    project_id = normalize_project_id(eff_settings.get("project_id", ""))
    username = normalize_username(eff_settings.get("service_account_username", ""))
    region = normalize_region(eff_settings.get("region", "us"))
    secret = _validated_secret(access_token)

    path, query = builder(arguments)
    url = _validated_url(region, path)
    params: dict[str, str | int] = {"project_id": project_id, **query}

    basic_pair = f"{username}:{secret}"
    basic_token = base64.b64encode(basic_pair.encode("utf-8")).decode("ascii")
    secret_values = (secret, basic_token, basic_pair)

    response = await api_responses.bounded_request(
        http,
        "GET",
        url,
        params=httpx.QueryParams(params),
        headers={
            "Authorization": f"Basic {basic_token}",
            "Accept": "application/json",
        },
        content=None,
        maximum=_MAX_RESPONSE_BYTES,
    )
    if response.is_error:
        raise _error_from_response(response, secret_values=secret_values)
    return _sanitized_response(response)


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify Mixpanel Service Account credentials and project access via `list_top_events`."""
    del app, secrets
    try:
        project_id = normalize_project_id(settings.get("project_id", ""))
        username = normalize_username(settings.get("service_account_username", ""))
        region = normalize_region(settings.get("region", "us"))
        _validated_secret(key)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    eff_settings = {
        **settings,
        "project_id": project_id,
        "service_account_username": username,
        "region": region,
    }
    try:
        response = await send(http, key, "list_top_events", {"limit": 1}, eff_settings)
    except ProviderError as error:
        raise _key_refusal(project_id, region, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused("Mixpanel did not answer. Nothing was stored; try again.") from error

    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Mixpanel returned an unreadable top-events response.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Mixpanel returned an unreadable top-events response.")

    return KeyAccount(
        key=f"{region}:{project_id}",
        name=f"Mixpanel {project_id} ({region.upper()})",
        address=username,
    )


def _validated_secret(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned or _CONTROL_CHARS.search(cleaned) or any(ch.isspace() for ch in cleaned):
        raise ProviderError(
            "needs_reconnect",
            "Connect Mixpanel again with a valid Service Account Secret.",
        )
    return cleaned


def _validated_url(region: str, path: str) -> str:
    host = _REGION_HOSTS[region]
    url = f"https://{host}/api/query{path}"
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in _ALLOWED_HOSTS or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not a Mixpanel API host; Atlas sent nothing.",
        )
    return url


def _validated_date(raw: object, field: str) -> date:
    if not isinstance(raw, str) or _CONTROL_CHARS.search(raw) or not _DATE_RE.fullmatch(raw):
        raise ProviderError("failed", f"{field} must be a valid YYYY-MM-DD date.")
    try:
        return date.fromisoformat(raw)
    except ValueError as error:
        raise ProviderError("failed", f"{field} must be a valid YYYY-MM-DD date.") from error


def _validated_date_range(arguments: Json) -> tuple[str, str]:
    start_d = _validated_date(arguments.get("from_date"), "from_date")
    end_d = _validated_date(arguments.get("to_date"), "to_date")
    if end_d < start_d:
        raise ProviderError("failed", "to_date must be on or after from_date.")
    return start_d.isoformat(), end_d.isoformat()


def _validated_text(raw: object, field: str, max_len: int) -> str:
    if (
        not isinstance(raw, str)
        or not raw.strip()
        or len(raw) > max_len
        or _CONTROL_CHARS.search(raw)
    ):
        raise ProviderError(
            "failed", f"{field} must be a non-empty string up to {max_len} characters."
        )
    return raw


def _validated_choice(raw: object, field: str, allowed: frozenset[str]) -> str:
    if not isinstance(raw, str) or raw not in allowed:
        choices = ", ".join(sorted(allowed))
        raise ProviderError("failed", f"{field} must be one of: {choices}.")
    return raw


def _validated_int(raw: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or not (minimum <= raw <= maximum):
        raise ProviderError(
            "failed", f"{field} must be an integer between {minimum} and {maximum}."
        )
    return raw


def _validated_positive_id(raw: object, field: str) -> int:
    if isinstance(raw, bool):
        raise ProviderError("failed", f"{field} must be a positive numeric ID.")
    if isinstance(raw, int):
        if raw < 1:
            raise ProviderError("failed", f"{field} must be a positive numeric ID.")
        return raw
    if isinstance(raw, str):
        cleaned = raw.strip()
        if (
            not _CONTROL_CHARS.search(raw)
            and _NUMERIC_ID_RE.fullmatch(cleaned)
            and int(cleaned) >= 1
        ):
            return int(cleaned)
    raise ProviderError("failed", f"{field} must be a positive numeric ID.")


def _list_top_events(arguments: Json) -> _BuiltRequest:
    query: dict[str, str | int] = {
        "limit": _validated_int(arguments.get("limit", _MAX_LIMIT), "limit", 1, _MAX_LIMIT),
    }
    if (event_type := arguments.get("type")) is not None:
        query["type"] = _validated_choice(event_type, "type", _EVENT_TYPES)
    return "/events/top", query


def _query_segmentation(arguments: Json) -> _BuiltRequest:
    from_date, to_date = _validated_date_range(arguments)
    query: dict[str, str | int] = {
        "event": _validated_text(arguments.get("event"), "event", 256),
        "from_date": from_date,
        "to_date": to_date,
        "limit": _validated_int(arguments.get("limit", _MAX_LIMIT), "limit", 1, _MAX_LIMIT),
    }
    if (on_expr := arguments.get("on")) is not None:
        query["on"] = _validated_text(on_expr, "on", 512)
    if (where_expr := arguments.get("where")) is not None:
        query["where"] = _validated_text(where_expr, "where", 1024)
    if (unit := arguments.get("unit")) is not None:
        query["unit"] = _validated_choice(unit, "unit", _SEG_UNITS)
    if (event_type := arguments.get("type")) is not None:
        query["type"] = _validated_choice(event_type, "type", _EVENT_TYPES)
    return "/segmentation", query


def _list_funnels(_arguments: Json) -> _BuiltRequest:
    return "/funnels/list", {}


def _query_funnel(arguments: Json) -> _BuiltRequest:
    from_date, to_date = _validated_date_range(arguments)
    query: dict[str, str | int] = {
        "funnel_id": _validated_positive_id(arguments.get("funnel_id"), "funnel_id"),
        "from_date": from_date,
        "to_date": to_date,
    }
    if (unit := arguments.get("unit")) is not None:
        query["unit"] = _validated_choice(unit, "unit", _BUCKET_UNITS)
    if (interval := arguments.get("interval")) is not None:
        query["interval"] = _validated_int(interval, "interval", 1, _MAX_INTERVAL)
    if (length := arguments.get("length")) is not None:
        query["length"] = _validated_int(length, "length", 1, _MAX_INTERVAL)
    if (length_unit := arguments.get("length_unit")) is not None:
        query["length_unit"] = _validated_choice(length_unit, "length_unit", _LENGTH_UNITS)
    if (on_expr := arguments.get("on")) is not None:
        query["on"] = _validated_text(on_expr, "on", 512)
    if (where_expr := arguments.get("where")) is not None:
        query["where"] = _validated_text(where_expr, "where", 1024)
    return "/funnels", query


def _query_retention(arguments: Json) -> _BuiltRequest:
    from_date, to_date = _validated_date_range(arguments)
    query: dict[str, str | int] = {"from_date": from_date, "to_date": to_date}
    if (ret_type := arguments.get("retention_type")) is not None:
        query["retention_type"] = _validated_choice(ret_type, "retention_type", _RETENTION_TYPES)
    if (born_event := arguments.get("born_event")) is not None:
        query["born_event"] = _validated_text(born_event, "born_event", 256)
    if (event := arguments.get("event")) is not None:
        query["event"] = _validated_text(event, "event", 256)
    if (born_where := arguments.get("born_where")) is not None:
        query["born_where"] = _validated_text(born_where, "born_where", 1024)
    if (where_expr := arguments.get("where")) is not None:
        query["where"] = _validated_text(where_expr, "where", 1024)
    if (unit := arguments.get("unit")) is not None:
        query["unit"] = _validated_choice(unit, "unit", _BUCKET_UNITS)
    if (interval_count := arguments.get("interval_count")) is not None:
        query["interval_count"] = _validated_int(interval_count, "interval_count", 1, _MAX_INTERVAL)
    if (on_expr := arguments.get("on")) is not None:
        query["on"] = _validated_text(on_expr, "on", 512)
    return "/retention", query


def _query_insights(arguments: Json) -> _BuiltRequest:
    bookmark_id = _validated_positive_id(arguments.get("bookmark_id"), "bookmark_id")
    return "/insights", {"bookmark_id": bookmark_id}


_BUILDERS: dict[str, _RequestBuilder] = {
    "list_top_events": _list_top_events,
    "query_segmentation": _query_segmentation,
    "list_funnels": _list_funnels,
    "query_funnel": _query_funnel,
    "query_retention": _query_retention,
    "query_insights": _query_insights,
}


def _sanitized_response(response: httpx.Response) -> httpx.Response:
    if not response.content:
        return response
    try:
        parsed: object = response.json()
    except ValueError as error:
        raise ProviderError("failed", "Mixpanel returned invalid JSON.") from error
    return httpx.Response(response.status_code, json=_strip_withheld(parsed))


def _strip_withheld(value: object) -> object:
    if isinstance(value, dict):
        return {
            str(key): _strip_withheld(inner)
            for key, inner in cast(Json, value).items()
            if str(key) not in _WITHHELD_FIELDS
        }
    if isinstance(value, list):
        return [_strip_withheld(item) for item in cast(list[object], value)]
    return value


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
    words = f"Mixpanel said: {said}" if said else f"Mixpanel answered with an error ({status})."
    if status == 401:
        return ProviderError(
            "token_refused",
            "Mixpanel no longer accepts these Service Account credentials.",
            status=status,
            said=said,
        )
    if busy(response):
        asking = "Mixpanel says Atlas is asking too often." + (f" It said: {said}" if said else "")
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


def _key_refusal(project_id: str, region: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Mixpanel rejected those Service Account credentials for project {project_id}"
            f" ({region.upper()}). Check your Username, Secret, Project ID, and region,"
            " then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            f"Mixpanel could not find project {project_id} in {region.upper()}."
            " Check your numeric Project ID and data residency region."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Mixpanel is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Mixpanel could not verify those credentials: {error}")
