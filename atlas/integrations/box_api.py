"""Box REST API v2.0 connector with strict numeric ID validation and Bearer auth."""

import json
import re
from collections.abc import Callable, Mapping
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_entry import App
from atlas.apps_workplace_connectors import BOX_APP as BOX_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, dict[str, str | int], Json | None]
type _RequestBuilder = Callable[[Json], _BuiltRequest]

__all__ = ["BOX_APP", "check_key", "send", "validate_box_id"]

_BASE = "https://api.box.com/2.0"
_ALLOWED_HOST = "api.box.com"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_NUMERIC_ID = re.compile(r"^\d{1,20}$")
_CSV_NUMERIC_IDS = re.compile(r"^\d{1,20}(?:,\d{1,20})*$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_SHARED_LINK_ACCESS = frozenset({"open", "company", "collaborators"})
_SHARED_LINK_PERMISSIONS = ("can_download", "can_preview", "can_edit")
_SEARCH_TYPES = frozenset({"file", "folder", "web_link"})
_SORT_FIELDS = frozenset({"id", "name", "date", "size"})
_DIRECTIONS = frozenset({"ASC", "DESC"})


def validate_box_id(value: object, field: str = "id", *, allow_zero: bool = False) -> str:
    """Validate a Box numeric file or folder ID (allowing '0' only for the root folder)."""
    if isinstance(value, bool) or value is None:
        raise ProviderError("failed", f"{field} must be a numeric Box ID.")
    text = str(value).strip()
    if _CONTROL_CHARS.search(text) or not _NUMERIC_ID.fullmatch(text):
        raise ProviderError("failed", f"{field} must be a numeric Box ID.")
    if not allow_zero and int(text) < 1:
        raise ProviderError("failed", f"{field} must be a positive numeric Box ID.")
    return text


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Execute one listed Box v2.0 REST operation using Bearer authentication."""
    del settings
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Box operation is not supported: {action}.")

    token = _validated_token(access_token)
    http_method, path, params, body = builder(arguments)
    url = _BASE + path
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != _ALLOWED_HOST or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not Box's API host; Atlas sent nothing.",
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
        raise _error_from_response(response, is_read=http_method == "GET", token=token)
    return response


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify the Box Bearer access token with `get_current_user`."""
    del app, settings, secrets
    try:
        _validated_token(key)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    try:
        response = await send(http, key, "get_current_user", {})
    except ProviderError as error:
        raise _key_refusal(error) from error
    except httpx.HTTPError as error:
        raise KeyRefused("Box did not answer. Nothing was stored; try again.") from error

    return _parse_user_account(response)


def _parse_user_account(response: httpx.Response) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Box returned an unreadable user response. Try again.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Box returned an unreadable user response. Try again.")
    user = cast(Json, payload)
    user_id = user.get("id")
    if user_id is None or not str(user_id).strip():
        raise KeyRefused("Box did not return a user ID for that access token.")
    name = user.get("name")
    login = user.get("login")
    return KeyAccount(
        key=str(user_id).strip(),
        name=name.strip() if isinstance(name, str) and name.strip() else str(user_id).strip(),
        address=login.strip() if isinstance(login, str) else "",
    )


def _validated_token(raw: str) -> str:
    token = raw.strip()
    if not token or _CONTROL_CHARS.search(token):
        raise ProviderError(
            "needs_reconnect",
            "Connect Box again with a valid Bearer access token.",
        )
    return token


def _get_current_user(arguments: Json) -> _BuiltRequest:
    query: dict[str, str | int] = {}
    if fields := _clean_text(arguments.get("fields"), "fields"):
        query["fields"] = fields
    return "GET", "/users/me", query, None


def _list_folder_items(arguments: Json) -> _BuiltRequest:
    folder_id = validate_box_id(arguments.get("folder_id", "0"), "folder_id", allow_zero=True)
    query = _pagination_query(arguments)
    if fields := _clean_text(arguments.get("fields"), "fields"):
        query["fields"] = fields
    if sort := _clean_text(arguments.get("sort"), "sort"):
        if sort not in _SORT_FIELDS:
            raise ProviderError("failed", "sort must be one of id, name, date, or size.")
        query["sort"] = sort
    if direction := _clean_text(arguments.get("direction"), "direction"):
        if direction not in _DIRECTIONS:
            raise ProviderError("failed", "direction must be ASC or DESC.")
        query["direction"] = direction
    if marker := _clean_text(arguments.get("marker"), "marker"):
        query["marker"] = marker
    if arguments.get("usemarker") is not None:
        query["usemarker"] = "true" if _bool_arg(arguments["usemarker"], "usemarker") else "false"
    return "GET", f"/folders/{folder_id}/items", query, None


def _get_file(arguments: Json) -> _BuiltRequest:
    file_id = validate_box_id(arguments.get("file_id"), "file_id")
    query: dict[str, str | int] = {}
    if fields := _clean_text(arguments.get("fields"), "fields"):
        query["fields"] = fields
    return "GET", f"/files/{file_id}", query, None


def _get_folder(arguments: Json) -> _BuiltRequest:
    folder_id = validate_box_id(arguments.get("folder_id"), "folder_id", allow_zero=True)
    query: dict[str, str | int] = {}
    if fields := _clean_text(arguments.get("fields"), "fields"):
        query["fields"] = fields
    return "GET", f"/folders/{folder_id}", query, None


def _search_content(arguments: Json) -> _BuiltRequest:
    search_query = _required_text(arguments.get("query"), "query")
    query: dict[str, str | int] = {"query": search_query, **_pagination_query(arguments)}
    if item_type := _clean_text(arguments.get("type"), "type"):
        if item_type not in _SEARCH_TYPES:
            raise ProviderError("failed", "type must be file, folder, or web_link.")
        query["type"] = item_type
    for field in ("content_types", "file_extensions", "fields"):
        if text := _clean_text(arguments.get(field), field):
            query[field] = text
    if ancestors := _clean_text(arguments.get("ancestor_folder_ids"), "ancestor_folder_ids"):
        if not _CSV_NUMERIC_IDS.fullmatch(ancestors):
            raise ProviderError(
                "failed", "ancestor_folder_ids must be comma-separated numeric Box folder IDs."
            )
        query["ancestor_folder_ids"] = ancestors
    return "GET", "/search", query, None


def _list_file_comments(arguments: Json) -> _BuiltRequest:
    file_id = validate_box_id(arguments.get("file_id"), "file_id")
    query = _pagination_query(arguments)
    if fields := _clean_text(arguments.get("fields"), "fields"):
        query["fields"] = fields
    return "GET", f"/files/{file_id}/comments", query, None


def _create_folder(arguments: Json) -> _BuiltRequest:
    name = _required_text(arguments.get("name"), "name")
    parent_id = validate_box_id(arguments.get("parent_id", "0"), "parent_id", allow_zero=True)
    return "POST", "/folders", {}, {"name": name, "parent": {"id": parent_id}}


def _create_comment(arguments: Json) -> _BuiltRequest:
    file_id = validate_box_id(arguments.get("file_id"), "file_id")
    message = _required_text(arguments.get("message"), "message")
    body: Json = {"item": {"type": "file", "id": file_id}, "message": message}
    return "POST", "/comments", {}, body


def _create_shared_link(arguments: Json) -> _BuiltRequest:
    item_type = _clean_text(arguments.get("item_type"), "item_type") or "file"
    if item_type not in {"file", "folder"}:
        raise ProviderError("failed", "item_type must be 'file' or 'folder'.")
    item_id = validate_box_id(arguments.get("item_id"), "item_id")
    shared_link: Json = {}
    if access := _clean_text(arguments.get("access"), "access"):
        if access not in _SHARED_LINK_ACCESS:
            raise ProviderError("failed", "access must be open, company, or collaborators.")
        shared_link["access"] = access
    if unshared_at := _clean_text(arguments.get("unshared_at"), "unshared_at"):
        shared_link["unshared_at"] = unshared_at
    if arguments.get("permissions") is not None:
        shared_link["permissions"] = _shared_link_permissions(arguments["permissions"])
    prefix = "/folders" if item_type == "folder" else "/files"
    return "PUT", f"{prefix}/{item_id}", {"fields": "shared_link"}, {"shared_link": shared_link}


def _shared_link_permissions(raw: object) -> Json:
    if not isinstance(raw, dict):
        raise ProviderError("failed", "permissions must be an object of boolean flags.")
    raw_obj = cast(Json, raw)
    perms: Json = {}
    for key in _SHARED_LINK_PERMISSIONS:
        if key in raw_obj and raw_obj[key] is not None:
            perms[key] = _bool_arg(raw_obj[key], f"permissions.{key}")
    return perms


_BUILDERS: dict[str, _RequestBuilder] = {
    "get_current_user": _get_current_user,
    "list_folder_items": _list_folder_items,
    "get_file": _get_file,
    "get_folder": _get_folder,
    "search_content": _search_content,
    "list_file_comments": _list_file_comments,
    "create_folder": _create_folder,
    "create_comment": _create_comment,
    "create_shared_link": _create_shared_link,
}


def _pagination_query(arguments: Json) -> dict[str, str | int]:
    query: dict[str, str | int] = {}
    if arguments.get("limit") is not None:
        query["limit"] = _bounded_int(arguments["limit"], "limit", 1, 100)
    if arguments.get("offset") is not None:
        query["offset"] = _bounded_int(arguments["offset"], "offset", 0, 10_000_000)
    return query


def _bounded_int(raw: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or not (minimum <= raw <= maximum):
        raise ProviderError(
            "failed", f"{field} must be an integer between {minimum} and {maximum}."
        )
    return raw


def _bool_arg(raw: object, field: str) -> bool:
    if not isinstance(raw, bool):
        raise ProviderError("failed", f"{field} must be a boolean.")
    return raw


def _clean_text(raw: object, field: str) -> str:
    if raw is None:
        return ""
    text = str(raw).strip()
    if _CONTROL_CHARS.search(text):
        raise ProviderError("failed", f"Invalid control characters in {field}.")
    return text


def _required_text(raw: object, field: str) -> str:
    text = _clean_text(raw, field)
    if not text:
        raise ProviderError("failed", f"{field} is required.")
    return text


def _scrub(text: str, token: str) -> str:
    cleaned = text.replace(token, "[REDACTED]") if token else text
    return redact(cleaned)


def _box_said(response: httpx.Response, token: str) -> str:
    try:
        body: object = response.json()
    except ValueError:
        return _scrub(said_in(response), token)
    if isinstance(body, dict):
        message = cast(Json, body).get("message")
        if isinstance(message, str) and message.strip():
            return _scrub(" ".join(message.split())[:300], token)
    return _scrub(said_in(response), token)


def _error_from_response(response: httpx.Response, *, is_read: bool, token: str) -> ProviderError:
    status = response.status_code
    said = _box_said(response, token)
    words = f"Box said: {said}" if said else f"Box answered with an error ({status})."
    if status == 401:
        return ProviderError(
            "token_refused",
            "Box no longer accepts this access token.",
            status=status,
            said=said,
        )
    if busy(response):
        asking = "Box says Atlas is asking too often." + (f" It said: {said}" if said else "")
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


def _key_refusal(error: ProviderError) -> KeyRefused:
    if error.kind in ("token_refused", "not_allowed") or error.status in (401, 403):
        return KeyRefused(
            "Box rejected that access token. Check your token and app scopes, then try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Box is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Box could not verify that access token: {error}")
