"""Zoom REST API v2 connector with strict meeting ID/UUID validation and Bearer auth."""

import json
import re
from collections.abc import Callable, Mapping
from typing import Any, cast
from urllib.parse import quote, urlsplit

import httpx

from atlas.apps_entry import App
from atlas.apps_workplace_connectors import ZOOM_APP as ZOOM_APP
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _BuiltRequest = tuple[str, str, dict[str, str | int], Json | None]
type _RequestBuilder = Callable[[Json], _BuiltRequest]

__all__ = [
    "ZOOM_APP",
    "check_key",
    "send",
    "validate_meeting_id",
    "validate_meeting_ref",
]

_BASE = "https://api.zoom.us/v2"
_ALLOWED_HOST = "api.zoom.us"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_NUMERIC_ID = re.compile(r"^\d{1,20}$")
_SAFE_UUID = re.compile(r"^[A-Za-z0-9_+=.-]{1,128}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_LIST_MEETING_TYPES = frozenset(
    {"scheduled", "live", "upcoming", "upcoming_meetings", "previous_meetings"}
)
_MEETING_TYPES = frozenset({1, 2, 3, 8})
_MEETING_TEXT_FIELDS = ("topic", "start_time", "timezone", "agenda")
_MEETING_BOOL_SETTINGS = (
    "host_video",
    "participant_video",
    "join_before_host",
    "mute_upon_entry",
    "waiting_room",
)
_AUTO_RECORDING = frozenset({"local", "cloud", "none"})


def validate_meeting_id(value: object, field: str = "meeting_id") -> str:
    """Validate a positive numeric Zoom meeting ID."""
    if isinstance(value, bool) or value is None:
        raise ProviderError("failed", f"{field} must be a positive numeric Zoom meeting ID.")
    text = str(value).strip()
    if _CONTROL_CHARS.search(text) or not _NUMERIC_ID.fullmatch(text) or int(text) < 1:
        raise ProviderError("failed", f"{field} must be a positive numeric Zoom meeting ID.")
    return text


def validate_meeting_ref(value: object, field: str = "meeting_id") -> str:
    """Validate a numeric Zoom meeting ID or safe meeting UUID (no '/', '..', '?', '#')."""
    if isinstance(value, bool) or value is None:
        raise ProviderError("failed", f"{field} must be a Zoom meeting ID or safe meeting UUID.")
    text = str(value).strip()
    if (
        not text
        or _CONTROL_CHARS.search(text)
        or ".." in text
        or text == "."
        or not _SAFE_UUID.fullmatch(text)
    ):
        raise ProviderError("failed", f"{field} must be a Zoom meeting ID or safe meeting UUID.")
    if text.isdigit() and (len(text) > 20 or int(text) < 1):
        raise ProviderError("failed", f"{field} must be a positive numeric Zoom meeting ID.")
    return text


