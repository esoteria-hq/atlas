"""Strictly read-only Plaid banking and investment connector over Plaid REST API."""

import json
import re
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_entry import App
from atlas.apps_finance_analytics_connectors import PLAID_APP as PLAID_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, Json]
type _RequestBuilder = Callable[[Json], _BuiltRequest]

__all__ = [
    "PLAID_APP",
    "check_key",
    "normalize_client_id",
    "normalize_environment",
    "send",
]

_ENVIRONMENT_HOSTS: dict[str, str] = {
    "production": "production.plaid.com",
    "sandbox": "sandbox.plaid.com",
    "development": "development.plaid.com",
}
_ALLOWED_HOSTS: frozenset[str] = frozenset(_ENVIRONMENT_HOSTS.values())
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_COUNT = 500
_MAX_OFFSET = 100_000
_MAX_ACCOUNT_IDS = 100

_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,128}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_WITHHELD_FIELDS: frozenset[str] = frozenset(
    {"access_token", "secret", "client_secret", "token", "account_number", "routing"}
)
_AUTH_ERROR_CODES: frozenset[str] = frozenset(
    {
        "INVALID_ACCESS_TOKEN",
        "INVALID_API_KEYS",
        "ITEM_LOGIN_REQUIRED",
        "INVALID_CREDENTIALS",
    }
)


def normalize_environment(raw: str) -> str:
    """Validate and normalize a Plaid environment (`production`, `sandbox`, or `development`)."""
    if _CONTROL_CHARS.search(raw):
        raise ProviderError(
            "needs_reconnect",
            "Choose a valid Plaid environment (production, sandbox, or development).",
        )
    cleaned = raw.strip().lower() or "production"
    if cleaned not in _ENVIRONMENT_HOSTS:
        raise ProviderError(
            "needs_reconnect",
            "Choose a valid Plaid environment (production, sandbox, or development).",
        )
    return cleaned


def normalize_client_id(raw: str) -> str:
    """Validate and normalize a Plaid `client_id` before any network call."""
    cleaned = raw.strip()
    if not cleaned or _CONTROL_CHARS.search(cleaned) or not _CLIENT_ID_RE.fullmatch(cleaned):
        raise ProviderError(
            "needs_reconnect",
            "Connect Plaid again with a valid Plaid Client ID.",
        )
    return cleaned


