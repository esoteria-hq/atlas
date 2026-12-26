"""A model call's connection is kept for the next call, and let go once it may be dead: a call sent
on a dead one would wait out the model's whole time to begin answering."""

import asyncio
import socket
import sys
import time
from contextlib import aclosing

import httpx2
import openai
import pytest

from atlas.harness import compressed_http, kept_connections
from atlas.harness.compressed_http import llm_http_client
from atlas.harness.model_call_limits import READ_OUT_SECONDS, READ_OUT_TRIES
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.store.sessions import Message
from tests.fakes.fake_model_line import ModelLine, model_line
from tests.suite_fixtures import SUITE_MODEL
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

ANSWER = "Acme renews first."
FAILED = b'event: error\ndata: {"type":"error","code":"server_error","message":"broke"}\n\n'


def _request() -> ModelRequest:
    return ModelRequest(
        "Help the user.",
        [Message("user", "Who renews first?")],
        "high",
        100,
        cache_scope="chat",
        runs_own=False,
    )


def _transport(line: ModelLine, *, address: str | None = None) -> OpenAITransport:
    timeout = httpx2.Timeout(HANG_GUARD)
    url = address or line.url
    client = openai.AsyncOpenAI(
        api_key="sk-test",
        base_url=url,
        max_retries=0,
        timeout=timeout,
        http_client=llm_http_client(base_url=url, wire="responses", timeout=timeout),
    )
    return OpenAITransport(client, model=SUITE_MODEL, profile="dana")


async def _answers(transport: OpenAITransport, calls: int = 1) -> None:
    for _ in range(calls):
        reply = await asyncio.wait_for(transport.reply(_request()), HANG_GUARD)
        assert reply.text == ANSWER


async def test_calls_that_follow_each_other_share_one_connection() -> None:
    async with model_line() as line:
        await _answers(_transport(line), 3)

        assert line.calls == [1, 1, 1]


@pytest.mark.parametrize(
    "after", [b"data: [DONE]\n\n", b": bye\n\n", FAILED, b"data: not json\n\n", b"\xff\xfe\n\n"]
)
async def test_what_follows_a_finished_answer_neither_changes_nor_fails_it(after: bytes) -> None:
    async with model_line(after=after) as line:
        await _answers(_transport(line), 2)

        assert line.calls == [1, 1]


async def test_an_answer_whose_end_never_comes_is_given_and_its_connection_closed() -> None:
    async with model_line(holds_the_end=True) as line:
        transport = _transport(line)

        await _answers(transport, 2)

        assert line.calls == [1, 2]


async def test_a_connection_that_breaks_after_the_answer_does_not_fail_it() -> None:
    async with model_line(holds_the_end=True) as line:
        transport = _transport(line)
        parts = transport.stream(_request())
        replies: list[str] = []
        async for part in parts:
            if isinstance(part, ModelReply):
                replies.append(part.text)
                line.lines[0].transport.abort()

        assert replies == [ANSWER]
        line.ended.set()
        await _answers(transport)
        assert line.calls == [1, 2]


async def test_a_server_that_always_keeps_the_end_back_stops_being_waited_for() -> None:
    async with model_line(holds_the_end=True) as line:
        transport = _transport(line)
        await _answers(transport, READ_OUT_TRIES)

        began = time.monotonic()
        await _answers(transport, 10)

        assert time.monotonic() - began < 10 * READ_OUT_SECONDS
        assert len(line.calls) == len(set(line.calls)) == READ_OUT_TRIES + 10


async def test_the_answer_comes_before_the_wait_for_its_end() -> None:
    async with (
        model_line(holds_the_end=True) as line,
        aclosing(_transport(line).stream(_request())) as parts,
    ):
        async for part in parts:
            if isinstance(part, ModelReply):
                assert not line.ended.is_set() and part.text == ANSWER
                return
    pytest.fail("no reply")


