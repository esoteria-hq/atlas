"""A call's history and tools go past the SDK's own check of every item, which costs about half a
millisecond an item on the engine's event loop, and still leave as the bytes the SDK would send."""

from contextlib import closing
from typing import Any

import httpx2
import openai
import pytest
from openai._utils import async_maybe_transform

from atlas.harness.model_apis import DEEPSEEK, KIMI, OPENAI, SERVER, ModelApi
from atlas.harness.openai_transport import (
    ModelError,
    ModelRequest,
    OpenAITransport,
    OutputSchema,
)
from atlas.harness.own_model import OwnKeyRoute
from atlas.harness.past_sdk_check import past_sdk_check
from atlas.harness.pricing import price_of
from atlas.pictures import Picture
from atlas.source_evidence import ContextNote
from atlas.store.db import connect
from atlas.store.sessions import Message, StoredNote, ToolCall

pytestmark = pytest.mark.anyio

MODEL = "gpt-6-luna"
PICTURE = Picture(media_type="image/png", data="iVBORw0KGgo=")
TOOL: dict[str, Any] = {
    "type": "function",
    "name": "ReadFile",
    "description": "Read a file — any file.",
    "parameters": {
        "type": "object",
        "properties": {"path": {"type": "string"}, "input": {"type": ["string", "null"]}},
        "required": ["path", "input"],
        "additionalProperties": False,
    },
    "strict": True,
}
THOUGHT = {
    "type": "reasoning",
    "id": "rs_1",
    "summary": [{"type": "summary_text", "text": "Look first."}],
    "encrypted_content": "gAAAA==",
}
HISTORY = [
    Message("user", "Earlier: the user asked about renewals.", summary=True),
    Message(
        "user",
        "Read “notes.pdf” and this ☂",
        pictures=(PICTURE,),
        notes=(StoredNote(evidence="[File notes.pdf: 3 pages]", trusted="[Now: Monday]"),),
    ),
    Message(
        "assistant",
        "Reading it.",
        tool_calls=(ToolCall("call_1", "ReadFile", '{"path": "notes.pdf", "input": null}'),),
        reasoning_items=(THOUGHT,),
        reasoning_model=MODEL,
    ),
    Message("tool", '{"text": "Renews in May"}', tool_call_id="call_1", tool_name="ReadFile"),
    Message("assistant", "It renews in May."),
    Message("user", "Thanks. Who signs?"),
]


class Wire(httpx2.AsyncBaseTransport):
    def __init__(self) -> None:
        self.bodies: list[bytes] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(await request.aread())
        return httpx2.Response(400, json={"error": {"message": "no", "code": "bad"}})


def _client(wire: Wire) -> openai.AsyncOpenAI:
    return openai.AsyncOpenAI(
        api_key="sk-test", max_retries=0, http_client=httpx2.AsyncClient(transport=wire)
    )


def _request(**more: Any) -> ModelRequest:
    asked: dict[str, Any] = {
        "tools": [TOOL],
        "note": ContextNote(task_state={"step": 1}, context="On the renewals page", trusted="Go."),
        "reasoning_summary": "auto",
    }
    return ModelRequest(
        "Help the user.",
        HISTORY,
        "high",
        100,
        cache_scope="chat",
        runs_own=False,
        **{**asked, **more},
    )


REQUESTS = {
    "a run's step": _request(),
    "no tools": _request(tools=()),
    "calls forbidden": _request(calls_allowed=False),
    "structured output": _request(
        tools=(), output=OutputSchema("answer", {"type": "object", "properties": {}})
    ),
    "a picture to look at": _request(picture=PICTURE, note=""),
}


@pytest.mark.parametrize("api", [OPENAI, DEEPSEEK, KIMI, SERVER], ids=lambda api: api.name)
@pytest.mark.parametrize("kind", REQUESTS)
async def test_a_call_leaves_as_the_bytes_the_sdk_would_send(
    monkeypatch: pytest.MonkeyPatch, api: ModelApi, kind: str
) -> None:
    wire, checked = Wire(), list[dict[str, Any]]()

    async def watched(data: Any, expected: Any) -> Any:
        checked.append(data)
        return await async_maybe_transform(data, expected)

    with closing(connect()) as database:
        own = OwnKeyRoute(api, price_of(MODEL), 200_000, None)
        transport = OpenAITransport(
            _client(wire), model=MODEL, profile="test", database=database, own=own
        )
        with pytest.raises(openai.BadRequestError):
            await _client(wire).responses.create(
                **transport.responses_body(REQUESTS[kind]), stream=True
            )
        monkeypatch.setattr("openai.resources.responses.responses.async_maybe_transform", watched)
        with pytest.raises(ModelError):
            await transport.reply(REQUESTS[kind])

    by_sdk, by_atlas = wire.bodies
    assert by_atlas == by_sdk, "the provider's prompt cache and Atlas's own body depend on it"
    assert [data["input"] for data in checked] == [[]], "the SDK was given the history to check"
    assert not [tool for tool in checked[0]["tools"] or ()], "the SDK was given the tools to check"


async def test_a_coding_agents_call_leaves_as_the_bytes_the_sdk_would_send() -> None:
    wire = Wire()
    calls: list[dict[str, Any]] = [
        {"input": "Fix the login bug"},
        {
            "input": [
                {"role": "user", "content": [{"type": "input_text", "text": "Fix it"}]},
                {"type": "function_call", "call_id": "c", "name": "read", "arguments": "{}"},
                {"type": "function_call_output", "call_id": "c", "output": [], "unknown": None},
            ],
            "tools": [TOOL],
            "temperature": 0.2,
        },
    ]
    for asked in calls:
        body: dict[str, Any] = {**asked, "model": MODEL, "store": False}
        wire.bodies.clear()
        for sent in (body, past_sdk_check(body)):
            with pytest.raises(openai.BadRequestError):
                await _client(wire).responses.create(**sent, stream=True)
        assert wire.bodies[0] == wire.bodies[1]
