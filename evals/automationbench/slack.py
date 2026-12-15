"""Slack between Atlas and AutomationBench: AutomationBench takes reads only as GET, refuses in
sentences where Slack gives codes, names a search match's channel by a string, and omits the root
message from `conversations.replies`."""

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from evals.automationbench.calls import (
    Fetch,
    Json,
    answer,
    asked_as_sent,
    json_object,
    json_objects,
    one_call,
    parsed,
)
from evals.automationbench.world import Asked

# The methods AutomationBench answers only as GET.
_READS = frozenset(
    {
        "conversations.list",
        "conversations.info",
        "conversations.members",
        "conversations.history",
        "conversations.replies",
        "reactions.get",
        "search.messages",
        "users.list",
        "users.lookupByEmail",
        "users.info",
    }
)
_SIGN_IN = ("oauth.", "auth.", "openid.")
_HISTORY_PAGES = 10


class Slack:
    def __init__(self, member_id: str) -> None:
        self._member = member_id

    def owns(self, request: httpx.Request) -> bool:
        if request.url.host != "slack.com" or not request.url.path.startswith("/api/"):
            return False
        method = _method(request)
        if method.startswith(_SIGN_IN):
            return False
        asked = asked_as_sent(request)
        user = (json_object(asked.body) or {}).get("user") or asked.params.get("user")
        return not (method == "users.info" and user == self._member)

    def answer_here(self, request: httpx.Request) -> httpx.Response | None:
        if _method(request) == "chat.getPermalink":
            asked = asked_as_sent(request)
            sent = json_object(asked.body) or asked.params
            link = (
                f"https://bench.slack.com/archives/{sent.get('channel')}/p{sent.get('message_ts')}"
            )
            return answer(request, 200, {"ok": True, "permalink": link})
        return None

    def asked(self, request: httpx.Request) -> Asked:
        sent = asked_as_sent(request)
        given = json_object(sent.body) or {}
        if _method(request) in _READS:
            return Asked("GET", sent.url, {**sent.params, **given})
        return Asked("POST", sent.url, sent.params, given)

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        if _method(request) == "conversations.replies":
            return await self._answer_replies(request, fetch)
        return await one_call(self, request, fetch)

    async def _answer_replies(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        asked = self.asked(request)
        upstream_params = (
            {k: v for k, v in asked.params.items() if k != "limit"}
            if ("oldest" in asked.params or "latest" in asked.params)
            else asked.params
        )
        text = await fetch(Asked(asked.method, asked.url, upstream_params))
        found = json_object(parsed(text))
        if found is None or _is_error(found):
            return self.response(request, text)
        channel = str(asked.params.get("channel") or "")
        target_ts = str(asked.params.get("ts") or "")
        if not channel or not target_ts:
            return self.response(request, text)

        replies = [_message(m) for m in json_objects(found.get("messages"))]
        if any(_same_ts(m.get("ts"), target_ts) for m in replies):
            return answer(
                request, 200, {**found, "messages": _filter_replies(replies, asked.params)}
            )

        raw_root = await _find_in_history(asked.url, channel, target_ts, fetch)
        if raw_root is None:
            return answer(
                request, 200, {**found, "messages": _filter_replies(replies, asked.params)}
            )

        raw_ts = raw_root.get("ts")
        if isinstance(raw_ts, str) and raw_ts != target_ts:
            extra_text = await fetch(Asked("GET", asked.url, {**upstream_params, "ts": raw_ts}))
            extra_found = json_object(parsed(extra_text))
            if extra_found is not None and not _is_error(extra_found):
                replies = _merge_messages(
                    replies, [_message(m) for m in json_objects(extra_found.get("messages"))]
                )

        root = _message(raw_root)
        only_replies = [m for m in replies if not _same_ts(m.get("ts"), root.get("ts"))]
        only_replies.sort(key=lambda m: _ts_key(str(m.get("ts") or "")) or (0, 0))
        return answer(
            request,
            200,
            {**found, "messages": _filter_replies([root, *only_replies], asked.params)},
        )

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        found = json_object(parsed(text))
        if found is None:
            return answer(request, 200, {"ok": False, "error": "invalid_response"})
        if _is_error(found):
            return answer(request, 200, {"ok": False, "error": _code(str(found.get("error")))})
        method = _method(request)
        if method == "conversations.list":
            found["channels"] = [
                {"is_member": True, "is_channel": True, **c}
                for c in json_objects(found.get("channels"))
            ]
        if method in {"conversations.history", "conversations.replies"}:
            found["messages"] = [_message(m) for m in json_objects(found.get("messages"))]
        if method == "search.messages":
            messages = json_object(found.get("messages")) or {}
            messages["matches"] = [
                _message(_match(m)) for m in json_objects(messages.get("matches"))
            ]
            found["messages"] = messages
        if method == "chat.postMessage":
            if isinstance(found.get("ts"), str):
                found["ts"] = _slack_ts(found["ts"])
            if (posted := json_object(found.get("message"))) is not None:
                found["message"] = _message(posted)
        return answer(request, 200, found)


def _method(request: httpx.Request) -> str:
    return request.url.path.removeprefix("/api/")


def _is_error(found: Json) -> bool:
    return found.get("ok") is False or ("error" in found and found.get("ok") is not True)


async def _find_in_history(
    replies_url: str, channel: str, target_ts: str, fetch: Fetch
) -> Json | None:
    history_url = replies_url.removesuffix("conversations.replies") + "conversations.history"
    cursor = ""
    for _ in range(_HISTORY_PAGES):
        params: Json = {"channel": channel, "limit": "999"}
        if cursor:
            params["cursor"] = cursor
        found = json_object(parsed(await fetch(Asked("GET", history_url, params))))
        if found is None or _is_error(found):
            return None
        for msg in json_objects(found.get("messages")):
            if _same_ts(msg.get("ts"), target_ts):
                return msg
        meta = json_object(found.get("response_metadata")) or {}
        next_cursor = str(meta.get("next_cursor") or "")
        if not found.get("has_more") or not next_cursor:
            return None
        cursor = next_cursor
    return None


def _merge_messages(existing: list[Json], incoming: list[Json]) -> list[Json]:
    merged = list(existing)
    for msg in incoming:
        if not any(_same_ts(seen.get("ts"), msg.get("ts")) for seen in merged):
            merged.append(msg)
    return merged


def _filter_replies(messages: list[Json], params: Json) -> list[Json]:
    filtered = [m for m in messages if _within_window(str(m.get("ts") or ""), params)]
    limit = _int_param(params.get("limit"))
    return filtered[: max(0, limit)] if limit is not None else filtered


def _within_window(ts: str, params: Json) -> bool:
    oldest, latest = params.get("oldest"), params.get("latest")
    if oldest is None and latest is None:
        return True
    current = _ts_key(ts)
    if current is None:
        return True
    inclusive = str(params.get("inclusive") or "").lower() == "true"
    low = _ts_key(str(oldest)) if oldest is not None else None
    high = _ts_key(str(latest)) if latest is not None else None
    after = low is None or current > low or (inclusive and current == low)
    before = high is None or current < high or (inclusive and current == high)
    return after and before


def _int_param(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _ts_key(value: str) -> tuple[int, int] | None:
    normalized = _slack_ts(value)
    seconds, _, fraction = normalized.partition(".")
    if not seconds.isdigit() or (fraction and not fraction.isdigit()):
        return None
    return int(seconds), int(fraction.ljust(6, "0")[:6])


def _same_ts(left: Any, right: Any) -> bool:
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    left_norm, right_norm = _slack_ts(left), _slack_ts(right)
    if left_norm == right_norm:
        return True
    left_key, right_key = _ts_key(left_norm), _ts_key(right_norm)
    return left_key is not None and left_key == right_key


def _match(match: Json) -> Json:
    channel = match.get("channel")
    if isinstance(channel, str):
        return {**match, "channel": {"id": channel, "name": channel}}
    return match


def _message(item: Json) -> Json:
    updated = dict(item)
    for key in ("ts", "thread_ts"):
        if isinstance(updated.get(key), str):
            updated[key] = _slack_ts(updated[key])
    return updated


def _slack_ts(value: str) -> str:
    """Convert ISO-8601 timestamps from AutomationBench seeds into Slack's Unix-epoch format."""
    try:
        float(value)
        return value
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    aware = dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    return f"{aware.timestamp():.6f}"


def _code(words: str) -> str:
    """Slack's code for AutomationBench's sentence (`Channel 'x' not found`)."""
    if re.fullmatch(r"[a-z_]+", words):
        return words
    lowered = words.lower()
    if "not found" in lowered:
        thing = lowered.split()[0].strip("'\"")
        return f"{thing}_not_found" if thing in {"channel", "user", "message"} else "not_found"
    if "not in channel" in lowered or "not a member" in lowered:
        return "not_in_channel"
    return "invalid_arguments"
