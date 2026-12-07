"""One side call of the engine's own (a routine sentence, a Compose app act, a draft revision):
made at its configured effort and recorded in usage under its task, with no session."""

import sqlite3
from dataclasses import dataclass

from atlas.config import Effort
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.store.usage import Task, record_usage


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
