"""Unbound legacy Connect cards settle without starting unrelated work."""

import asyncio
from contextlib import closing
from typing import Any, cast

from atlas.api import connect_cards as connect_card_replies
from atlas.api.live_sessions import CorrectionRefused, LiveSessions
from atlas.harness.agent import Agent
from atlas.store import connect_cards, sessions
from atlas.store.db import connect


class _EndingSession:
    """A chat whose run ends before it takes a correction."""

    def __init__(self) -> None:
        self.running = True
        self.started: list[str] = []

    def publish(self, _payload: object) -> None:
        pass

    def correct(self, _text: str) -> None:
        raise CorrectionRefused("The run ended first.")

    async def wait_run(self) -> None:
        self.running = False

    def start_run(self, text: str, _run: object) -> None:
        self.started.append(text)


class _Sessions:
    def __init__(self, session: _EndingSession) -> None:
        self.session = session

    def open(self, _session_id: str) -> _EndingSession:
        return self.session


class _Agent:
    owner = "atlas"

    def run(self, *_args: Any, **_kwargs: Any) -> object:
        return object()


def test_a_legacy_connect_reply_without_a_task_cannot_start_new_work() -> None:
    chat = _EndingSession()
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="gpt", now=1)
        card = connect_cards.ask(
            database,
            session_id="chat",
            tool_call_id="ask",
            connector="hubspot",
            why="a deal",
            now=1,
        )
        connect_cards.settle(database, card.id, "connected", 2)
        settled = connect_cards.of_call(database, "chat", "ask")
        assert settled is not None

        async def replied() -> None:
            connect_card_replies.reply(
                cast(Agent, _Agent()),
                cast(LiveSessions, _Sessions(chat)),
                database,
                settled,
                now=3,
            )
            for _ in range(10):
                await asyncio.sleep(0)

        asyncio.run(replied())
    assert chat.started == []