async def send(
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Execute one listed Zoom v2 REST operation using Bearer authentication."""
    del settings
    builder = _BUILDERS.get(action)
    if builder is None:
        raise ProviderError("not_allowed", f"This Zoom operation is not supported: {action}.")

    token = _validated_token(access_token)
    http_method, path, params, body = builder(arguments)
    url = _BASE + path
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != _ALLOWED_HOST or parts.port is not None:
        raise ProviderError(
            "not_allowed",
            f"{parts.hostname} is not Zoom's API host; Atlas sent nothing.",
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
    """Verify the Zoom Bearer access token with `get_current_user`."""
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
        raise KeyRefused("Zoom did not answer. Nothing was stored; try again.") from error

    return _parse_user_account(response)


def _parse_user_account(response: httpx.Response) -> KeyAccount:
    try:
        payload: object = response.json()
    except ValueError as error:
        raise KeyRefused("Zoom returned an unreadable user response. Try again.") from error
    if not isinstance(payload, dict):
        raise KeyRefused("Zoom returned an unreadable user response. Try again.")
    user = cast(Json, payload)
    user_id = user.get("id")
    if not isinstance(user_id, str) or not user_id.strip():
        raise KeyRefused("Zoom did not return a user ID for that access token.")
    full_name = _display_name(user) or user_id.strip()
    email = user.get("email")
    return KeyAccount(
        key=user_id.strip(),
        name=full_name,
        address=email.strip() if isinstance(email, str) else "",
    )


def _display_name(user: Json) -> str:
    display = user.get("display_name")
    if isinstance(display, str) and display.strip():
        return display.strip()
    parts = [
        value.strip()
        for key in ("first_name", "last_name")
        if isinstance(value := user.get(key), str) and value.strip()
    ]
    return " ".join(parts)


def _validated_token(raw: str) -> str:
    token = raw.strip()
    if not token or _CONTROL_CHARS.search(token):
        raise ProviderError(
            "needs_reconnect",
            "Connect Zoom again with a valid Bearer access token.",
        )
    return token


def _get_current_user(_arguments: Json) -> _BuiltRequest:
    return "GET", "/users/me", {}, None


def _list_meetings(arguments: Json) -> _BuiltRequest:
    query = _paging_query(arguments)
    if meeting_type := _clean_text(arguments.get("type"), "type"):
        if meeting_type not in _LIST_MEETING_TYPES:
            raise ProviderError("failed", "Unsupported Zoom meeting list type.")
        query["type"] = meeting_type
    for field in ("from", "to"):
        if value := _clean_text(arguments.get(field), field):
            query[field] = value
    return "GET", "/users/me/meetings", query, None


def _get_meeting(arguments: Json) -> _BuiltRequest:
    mid = validate_meeting_id(arguments.get("meeting_id"), "meeting_id")
    query: dict[str, str | int] = {}
    if occ := _clean_text(arguments.get("occurrence_id"), "occurrence_id"):
        query["occurrence_id"] = occ
    if arguments.get("show_previous_occurrences") is not None:
        flag = _bool_arg(arguments["show_previous_occurrences"], "show_previous_occurrences")
        query["show_previous_occurrences"] = "true" if flag else "false"
    return "GET", f"/meetings/{mid}", query, None


def _list_recordings(arguments: Json) -> _BuiltRequest:
    query = _paging_query(arguments)
    for field in ("from", "to"):
        if value := _clean_text(arguments.get(field), field):
            query[field] = value
    if arguments.get("trash") is not None:
        query["trash"] = "true" if _bool_arg(arguments["trash"], "trash") else "false"
    return "GET", "/users/me/recordings", query, None


def _get_meeting_summary(arguments: Json) -> _BuiltRequest:
    ref = validate_meeting_ref(arguments.get("meeting_id"), "meeting_id")
    encoded = quote(ref, safe="")
    return "GET", f"/meetings/{encoded}/meeting_summary", {}, None


def _list_past_participants(arguments: Json) -> _BuiltRequest:
    ref = validate_meeting_ref(arguments.get("meeting_id"), "meeting_id")
    encoded = quote(ref, safe="")
    return "GET", f"/past_meetings/{encoded}/participants", _paging_query(arguments), None


def _create_meeting(arguments: Json) -> _BuiltRequest:
    body = _meeting_payload(arguments, require_topic=True)
    return "POST", "/users/me/meetings", {}, body


def _update_meeting(arguments: Json) -> _BuiltRequest:
    mid = validate_meeting_id(arguments.get("meeting_id"), "meeting_id")
    body = _meeting_payload(arguments, require_topic=False)
    if not body:
        raise ProviderError("failed", "Provide at least one field to update on the Zoom meeting.")
    return "PATCH", f"/meetings/{mid}", {}, body


def _meeting_payload(arguments: Json, *, require_topic: bool) -> Json:
    body: Json = {}
    for field in _MEETING_TEXT_FIELDS:
        if text := _clean_text(arguments.get(field), field):
            body[field] = text
    if require_topic and "topic" not in body:
        raise ProviderError("failed", "topic is required to create a Zoom meeting.")
    if arguments.get("type") is not None:
        mtype = arguments["type"]
        if isinstance(mtype, bool) or not isinstance(mtype, int) or mtype not in _MEETING_TYPES:
            raise ProviderError("failed", "type must be 1, 2, 3, or 8.")
        body["type"] = mtype
    if arguments.get("duration") is not None:
        body["duration"] = _bounded_int(arguments["duration"], "duration", 1, 1440)
    if arguments.get("settings") is not None:
        body["settings"] = _meeting_settings(arguments["settings"])
    return body


def _meeting_settings(raw: object) -> Json:
    if not isinstance(raw, dict):
        raise ProviderError("failed", "settings must be an object.")
    raw_obj = cast(Json, raw)
    cleaned: Json = {}
    for field in _MEETING_BOOL_SETTINGS:
        if field in raw_obj and raw_obj[field] is not None:
            cleaned[field] = _bool_arg(raw_obj[field], f"settings.{field}")
    if "auto_recording" in raw_obj and raw_obj["auto_recording"] is not None:
        recording = _clean_text(raw_obj["auto_recording"], "settings.auto_recording")
        if recording not in _AUTO_RECORDING:
            raise ProviderError("failed", "settings.auto_recording must be local, cloud, or none.")
        cleaned["auto_recording"] = recording
    return cleaned


_BUILDERS: dict[str, _RequestBuilder] = {
    "get_current_user": _get_current_user,
    "list_meetings": _list_meetings,
    "get_meeting": _get_meeting,
    "list_recordings": _list_recordings,
    "get_meeting_summary": _get_meeting_summary,
    "list_past_participants": _list_past_participants,
    "create_meeting": _create_meeting,
    "update_meeting": _update_meeting,
}


def _paging_query(arguments: Json) -> dict[str, str | int]:
    query: dict[str, str | int] = {}
    if arguments.get("page_size") is not None:
        query["page_size"] = _bounded_int(arguments["page_size"], "page_size", 1, 100)
    if token := _clean_text(arguments.get("next_page_token"), "next_page_token"):
        query["next_page_token"] = token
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


def _scrub(text: str, token: str) -> str:
    cleaned = text.replace(token, "[REDACTED]") if token else text
    return redact(cleaned)


def _zoom_said(response: httpx.Response, token: str) -> str:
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
    said = _zoom_said(response, token)
    words = f"Zoom said: {said}" if said else f"Zoom answered with an error ({status})."
    if status == 401:
        return ProviderError(
            "token_refused",
            "Zoom no longer accepts this access token.",
            status=status,
            said=said,
        )
    if busy(response):
        asking = "Zoom says Atlas is asking too often." + (f" It said: {said}" if said else "")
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
            "Zoom rejected that access token. Check your token and app scopes, then try again."
        )
    if error.kind == "rate_limited" or error.status in (429, 503):
        return KeyRefused("Zoom is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Zoom could not verify that access token: {error}")
