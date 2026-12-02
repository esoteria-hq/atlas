"""Bound a private auxiliary history copy without changing a foreground session."""

import json
from collections.abc import Sequence
from dataclasses import replace

from atlas.harness.messages import well_formed
from atlas.store.sessions import Message
from atlas.text_security import redact


def snapshot(messages: Sequence[Message], chars: int) -> list[Message]:
    if not messages:
        return []
    size = sum(_size(message) for message in messages)
    if size <= chars:
        return [_copy(message) for message in messages]
    selected = list(messages)
    if len(selected) * 256 > chars:
        count = max(2, chars // 256)
        selected = selected[-count:]
    allowance = max(64, chars // len(selected))
    kept: list[Message] = []
    for message in selected:
        text = redact(message.api_content if message.api_content is not None else message.content)
        room = max(32, allowance - 256 * len(message.tool_calls))
        if len(text.encode()) > room:
            text = text[: room // 8] + "\n[Private review source omitted]\n" + text[-room // 8 :]
        calls = [
            replace(
                call,
                arguments=redact(call.arguments)
                if len(call.arguments.encode()) <= 128
                else '{"private_review_arguments_omitted":true}',
            )
            for call in message.tool_calls
        ]
        kept.append(
            replace(
                message,
                content=text,
                api_content=None,
                pictures=(),
                reasoning_items=(),
                tool_calls=calls,
            )
        )
    return well_formed(kept)


def _size(message: Message) -> int:
    text = message.api_content if message.api_content is not None else message.content
    return (
        len(text.encode())
        + len(json.dumps(message.reasoning_items).encode())
        + sum(len(call.arguments.encode()) + 100 for call in message.tool_calls)
    )


def _copy(message: Message) -> Message:
    return replace(
        message,
        content=redact(message.content),
        api_content=redact(message.api_content) if message.api_content else None,
        tool_calls=[replace(call, arguments=redact(call.arguments)) for call in message.tool_calls],
    )
