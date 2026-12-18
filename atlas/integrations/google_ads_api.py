"""Google Ads REST API connector with customer ID validation and read-only GAQL enforcement."""

import json
import re
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_entry import App
from atlas.apps_growth_connectors import GOOGLE_ADS_APP as GOOGLE_ADS_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, Json | None]
type _RequestBuilder = Callable[[Json, str], _BuiltRequest]

__all__ = [
    "GOOGLE_ADS_APP",
    "check_key",
    "normalize_customer_id",
    "send",
    "validate_gaql",
]

_BASE = "https://googleads.googleapis.com"
_API_VERSION = "v18"
_ALLOWED_HOST = "googleads.googleapis.com"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_HYPHENATED_DIGITS = re.compile(r"^\d+(?:-\d+)*$")
_TEN_DIGITS = re.compile(r"^\d{10}$")
_NUMERIC_ID = re.compile(r"^\d{1,20}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_GAQL_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_STRING_LITERAL = re.compile(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"")
_FORBIDDEN_GAQL_KEYWORDS = frozenset(
    {
        "insert",
        "update",
        "delete",
        "drop",
        "alter",
        "create",
        "truncate",
        "merge",
        "mutate",
        "exec",
        "execute",
        "grant",
        "revoke",
        "into",
        "set",
        "call",
        "replace",
        "remove",
        "union",
    }
)
_ALLOWED_STATUSES = frozenset({"ENABLED", "PAUSED", "REMOVED"})
_ALLOWED_DATE_RANGES = frozenset(
    {
        "TODAY",
        "YESTERDAY",
        "LAST_7_DAYS",
        "LAST_14_DAYS",
        "LAST_30_DAYS",
        "THIS_MONTH",
        "LAST_MONTH",
    }
)
_MIN_BUDGET_MICROS = 10_000
_MAX_BUDGET_MICROS = 10_000_000_000_000
_READ_ACTIONS: frozenset[str] = frozenset(
    {
        "list_accessible_customers",
        "get_customer",
        "search_campaigns",
        "get_campaign_metrics",
        "search_ad_groups",
        "search_keywords",
        "search_gaql",
    }
)


def normalize_customer_id(raw: str, field: str = "customer_id") -> str:
    """Validate and normalize a 10-digit Google Ads Customer ID (hyphens stripped)."""
    candidate = raw.strip()
    if (
        not candidate
        or _CONTROL_CHARS.search(candidate)
        or not _HYPHENATED_DIGITS.fullmatch(candidate)
    ):
        raise ProviderError(
            "needs_reconnect",
            f"Enter a valid 10-digit Google Ads {field} (for example 123-456-7890).",
        )
    digits = candidate.replace("-", "")
    if not _TEN_DIGITS.fullmatch(digits):
        raise ProviderError(
            "needs_reconnect",
            f"Enter a valid 10-digit Google Ads {field} (for example 123-456-7890).",
        )
    return digits


def validate_gaql(query: str) -> str:
    """Ensure a GAQL query is strictly a single read-only `SELECT ... FROM ...` statement."""
    cleaned = query.strip()
    if not cleaned or len(cleaned) > 8192 or _GAQL_CONTROL_CHARS.search(cleaned):
        raise ProviderError("not_allowed", "GAQL query must be a non-empty read-only SELECT query.")
    unquoted = _STRING_LITERAL.sub(" '' ", cleaned)
    if ";" in unquoted or "--" in unquoted or "/*" in unquoted or "*/" in unquoted:
        raise ProviderError(
            "not_allowed",
            "GAQL queries must be a single SELECT statement without comments or semicolons.",
        )
    if not re.match(r"^SELECT\s+", unquoted, re.IGNORECASE):
        raise ProviderError("not_allowed", "GAQL queries must start with SELECT.")
    if not re.search(r"\bFROM\s+[a-z][a-z0-9_]*\b", unquoted, re.IGNORECASE):
        raise ProviderError("not_allowed", "GAQL queries must specify a FROM resource.")
    tokens = set(re.findall(r"\b[a-z_]+\b", unquoted.lower()))
    if tokens & _FORBIDDEN_GAQL_KEYWORDS:
        raise ProviderError(
            "not_allowed",
            "GAQL search only permits read-only SELECT queries; mutating keywords are blocked.",
        )
    return cleaned


async def send(
    http: httpx.AsyncClient,
    credentials: tuple[str, str],
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Execute one listed Google Ads REST operation with `(access_token, developer_token)`."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Google Ads operation is not supported: {action}.")

    raw_token, raw_dev_token = credentials
    token = _validated_secret(raw_token, "OAuth Bearer access token")
    dev_token = _validated_secret(raw_dev_token, "Developer Token")
    eff_settings = settings or {}

    raw_login = eff_settings.get("login_customer_id", "").strip()
    login_customer_id = normalize_customer_id(raw_login, "login_customer_id") if raw_login else ""
    customer_id = _effective_customer_id(action, arguments, eff_settings)

    http_method, path, body = builder(arguments, customer_id)
    url = _BASE + path
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != _ALLOWED_HOST or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not Google Ads' API host; Atlas sent nothing.",
        )

    headers = {
        "Authorization": f"Bearer {token}",
        "developer-token": dev_token,
        "Accept": "application/json",
    }
    if login_customer_id:
        headers["login-customer-id"] = login_customer_id

    content: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        content = json.dumps(body).encode("utf-8")

    response = await api_responses.bounded_request(
        http,
        http_method,
        url,
        params=None,
        headers=headers,
        content=content,
        maximum=_MAX_RESPONSE_BYTES,
    )
    if response.is_error:
        raise _error_from_response(
            response,
            is_read=action in _READ_ACTIONS,
            secret_values=(token, dev_token),
        )
    return response


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify OAuth Bearer token, Developer Token, and Customer ID via `get_customer`."""
    del app
    dev_token = (secrets or {}).get("developer_token", "")
    try:
        cid = normalize_customer_id(settings.get("customer_id", ""), "customer_id")
        if raw_login := settings.get("login_customer_id", "").strip():
            normalize_customer_id(raw_login, "login_customer_id")
        _validated_secret(key, "OAuth Bearer access token")
        _validated_secret(dev_token, "Developer Token")
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    try:
        response = await send(
            http, (key, dev_token), "get_customer", {}, {**settings, "customer_id": cid}
        )
    except ProviderError as error:
        raise _key_refusal(cid, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused("Google Ads did not answer. Nothing was stored; try again.") from error

    return _parse_customer_account(response, cid)


def _parse_customer_account(response: httpx.Response, cid: str) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Google Ads returned an unreadable customer response.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Google Ads returned an unreadable customer response.")

    results = cast(Json, payload).get("results")
    customer: Json = {}
    if isinstance(results, list) and results and isinstance(results[0], dict):
        first = cast(Json, results[0]).get("customer")
        if isinstance(first, dict):
            customer = cast(Json, first)
    name = customer.get("descriptiveName")
    return KeyAccount(
        key=cid,
        name=name.strip() if isinstance(name, str) and name.strip() else f"Google Ads {cid}",
    )


def _effective_customer_id(action: str, arguments: Json, settings: Mapping[str, str]) -> str:
    raw_customer = arguments.get("customer_id")
    if raw_customer is not None:
        return normalize_customer_id(str(raw_customer), "customer_id")
    if action == "list_accessible_customers":
        return ""
    return normalize_customer_id(settings.get("customer_id", ""), "customer_id")


def _validated_secret(raw: str, label: str) -> str:
    cleaned = raw.strip()
    if not cleaned or _CONTROL_CHARS.search(cleaned):
        raise ProviderError("needs_reconnect", f"Connect Google Ads again with a valid {label}.")
    return cleaned


def _numeric_id(value: object, field: str) -> str:
    if isinstance(value, bool):
        raise ProviderError("failed", f"{field} must be a positive numeric Google Ads ID.")
    text = str(value).strip()
    if not _NUMERIC_ID.fullmatch(text) or int(text) < 1:
        raise ProviderError("failed", f"{field} must be a positive numeric Google Ads ID.")
    return text


def _bounded_limit(arguments: Json, field: str = "limit", default: int = 100) -> int:
    raw = arguments.get(field, default)
    if isinstance(raw, bool) or not isinstance(raw, int) or not (1 <= raw <= 1000):
        raise ProviderError("failed", f"{field} must be an integer between 1 and 1000.")
    return raw


def _search_path(customer_id: str) -> str:
    return f"/{_API_VERSION}/customers/{customer_id}/googleAds:search"


def _status_clause(arguments: Json, column: str, label: str) -> str | None:
    status = arguments.get("status")
    if not status:
        return None
    if str(status) not in _ALLOWED_STATUSES:
        raise ProviderError("failed", f"Unsupported {label} status: {status!r}.")
    return f"{column} = '{status}'"


def _date_clause(arguments: Json) -> str | None:
    start_s, end_s = arguments.get("start_date"), arguments.get("end_date")
    if start_s or end_s:
        if not (isinstance(start_s, str) and isinstance(end_s, str)):
            raise ProviderError("failed", "Provide both start_date and end_date (YYYY-MM-DD).")
        try:
            start_d, end_d = date.fromisoformat(start_s), date.fromisoformat(end_s)
        except ValueError as error:
            raise ProviderError("failed", f"Invalid YYYY-MM-DD date: {error}") from error
        if end_d < start_d:
            raise ProviderError("failed", "end_date must be on or after start_date.")
        return f"segments.date BETWEEN '{start_s}' AND '{end_s}'"
    date_range = arguments.get("date_range")
    if not date_range:
        return None
    if str(date_range) not in _ALLOWED_DATE_RANGES:
        raise ProviderError("failed", f"Unsupported date_range: {date_range!r}.")
    return f"segments.date DURING {date_range}"


def _list_accessible_customers(_arguments: Json, _customer_id: str) -> _BuiltRequest:
    return "GET", f"/{_API_VERSION}/customers:listAccessibleCustomers", None


def _get_customer(_arguments: Json, customer_id: str) -> _BuiltRequest:
    query = (
        "SELECT customer.id, customer.descriptive_name, customer.currency_code,"
        " customer.time_zone, customer.status, customer.manager FROM customer LIMIT 1"
    )
    return "POST", _search_path(customer_id), {"query": query}


def _search_campaigns(arguments: Json, customer_id: str) -> _BuiltRequest:
    clause = _status_clause(arguments, "campaign.status", "campaign")
    where = f" WHERE {clause}" if clause else ""
    limit = _bounded_limit(arguments)
    query = (
        "SELECT campaign.id, campaign.name, campaign.status, campaign.advertising_channel_type,"
        " campaign.campaign_budget, campaign_budget.amount_micros"
        f" FROM campaign{where} ORDER BY campaign.id LIMIT {limit}"
    )
    return "POST", _search_path(customer_id), {"query": query}


def _get_campaign_metrics(arguments: Json, customer_id: str) -> _BuiltRequest:
    clauses: list[str] = []
    if arguments.get("campaign_id") is not None:
        clauses.append(f"campaign.id = {_numeric_id(arguments['campaign_id'], 'campaign_id')}")
    if period := _date_clause(arguments):
        clauses.append(period)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    limit = _bounded_limit(arguments)
    query = (
        "SELECT campaign.id, campaign.name, campaign.status, metrics.impressions,"
        " metrics.clicks, metrics.cost_micros, metrics.conversions, metrics.conversions_value"
        f" FROM campaign{where} ORDER BY metrics.cost_micros DESC LIMIT {limit}"
    )
    return "POST", _search_path(customer_id), {"query": query}


def _search_ad_groups(arguments: Json, customer_id: str) -> _BuiltRequest:
    clauses: list[str] = []
    if arguments.get("campaign_id") is not None:
        clauses.append(f"campaign.id = {_numeric_id(arguments['campaign_id'], 'campaign_id')}")
    if status_c := _status_clause(arguments, "ad_group.status", "ad group"):
        clauses.append(status_c)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    limit = _bounded_limit(arguments)
    query = (
        "SELECT ad_group.id, ad_group.name, ad_group.status, ad_group.cpc_bid_micros,"
        f" campaign.id, campaign.name FROM ad_group{where} ORDER BY ad_group.id LIMIT {limit}"
    )
    return "POST", _search_path(customer_id), {"query": query}


def _search_keywords(arguments: Json, customer_id: str) -> _BuiltRequest:
    clauses = ["ad_group_criterion.type = 'KEYWORD'"]
    if arguments.get("campaign_id") is not None:
        clauses.append(f"campaign.id = {_numeric_id(arguments['campaign_id'], 'campaign_id')}")
    if arguments.get("ad_group_id") is not None:
        clauses.append(f"ad_group.id = {_numeric_id(arguments['ad_group_id'], 'ad_group_id')}")
    if status_c := _status_clause(arguments, "ad_group_criterion.status", "keyword"):
        clauses.append(status_c)
    where = f" WHERE {' AND '.join(clauses)}"
    limit = _bounded_limit(arguments)
    query = (
        "SELECT ad_group_criterion.criterion_id, ad_group_criterion.keyword.text,"
        " ad_group_criterion.keyword.match_type, ad_group_criterion.status,"
        " ad_group.id, campaign.id, metrics.impressions, metrics.clicks, metrics.cost_micros"
        f" FROM keyword_view{where} LIMIT {limit}"
    )
    return "POST", _search_path(customer_id), {"query": query}


def _search_gaql(arguments: Json, customer_id: str) -> _BuiltRequest:
    raw_query = arguments.get("query")
    if not isinstance(raw_query, str):
        raise ProviderError("not_allowed", "query must be a read-only GAQL SELECT string.")
    body: Json = {"query": validate_gaql(raw_query)}
    if arguments.get("page_size") is not None:
        body["pageSize"] = _bounded_limit(arguments, "page_size")
    if arguments.get("page_token") is not None:
        token = str(arguments["page_token"])
        if _CONTROL_CHARS.search(token):
            raise ProviderError("failed", "Invalid page_token.")
        body["pageToken"] = token
    return "POST", _search_path(customer_id), body


def _mutate_campaign_status(arguments: Json, customer_id: str, target_status: str) -> _BuiltRequest:
    cid = _numeric_id(arguments.get("campaign_id"), "campaign_id")
    return (
        "POST",
        f"/{_API_VERSION}/customers/{customer_id}/campaigns:mutate",
        {
            "operations": [
                {
                    "update": {
                        "resourceName": f"customers/{customer_id}/campaigns/{cid}",
                        "status": target_status,
                    },
                    "updateMask": "status",
                }
            ]
        },
    )


def _pause_campaign(arguments: Json, customer_id: str) -> _BuiltRequest:
    return _mutate_campaign_status(arguments, customer_id, "PAUSED")


def _enable_campaign(arguments: Json, customer_id: str) -> _BuiltRequest:
    return _mutate_campaign_status(arguments, customer_id, "ENABLED")


def _update_campaign_budget(arguments: Json, customer_id: str) -> _BuiltRequest:
    bid = _numeric_id(arguments.get("budget_id"), "budget_id")
    amount = arguments.get("amount_micros")
    if (
        isinstance(amount, bool)
        or not isinstance(amount, int)
        or not (_MIN_BUDGET_MICROS <= amount <= _MAX_BUDGET_MICROS)
    ):
        raise ProviderError(
            "failed",
            f"amount_micros must be an integer between {_MIN_BUDGET_MICROS}"
            f" and {_MAX_BUDGET_MICROS}.",
        )
    return (
        "POST",
        f"/{_API_VERSION}/customers/{customer_id}/campaignBudgets:mutate",
        {
            "operations": [
                {
                    "update": {
                        "resourceName": f"customers/{customer_id}/campaignBudgets/{bid}",
                        "amountMicros": str(amount),
                    },
                    "updateMask": "amount_micros",
                }
            ]
        },
    )


_BUILDERS: dict[str, _RequestBuilder] = {
    "list_accessible_customers": _list_accessible_customers,
    "get_customer": _get_customer,
    "search_campaigns": _search_campaigns,
    "get_campaign_metrics": _get_campaign_metrics,
    "search_ad_groups": _search_ad_groups,
    "search_keywords": _search_keywords,
    "search_gaql": _search_gaql,
    "pause_campaign": _pause_campaign,
    "enable_campaign": _enable_campaign,
    "update_campaign_budget": _update_campaign_budget,
}


def _scrub(text: str, secret_values: tuple[str, ...]) -> str:
    cleaned = text
    for secret in secret_values:
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return redact(cleaned)


def _error_from_response(
    response: httpx.Response, *, is_read: bool, secret_values: tuple[str, ...]
) -> ProviderError:
    status = response.status_code
    said = _scrub(said_in(response), secret_values)
    words = f"Google Ads said: {said}" if said else f"Google Ads answered with an error ({status})."
    if status == 401:
        return ProviderError(
            "token_refused",
            "Google Ads no longer accepts this OAuth access token.",
            status=status,
            said=said,
        )
    if busy(response):
        asking = "Google Ads says Atlas is asking too often." + (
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
    return ProviderError(
        "failed",
        words,
        status=status,
        said=said,
        uncertain=(not is_read and status >= 500),
    )


def _key_refusal(customer_id: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Google Ads rejected those credentials for customer {customer_id}."
            " Check your OAuth Bearer token, Developer Token, and Manager Account ID,"
            " then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            f"Google Ads could not find customer {customer_id}. Check your 10-digit Customer ID."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Google Ads is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Google Ads could not verify those credentials: {error}")