async def send(
    http: httpx.AsyncClient,
    credentials: tuple[str, str],
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Execute one strictly read-only Plaid API operation with `(access_token, plaid_secret)`."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Plaid operation is not supported: {action}.")

    raw_access_token, raw_plaid_secret = credentials
    access_token = _validated_secret(raw_access_token, "Plaid access_token")
    plaid_secret = _validated_secret(raw_plaid_secret, "Plaid Secret")
    eff_settings = settings or {}
    client_id = normalize_client_id(eff_settings.get("client_id", ""))
    env = normalize_environment(eff_settings.get("environment", "production"))

    path, extra_body = builder(arguments)
    url = _validated_url(env, path)
    payload: Json = {
        "client_id": client_id,
        "secret": plaid_secret,
        "access_token": access_token,
        **extra_body,
    }
    secret_values = (access_token, plaid_secret, client_id)

    response = await api_responses.bounded_request(
        http,
        "POST",
        url,
        params=None,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        content=json.dumps(payload).encode("utf-8"),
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
    """Verify Plaid `access_token`, `client_id`, `plaid_secret`, and environment via `get_item`."""
    del app
    plaid_secret = (secrets or {}).get("plaid_secret", "")
    try:
        client_id = normalize_client_id(settings.get("client_id", ""))
        env = normalize_environment(settings.get("environment", "production"))
        _validated_secret(key, "Plaid access_token")
        _validated_secret(plaid_secret, "Plaid Secret")
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    eff_settings = {**settings, "client_id": client_id, "environment": env}
    try:
        response = await send(http, (key, plaid_secret), "get_item", {}, eff_settings)
    except ProviderError as error:
        raise _key_refusal(env, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused("Plaid did not answer. Nothing was stored; try again.") from error

    return _parse_item_account(response, env)


def _validated_secret(raw: str, label: str) -> str:
    cleaned = raw.strip()
    if not cleaned or _CONTROL_CHARS.search(cleaned) or any(ch.isspace() for ch in cleaned):
        raise ProviderError("needs_reconnect", f"Connect Plaid again with a valid {label}.")
    return cleaned


def _validated_url(env: str, path: str) -> str:
    host = _ENVIRONMENT_HOSTS[env]
    url = f"https://{host}{path}"
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in _ALLOWED_HOSTS or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not a Plaid API host; Atlas sent nothing.",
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
    start_raw = arguments.get("start_date")
    end_raw = arguments.get("end_date")
    start_d = _validated_date(start_raw, "start_date")
    end_d = _validated_date(end_raw, "end_date")
    if end_d < start_d:
        raise ProviderError("failed", "end_date must be on or after start_date.")
    return start_d.isoformat(), end_d.isoformat()


def _validated_account_ids(raw: object) -> list[str] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ProviderError(
            "failed", f"account_ids must be a non-empty list of up to {_MAX_ACCOUNT_IDS} IDs."
        )
    items = cast(list[object], raw)
    if not items or len(items) > _MAX_ACCOUNT_IDS:
        raise ProviderError(
            "failed", f"account_ids must be a non-empty list of up to {_MAX_ACCOUNT_IDS} IDs."
        )
    cleaned: list[str] = []
    for item in items:
        if (
            not isinstance(item, str)
            or not item.strip()
            or len(item) > 128
            or _CONTROL_CHARS.search(item)
            or ".." in item
            or "/" in item
        ):
            raise ProviderError("failed", "account_ids contains an invalid account ID.")
        cleaned.append(item.strip())
    return cleaned


def _validated_int(raw: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or not (minimum <= raw <= maximum):
        raise ProviderError(
            "failed", f"{field} must be an integer between {minimum} and {maximum}."
        )
    return raw


def _validated_iso_datetime(raw: object, field: str) -> str:
    if (
        not isinstance(raw, str)
        or not raw.strip()
        or len(raw.strip()) > 64
        or _CONTROL_CHARS.search(raw)
    ):
        raise ProviderError("failed", f"{field} must be a valid ISO-8601 timestamp.")
    cleaned = raw.strip()
    try:
        datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as error:
        raise ProviderError("failed", f"{field} must be a valid ISO-8601 timestamp.") from error
    return cleaned


def _account_filter_body(arguments: Json) -> Json:
    account_ids = _validated_account_ids(arguments.get("account_ids"))
    return {"options": {"account_ids": account_ids}} if account_ids else {}


def _get_item(_arguments: Json) -> _BuiltRequest:
    return "/item/get", {}


def _get_accounts(arguments: Json) -> _BuiltRequest:
    return "/accounts/get", _account_filter_body(arguments)


def _get_balances(arguments: Json) -> _BuiltRequest:
    options: Json = {}
    if account_ids := _validated_account_ids(arguments.get("account_ids")):
        options["account_ids"] = account_ids
    if (min_dt := arguments.get("min_last_updated_datetime")) is not None:
        options["min_last_updated_datetime"] = _validated_iso_datetime(
            min_dt, "min_last_updated_datetime"
        )
    return "/accounts/balance/get", {"options": options} if options else {}


def _list_transactions(arguments: Json) -> _BuiltRequest:
    start_date, end_date = _validated_date_range(arguments)
    options: Json = {
        "count": _validated_int(arguments.get("count", 100), "count", 1, _MAX_COUNT),
    }
    if (offset := arguments.get("offset")) is not None:
        options["offset"] = _validated_int(offset, "offset", 0, _MAX_OFFSET)
    if account_ids := _validated_account_ids(arguments.get("account_ids")):
        options["account_ids"] = account_ids
    if (pfc := arguments.get("include_personal_finance_category")) is not None:
        if not isinstance(pfc, bool):
            raise ProviderError("failed", "include_personal_finance_category must be a boolean.")
        options["include_personal_finance_category"] = pfc
    return "/transactions/get", {
        "start_date": start_date,
        "end_date": end_date,
        "options": options,
    }


def _get_investments_holdings(arguments: Json) -> _BuiltRequest:
    return "/investments/holdings/get", _account_filter_body(arguments)


def _list_investment_transactions(arguments: Json) -> _BuiltRequest:
    start_date, end_date = _validated_date_range(arguments)
    options: Json = {
        "count": _validated_int(arguments.get("count", 100), "count", 1, _MAX_COUNT),
    }
    if (offset := arguments.get("offset")) is not None:
        options["offset"] = _validated_int(offset, "offset", 0, _MAX_OFFSET)
    if account_ids := _validated_account_ids(arguments.get("account_ids")):
        options["account_ids"] = account_ids
    return "/investments/transactions/get", {
        "start_date": start_date,
        "end_date": end_date,
        "options": options,
    }


def _get_liabilities(arguments: Json) -> _BuiltRequest:
    return "/liabilities/get", _account_filter_body(arguments)


_BUILDERS: dict[str, _RequestBuilder] = {
    "get_item": _get_item,
    "get_accounts": _get_accounts,
    "get_balances": _get_balances,
    "list_transactions": _list_transactions,
    "get_investments_holdings": _get_investments_holdings,
    "list_investment_transactions": _list_investment_transactions,
    "get_liabilities": _get_liabilities,
}


def _sanitized_response(response: httpx.Response) -> httpx.Response:
    if not response.content:
        return response
    try:
        parsed: object = response.json()
    except ValueError as error:
        raise ProviderError("failed", "Plaid returned invalid JSON.") from error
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


def _parse_item_account(response: httpx.Response, env: str) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Plaid returned an unreadable item response.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Plaid returned an unreadable item response.")
    item_raw = cast(Json, payload).get("item")
    if not isinstance(item_raw, dict):
        raise KeyRefused("Plaid did not return item details for that access token.")
    item = cast(Json, item_raw)
    item_id = item.get("item_id")
    if not isinstance(item_id, str) or not item_id.strip():
        raise KeyRefused("Plaid did not return an item_id for that access token.")
    inst = item.get("institution_name") or item.get("institution_id")
    label = inst.strip() if isinstance(inst, str) and inst.strip() else item_id.strip()[:12]
    return KeyAccount(key=f"{env}:{item_id.strip()}", name=f"Plaid ({env}) · {label}")


def _plaid_error_details(response: httpx.Response) -> tuple[str, str, str]:
    try:
        parsed: object = response.json()
    except ValueError:
        return "", "", said_in(response)
    if not isinstance(parsed, dict):
        return "", "", said_in(response)
    data = cast(Json, parsed)
    error_type = str(data.get("error_type") or "")
    error_code = str(data.get("error_code") or "")
    raw_msg = data.get("display_message") or data.get("error_message") or said_in(response)
    message = str(raw_msg) if isinstance(raw_msg, str) else ""
    if error_code and error_code not in message:
        message = f"{error_code}: {message}" if message else error_code
    return error_type, error_code, message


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
    error_type, error_code, raw_said = _plaid_error_details(response)
    said = _scrub(raw_said, secret_values)
    words = f"Plaid said: {said}" if said else f"Plaid answered with an error ({status})."
    if status == 401 or error_code in _AUTH_ERROR_CODES:
        return ProviderError(
            "token_refused",
            "Plaid no longer accepts these credentials or this Item requires reconnection.",
            status=status,
            said=said,
        )
    if busy(response) or error_type == "RATE_LIMIT_EXCEEDED":
        asking = "Plaid says Atlas is asking too often." + (f" It said: {said}" if said else "")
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


def _key_refusal(env: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Plaid rejected those credentials in {env}."
            " Check your Client ID, Plaid Secret, access_token, and environment, then try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Plaid is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Plaid could not verify those credentials: {error}")
