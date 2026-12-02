"""Stopping the engine: every run finishes the step it is on and yields its task for the next
engine (a restart yield), within a limit."""

import asyncio
import sqlite3
from collections.abc import AsyncIterator
from contextlib import closing
from datetime import UTC, datetime

import pytest
import uvicorn
from fastapi import FastAPI

from atlas.api import engine_stop
from atlas.config import language_model
from atlas.harness.agent import Agent, Clock
from atlas.harness.events import RunEvent
from atlas.store import tasks
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.harness.test_agent import NOW
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

REMEMBER = ToolCall("UpdateMemory", {"action": "write", "section": "Facts", "fact": "Acme renews."})


async def test_stopping_waits_only_until_every_run_has_yielded_its_task(
    fake_openai: FakeOpenAI,
) -> None:
    paused = Hold()
    fake_openai.reply("Saving Acme's renewal date.", paused, REMEMBER)
    with closing(connect()) as connection:
        agent = _agent(connection, fake_openai, _at_now)
        run = agent.run("restarting", "Remember Acme renews", trigger="chat", toolset="chat")
        events = asyncio.ensure_future(_drain(run.events))
        await asyncio.to_thread(paused.wait_reached)
        stopping = asyncio.ensure_future(
            engine_stop.yield_runs(agent, connection, _at_now, within=60)
        )
        await asyncio.sleep(0.2)
        assert not stopping.done()
        paused.release()
        await asyncio.wait_for(stopping, timeout=HANG_GUARD)
        await events
        await agent.aclose()
        current = tasks.current(connection, "restarting")
    assert current is not None and (current.status, current.owner) == ("ready", None)


async def test_a_step_longer_than_the_limit_is_left_to_the_caller_still_the_engines_own(
    fake_openai: FakeOpenAI,
) -> None:
    paused = Hold()
    fake_openai.reply("Saving Acme's renewal date.", paused, REMEMBER)
    now = NOW.timestamp()

    def clock() -> datetime:
        return datetime.fromtimestamp(now, UTC)

    with closing(connect()) as connection:
        agent = _agent(connection, fake_openai, clock)
        run = agent.run("restarting", "Remember Acme renews", trigger="chat", toolset="chat")
        events = asyncio.ensure_future(_drain(run.events))
        await asyncio.to_thread(paused.wait_reached)
        now += 50
        await asyncio.wait_for(
            engine_stop.yield_runs(agent, connection, clock, within=0.3), timeout=HANG_GUARD
        )
        assert not events.done()
        current = tasks.current(connection, "restarting")
        assert current is not None
        # The lease it started with ran out 60 seconds after it began.
        assert tasks.owned(connection, current, now=now + 50)
        events.cancel()
        paused.release()
        await asyncio.gather(events, return_exceptions=True)
        await agent.aclose()


def _at_now() -> datetime:
    return NOW


def _agent(connection: sqlite3.Connection, fake: FakeOpenAI, clock: Clock) -> Agent:
    return Agent(
        connection, fake.client(), language_model=language_model(), profile="dana", clock=clock
    )


async def _drain(events: AsyncIterator[RunEvent]) -> None:
    async for _ in events:
        pass


async def test_the_runs_yield_before_the_server_closes_any_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []

    async def closes_connections(_server: uvicorn.Server, sockets: object = None) -> None:
        order.append("connections closed")

    async def yield_runs() -> None:
        order.append("runs yielded")

    monkeypatch.setattr(uvicorn.Server, "shutdown", closes_connections)
    server = engine_stop.EngineServer(uvicorn.Config(FastAPI()), yield_runs)

    await server.shutdown()

    assert order == ["runs yielded", "connections closed"]