async def test_a_stop_as_the_end_is_awaited_ends_the_call_and_closes_its_connection() -> None:
    async with model_line(holds_the_end=True) as line:
        transport = _transport(line)
        got = asyncio.Event()

        async def read() -> None:
            async for part in transport.stream(_request()):
                if isinstance(part, ModelReply):
                    got.set()

        task = asyncio.create_task(read())
        await asyncio.wait_for(got.wait(), HANG_GUARD)
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, HANG_GUARD)

        line.ended.set()
        await _answers(transport)
        assert line.calls == [1, 2]


async def test_a_connection_the_server_closed_is_not_used_again() -> None:
    async with model_line() as line:
        transport = _transport(line)
        await _answers(transport)

        line.lines[0].close()
        await line.lines[0].wait_closed()
        await _answers(transport)

        assert line.calls == [1, 2]


@pytest.mark.parametrize("route", ["direct", "compressed", "proxy"])
async def test_a_connection_from_before_the_computer_slept_is_not_used_again(
    route: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with model_line() as line:
        address = None
        if route == "compressed":

            def zstd(base_url: str, *, wire: str) -> str:
                return "zstd"

            monkeypatch.setattr(compressed_http, "encoding_for_url", zstd)
        if route == "proxy":
            monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{line.port}")
            address = "http://model.test/v1"
        transport = _transport(line, address=address)
        await _answers(transport, 2)
        assert line.calls == [1, 1]

        woke = time.time() + 3600
        monkeypatch.setattr(kept_connections, "_wall", lambda: woke)
        await _answers(transport)

        assert line.calls == [1, 1, 2]


async def test_a_connection_from_another_network_is_not_used_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with model_line() as line:
        transport = _transport(line)
        await _answers(transport)

        def elsewhere(peer: str) -> str:
            return "192.0.2.7"

        monkeypatch.setattr(kept_connections, "_way_out", elsewhere)
        await _answers(transport)

        assert line.calls == [1, 2]


@pytest.mark.parametrize("here", [True, False])
async def test_a_kept_connection_nobody_acknowledges_ends_soon_unless_on_this_computer(
    here: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, limit = kept_connections._UNHEARD[sys.platform]  # pyright: ignore[reportPrivateUsage] - the system's own
    limits: list[int] = []

    async def read_limit(response: httpx2.Response) -> None:
        kept = response.extensions["network_stream"].get_extra_info("socket")
        limits.append(kept.getsockopt(socket.IPPROTO_TCP, name))

    def on_this_computer(peer: str) -> bool:
        return here

    monkeypatch.setattr(kept_connections, "_on_this_computer", on_this_computer)
    async with model_line() as line:
        timeout = httpx2.Timeout(HANG_GUARD)
        client = llm_http_client(base_url=line.url, wire="responses", timeout=timeout)
        client.event_hooks["response"].append(read_limit)
        async with client:
            await client.post(f"{line.url}/responses", json={})

    assert (limits == [limit]) is not here


async def test_a_system_that_refuses_the_limit_still_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def elsewhere(peer: str) -> bool:
        return False

    monkeypatch.setattr(kept_connections, "_on_this_computer", elsewhere)
    monkeypatch.setitem(kept_connections._UNHEARD, sys.platform, (9999, 1))  # pyright: ignore[reportPrivateUsage] - the system's own
    async with model_line() as line:
        await _answers(_transport(line), 2)

        assert line.calls == [1, 1]


async def test_letting_go_leaves_a_call_in_progress_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    async with model_line(holds_the_end=True) as line:
        transport = _transport(line)
        async with aclosing(transport.stream(_request())) as parts:
            await anext(parts)
            woke = time.time() + 3600
            monkeypatch.setattr(kept_connections, "_wall", lambda: woke)
            line.ended.set()
            await _answers(transport)

            assert [p.text async for p in parts if isinstance(p, ModelReply)] == [ANSWER]
        assert line.calls == [1, 2]
