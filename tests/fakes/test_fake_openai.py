"""The fake OpenAI, driven through the real SDK: scripted streams, usage, failures and holds."""

import asyncio
import json
from typing import Any

import pytest
from openai import AsyncOpenAI, AsyncStream, BadRequestError, InternalServerError
from openai.types.responses import ResponseStreamEvent

from tests.fakes.fake_openai import FakeOpenAI, Hold, Reasoning, ToolCall, Usage

pytestmark = pytest.mark.anyio


async def stream_text(client: AsyncOpenAI) -> tuple[list[str], str]:
    stream = await client.responses.create(model="gpt-6-luna", input="hi", stream=True)
    deltas: list[str] = []
    final_text = ""
    async for event in stream:
        if event.type == "response.output_text.delta":
            deltas.append(event.delta)
        if event.type == "response.completed":
            final_text = event.response.output_text
    return deltas, final_text


async def test_streams_a_scripted_reply_as_text_deltas(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Hel", "lo")

    assert await stream_text(fake_openai.client()) == (["Hel", "lo"], "Hello")


async def test_records_every_request_body_in_order(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("one")
    fake_openai.reply("two")
    client = fake_openai.client()

    await client.responses.create(model="gpt-6-luna", input="first", store=False)
    await client.responses.create(model="gpt-6-luna", input="second", stream=True)

    assert [(r["input"], r.get("store")) for r in fake_openai.requests] == [
        ("first", False),
        ("second", None),
    ]


async def test_serves_a_reply_without_streaming(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Hel", "lo")

    response = await fake_openai.client().responses.create(model="gpt-6-luna", input="hi")

    assert (response.status, response.output_text) == ("completed", "Hello")


async def test_reports_the_scripted_usage(fake_openai: FakeOpenAI) -> None:
    usage = Usage(
        input_tokens=1_300,
        cached_tokens=1_024,
        cache_write_tokens=200,
        output_tokens=60,
        reasoning_tokens=16,
    )
    fake_openai.reply("Hi", usage=usage)
    fake_openai.reply("Hi", usage=usage)
    client = fake_openai.client()

    plain = await client.responses.create(model="gpt-6-luna", input="hi")
    streamed = await client.responses.create(model="gpt-6-luna", input="hi", stream=True)
    completed = [e.response async for e in streamed if e.type == "response.completed"]

    expected = {
        "input_tokens": 1_300,
        "input_tokens_details": {"cached_tokens": 1_024, "cache_write_tokens": 200},
        "output_tokens": 60,
        "output_tokens_details": {"reasoning_tokens": 16},
        "total_tokens": 1_360,
    }
    assert plain.usage is not None and completed[0].usage is not None
    assert plain.usage.model_dump() == expected
    assert completed[0].usage.model_dump() == expected


async def test_streams_reasoning_text_and_parallel_function_calls(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(
        Reasoning("enc-1"),
        "Checking both.",
        ToolCall("SearchPastChats", {"query": "Acme"}),
        ToolCall("UpdateMemory", '{"action": "add"'),
    )
    client = fake_openai.client()

    async with client.responses.stream(
        model="gpt-6-luna", input="hi", include=["reasoning.encrypted_content"]
    ) as stream:
        final = await stream.get_final_response()

    reasoning, message, search, memory = final.output
    assert reasoning.type == "reasoning" and reasoning.encrypted_content == "enc-1"
    assert message.type == "message" and final.output_text == "Checking both."
    assert search.type == "function_call" and memory.type == "function_call"
    assert (search.name, json.loads(search.arguments)) == ("SearchPastChats", {"query": "Acme"})
    assert (memory.name, memory.arguments) == ("UpdateMemory", '{"action": "add"')
    assert search.call_id != memory.call_id


async def test_a_function_call_keeps_the_call_id_it_was_given(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(ToolCall("UpdateMemory", {}, call_id="call_abc"))

    response = await fake_openai.client().responses.create(model="gpt-6-luna", input="hi")

    [call] = response.output
    assert call.type == "function_call" and call.call_id == "call_abc"


async def test_encrypted_reasoning_is_complete_only_when_its_item_is_done(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Hi")
    client = fake_openai.client()

    stream = await client.responses.create(
        model="gpt-6-luna", input="hi", stream=True, include=["reasoning.encrypted_content"]
    )
    seen: list[tuple[str, str | None]] = []
    async for event in stream:
        if event.type == "response.output_item.added" or event.type == "response.output_item.done":
            item = event.item
            if item.type == "reasoning":
                seen.append((event.type, item.encrypted_content))

    assert seen == [("response.output_item.added", None), ("response.output_item.done", "enc-1")]


async def test_reasoning_is_not_encrypted_into_the_reply_unless_asked(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Hi")

    response = await fake_openai.client().responses.create(model="gpt-6-luna", input="hi")

    reasoning = response.output[0]
    assert reasoning.type == "reasoning" and reasoning.encrypted_content is None


async def test_a_context_overflow_fails_the_way_openai_does(fake_openai: FakeOpenAI) -> None:
    fake_openai.fail(400, "context_length_exceeded")

    with pytest.raises(BadRequestError) as caught:
        await fake_openai.client().responses.create(model="gpt-6-luna", input="hi", stream=True)

    assert (caught.value.code, caught.value.type) == (
        "context_length_exceeded",
        "invalid_request_error",
    )


async def test_a_server_error_fails_with_its_status(fake_openai: FakeOpenAI) -> None:
    fake_openai.fail(500)

    with pytest.raises(InternalServerError) as caught:
        await fake_openai.client().responses.create(model="gpt-6-luna", input="hi")

    assert (caught.value.status_code, caught.value.type) == (500, "server_error")


async def test_a_request_with_no_scripted_reply_is_refused(fake_openai: FakeOpenAI) -> None:
    with pytest.raises(BadRequestError, match="no scripted reply"):
        await fake_openai.client().responses.create(model="gpt-6-luna", input="hi")

    assert [r["input"] for r in fake_openai.requests] == ["hi"]


async def read_deltas(stream: AsyncStream[ResponseStreamEvent], into: list[str]) -> None:
    async for event in stream:
        if event.type == "response.output_text.delta":
            into.append(event.delta)


async def test_a_held_reply_streams_up_to_the_hold_until_released(
    fake_openai: FakeOpenAI,
) -> None:
    hold = Hold()
    fake_openai.reply("Hel", hold, "lo")
    stream = await fake_openai.client().responses.create(
        model="gpt-6-luna", input="hi", stream=True
    )
    deltas: list[str] = []
    reader = asyncio.create_task(read_deltas(stream, deltas))

    await asyncio.to_thread(hold.wait_reached)
    held = list(deltas)
    await asyncio.to_thread(hold.release)
    await reader

    assert (held, deltas) == (["Hel"], ["Hel", "lo"])


async def test_a_hold_nobody_releases_lets_the_reply_go_on_and_fails_its_late_release(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.fakes.holds.HOLD_GIVES_UP", 0.1)
    hold = Hold()
    fake_openai.reply("Hel", hold, "lo")
    stream = await fake_openai.client().responses.create(
        model="gpt-6-luna", input="hi", stream=True
    )
    deltas: list[str] = []

    await read_deltas(stream, deltas)

    assert deltas == ["Hel", "lo"]
    with pytest.raises(AssertionError, match="nothing released the hold"):
        hold.release()


async def test_a_held_reply_can_be_abandoned(fake_openai: FakeOpenAI) -> None:
    hold = Hold()
    fake_openai.reply("Hel", hold, "lo")
    stream = await fake_openai.client().responses.create(
        model="gpt-6-luna", input="hi", stream=True
    )
    reader = asyncio.create_task(read_deltas(stream, []))
    await asyncio.to_thread(hold.wait_reached)

    reader.cancel()

    with pytest.raises(asyncio.CancelledError):
        await reader


def is_title_request(body: dict[str, Any]) -> bool:
    return body.get("reasoning", {}).get("effort") == "none"


async def test_a_routed_reply_answers_only_the_requests_it_matches(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Here is the answer.")
    fake_openai.reply('{"title": "Acme renewal"}', when=is_title_request)
    client = fake_openai.client()

    title = await client.responses.create(
        model="gpt-6-luna", input="name it", reasoning={"effort": "none"}
    )
    answer = await client.responses.create(
        model="gpt-6-luna", input="hi", reasoning={"effort": "high"}
    )

    assert (title.output_text, answer.output_text) == (
        '{"title": "Acme renewal"}',
        "Here is the answer.",
    )


async def test_a_side_call_takes_only_replies_routed_to_it_and_is_recorded_apart() -> None:
    fake = FakeOpenAI(side_calls=is_title_request)
    fake.reply("Here is the answer.")
    client = fake.client()

    with pytest.raises(BadRequestError, match="no scripted reply"):
        await client.responses.create(
            model="gpt-6-luna", input="name it", reasoning={"effort": "none"}
        )
    answer = await client.responses.create(
        model="gpt-6-luna", input="hi", reasoning={"effort": "high"}
    )

    assert answer.output_text == "Here is the answer."
    assert [r["input"] for r in fake.requests] == ["hi"]
    assert [r["input"] for r in fake.side_requests] == ["name it"]


async def test_isolated_research_cannot_consume_or_obscure_an_ordinary_side_call() -> None:
    def research(body: dict[str, Any]) -> bool:
        return body["input"] == "research"

    fake = FakeOpenAI(side_calls=lambda _: True, isolated_calls=research)
    fake.reply("rewritten", when=lambda _: True)
    fake.reply("researched", when=research, isolated=True)
    client = fake.client()
    researched, rewritten = await asyncio.gather(
        client.responses.create(model="gpt-6-luna", input="research"),
        client.responses.create(model="gpt-6-luna", input="rewrite"),
    )
    assert (researched.output_text, rewritten.output_text) == ("researched", "rewritten")
    assert [r["input"] for r in fake.side_requests] == ["rewrite"]
    assert [r["input"] for r in fake.isolated_requests] == ["research"]
    assert fake.requests == []
