"""A signed provider callback's body is read whole and bounded before any profile sees it."""

from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from atlas.source_event_route import MOST_BYTES


async def read(scope: Scope, receive: Receive, send: Send) -> bytes | int:
    """The whole body, or the status the request already ended with: 413, answered here, past
    MOST_BYTES; 400, unanswered, when the client left."""
    raw = bytearray()
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return 400
        part = message.get("body", b"")
        if len(raw) + len(part) > MOST_BYTES:
            response = JSONResponse({"error": "Event body too large."}, status_code=413)
            await response(scope, receive, send)
            return 413
        raw.extend(part)
        if not message.get("more_body", False):
            return bytes(raw)
