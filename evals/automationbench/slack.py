"""Slack between Atlas and AutomationBench: Atlas posts every Web API method as a form, where
AutomationBench takes its reads only as GET; its refusals are sentences where Slack's are codes; a
search match names its channel by a string where Slack gives an object. Sign-in and Atlas's
checks of its own member stay on the fake Slack."""

import re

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
        return await one_call(self, request, fetch)

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        found = json_object(parsed(text))
        if found is None:
            return answer(request, 200, {"ok": False, "error": "invalid_response"})
        if found.get("ok") is False:
            return answer(request, 200, {"ok": False, "error": _code(str(found.get("error")))})
        method = _method(request)
        if method == "conversations.list":
            found["channels"] = [
                {"is_member": True, "is_channel": True, **c}
                for c in json_objects(found.get("channels"))
            ]
        if method == "search.messages":
            messages = json_object(found.get("messages")) or {}
            messages["matches"] = [_match(m) for m in json_objects(messages.get("matches"))]
            found["messages"] = messages
        return answer(request, 200, found)


def _method(request: httpx.Request) -> str:
    return request.url.path.removeprefix("/api/")


def _match(match: Json) -> Json:
    channel = match.get("channel")
    if isinstance(channel, str):
        return {**match, "channel": {"id": channel, "name": channel}}
    return match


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
