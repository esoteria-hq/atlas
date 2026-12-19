"""Shopify Admin REST API connector with strict store-domain SSRF validation."""

import json
import re
from collections.abc import Callable, Mapping
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_entry import App
from atlas.apps_growth_connectors import SHOPIFY_APP as SHOPIFY_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, dict[str, str | int], Json | None]
type _RequestBuilder = Callable[[Json], _BuiltRequest]

__all__ = ["SHOPIFY_APP", "check_key", "send", "validate_shop_domain"]

_API_VERSION = "2025-01"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_SHOP_DOMAIN = re.compile(r"^(?:[a-z0-9]|[a-z0-9][a-z0-9-]{0,61}[a-z0-9])\.myshopify\.com$")
_NUMERIC_ID = re.compile(r"^\d{1,20}$")
_CSV_NUMERIC_IDS = re.compile(r"^\d{1,20}(?:,\d{1,20})*$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def validate_shop_domain(raw: str) -> str:
    """Validate and normalize a Shopify store domain (`<store>.myshopify.com`)."""
    candidate = raw.strip().lower()
    if not candidate or _CONTROL_CHARS.search(candidate) or not _SHOP_DOMAIN.fullmatch(candidate):
        raise ProviderError(
            "needs_reconnect",
            "Enter a valid Shopify store domain in the form <store>.myshopify.com"
            " without a scheme, path, or port.",
        )
    return candidate


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Execute one listed Shopify Admin REST operation against the validated store host."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Shopify operation is not supported: {action}.")

    token = _validated_token(access_token)
    shop_domain = validate_shop_domain((settings or {}).get("shop_domain", ""))
    base = f"https://{shop_domain}/admin/api/{_API_VERSION}"

    http_method, path, params, body = builder(arguments)
    url = base + path
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != shop_domain or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not the connected Shopify store host; Atlas sent nothing.",
        )

    headers = {"X-Shopify-Access-Token": token, "Accept": "application/json"}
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
        raise _error_from_response(response, is_read=http_method == "GET", token=token)
    return response


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify the Shopify Admin API access token and store domain with `get_shop`."""
    del app, secrets
    try:
        shop_domain = validate_shop_domain(settings.get("shop_domain", ""))
        _validated_token(key)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    try:
        response = await send(http, key, "get_shop", {}, {**settings, "shop_domain": shop_domain})
    except ProviderError as error:
        raise _key_refusal(shop_domain, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused(
            "Shopify did not answer. Nothing was stored; check your store domain and try again."
        ) from error

    return _parse_shop_account(response, shop_domain)


def _parse_shop_account(response: httpx.Response, shop_domain: str) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Shopify returned an unreadable shop response. Try again.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Shopify returned an unreadable shop response. Try again.")
    shop = cast(Json, payload).get("shop")
    if not isinstance(shop, dict):
        raise KeyRefused("Shopify did not return shop details for that access token.")
    shop_obj = cast(Json, shop)
    shop_id = shop_obj.get("id")
    if shop_id is None or str(shop_id) == "":
        raise KeyRefused("Shopify did not return a shop ID for that access token.")
    name = shop_obj.get("name")
    email = shop_obj.get("email")
    return KeyAccount(
        key=f"{shop_domain}:{shop_id}",
        name=name if isinstance(name, str) and name.strip() else shop_domain,
        address=email if isinstance(email, str) else "",
    )


def _validated_token(raw: str) -> str:
    token = raw.strip()
    if not token or _CONTROL_CHARS.search(token):
        raise ProviderError(
            "needs_reconnect",
            "Connect Shopify again with a valid Admin API access token.",
        )
    return token


def _numeric_id(value: object, field: str) -> str:
    if isinstance(value, bool):
        raise ProviderError("failed", f"{field} must be a positive numeric Shopify ID.")
    text = str(value).strip()
    if not _NUMERIC_ID.fullmatch(text) or int(text) < 1:
        raise ProviderError("failed", f"{field} must be a positive numeric Shopify ID.")
    return text


def _csv_ids(value: object, field: str) -> str:
    text = str(value).strip()
    if not _CSV_NUMERIC_IDS.fullmatch(text):
        raise ProviderError("failed", f"{field} must be comma-separated numeric Shopify IDs.")
    return text


def _get_shop(_arguments: Json) -> _BuiltRequest:
    return "GET", "/shop.json", {}, None


def _list_locations(_arguments: Json) -> _BuiltRequest:
    return "GET", "/locations.json", {}, None


def _list_orders(arguments: Json) -> _BuiltRequest:
    query = _pick_query(
        arguments,
        (
            "status",
            "financial_status",
            "fulfillment_status",
            "created_at_min",
            "created_at_max",
            "updated_at_min",
            "since_id",
            "limit",
            "fields",
        ),
        numeric_fields=("since_id", "limit"),
    )
    return "GET", "/orders.json", query, None


def _get_order(arguments: Json) -> _BuiltRequest:
    oid = _numeric_id(arguments.get("order_id"), "order_id")
    return "GET", f"/orders/{oid}.json", _pick_query(arguments, ("fields",)), None


def _list_products(arguments: Json) -> _BuiltRequest:
    query = _pick_query(
        arguments,
        (
            "status",
            "product_type",
            "vendor",
            "collection_id",
            "created_at_min",
            "updated_at_min",
            "since_id",
            "limit",
            "fields",
        ),
        numeric_fields=("collection_id", "since_id", "limit"),
    )
    return "GET", "/products.json", query, None


def _get_product(arguments: Json) -> _BuiltRequest:
    pid = _numeric_id(arguments.get("product_id"), "product_id")
    return "GET", f"/products/{pid}.json", _pick_query(arguments, ("fields",)), None


def _list_customers(arguments: Json) -> _BuiltRequest:
    query = _pick_query(
        arguments,
        ("since_id", "created_at_min", "updated_at_min", "limit", "fields"),
        numeric_fields=("since_id", "limit"),
    )
    if arguments.get("ids") is not None:
        query["ids"] = _csv_ids(arguments["ids"], "ids")
    return "GET", "/customers.json", query, None


def _get_customer(arguments: Json) -> _BuiltRequest:
    cid = _numeric_id(arguments.get("customer_id"), "customer_id")
    return "GET", f"/customers/{cid}.json", _pick_query(arguments, ("fields",)), None


def _list_inventory_levels(arguments: Json) -> _BuiltRequest:
    query = _pick_query(arguments, ("updated_at_min", "limit"), numeric_fields=("limit",))
    if arguments.get("inventory_item_ids") is not None:
        query["inventory_item_ids"] = _csv_ids(
            arguments["inventory_item_ids"], "inventory_item_ids"
        )
    if arguments.get("location_ids") is not None:
        query["location_ids"] = _csv_ids(arguments["location_ids"], "location_ids")
    return "GET", "/inventory_levels.json", query, None


def _list_collections(arguments: Json) -> _BuiltRequest:
    kind = str(arguments.get("collection_type", "custom"))
    if kind not in {"custom", "smart"}:
        raise ProviderError("failed", "collection_type must be 'custom' or 'smart'.")
    path = "/smart_collections.json" if kind == "smart" else "/custom_collections.json"
    query = _pick_query(
        arguments,
        ("title", "product_id", "since_id", "limit", "fields"),
        numeric_fields=("product_id", "since_id", "limit"),
    )
    return "GET", path, query, None


def _create_draft_order(arguments: Json) -> _BuiltRequest:
    draft = arguments.get("draft_order")
    if not isinstance(draft, dict):
        raise ProviderError("failed", "draft_order must be an object.")
    return "POST", "/draft_orders.json", {}, {"draft_order": cast(Json, draft)}


def _update_product(arguments: Json) -> _BuiltRequest:
    pid = _numeric_id(arguments.get("product_id"), "product_id")
    product = arguments.get("product")
    if not isinstance(product, dict):
        raise ProviderError("failed", "product must be an object.")
    return "PUT", f"/products/{pid}.json", {}, {"product": {"id": int(pid), **cast(Json, product)}}


def _cancel_order(arguments: Json) -> _BuiltRequest:
    oid = _numeric_id(arguments.get("order_id"), "order_id")
    body = {
        field: arguments[field]
        for field in ("reason", "email", "restock", "amount", "currency")
        if arguments.get(field) is not None
    }
    return "POST", f"/orders/{oid}/cancel.json", {}, body


_BUILDERS: dict[str, _RequestBuilder] = {
    "get_shop": _get_shop,
    "list_orders": _list_orders,
    "get_order": _get_order,
    "list_products": _list_products,
    "get_product": _get_product,
    "list_customers": _list_customers,
    "get_customer": _get_customer,
    "list_inventory_levels": _list_inventory_levels,
    "list_locations": _list_locations,
    "list_collections": _list_collections,
    "create_draft_order": _create_draft_order,
    "update_product": _update_product,
    "cancel_order": _cancel_order,
}


def _pick_query(
    arguments: Json,
    names: tuple[str, ...],
    *,
    numeric_fields: tuple[str, ...] = (),
) -> dict[str, str | int]:
    query: dict[str, str | int] = {}
    for name in names:
        if arguments.get(name) is None:
            continue
        value = arguments[name]
        if name in numeric_fields:
            query[name] = int(_numeric_id(value, name))
        else:
            text = str(value)
            if _CONTROL_CHARS.search(text):
                raise ProviderError("failed", f"Invalid control characters in {name}.")
            query[name] = text
    return query


def _scrub(text: str, token: str) -> str:
    cleaned = text.replace(token, "[REDACTED]") if token else text
    return redact(cleaned)


def _shopify_said(response: httpx.Response, token: str) -> str:
    try:
        body: object = response.json()
    except ValueError:
        return _scrub(said_in(response), token)
    if isinstance(body, dict):
        errors = cast(Json, body).get("errors")
        if isinstance(errors, str) and errors.strip():
            return _scrub(" ".join(errors.split())[:300], token)
        if isinstance(errors, dict | list):
            return _scrub(json.dumps(errors)[:300], token)
    return _scrub(said_in(response), token)


def _error_from_response(response: httpx.Response, *, is_read: bool, token: str) -> ProviderError:
    status = response.status_code
    said = _shopify_said(response, token)
    words = f"Shopify said: {said}" if said else f"Shopify answered with an error ({status})."
    if status == 401:
        return ProviderError(
            "token_refused",
            "Shopify no longer accepts this Admin API access token.",
            status=status,
            said=said,
        )
    if busy(response):
        asking = "Shopify says Atlas is asking too often." + (f" It said: {said}" if said else "")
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
    return ProviderError(
        "failed",
        words,
        status=status,
        said=said,
        uncertain=(not is_read and status >= 500),
    )


def _key_refusal(shop_domain: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Shopify rejected that access token for {shop_domain}."
            " Check the token and Admin API scopes, then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            f"Shopify could not find the store {shop_domain}."
            " Check your store domain and try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Shopify is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Shopify could not verify that access token: {error}")
