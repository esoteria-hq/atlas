"""Strictly read-only Workday REST API connector with host and tenant SSRF validation."""

import re
from collections.abc import Callable, Mapping
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_entry import App
from atlas.apps_workplace_connectors import WORKDAY_APP as WORKDAY_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, dict[str, str | int]]
type _RequestBuilder = Callable[[Json, str], _BuiltRequest]

__all__ = [
    "WORKDAY_APP",
    "check_key",
    "send",
    "validate_host",
    "validate_tenant",
]

_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_WORKDAY_HOST = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.(?:my)?workday\.com$")
_WORKDAY_TENANT = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
_WORKDAY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def validate_host(raw: str) -> str:
    """Validate and normalize a Workday API host (`<host>.workday.com` or `.myworkday.com`)."""
    candidate = raw.strip().lower()
    if not candidate or _CONTROL_CHARS.search(candidate) or not _WORKDAY_HOST.fullmatch(candidate):
        raise ProviderError(
            "needs_reconnect",
            "Enter a valid Workday API host ending in .workday.com or .myworkday.com"
            " without a scheme, path, or port.",
        )
    return candidate


def validate_tenant(raw: str) -> str:
    """Validate a Workday tenant slug (letters, digits, underscores, hyphens)."""
    candidate = raw.strip()
    if (
        not candidate
        or _CONTROL_CHARS.search(candidate)
        or not _WORKDAY_TENANT.fullmatch(candidate)
    ):
        raise ProviderError(
            "needs_reconnect",
            "Enter a valid Workday tenant slug using only letters, digits, underscores, and"
            " hyphens.",
        )
    return candidate


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Execute one listed read-only Workday REST operation against the validated tenant host."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Workday operation is not supported: {action}.")

    token = _validated_token(access_token)
    cfg = settings or {}
    host = validate_host(cfg.get("host", ""))
    tenant = validate_tenant(cfg.get("tenant", ""))

    path, params = builder(arguments, tenant)
    url = f"https://{host}/ccx/api{path}"
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != host or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not the connected Workday host; Atlas sent nothing.",
        )

    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    response = await api_responses.bounded_request(
        http,
        "GET",
        url,
        params=httpx.QueryParams(params) if params else None,
        headers=headers,
        content=None,
        maximum=_MAX_RESPONSE_BYTES,
    )
    if response.is_error:
        raise _error_from_response(response, token=token)
    return response


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify the Workday Bearer access token, host, and tenant with `get_current_worker`."""
    del app, secrets
    try:
        host = validate_host(settings.get("host", ""))
        tenant = validate_tenant(settings.get("tenant", ""))
        _validated_token(key)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    try:
        response = await send(
            http,
            key,
            "get_current_worker",
            {},
            {**settings, "host": host, "tenant": tenant},
        )
    except ProviderError as error:
        raise _key_refusal(host, tenant, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused(
            "Workday did not answer. Nothing was stored; check your host and tenant and try again."
        ) from error

    return _parse_worker_account(response, host, tenant)


def _parse_worker_account(response: httpx.Response, host: str, tenant: str) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Workday returned an unreadable worker response. Try again.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Workday returned an unreadable worker response. Try again.")
    worker = cast(Json, payload)
    worker_id = worker.get("id")
    if not isinstance(worker_id, str) or not worker_id.strip():
        raise KeyRefused("Workday did not return a worker ID for that access token.")
    descriptor = worker.get("descriptor") or worker.get("name")
    email = worker.get("primaryWorkEmail") or worker.get("email")
    return KeyAccount(
        key=f"{host}:{tenant}:{worker_id.strip()}",
        name=(
            descriptor.strip()
            if isinstance(descriptor, str) and descriptor.strip()
            else f"{tenant}:{worker_id.strip()}"
        ),
        address=email.strip() if isinstance(email, str) else "",
    )


def _validated_token(raw: str) -> str:
    token = raw.strip()
    if not token or _CONTROL_CHARS.search(token):
        raise ProviderError(
            "needs_reconnect",
            "Connect Workday again with a valid Bearer access token.",
        )
    return token


def _workday_id(value: object, field: str) -> str:
    if isinstance(value, bool) or value is None:
        raise ProviderError("failed", f"{field} must be a valid Workday ID.")
    text = str(value).strip()
    if _CONTROL_CHARS.search(text) or not _WORKDAY_ID.fullmatch(text):
        raise ProviderError("failed", f"{field} must be a valid Workday ID.")
    return text


def _get_current_worker(_arguments: Json, tenant: str) -> _BuiltRequest:
    return f"/common/v1/{tenant}/workers/me", {}


def _list_workers(arguments: Json, tenant: str) -> _BuiltRequest:
    query = _list_query(arguments, extra_text=("search",))
    return f"/common/v1/{tenant}/workers", query


def _get_worker(arguments: Json, tenant: str) -> _BuiltRequest:
    wid = _workday_id(arguments.get("worker_id"), "worker_id")
    return f"/common/v1/{tenant}/workers/{wid}", {}


def _list_time_off_entries(arguments: Json, tenant: str) -> _BuiltRequest:
    query = _list_query(arguments, extra_text=("from", "to"))
    if arguments.get("worker_id") is not None:
        wid = _workday_id(arguments["worker_id"], "worker_id")
        return f"/absenceManagement/v1/{tenant}/workers/{wid}/timeOffEntries", query
    return f"/absenceManagement/v1/{tenant}/timeOffEntries", query


def _list_organizations(arguments: Json, tenant: str) -> _BuiltRequest:
    query = _list_query(arguments, extra_text=("search", "type"))
    return f"/staffing/v6/{tenant}/organizations", query


def _list_job_requisitions(arguments: Json, tenant: str) -> _BuiltRequest:
    query = _list_query(arguments, extra_text=("search", "status"))
    return f"/recruiting/v3/{tenant}/jobRequisitions", query


_BUILDERS: dict[str, _RequestBuilder] = {
    "get_current_worker": _get_current_worker,
    "list_workers": _list_workers,
    "get_worker": _get_worker,
    "list_time_off_entries": _list_time_off_entries,
    "list_organizations": _list_organizations,
    "list_job_requisitions": _list_job_requisitions,
}


def _list_query(arguments: Json, *, extra_text: tuple[str, ...] = ()) -> dict[str, str | int]:
    query: dict[str, str | int] = {}
    if arguments.get("limit") is not None:
        query["limit"] = _bounded_int(arguments["limit"], "limit", 1, 100)
    if arguments.get("offset") is not None:
        query["offset"] = _bounded_int(arguments["offset"], "offset", 0, 10_000_000)
    for field in extra_text:
        if value := _clean_text(arguments.get(field), field):
            query[field] = value
    return query


def _bounded_int(raw: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or not (minimum <= raw <= maximum):
        raise ProviderError(
            "failed", f"{field} must be an integer between {minimum} and {maximum}."
        )
    return raw


def _clean_text(raw: object, field: str) -> str:
    if raw is None:
        return ""
    text = str(raw).strip()
    if _CONTROL_CHARS.search(text):
        raise ProviderError("failed", f"Invalid control characters in {field}.")
    return text


def _scrub(text: str, token: str) -> str:
    cleaned = text.replace(token, "[REDACTED]") if token else text
    return redact(cleaned)


def _workday_said(response: httpx.Response, token: str) -> str:
    try:
        body: object = response.json()
    except ValueError:
        return _scrub(said_in(response), token)
    if isinstance(body, dict):
        body_obj = cast(Json, body)
        for key in ("error", "error_description", "message"):
            val = body_obj.get(key)
            if isinstance(val, str) and val.strip():
                return _scrub(" ".join(val.split())[:300], token)
        errors = body_obj.get("errors")
        if isinstance(errors, list) and errors:
            first = cast(list[object], errors)[0]
            if isinstance(first, dict):
                detail = cast(Json, first).get("error")
                if isinstance(detail, str) and detail.strip():
                    return _scrub(" ".join(detail.split())[:300], token)
    return _scrub(said_in(response), token)


def _error_from_response(response: httpx.Response, *, token: str) -> ProviderError:
    status = response.status_code
    said = _workday_said(response, token)
    words = f"Workday said: {said}" if said else f"Workday answered with an error ({status})."
    if status == 401:
        return ProviderError(
            "token_refused",
            "Workday no longer accepts this access token.",
            status=status,
            said=said,
        )
    if busy(response):
        asking = "Workday says Atlas is asking too often." + (f" It said: {said}" if said else "")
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


def _key_refusal(host: str, tenant: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Workday rejected that access token for {host}/{tenant}."
            " Check your token and API client scopes, then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            f"Workday could not find tenant {tenant} on {host}."
            " Check your host and tenant slug and try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Workday is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Workday could not verify that access token: {error}")
