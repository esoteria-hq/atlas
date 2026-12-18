"""Square Connect v2 API connector with strict environment and ID validation."""

import json
import re
import uuid
from collections.abc import Callable, Mapping
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_commerce_social_connectors import SQUARE_APP as SQUARE_APP
from atlas.apps_entry import App
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, dict[str, str | int], Json | None]
type _RequestBuilder = Callable[[Json], _BuiltRequest]

__all__ = ["SQUARE_APP", "check_key", "send", "validate_environment"]

_SQUARE_VERSION = "2025-01-23"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_ENV_HOSTS: dict[str, str] = {
    "production": "connect.squareup.com",
    "sandbox": "connect.squareupsandbox.com",
}
_SQUARE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_CATALOG_TYPES = re.compile(r"^[A-Z_]+(?:,[A-Z_]+)*$")
_LAST_4 = re.compile(r"^\d{4}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_READ_ACTIONS: frozenset[str] = frozenset(
    {
        "list_locations",
        "get_location",
        "list_payments",
        "search_orders",
        "list_catalog_items",
        "list_customers",
        "list_invoices",
    }
)
_AUTH_ERROR_CODES = frozenset({"UNAUTHORIZED", "ACCESS_TOKEN_EXPIRED", "ACCESS_TOKEN_REVOKED"})
_PERMISSION_ERROR_CODES = frozenset({"FORBIDDEN", "INSUFFICIENT_SCOPES"})


