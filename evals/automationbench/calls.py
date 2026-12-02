"""What every app's translation shares: an API call Atlas makes, read as AutomationBench's `fetch`
takes it, and AutomationBench's text answer made back into an HTTP response."""

import json
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, cast
from urllib.parse import parse_qsl

import httpx

from evals.automationbench.world import Asked

type Json = dict[str, Any]
# Asks AutomationBench's world one call; its answer's text.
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

    def asked(self, request: httpx.Request) -> Asked:
        """The call in AutomationBench's terms."""
        ...

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        """AutomationBench's answer as the real API would give it."""
        ...

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        """The real API's answer to the request, from as many world calls as it takes (one, but
        for a batch such as Salesforce's composite requests)."""
        ...


async def one_call(app: App, request: httpx.Request, fetch: Fetch) -> httpx.Response:
    """The answer to a request the world answers in one call."""
    return app.response(request, await fetch(app.asked(request)))


def asked_as_sent(request: httpx.Request, *, url: str | None = None) -> Asked:
    """The request as AutomationBench takes it: the URL without its query, the query's repeated
    keys as lists, a JSON or form body as a dict."""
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
    """A JSON response to `request` (no body when `body` is None)."""
    if body is None:
        return httpx.Response(status, request=request)
    return httpx.Response(status, json=body, request=request)


def parsed(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def json_object(value: Any) -> Json | None:
    """`value` when it is a JSON object, else None."""
    return cast(Json, value) if isinstance(value, dict) else None


def json_objects(value: Any) -> list[Json]:
    """The JSON objects in `value` when it is a list, else none."""
    if not isinstance(value, list):
        return []
    return [cast(Json, item) for item in cast(list[Any], value) if isinstance(item, dict)]
