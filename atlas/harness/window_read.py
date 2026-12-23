"""Read-only observations on a vision-capable model server."""

import asyncio
import re
import sqlite3
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atlas.harness.openai_stream_events import StreamPart
    from atlas.harness.openai_transport import ModelRequest
    from atlas.model_providers import ServerModel


def current_frame_only(request: "ModelRequest", database: sqlite3.Connection) -> bool:
    """A standalone answer has no need to summarize previous photos before dispatch."""
    if not request.window_question:
        return False
    from atlas.store import model_keys

    own = model_keys.saved(database)
    return (
        own is not None
        and own.refused_at is None
        and own.server is not None
        and own.server.sees
        and model_keys.subscription(database) is None
    )


async def for_server(
    request: "ModelRequest", server: "ServerModel | None"
) -> tuple["ModelRequest | None", bytes | None]:
    """Offer just this press. Keep the complete session for the next interactive request."""
    if server is None or not server.sees or not request.window_question:
        return request, None

    from atlas.harness import sent_pictures, window_field
    from atlas.harness.compose_instructions import read_window

    try:
        detail, marker = await window_field.detail(request.history[-1])
    except asyncio.CancelledError:
        sent_pictures.withdraw(request.history[-1].pictures[0])
        raise
    if detail is None:
        sent_pictures.withdraw(request.history[-1].pictures[0])
        return None, None
    return replace(
        request,
        instructions=read_window(request.instructions),
        history=(detail,),
        tools=(),
        calls_allowed=False,
        answer_tokens=min(request.answer_tokens, 512),
    ), marker


def private_answer() -> tuple["StreamPart", "StreamPart"]:
    """Do not make a model call for a frame with a private field."""
    from atlas.harness.compose_instructions import TO_READ
    from atlas.harness.openai_stream_events import ModelReply, TextDelta

    text = f"{TO_READ}\nI stopped because this window may contain private information."
    return TextDelta(text), ModelReply("atlas-window-read", text)


def _spacing(words: str, marker: bytes | None) -> str:
    """Only remove spaces around a single hyphen when every other character agrees."""
    if marker is None or len(words) > 64:
        return words
    from atlas.harness.window_field import identifier

    compact = re.sub(r" *- *", "-", words.strip())
    return compact if identifier(compact) == marker else words


async def answer(
    parts: AsyncIterator["StreamPart"], marker: bytes | None = None
) -> AsyncGenerator["StreamPart"]:
    """Keep an unsolicited action or insertion out of the loop, even on a malformed stream.

    Only an entire answer is safe to deliver. The user can still cancel during inference.
    """
    from atlas.harness.compose_instructions import TO_READ, declared_kind
    from atlas.harness.openai_stream_events import (
        CallTraced,
        ModelReply,
        TextDelta,
        ToolCallArgsDelta,
        ToolCallDone,
        ToolCallStart,
    )

    attempted = False
    async for part in parts:
        if isinstance(part, CallTraced):
            yield part
        elif isinstance(part, (ToolCallStart, ToolCallArgsDelta, ToolCallDone)):
            attempted = True
        elif isinstance(part, ModelReply):
            _, words = declared_kind(part.text)
            if attempted or part.tool_calls or not words.strip():
                words = "I couldn't verify that from the window."
            else:
                words = _spacing(words, marker)
            text = f"{TO_READ}\n{words}"
            yield TextDelta(text)
            yield replace(part, text=text, tool_calls=[])
