"""A model call's spending, held before it is sent, is let go of however the call ends: one that
breaks after the hold and before it is sent (its Trace couldn't be begun) was never charged, so
its hold settles at nothing rather than counting against the cap until the next start."""

import sqlite3
from contextlib import closing

import pytest

from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.store import traces
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _request() -> ModelRequest:
    return ModelRequest("Read this.", [Message("user", "The mail")], "low", 100, cache_scope="x")


def _broken_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object, **__: object) -> None:
        raise RuntimeError("the Trace couldn't be begun")

    monkeypatch.setattr(traces, "begin", broken)


def _holds(database: sqlite3.Connection) -> list[tuple[str, float | None]]:
    return database.execute("SELECT status, actual_usd FROM call_allowances").fetchall()


async def test_an_openai_call_that_breaks_before_it_is_sent_lets_go_of_its_hold(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _broken_trace(monkeypatch)
    with closing(connect()) as database:
        transport = OpenAITransport(
            fake_openai.client(), model="gpt-6-luna", profile="dana", database=database
        )

        with pytest.raises(RuntimeError):
            await transport.reply(_request())

        assert _holds(database) == [("billed", 0)]
    assert fake_openai.requests == []


async def test_a_gemini_call_that_breaks_before_it_is_sent_lets_go_of_its_hold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _broken_trace(monkeypatch)
    with closing(connect()) as database:
        transport = GeminiTransport(
            "gemini-key", model="gemini-3.1-pro", profile="dana", database=database
        )

        with pytest.raises(RuntimeError):
            await transport.reply(_request())

        assert _holds(database) == [("billed", 0)]
