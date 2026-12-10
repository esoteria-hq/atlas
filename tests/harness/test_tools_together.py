"""Calls the model makes in one step that only read the web run at the same time; anything else
runs one at a time, in the order called (Hermes's tool batches,
`agent/tool_dispatch_helpers.py`)."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing, closing
from datetime import UTC, datetime

import httpx
import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.tool_batches import batches, together
from atlas.integrations.tavily import Found
from atlas.store.db import connect
from atlas.store.sessions import ToolCall as SessionToolCall
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_tavily import KEY, FakeTavily

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def web_search_set_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)


NOW = datetime(2026, 11, 6, 7, 0, tzinfo=UTC)
MODEL = LanguageModelConfig(
    model="deepseek-flash",
    effort=Efforts(
        run="high",
        compression_summary="high",
        memory_upkeep="high",
        title="none",
        rolodex="low",
        vision="medium",
    ),
    compress_at_tokens=250_000,
)


class SlowWeb(FakeTavily):
    def __init__(self) -> None:
        super().__init__()
        self.open = 0
        self.most_open = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.open += 1
        self.most_open = max(self.most_open, self.open)
        try:
            await asyncio.sleep(0.2)
            return await super().handle_async_request(request)
        finally:
            self.open -= 1


async def _run(fake_openai: FakeOpenAI, web: SlowWeb, *calls: ToolCall) -> None:
    fake_openai.reply(*calls)
    fake_openai.reply("Found them.")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=MODEL,
            profile="dana",
            clock=lambda: NOW,
            web=web.client(lambda: NOW),
        )
        # The user names the page the step reads, so its address meets no review.
        run = agent.run(
            "chat-1", "Find gyms in HSR Layout, like hammer.example", trigger="chat", toolset="chat"
        )
        async for _ in run.events:
            pass
        await agent.aclose()


def _search(query: str) -> ToolCall:
    return ToolCall("WebSearch", {"search_term": query, "max_results": 3})


async def test_searches_and_page_reads_in_one_step_run_at_the_same_time(
    fake_openai: FakeOpenAI,
) -> None:
    web = SlowWeb()
    web.found("gyms hsr layout", Found("Fuel Factory", "https://fuel.example", "4.8 stars"))
    web.page("https://hammer.example", "Hammer Fitness, open 5 am to 11 pm.")

    await _run(
        fake_openai,
        web,
        _search("gyms hsr layout"),
        _search("gym fees hsr layout"),
        ToolCall("WebFetch", {"url": "https://hammer.example"}),
    )

    assert web.most_open == 3
    sent = str(conversation(fake_openai.requests[-1]))
    assert "Fuel Factory" in sent and "open 5 am to 11 pm" in sent


async def test_a_call_that_isnt_only_a_read_keeps_the_step_in_order(
    fake_openai: FakeOpenAI,
) -> None:
    web = SlowWeb()

    await _run(
        fake_openai,
        web,
        _search("gyms hsr layout"),
        ToolCall("TodoWrite", {"todos": [{"content": "Compare fees", "status": "pending"}]}),
        _search("gym fees hsr layout"),
    )

    assert web.most_open == 1
    assert [request.body["query"] for request in web.requests] == [
        "gyms hsr layout",
        "gym fees hsr layout",
    ]


async def test_closing_a_batch_closes_every_call_still_running() -> None:
    closed: list[str] = []

    async def reading(name: str) -> AsyncGenerator[str]:
        try:
            yield f"{name} started"
            await asyncio.sleep(30)
            yield f"{name} done"
        finally:
            closed.append(name)

    stream = together([reading("search"), reading("page")])
    async with aclosing(stream):
        assert await anext(stream) in {"search started", "page started"}

    assert sorted(closed) == ["page", "search"]


def test_batches_group_adjacent_read_only_tools_and_keep_writes_separate() -> None:
    calls = [
        SessionToolCall("r1", "Read", '{"path": "notepad/a.md"}'),
        SessionToolCall("m1", "SearchEmailThreads", '{"query": "Acme"}'),
        SessionToolCall("s1", "Shell", '{"command": "ls"}'),
        SessionToolCall("x1", "ReadRolodexFile", '{"path": "people/priya.md"}'),
        SessionToolCall("c1", "ListCalendarEvents", "{}"),
    ]

    grouped = [[call.call_id for call in group] for group in batches(calls)]

    assert grouped == [["r1", "m1"], ["s1"], ["x1", "c1"]]


def test_batches_unwrap_dynamic_read_calls() -> None:
    calls = [
        SessionToolCall(
            "d1",
            "CallDynamicTool",
            '{"namespace": "email", "toolName": "ReadEmailThread",'
            ' "arguments": {"thread_id": "t1"}}',
        ),
        SessionToolCall(
            "d2",
            "CallDynamicTool",
            '{"namespace": "slack", "toolName": "ReadSlackConversation",'
            ' "arguments": {"channel_id": "C1"}}',
        ),
    ]

    grouped = [[call.call_id for call in group] for group in batches(calls)]

    assert grouped == [["d1", "d2"]]


def test_batches_keep_same_external_provider_reads_sequential() -> None:
    calls = [
        SessionToolCall("m1", "SearchEmailThreads", '{"words": "contract"}'),
        SessionToolCall("s1", "SearchSlack", '{"words": "contract"}'),
        SessionToolCall("m2", "SearchEmailThreads", '{"words": "renewal"}'),
        SessionToolCall("s2", "ReadSlackConversation", '{"channel": "acme"}'),
        SessionToolCall("r1", "Read", '{"path": "a.md"}'),
        SessionToolCall("r2", "Read", '{"path": "b.md"}'),
    ]

    grouped = [[call.call_id for call in group] for group in batches(calls)]

    assert grouped == [["m1", "s1"], ["m2", "s2", "r1", "r2"]]
