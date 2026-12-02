"""Tools that wait on the network: an async tool's run awaits it while the engine keeps serving."""

import json
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.tools import registry, toolsets
from atlas.tools.registry import ToolContext
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type AsyncHandler = Callable[[dict[str, Any], ToolContext], Awaitable[str]]

# The tests' clock (tests/api/conftest.py), which stamps each tool step.
STEP_AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()

_LOOK_UP = "look_up_deal"


@pytest.fixture
def offer_async_tool(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[AsyncHandler], None]]:
    """Register `look_up_deal` with the given async handler and offer it in chat, for this test
    only: the registry is the process's, so the tool is taken out again afterwards."""

    def offer(handler: AsyncHandler) -> None:
        schema = {"description": "Look up a deal.", "parameters": {"type": "object"}}
        registry.register(
            _LOOK_UP, schema, handler, namespace="atlas", step=("look", "something up")
        )
        monkeypatch.setitem(toolsets.TOOLSETS, "chat", (*toolsets.TOOLSETS["chat"], _LOOK_UP))

    yield offer
    registry.unregister(_LOOK_UP)


def test_an_async_tool_result_reaches_the_rep_and_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, offer_async_tool: Callable[[AsyncHandler], None]
) -> None:
    async def look_up(arguments: dict[str, Any], context: ToolContext) -> str:
        return json.dumps({"message": f"Acme is at {arguments['stage']}."})

    offer_async_tool(look_up)
    fake_openai.reply(ToolCall(_LOOK_UP, {"stage": "Contract sent"}, call_id="call-1"))
    fake_openai.reply("Acme is at Contract sent.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Where is Acme?")

    complete = next(event for event in events if event["type"] == "tool.complete")
    assert complete["payload"] == {
        "tool_call_id": "call-1",
        "name": _LOOK_UP,
        "ok": True,
        "summary": "Acme is at Contract sent.",
        "at": STEP_AT,
        "info_cards": [],
    }
    output = conversation(fake_openai.requests[1])[-1]
    assert output["call_id"] == "call-1"
    assert json.loads(output["output"]) == {"message": "Acme is at Contract sent."}


def test_a_ping_is_answered_while_an_async_tool_waits(
    fake_openai: FakeOpenAI, rpc: Rpc, offer_async_tool: Callable[[AsyncHandler], None]
) -> None:
    hold = Hold()

    async def look_up(arguments: dict[str, Any], context: ToolContext) -> str:
        await hold.reach()
        return json.dumps({"message": "Found it."})

    offer_async_tool(look_up)
    fake_openai.reply(ToolCall(_LOOK_UP, {}, call_id="call-1"))
    fake_openai.reply("Found it.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Where is Acme?"})
    assert rpc.event()["type"] == "tool.start"
    hold.wait_reached()

    pong = rpc.call("ping")
    hold.release()
    rest = rpc.events_until_complete()

    assert pong == {}
    assert [event["type"] for event in rest] == [
        "tool.complete",
        "message.delta",
        "message.complete",
    ]
    assert rest[-1]["payload"]["status"] == "complete"


def test_another_session_answers_while_an_async_tool_waits(
    fake_openai: FakeOpenAI, rpc: Rpc, offer_async_tool: Callable[[AsyncHandler], None]
) -> None:
    hold = Hold()

    async def look_up(arguments: dict[str, Any], context: ToolContext) -> str:
        await hold.reach()
        return json.dumps({"message": "Found it."})

    offer_async_tool(look_up)
    fake_openai.reply(ToolCall(_LOOK_UP, {}, call_id="call-1"))
    fake_openai.reply("Morning!")
    fake_openai.reply("Found it.")
    waiting = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": waiting, "text": "Where is Acme?"})
    assert rpc.event()["type"] == "tool.start"
    hold.wait_reached()

    other = rpc.call("session.create")["session_id"]
    other_events = rpc.submit(other, "Morning")
    hold.release()
    waiting_events = rpc.events_until_complete()

    assert {event["session_id"] for event in other_events} == {other}
    assert other_events[-1]["payload"]["text"] == "Morning!"
    assert waiting_events[-1]["session_id"] == waiting
    assert waiting_events[-1]["payload"]["text"] == "Found it."


def test_an_async_tool_that_raises_comes_back_to_the_model_as_an_error(
    fake_openai: FakeOpenAI, rpc: Rpc, offer_async_tool: Callable[[AsyncHandler], None]
) -> None:
    async def look_up(arguments: dict[str, Any], context: ToolContext) -> str:
        raise TimeoutError("HubSpot didn't answer")

    offer_async_tool(look_up)
    fake_openai.reply(ToolCall(_LOOK_UP, {}, call_id="call-1"))
    fake_openai.reply("HubSpot is down.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Where is Acme?")

    complete = next(event for event in events if event["type"] == "tool.complete")
    assert complete["payload"]["ok"] is False
    output = json.loads(conversation(fake_openai.requests[1])[-1]["output"])
    assert output == {"error": "Tool execution failed: TimeoutError: HubSpot didn't answer"}
    assert events[-1]["payload"]["status"] == "complete"
