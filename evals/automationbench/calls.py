"""What every app's translation shares: an API call Atlas makes, read as AutomationBench's `fetch`
takes it, and AutomationBench's text answer made back into an HTTP response."""

import json
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, cast
from urllib.parse import parse_qsl

import httpx

from evals.automationbench.world import Asked

type Json = dict[str, Any]
type Fetch = Callable[[Asked], Awaitable[str]]


class App(Protocol):
    """One app's translation between Atlas's real API calls and AutomationBench's simulation."""

    def owns(self, request: httpx.Request) -> bool:
        """Whether the request is one of this app's data calls (not its sign-in)."""
        ...

    def answer_here(self, request: httpx.Request) -> httpx.Response | None:
        """An answer for a call AutomationBench doesn't simulate but a real account always has
        (Gmail's profile, Salesforce's organization); None to ask AutomationBench."""
        ...

    def asked(self, request: httpx.Request) -> Asked: ...

    def response(self, request: httpx.Request, text: str) -> httpx.Response: ...

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        """The real API's answer, from as many world calls as it takes (more for a batch)."""
        ...


async def one_call(app: App, request: httpx.Request, fetch: Fetch) -> httpx.Response:
    return app.response(request, await fetch(app.asked(request)))


def asked_as_sent(request: httpx.Request, *, url: str | None = None) -> Asked:
    params: Json = {}
    for key, value in request.url.params.multi_items():
        if key in params:
            held = params[key]
            params[key] = [*held, value] if isinstance(held, list) else [held, value]
        else:
            params[key] = value
    return Asked(
        request.method,
        url or str(request.url.copy_with(query=None, fragment=None)),
        params,
        body_of(request),
    )


def body_of(request: httpx.Request) -> Any:
    content = request.content
    if not content:
        return None
    kind = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in kind:
        return dict(parse_qsl(content.decode()))
    try:
        return json.loads(content)
    except ValueError:
        return content.decode(errors="replace")


def answer(request: httpx.Request, status: int, body: Any = None) -> httpx.Response:
    if body is None:
        return httpx.Response(status, request=request)
    return httpx.Response(status, json=body, request=request)


def parsed(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def json_object(value: Any) -> Json | None:
    return cast(Json, value) if isinstance(value, dict) else None


def json_objects(value: Any) -> list[Json]:
    if not isinstance(value, list):
        return []
    return [cast(Json, item) for item in cast(list[Any], value) if isinstance(item, dict)]


def response_failure(response: httpx.Response, *, max_len: int = 500) -> tuple[bool, str]:
    """Whether a response failed (status >= 400 or JSON `ok is False`) and a concise reason."""
    body = parsed(response.content.decode(errors="replace")) if response.content else None
    obj = json_object(body)
    if obj is not None and obj.get("ok") is False:
        return True, _error_summary(obj, response.status_code)[:max_len]
    if response.status_code >= 400:
        return True, _error_summary(body, response.status_code)[:max_len]
    return False, ""


def _error_summary(body: Any, status: int) -> str:
    if (obj := json_object(body)) is not None:
        if (nested := json_object(obj.get("error"))) is not None:
            message = nested.get("message") or nested.get("status")
            if message:
                return str(message)
        if obj.get("error"):
            return str(obj["error"])
        if obj.get("message"):
            return str(obj["message"])
        if obj.get("detail"):
            return str(obj["detail"])
        if obj.get("ok") is False:
            return "ok=false"
        return json.dumps(obj)
    if items := json_objects(body):
        parts: list[str] = []
        for item in items:
            code, message = item.get("errorCode"), item.get("message")
            if code and message:
                parts.append(f"{code}: {message}")
            elif message or code:
                parts.append(str(message or code))
        if parts:
            return "; ".join(parts)
    if isinstance(body, str) and body.strip():
        return body.strip()
    return f"HTTP {status}"