def validate_environment(raw: str) -> tuple[str, str]:
    """Validate a Square environment (`production` or `sandbox`) and return `(env, host)`."""
    candidate = raw.strip().lower()
    if not candidate or _CONTROL_CHARS.search(candidate) or candidate not in _ENV_HOSTS:
        raise ProviderError(
            "needs_reconnect",
            "Choose a valid Square environment: production or sandbox.",
        )
    return candidate, _ENV_HOSTS[candidate]


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Execute one listed Square Connect v2 operation against the validated environment host."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Square operation is not supported: {action}.")

    token = _validated_token(access_token)
    raw_env = "production" if settings is None else settings.get("environment", "production")
    _env, host = validate_environment(raw_env)

    http_method, path, params, body = builder(arguments)
    url = f"https://{host}/v2{path}"
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != host or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not a Square API host; Atlas sent nothing.",
        )

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Square-Version": _SQUARE_VERSION,
    }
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
        raise _error_from_response(response, is_read=action in _READ_ACTIONS, token=token)
    return response


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify the Square access token and environment using `list_locations`."""
    del app, secrets
    try:
        env, _host = validate_environment(settings.get("environment", "production"))
        _validated_token(key)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    try:
        response = await send(http, key, "list_locations", {}, {**settings, "environment": env})
    except ProviderError as error:
        raise _key_refusal(env, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused(
            "Square did not answer. Nothing was stored; check your connection and try again."
        ) from error

    return _parse_location_account(response, env)


def _parse_location_account(response: httpx.Response, env: str) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Square returned an unreadable locations response. Try again.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Square returned an unreadable locations response. Try again.")
    locations = cast(Json, payload).get("locations")
    if not isinstance(locations, list) or not locations or not isinstance(locations[0], dict):
        raise KeyRefused("Square did not return any locations for that access token.")
    first = cast(Json, locations[0])
    location_id = first.get("id")
    if not isinstance(location_id, str) or not location_id.strip():
        raise KeyRefused("Square did not return a location ID for that access token.")
    raw_name = first.get("business_name") or first.get("name")
    email = first.get("business_email")
    return KeyAccount(
        key=f"{env}:{location_id.strip()}",
        name=raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else location_id,
        address=email.strip() if isinstance(email, str) else "",
    )


def _validated_token(raw: str) -> str:
    token = raw.strip()
    if not token or _CONTROL_CHARS.search(token):
        raise ProviderError(
            "needs_reconnect",
            "Connect Square again with a valid access token.",
        )
    return token


def _square_id(value: object, field: str) -> str:
    if isinstance(value, bool) or not isinstance(value, str):
        raise ProviderError("failed", f"{field} must be a valid Square ID string.")
    text = value.strip()
    if not _SQUARE_ID.fullmatch(text):
        raise ProviderError("failed", f"{field} must be a valid Square ID.")
    return text


def _bounded_int(value: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (minimum <= value <= maximum):
        raise ProviderError(
            "failed",
            f"{field} must be an integer between {minimum} and {maximum}.",
        )
    return value


def _clean_text(raw: object, field: str) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ProviderError("failed", f"{field} must be a string.")
    text = raw.strip()
    if _CONTROL_CHARS.search(text):
        raise ProviderError("failed", f"Invalid control characters in {field}.")
    return text


def _idempotency_key(raw: object) -> str:
    if raw is None:
        return str(uuid.uuid4())
    key = _clean_text(raw, "idempotency_key")
    if not key or len(key) > 128:
        raise ProviderError("failed", "idempotency_key must be 1 to 128 characters.")
    return key


def _list_locations(_arguments: Json) -> _BuiltRequest:
    return "GET", "/locations", {}, None


def _get_location(arguments: Json) -> _BuiltRequest:
    loc_id = _square_id(arguments.get("location_id"), "location_id")
    return "GET", f"/locations/{loc_id}", {}, None


def _list_payments(arguments: Json) -> _BuiltRequest:
    query = _pick_text_query(
        arguments,
        ("begin_time", "end_time", "sort_order", "cursor", "card_brand"),
    )
    if arguments.get("location_id") is not None:
        query["location_id"] = _square_id(arguments["location_id"], "location_id")
    if arguments.get("total") is not None:
        query["total"] = _bounded_int(arguments["total"], "total", 0, 1_000_000_000)
    if arguments.get("last_4") is not None:
        last_4 = _clean_text(arguments["last_4"], "last_4")
        if not _LAST_4.fullmatch(last_4):
            raise ProviderError("failed", "last_4 must be exactly 4 digits.")
        query["last_4"] = last_4
    if arguments.get("limit") is not None:
        query["limit"] = _bounded_int(arguments["limit"], "limit", 1, 100)
    return "GET", "/payments", query, None


def _search_orders(arguments: Json) -> _BuiltRequest:
    raw_ids = arguments.get("location_ids")
    if not isinstance(raw_ids, list):
        raise ProviderError("failed", "location_ids must be a list of 1 to 10 Square location IDs.")
    items = cast(list[object], raw_ids)
    if not items or len(items) > 10:
        raise ProviderError("failed", "location_ids must be a list of 1 to 10 Square location IDs.")
    location_ids = [_square_id(item, "location_ids") for item in items]
    body: Json = {"location_ids": location_ids}
    if cursor := _clean_text(arguments.get("cursor"), "cursor"):
        body["cursor"] = cursor
    if arguments.get("query") is not None:
        if not isinstance(arguments["query"], dict):
            raise ProviderError("failed", "query must be an object.")
        body["query"] = cast(Json, arguments["query"])
    if arguments.get("limit") is not None:
        body["limit"] = _bounded_int(arguments["limit"], "limit", 1, 100)
    if arguments.get("return_entries") is not None:
        if not isinstance(arguments["return_entries"], bool):
            raise ProviderError("failed", "return_entries must be a boolean.")
        body["return_entries"] = arguments["return_entries"]
    return "POST", "/orders/search", {}, body


def _list_catalog_items(arguments: Json) -> _BuiltRequest:
    query = _pick_text_query(arguments, ("cursor",))
    if arguments.get("types") is not None:
        types = _clean_text(arguments["types"], "types")
        if not _CATALOG_TYPES.fullmatch(types):
            raise ProviderError("failed", "types must be comma-separated uppercase catalog types.")
        query["types"] = types
    if arguments.get("catalog_version") is not None:
        query["catalog_version"] = _bounded_int(
            arguments["catalog_version"], "catalog_version", 1, 2**63 - 1
        )
    return "GET", "/catalog/list", query, None


def _list_customers(arguments: Json) -> _BuiltRequest:
    query = _pick_text_query(arguments, ("cursor", "sort_field", "sort_order"))
    if arguments.get("limit") is not None:
        query["limit"] = _bounded_int(arguments["limit"], "limit", 1, 100)
    if arguments.get("count") is not None:
        if not isinstance(arguments["count"], bool):
            raise ProviderError("failed", "count must be a boolean.")
        query["count"] = "true" if arguments["count"] else "false"
    return "GET", "/customers", query, None


def _list_invoices(arguments: Json) -> _BuiltRequest:
    query: dict[str, str | int] = {
        "location_id": _square_id(arguments.get("location_id"), "location_id")
    }
    if cursor := _clean_text(arguments.get("cursor"), "cursor"):
        query["cursor"] = cursor
    if arguments.get("limit") is not None:
        query["limit"] = _bounded_int(arguments["limit"], "limit", 1, 100)
    return "GET", "/invoices", query, None


def _create_invoice(arguments: Json) -> _BuiltRequest:
    raw_invoice = arguments.get("invoice")
    if not isinstance(raw_invoice, dict):
        raise ProviderError("failed", "invoice must be an object.")
    invoice = dict(cast(Json, raw_invoice))
    invoice["location_id"] = _square_id(invoice.get("location_id"), "invoice.location_id")
    if invoice.get("order_id") is not None:
        invoice["order_id"] = _square_id(invoice["order_id"], "invoice.order_id")
    body: Json = {
        "idempotency_key": _idempotency_key(arguments.get("idempotency_key")),
        "invoice": invoice,
    }
    return "POST", "/invoices", {}, body


def _create_payment_link(arguments: Json) -> _BuiltRequest:
    quick_pay = arguments.get("quick_pay")
    order = arguments.get("order")
    if quick_pay is None and order is None:
        raise ProviderError("failed", "create_payment_link requires quick_pay or order.")
    if quick_pay is not None and order is not None:
        raise ProviderError("failed", "Provide either quick_pay or order, not both.")

    body: Json = {"idempotency_key": _idempotency_key(arguments.get("idempotency_key"))}
    if quick_pay is not None:
        body["quick_pay"] = _validated_location_payload(quick_pay, "quick_pay")
    else:
        body["order"] = _validated_location_payload(order, "order")
    for field in ("description", "payment_note"):
        if text := _clean_text(arguments.get(field), field):
            body[field] = text
    for field in ("checkout_options", "pre_populated_data"):
        if arguments.get(field) is not None:
            if not isinstance(arguments[field], dict):
                raise ProviderError("failed", f"{field} must be an object.")
            body[field] = cast(Json, arguments[field])
    return "POST", "/online-checkout/payment-links", {}, body


def _validated_location_payload(raw: object, name: str) -> Json:
    if not isinstance(raw, dict):
        raise ProviderError("failed", f"{name} must be an object.")
    payload = dict(cast(Json, raw))
    payload["location_id"] = _square_id(payload.get("location_id"), f"{name}.location_id")
    return payload


def _update_catalog_item(arguments: Json) -> _BuiltRequest:
    object_id = _square_id(arguments.get("object_id"), "object_id")
    version = _bounded_int(arguments.get("version"), "version", 0, 2**63 - 1)
    item_data = arguments.get("item_data")
    if not isinstance(item_data, dict):
        raise ProviderError("failed", "item_data must be an object.")
    catalog_object: Json = {
        "type": "ITEM",
        "id": object_id,
        "version": version,
        "item_data": cast(Json, item_data),
    }
    if arguments.get("present_at_all_locations") is not None:
        if not isinstance(arguments["present_at_all_locations"], bool):
            raise ProviderError("failed", "present_at_all_locations must be a boolean.")
        catalog_object["present_at_all_locations"] = arguments["present_at_all_locations"]
    body: Json = {
        "idempotency_key": _idempotency_key(arguments.get("idempotency_key")),
        "object": catalog_object,
    }
    return "POST", "/catalog/object", {}, body


_BUILDERS: dict[str, _RequestBuilder] = {
    "list_locations": _list_locations,
    "get_location": _get_location,
    "list_payments": _list_payments,
    "search_orders": _search_orders,
    "list_catalog_items": _list_catalog_items,
    "list_customers": _list_customers,
    "list_invoices": _list_invoices,
    "create_invoice": _create_invoice,
    "create_payment_link": _create_payment_link,
    "update_catalog_item": _update_catalog_item,
}


def _pick_text_query(arguments: Json, names: tuple[str, ...]) -> dict[str, str | int]:
    query: dict[str, str | int] = {}
    for name in names:
        if text := _clean_text(arguments.get(name), name):
            query[name] = text
    return query


def _scrub(text: str, token: str) -> str:
    cleaned = text.replace(token, "[REDACTED]") if token else text
    return redact(cleaned)


def _square_error_detail(response: httpx.Response, token: str) -> tuple[str, str]:
    try:
        parsed: object = response.json()
    except ValueError:
        return "", _scrub(said_in(response), token)
    if isinstance(parsed, dict):
        errors = cast(Json, parsed).get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            first = cast(Json, errors[0])
            code = str(first.get("code", "")).strip()
            detail = first.get("detail") or first.get("code")
            if isinstance(detail, str) and detail.strip():
                return code, _scrub(" ".join(detail.split())[:300], token)
            return code, _scrub(said_in(response), token)
    return "", _scrub(said_in(response), token)


def _error_from_response(response: httpx.Response, *, is_read: bool, token: str) -> ProviderError:
    status = response.status_code
    code, said = _square_error_detail(response, token)
    words = f"Square said: {said}" if said else f"Square answered with an error ({status})."
    if status == 401 or code in _AUTH_ERROR_CODES:
        return ProviderError(
            "token_refused",
            "Square no longer accepts this access token.",
            status=status,
            said=said,
        )
    if busy(response) or code == "RATE_LIMITED":
        asking = "Square says Atlas is asking too often." + (f" It said: {said}" if said else "")
        return ProviderError(
            "rate_limited",
            asking,
            retry_after=retry_after(response),
            status=status,
            said=said,
        )
    if status == 403 or code in _PERMISSION_ERROR_CODES:
        return ProviderError("not_allowed", words, status=status, said=said)
    if status == 404 or code == "NOT_FOUND":
        return ProviderError("not_found", words, status=status, said=said)
    return ProviderError(
        "failed",
        words,
        status=status,
        said=said,
        uncertain=(not is_read and status >= 500),
    )


def _key_refusal(env: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Square rejected that access token for {env}."
            " Check the token, environment, and permissions, then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            f"Square could not find locations in {env}. Check your environment and try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Square is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Square could not verify that access token: {error}")
