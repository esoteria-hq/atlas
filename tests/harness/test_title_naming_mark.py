"""A chat is named by one title call at a time (`harness.titles.Titler`): a naming that has ended
never clears the mark of the naming that followed it, so a message that comes while that one is
going asks for no second call."""

import asyncio
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import cast

from atlas.harness.openai_transport import ModelError, ModelReply, ModelRequest, OpenAITransport
from atlas.harness.titles import Titler
from atlas.one_off_tasks import OneOffTasks
from atlas.store import sessions
from atlas.store.db import connect

SESSION = "acme-chat"


class _Transport:
    """The first title call fails for good, and as it does, the user's next message is saved; the
    calls after it wait until `answer` is set."""

    model = "gpt-6-luna"

    def __init__(self) -> None:
        self.calls = 0
        self.answer = asyncio.Event()
        self.next_message: Callable[[], None] = lambda: None

    async def reply(self, _request: ModelRequest) -> ModelReply:
        self.calls += 1
        if self.calls == 1:
            # Runs after this naming ends but before its task's end is heard.
            asyncio.get_running_loop().call_soon(self.next_message)
            raise ModelError("no model today", retryable=False)
        await self.answer.wait()
        return ModelReply(self.model, '{"title": "Acme renewal"}')


def test_a_naming_that_ended_leaves_the_next_namings_mark_alone() -> None:
    async def three_messages() -> int:
        with closing(connect()) as database:
            sessions.create_session(database, SESSION, source="chat", model="", now=1)
            sessions.add_message(
                database, SESSION, sessions.Message("user", "How is Acme's renewal going?"), now=1
            )
            transport = _Transport()
            titler = Titler(
                database,
                cast(OpenAITransport, transport),
                effort="none",
                clock=lambda: datetime(2026, 11, 9, tzinfo=UTC),
                on_title=lambda _session, _title: None,
                one_offs=OneOffTasks(),
            )
            transport.next_message = lambda: titler.rep_message_saved(SESSION)
            titler.rep_message_saved(SESSION)
            for _ in range(5):
                await asyncio.sleep(0)
            # A third message while the second naming waits on its call.
            titler.rep_message_saved(SESSION)
            for _ in range(5):
                await asyncio.sleep(0)
            transport.answer.set()
            await asyncio.sleep(0.05)
            return transport.calls

    assert asyncio.run(three_messages()) == 2
