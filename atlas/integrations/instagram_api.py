"""Instagram Graph API connector with strict numeric ID validation and Bearer auth."""

import json
import re
from collections.abc import Callable, Mapping
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_commerce_social_connectors import INSTAGRAM_APP as INSTAGRAM_APP
from atlas.apps_entry import App
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, dict[str, str | int], Json | None]
type _RequestBuilder = Callable[[Json, str], _BuiltRequest]

__all__ = ["INSTAGRAM_APP", "check_key", "send", "validate_ig_account_id"]

_BASE = "https://graph.facebook.com/v21.0"
_ALLOWED_HOST = "graph.facebook.com"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_NUMERIC_ID = re.compile(r"^\d{1,20}$")
_METRIC_CSV = re.compile(r"^[a-z][a-z0-9_]*(?:,[a-z][a-z0-9_]*)*$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_BODY_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_META_RATE_LIMIT_CODES = frozenset({4, 17, 32, 613, 80000, 80004})
_META_PERMISSION_CODES = frozenset({10, 200, 294})
_VALID_PERIODS = frozenset({"day", "week", "days_28", "lifetime"})
_VALID_MEDIA_TYPES = frozenset({"IMAGE", "REELS", "STORIES", "VIDEO"})

_READ_ACTIONS: frozenset[str] = frozenset(
    {
        "get_account",
        "list_media",
        "get_media",
        "get_media_insights",
        "list_comments",
        "list_stories",
    }
)
_DEFAULT_FIELDS: dict[str, str] = {
    "get_account": ("id,username,name,biography,followers_count,follows_count,media_count,website"),
    "list_media": (
        "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count"
    ),
    "get_media": (
        "id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,"
        "timestamp,username,like_count,comments_count"
    ),
    "list_comments": "id,text,username,timestamp,like_count,hidden",
    "list_stories": "id,media_type,media_product_type,media_url,permalink,timestamp",
}


def validate_ig_account_id(raw: str) -> str:
    """Validate a numeric Instagram Business Account ID."""
    candidate = raw.strip()
    if (
        not candidate
        or _CONTROL_CHARS.search(candidate)
        or not _NUMERIC_ID.fullmatch(candidate)
        or int(candidate) < 1
    ):
        raise ProviderError(
            "needs_reconnect",
            "Enter a valid numeric Instagram Business Account ID (for example 17841405309211844).",
        )
    return candidate


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Run one listed Instagram Graph API operation using Bearer auth and strict ID checks."""
    if action not in _BUILDERS and action != "publish_media":
        raise ProviderError("not_allowed", f"This Instagram operation is not supported: {action}.")

    token = _validated_token(access_token)
    account_id = validate_ig_account_id((settings or {}).get("ig_account_id", ""))

    if action == "publish_media":
        return await _run_publish_media(http, token, arguments, account_id)

    http_method, path, params, body = _BUILDERS[action](arguments, account_id)
    return await _execute(
        http,
        token,
        (http_method, path, params, body),
        is_read=action in _READ_ACTIONS,
    )


async def _run_publish_media(
    http: httpx.AsyncClient,
    token: str,
    arguments: Json,
    account_id: str,
) -> httpx.Response:
    if arguments.get("creation_id") is not None:
        creation_id = _numeric_id(arguments["creation_id"], "creation_id")
        return await _execute(
            http,
            token,
            ("POST", f"/{account_id}/media_publish", {}, {"creation_id": creation_id}),
            is_read=False,
        )

    container_body = _build_media_container(arguments)
    container_resp = await _execute(
        http,
        token,
        ("POST", f"/{account_id}/media", {}, container_body),
        is_read=False,
    )
    creation_id = _parse_creation_id(container_resp)
    return await _execute(
        http,
        token,
        ("POST", f"/{account_id}/media_publish", {}, {"creation_id": creation_id}),
        is_read=False,
    )


async def _execute(
    http: httpx.AsyncClient,
    token: str,
    built: _BuiltRequest,
    *,
    is_read: bool,
) -> httpx.Response:
    http_method, path, params, body = built
    url = _BASE + path
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != _ALLOWED_HOST or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not Meta's Graph API host; Atlas sent nothing.",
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
        raise _error_from_response(response, is_read=is_read, token=token)
    return response


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify the Instagram Graph API access token and IG account ID with `get_account`."""
    del app, secrets
    try:
        account_id = validate_ig_account_id(settings.get("ig_account_id", ""))
        _validated_token(key)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    try:
        response = await send(
            http, key, "get_account", {}, {**settings, "ig_account_id": account_id}
        )
    except ProviderError as error:
        raise _key_refusal(account_id, error) from error
    except httpx.HTTPError as error:
        raise KeyRefused("Instagram did not answer. Nothing was stored; try again.") from error

    return _parse_account(response, account_id)


def _parse_account(response: httpx.Response, account_id: str) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Instagram returned an unreadable account response.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Instagram returned an unreadable account response.")
    body = cast(Json, payload)
    returned_id = body.get("id")
    if not isinstance(returned_id, str) or not returned_id.strip():
        raise KeyRefused("Instagram did not return an account ID for that access token.")
    username = body.get("username")
    name = body.get("name")
    display = (
        f"@{username.strip()}"
        if isinstance(username, str) and username.strip()
        else (name.strip() if isinstance(name, str) and name.strip() else account_id)
    )
    return KeyAccount(key=account_id, name=display)


def _parse_creation_id(response: httpx.Response) -> str:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise ProviderError(
            "failed", "Instagram returned an unreadable media container."
        ) from error
    if not isinstance(payload, dict):
        raise ProviderError("failed", "Instagram returned an unreadable media container.")
    return _numeric_id(cast(Json, payload).get("id"), "creation_id")


def _validated_token(raw: str) -> str:
    token = raw.strip()
    if not token or _CONTROL_CHARS.search(token):
        raise ProviderError(
            "needs_reconnect",
            "Connect Instagram again with a valid Graph API access token.",
        )
    return token


def _numeric_id(value: object, field: str) -> str:
    if isinstance(value, bool):
        raise ProviderError("failed", f"{field} must be a positive numeric Instagram ID.")
    text = str(value).strip()
    if not _NUMERIC_ID.fullmatch(text) or int(text) < 1:
        raise ProviderError("failed", f"{field} must be a positive numeric Instagram ID.")
    return text


def _bounded_limit(raw: object) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or not (1 <= raw <= 100):
        raise ProviderError("failed", "limit must be an integer between 1 and 100.")
    return raw


def _clean_text(raw: object, field: str) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ProviderError("failed", f"{field} must be a string.")
    text = raw.strip()
    if _CONTROL_CHARS.search(text):
        raise ProviderError("failed", f"Invalid control characters in {field}.")
    return text


def _clean_body_text(raw: object, field: str, *, max_length: int) -> str:
    if not isinstance(raw, str):
        raise ProviderError("failed", f"{field} must be a string.")
    text = raw.strip()
    if not text or len(text) > max_length or _BODY_CONTROL_CHARS.search(text):
        raise ProviderError(
            "failed",
            f"{field} must be a non-empty string up to {max_length} characters without control"
            " characters.",
        )
    return text


def _validated_https_url(raw: object, field: str) -> str:
    url = _clean_text(raw, field)
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ProviderError("failed", f"{field} must be a valid https:// URL.")
    return url


def _get_account(arguments: Json, account_id: str) -> _BuiltRequest:
    fields = _clean_text(arguments.get("fields"), "fields") or _DEFAULT_FIELDS["get_account"]
    return "GET", f"/{account_id}", {"fields": fields}, None


def _list_media(arguments: Json, account_id: str) -> _BuiltRequest:
    query = _paged_query("list_media", arguments)
    for name in ("since", "until"):
        if text := _clean_text(arguments.get(name), name):
            query[name] = text
    return "GET", f"/{account_id}/media", query, None


def _get_media(arguments: Json, _account_id: str) -> _BuiltRequest:
    media_id = _numeric_id(arguments.get("media_id"), "media_id")
    fields = _clean_text(arguments.get("fields"), "fields") or _DEFAULT_FIELDS["get_media"]
    return "GET", f"/{media_id}", {"fields": fields}, None


def _get_media_insights(arguments: Json, _account_id: str) -> _BuiltRequest:
    media_id = _numeric_id(arguments.get("media_id"), "media_id")
    metric = _clean_text(arguments.get("metric"), "metric")
    if not metric or not _METRIC_CSV.fullmatch(metric):
        raise ProviderError(
            "failed",
            "metric must be a comma-separated list of lowercase Instagram insight metric names.",
        )
    query: dict[str, str | int] = {"metric": metric}
    if period := _clean_text(arguments.get("period"), "period"):
        if period not in _VALID_PERIODS:
            raise ProviderError("failed", "period must be day, week, days_28, or lifetime.")
        query["period"] = period
    return "GET", f"/{media_id}/insights", query, None


def _list_comments(arguments: Json, _account_id: str) -> _BuiltRequest:
    media_id = _numeric_id(arguments.get("media_id"), "media_id")
    return "GET", f"/{media_id}/comments", _paged_query("list_comments", arguments), None


def _list_stories(arguments: Json, account_id: str) -> _BuiltRequest:
    return "GET", f"/{account_id}/stories", _paged_query("list_stories", arguments), None


def _build_media_container(arguments: Json) -> Json:
    has_image = arguments.get("image_url") is not None
    has_video = arguments.get("video_url") is not None
    if not has_image and not has_video:
        raise ProviderError(
            "failed", "publish_media requires creation_id, image_url, or video_url."
        )
    if has_image and has_video:
        raise ProviderError("failed", "Provide either image_url or video_url, not both.")

    body: Json = {}
    if has_image:
        body["image_url"] = _validated_https_url(arguments["image_url"], "image_url")
    else:
        body["video_url"] = _validated_https_url(arguments["video_url"], "video_url")
    if arguments.get("media_type") is not None:
        media_type = _clean_text(arguments["media_type"], "media_type")
        if media_type not in _VALID_MEDIA_TYPES:
            raise ProviderError("failed", "media_type must be IMAGE, REELS, STORIES, or VIDEO.")
        body["media_type"] = media_type
    if arguments.get("caption") is not None:
        body["caption"] = _clean_body_text(arguments["caption"], "caption", max_length=2200)
    if arguments.get("share_to_feed") is not None:
        if not isinstance(arguments["share_to_feed"], bool):
            raise ProviderError("failed", "share_to_feed must be a boolean.")
        body["share_to_feed"] = arguments["share_to_feed"]
    if arguments.get("location_id") is not None:
        body["location_id"] = _numeric_id(arguments["location_id"], "location_id")
    return body


def _reply_to_comment(arguments: Json, _account_id: str) -> _BuiltRequest:
    comment_id = _numeric_id(arguments.get("comment_id"), "comment_id")
    message = _clean_body_text(arguments.get("message"), "message", max_length=2200)
    return "POST", f"/{comment_id}/replies", {}, {"message": message}


_BUILDERS: dict[str, _RequestBuilder] = {
    "get_account": _get_account,
    "list_media": _list_media,
    "get_media": _get_media,
    "get_media_insights": _get_media_insights,
    "list_comments": _list_comments,
    "list_stories": _list_stories,
    "reply_to_comment": _reply_to_comment,
}


def _paged_query(action: str, arguments: Json) -> dict[str, str | int]:
    query: dict[str, str | int] = {
        "fields": _clean_text(arguments.get("fields"), "fields") or _DEFAULT_FIELDS[action]
    }
    if arguments.get("limit") is not None:
        query["limit"] = _bounded_limit(arguments["limit"])
    for cursor in ("after", "before"):
        if text := _clean_text(arguments.get(cursor), cursor):
            query[cursor] = text
    return query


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

    words = f"Instagram said: {said}" if said else f"Instagram answered with an error ({status})."
    if status == 401 or meta_code == 190:
        return ProviderError(
            "token_refused",
            "Instagram no longer accepts this access token.",
            status=status,
            said=said,
        )
    if busy(response) or meta_code in _META_RATE_LIMIT_CODES:
        asking = "Instagram says Atlas is asking too often." + (f" It said: {said}" if said else "")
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
            f"Instagram rejected that access token for account {account_id}."
            " Check your Graph API token and Instagram permissions, then try again."
        )
    if error.kind == "not_found" or error.status == 404:
        return KeyRefused(
            f"Instagram could not find account {account_id}."
            " Check your Instagram Business Account ID and try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Instagram is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Instagram could not verify that access token: {error}")
