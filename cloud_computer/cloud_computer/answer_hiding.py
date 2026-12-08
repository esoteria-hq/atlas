"""Every JSON answer the service gives, with each value a private fill typed taken out while a page
may still hold it
(docs/adr/2026-10-29-a-page-holding-only-atlas-fills-can-be-read-hidden-and-submitted.md)."""

import json
import re
from collections.abc import Awaitable, Callable, Iterable
from typing import cast
from urllib.parse import quote, quote_plus

from fastapi import FastAPI, Request, Response
from starlette.responses import StreamingResponse

SHORTEST_HIDDEN = 4
HIDDEN = "[hidden]"


def hide_held_fills(app: FastAPI, held: Callable[[], set[str]]) -> None:
    """Hide every value `held` names in every answer; added last, so it wraps every other
    middleware's answer too."""

    @app.middleware("http")
    async def hidden(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        answer = await call_next(request)
        values = held()
        if not values or not answer.headers.get("content-type", "").startswith("application/json"):
            return answer
        # What the app answered, streamed back to this middleware (BaseHTTPMiddleware's way).
        chunks = [chunk async for chunk in cast(StreamingResponse, answer).body_iterator]
        body = b"".join(
            chunk.encode() if isinstance(chunk, str) else bytes(chunk) for chunk in chunks
        )
        text = redact(body.decode(errors="surrogateescape"), values)
        headers = {
            name: value for name, value in answer.headers.items() if name != "content-length"
        }
        return Response(
            text.encode(errors="surrogateescape"), status_code=answer.status_code, headers=headers
        )


def redact(text: str, values: set[str]) -> str:
    """`text` with each of `values` replaced: as written, as JSON and a web address write it, and
    a number with its digits grouped by spaces or dashes."""
    for value in _longest_first(each for each in values if len(each) >= SHORTEST_HIDDEN):
        forms = {
            value,
            json.dumps(value)[1:-1],
            json.dumps(value, ensure_ascii=False)[1:-1],
            quote(value, safe=""),
            quote_plus(value, safe=""),
        }
        for form in sorted(forms, key=len, reverse=True):
            text = text.replace(form, HIDDEN)
        if grouped := _grouped(value):
            text = grouped.sub(HIDDEN, text)
    return text


def holds_any(text: str, values: set[str]) -> bool:
    """Whether `text` is one of `values`, or holds one in a form `redact` hides."""
    return text in values or redact(text, values) != text


def _longest_first(values: Iterable[str]) -> list[str]:
    """Longest first, so a value inside another (a username in its password) hides it whole."""
    return sorted(values, key=len, reverse=True)


def _grouped(value: str) -> re.Pattern[str] | None:
    digits = re.sub(r"[\s-]", "", value)
    if not re.fullmatch(r"\d{4,}", digits):
        return None
    between = r"(?:[\s-]|\\u00a0|%20|\+)?"
    return re.compile(r"(?<!\d)" + between.join(digits) + r"(?!\d)")
