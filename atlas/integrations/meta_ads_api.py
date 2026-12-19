"""Meta Marketing API connector with ad account ID validation and Bearer auth."""

import json
import re
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_entry import App
from atlas.apps_growth_connectors import META_ADS_APP as META_ADS_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, dict[str, str | int], Json | None]
type _RequestBuilder = Callable[[Json, str], _BuiltRequest]

__all__ = ["META_ADS_APP", "check_key", "normalize_ad_account_id", "send"]

_BASE = "https://graph.facebook.com/v21.0"
_ALLOWED_HOST = "graph.facebook.com"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_AD_ACCOUNT_ID = re.compile(r"^(?:act_)?(\d{1,20})$")
_NUMERIC_ID = re.compile(r"^\d{1,20}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_META_RATE_LIMIT_CODES = frozenset({4, 17, 32, 613, 80000, 80004})
_META_PERMISSION_CODES = frozenset({10, 200, 294})

_READ_ACTIONS: frozenset[str] = frozenset(
    {
        "get_ad_account",
        "list_campaigns",
        "list_ad_sets",
        "list_ads",
        "get_insights",
        "list_custom_audiences",
    }
)
_DEFAULT_FIELDS: dict[str, str] = {
    "get_ad_account": "id,account_id,name,account_status,currency,timezone_name,amount_spent",
    "list_campaigns": "id,name,status,effective_status,objective,daily_budget,lifetime_budget",
    "list_ad_sets": "id,name,campaign_id,status,effective_status,daily_budget,optimization_goal",
    "list_ads": "id,name,adset_id,campaign_id,status,effective_status",
    "get_insights": "campaign_id,campaign_name,impressions,clicks,spend,ctr,cpc,actions",
    "list_custom_audiences": (
        "id,name,subtype,approximate_count_lower_bound,approximate_count_upper_bound"
    ),
}


def normalize_ad_account_id(raw: str) -> str:
    """Validate and normalize a Meta Ad Account ID (`act_<digits>` or raw digits)."""
    candidate = raw.strip()
    match = _AD_ACCOUNT_ID.fullmatch(candidate)
    if not match or _CONTROL_CHARS.search(candidate):
        raise ProviderError(
            "needs_reconnect",
            "Enter a valid Meta Ad Account ID in the form act_<digits>"
            " (for example act_123456789).",
        )
    return f"act_{match[1]}"


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Run one listed Meta Marketing API operation using Bearer auth and strict ID checks."""
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Meta Ads operation is not supported: {action}.")

    token = _validated_token(access_token)
    account_id = normalize_ad_account_id((settings or {}).get("ad_account_id", ""))

    http_method, path, params, body = builder(arguments, account_id)
    url = _BASE + path
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != _ALLOWED_HOST or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not Meta's Marketing API host; Atlas sent nothing.",
        )

    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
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
    """Verify the Meta Marketing API access token and Ad Account ID with `get_ad_account`."""
    del app, secrets
    try:
        account_id = normalize_ad_account_id(settings.get("ad_account_id", ""))
        _validated_token(key)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    try:
        response = await send(
            http, key, "get_ad_account", {}, {**settings, "ad_account_id": account_id}
        )
    except ProviderError as error:
        raise _key_refusal(account_id, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused("Meta Ads did not answer. Nothing was stored; try again.") from error

    return _parse_account(response, account_id)


def _parse_account(response: httpx.Response, account_id: str) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Meta Ads returned an unreadable ad account response.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Meta Ads returned an unreadable ad account response.")
    body = cast(Json, payload)
    returned_id = body.get("id")
    if not isinstance(returned_id, str) or not returned_id.strip():
        raise KeyRefused("Meta Ads did not return an ad account ID for that access token.")
    name = body.get("name")
    return KeyAccount(
        key=account_id,
        name=name.strip() if isinstance(name, str) and name.strip() else account_id,
    )


def _validated_token(raw: str) -> str:
    token = raw.strip()
    if not token or _CONTROL_CHARS.search(token):
        raise ProviderError(
            "needs_reconnect",
            "Connect Meta Ads again with a valid Marketing API access token.",
        )
    return token


def _numeric_id(value: object, field: str) -> str:
    if isinstance(value, bool):
        raise ProviderError("failed", f"{field} must be a positive numeric Meta ID.")
    text = str(value).strip()
    if not _NUMERIC_ID.fullmatch(text) or int(text) < 1:
        raise ProviderError("failed", f"{field} must be a positive numeric Meta ID.")
    return text


def _get_ad_account(arguments: Json, account_id: str) -> _BuiltRequest:
    fields = _clean_text(arguments.get("fields"), "fields") or _DEFAULT_FIELDS["get_ad_account"]
    return "GET", f"/{account_id}", {"fields": fields}, None


def _list_campaigns(arguments: Json, account_id: str) -> _BuiltRequest:
    return "GET", f"/{account_id}/campaigns", _list_query("list_campaigns", arguments), None


def _list_ad_sets(arguments: Json, account_id: str) -> _BuiltRequest:
    scope = (
        _numeric_id(arguments["campaign_id"], "campaign_id")
        if arguments.get("campaign_id") is not None
        else account_id
    )
    return "GET", f"/{scope}/adsets", _list_query("list_ad_sets", arguments), None


def _list_ads(arguments: Json, account_id: str) -> _BuiltRequest:
    if arguments.get("adset_id") is not None:
        scope = _numeric_id(arguments["adset_id"], "adset_id")
    elif arguments.get("campaign_id") is not None:
        scope = _numeric_id(arguments["campaign_id"], "campaign_id")
    else:
        scope = account_id
    return "GET", f"/{scope}/ads", _list_query("list_ads", arguments), None


def _get_insights(arguments: Json, account_id: str) -> _BuiltRequest:
    query: dict[str, str | int] = {
        "fields": _clean_text(arguments.get("fields"), "fields") or _DEFAULT_FIELDS["get_insights"]
    }
    for name in ("level", "date_preset", "breakdowns", "time_increment", "after"):
        if text := _clean_text(arguments.get(name), name):
            query[name] = text
    if arguments.get("time_range") is not None:
        query["time_range"] = _encode_time_range(arguments["time_range"])
    if arguments.get("limit") is not None:
        query["limit"] = _bounded_limit(arguments["limit"])
    return "GET", f"/{account_id}/insights", query, None


def _encode_time_range(raw: object) -> str:
    if not isinstance(raw, dict):
        raise ProviderError("failed", "time_range must be an object with since and until.")
    tr_obj = cast(Json, raw)
    since, until = str(tr_obj.get("since", "")), str(tr_obj.get("until", ""))
    try:
        since_d, until_d = date.fromisoformat(since), date.fromisoformat(until)
    except ValueError as error:
        raise ProviderError("failed", f"Invalid time_range YYYY-MM-DD: {error}") from error
    if until_d < since_d:
        raise ProviderError("failed", "time_range.until must be on or after since.")
    return json.dumps({"since": since, "until": until}, separators=(",", ":"))


def _list_custom_audiences(arguments: Json, account_id: str) -> _BuiltRequest:
    return (
        "GET",
        f"/{account_id}/customaudiences",
        _list_query("list_custom_audiences", arguments),
        None,
    )


def _pause_campaign(arguments: Json, _account_id: str) -> _BuiltRequest:
    cid = _numeric_id(arguments.get("campaign_id"), "campaign_id")
    return "POST", f"/{cid}", {}, {"status": "PAUSED"}


def _enable_campaign(arguments: Json, _account_id: str) -> _BuiltRequest:
    cid = _numeric_id(arguments.get("campaign_id"), "campaign_id")
    return "POST", f"/{cid}", {}, {"status": "ACTIVE"}


def _update_campaign_budget(arguments: Json, _account_id: str) -> _BuiltRequest:
    cid = _numeric_id(arguments.get("campaign_id"), "campaign_id")
    budget = arguments.get("daily_budget")
    if (
        isinstance(budget, bool)
        or not isinstance(budget, int)
        or not (100 <= budget <= 1_000_000_000)
    ):
        raise ProviderError(
            "failed",
            "daily_budget must be an integer in minor currency units between 100 and 1000000000.",
        )
    return "POST", f"/{cid}", {}, {"daily_budget": budget}


_BUILDERS: dict[str, _RequestBuilder] = {
    "get_ad_account": _get_ad_account,
    "list_campaigns": _list_campaigns,
    "list_ad_sets": _list_ad_sets,
    "list_ads": _list_ads,
    "get_insights": _get_insights,
    "list_custom_audiences": _list_custom_audiences,
    "pause_campaign": _pause_campaign,
    "enable_campaign": _enable_campaign,
    "update_campaign_budget": _update_campaign_budget,
}


def _list_query(action: str, arguments: Json) -> dict[str, str | int]:
    query: dict[str, str | int] = {
        "fields": _clean_text(arguments.get("fields"), "fields") or _DEFAULT_FIELDS[action]
    }
    if arguments.get("effective_status") is not None:
        statuses = arguments["effective_status"]
        if not isinstance(statuses, list):
            raise ProviderError("failed", "effective_status must be a list of status strings.")
        cleaned = [str(item) for item in cast(list[object], statuses)]
        query["effective_status"] = json.dumps(cleaned, separators=(",", ":"))
    if arguments.get("limit") is not None:
        query["limit"] = _bounded_limit(arguments["limit"])
    if after := _clean_text(arguments.get("after"), "after"):
        query["after"] = after
    return query


def _bounded_limit(raw: object) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or not (1 <= raw <= 100):
        raise ProviderError("failed", "limit must be an integer between 1 and 100.")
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


def _meta_error_codes(response: httpx.Response) -> tuple[int | None, int | None]:
    try:
        parsed: object = response.json()
    except ValueError:
        return None, None
    if not isinstance(parsed, dict):
        return None, None
    err = cast(Json, parsed).get("error")
    if not isinstance(err, dict):
        return None, None
    err_obj = cast(Json, err)
    code = cast(int, err_obj["code"]) if isinstance(err_obj.get("code"), int) else None
    subcode = (
        cast(int, err_obj["error_subcode"])
        if isinstance(err_obj.get("error_subcode"), int)
        else None
    )
    return code, subcode


def _error_from_response(response: httpx.Response, *, is_read: bool, token: str) -> ProviderError:
    status = response.status_code
    said = _scrub(said_in(response), token)
    meta_code, meta_subcode = _meta_error_codes(response)

    words = f"Meta Ads said: {said}" if said else f"Meta Ads answered with an error ({status})."
    if status == 401 or meta_code == 190:
        return ProviderError(
            "token_refused",
            "Meta Ads no longer accepts this access token.",
            status=status,
            said=said,
        )
    if busy(response) or meta_code in _META_RATE_LIMIT_CODES:
        asking = "Meta Ads says Atlas is asking too often." + (f" It said: {said}" if said else "")
        return ProviderError(
            "rate_limited",
            asking,
            retry_after=retry_after(response),
            status=status,
            said=said,
        )
    if status == 403 or meta_code in _META_PERMISSION_CODES:
        return ProviderError("not_allowed", words, status=status, said=said)
    if status == 404 or (meta_code == 100 and meta_subcode == 33):
        return ProviderError("not_found", words, status=status, said=said)
    return ProviderError(
        "failed",
        words,
        status=status,
        said=said,
        uncertain=(not is_read and status >= 500),
    )


def _key_refusal(account_id: str, error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            f"Meta Ads rejected that access token for {account_id}."
            " Check your Marketing API token and ad account permissions, then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            f"Meta Ads could not find {account_id}. Check your Ad Account ID and try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Meta Ads is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Meta Ads could not verify that access token: {error}")
