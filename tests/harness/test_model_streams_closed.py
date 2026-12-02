"""A model call's response stream is closed on the loop that read it, however the call ends: run
to its end, broken off, or cancelled. Left suspended, the readers openai and httpx read it
through stayed alive in a cycle until the garbage collector finalized them from whatever thread
it ran on, which once crashed a test process (ESO-324)."""

import asyncio
import gc
import types
import weakref
from typing import cast

import pytest

from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.store.sessions import Message
from tests.fakes.fake_openai import FakeOpenAI
from tests.suite_fixtures import SUITE_MODEL
from tests.waits import HANG_GUARD

pytestmark = [
    pytest.mark.anyio,
    # A reader finalized by the collector reports here ("Exception ignored in ..."): a failure.
    pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning"),
]


def _request() -> ModelRequest:
    return ModelRequest(
        "Help the user.", [Message("user", "Who renews first?")], "high", 100, cache_scope="chat"
    )


def _suspended_readers() -> set[int]:
    """The async generators still suspended mid-read of a response, by id: openai's, httpx's and
    Atlas's own readers of a stream. By exact type: `isinstance` asks an object its class, and a
    weak proxy whose object is gone raises when asked."""
    readers = [
        cast(types.AsyncGeneratorType[object, object], found)
        for found in gc.get_objects()
        if type(found) is types.AsyncGeneratorType
    ]
    return {
        id(reader)
        for reader in readers
        if reader.ag_frame is not None
        and any(
            part in reader.ag_code.co_filename
            for part in ("/openai/", "/httpx2/", "/httpx/", "model_call_limits")
        )
    }


def test_a_weak_proxy_left_dead_by_an_earlier_test_does_not_stop_the_count() -> None:
    # Any earlier test in the process can leave a `weakref.proxy` whose object is gone; asking
    # one its type raised ReferenceError (CI run 44957113334, shard 2: all three tests here).
    class Held:
        pass

    held = Held()
    left = [weakref.proxy(held)]
    del held

    assert left and isinstance(_suspended_readers(), set)


async def _settled() -> None:
    # A reader dropped on the loop is closed by the loop's own task: let it run.
    await asyncio.sleep(0.05)


async def test_a_call_read_to_its_end_leaves_no_reader_suspended(
    fake_openai: FakeOpenAI,
) -> None:
    transport = OpenAITransport(fake_openai.client(), model=SUITE_MODEL, profile="dana")
    before = _suspended_readers()
    fake_openai.reply("Acme renews first, then Globex.")

    assert isinstance(await transport.reply(_request()), ModelReply)
    await _settled()

    assert _suspended_readers() - before == set()


async def test_a_stream_broken_off_mid_answer_leaves_no_reader_suspended(
    fake_openai: FakeOpenAI,
) -> None:
    transport = OpenAITransport(fake_openai.client(), model=SUITE_MODEL, profile="dana")
    before = _suspended_readers()
    fake_openai.reply("Acme ", "renews ", "first.")

    parts = transport.stream(_request())
    async for _ in parts:
        break
    del parts
    await _settled()

    assert _suspended_readers() - before == set()


async def test_a_call_cancelled_mid_answer_leaves_no_reader_suspended(
    fake_openai: FakeOpenAI,
) -> None:
    transport = OpenAITransport(fake_openai.client(), model=SUITE_MODEL, profile="dana")
    before = _suspended_readers()
    fake_openai.reply("Acme ", "renews ", "first.")
    reading = asyncio.Event()

    async def read() -> None:
        async for _ in transport.stream(_request()):
            reading.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(read())
    await asyncio.wait_for(reading.wait(), HANG_GUARD)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await _settled()

    assert _suspended_readers() - before == set()
