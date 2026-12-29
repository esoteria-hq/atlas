"""Gmail threads that arrive together are turned into words one by one, so the engine keeps serving
between them."""

import asyncio
import json

import httpx
import pytest

from atlas.integrations import gmail

pytestmark = pytest.mark.anyio


async def test_the_loop_turns_between_threads_that_arrive_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread: dict[str, object] = {"messages": [{"id": "m1", "payload": {"headers": []}}]}
    arrived = asyncio.Event()
    turns = 0
    read_at: list[int] = []

    async def answer(_: httpx.Request) -> httpx.Response:
        await arrived.wait()
        return httpx.Response(200, content=json.dumps(thread))

    async def turn() -> None:
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)

    message = gmail._message  # pyright: ignore[reportPrivateUsage] - notes when each is read

    def noted(raw: dict[str, object]) -> object:
        read_at.append(turns)
        return message(raw)

    monkeypatch.setattr(gmail, "_message", noted)
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        reads = [asyncio.create_task(gmail.read_thread(http, "token", f"t{n}")) for n in range(8)]
        await asyncio.sleep(0.01)
        ticking = asyncio.create_task(turn())
        arrived.set()
        found = await asyncio.gather(*reads)
        ticking.cancel()

    assert [each.thread_id for each in found] == [f"t{n}" for n in range(8)]
    assert len(set(read_at)) == 8
