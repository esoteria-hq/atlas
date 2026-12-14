"""One side call of the engine's own (a routine sentence, a Compose app act, a draft revision):
made at its configured effort and recorded in usage under its task, with no session."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from atlas.config import Effort
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport, OutputSchema
from atlas.store.sessions import Message
from atlas.store.usage import Task, record_usage
from atlas.tools.registry import StructuredAsk


@dataclass(frozen=True)
class Asking:
    """How to make a side call and record it: the transport, the effort, the profile database
    its usage goes in, and now (Unix seconds)."""

    transport: OpenAITransport
    effort: Effort
    database: sqlite3.Connection
    now: float


async def ask(asking: Asking, request: ModelRequest, task: Task) -> ModelReply:
    """The reply, its usage recorded under `task`. Raises ModelError when the call fails."""
    reply = await asking.transport.reply(request)
    record_usage(
        asking.database,
        None,
        task=task,
        model=reply.model,
        usage=reply.usage,
        now=asking.now,
        call_id=reply.call_id,
    )
    return reply


def structured_ask(asking: Callable[[], Asking]) -> StructuredAsk:
    """Port for tools needing a strict JSON answer from the profile's side model."""

    async def call(
        *,
        instructions: str,
        prompt: str,
        schema_name: str,
        schema: dict[str, Any],
        cache_scope: str,
        task: Task = "ambient_decision",
        answer_tokens: int = 1200,
    ) -> tuple[str, str]:
        current = asking()
        reply = await ask(
            current,
            ModelRequest(
                instructions,
                [Message("user", prompt)],
                current.effort,
                answer_tokens,
                output=OutputSchema(schema_name, schema),
                cache_scope=cache_scope,
                runs_own=False,
            ),
            task,
        )
        return reply.text, reply.model

    return call
