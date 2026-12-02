"""Public engine test helpers for scripted guardrail runs and model-visible results."""

import json
from typing import cast

from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation


def script_calls(fake_openai: FakeOpenAI, *calls: tuple[str, Json], then: str = "Done.") -> None:
    for number, (name, arguments) in enumerate(calls):
        fake_openai.reply(ToolCall(name, arguments, call_id=f"call-{number}"))
    fake_openai.reply(then)


def tool_result(fake_openai: FakeOpenAI, number: int) -> str:
    """What the call `call-<number>` gave back, as the model read it."""
    return next(
        str(item["output"])
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == f"call-{number}" and item["type"] == "function_call_output"
    )


def loop_note(told: str) -> str:
    """The loop guardrails' note on a result (`atlas_note`), or ""."""
    parsed: object = json.loads(told)
    return str(cast(Json, parsed).get("atlas_note", "")) if isinstance(parsed, dict) else ""


def current_task(rpc: Rpc, session_id: str) -> Json:
    task: Json = rpc.call("task.list", {"session_id": session_id})["tasks"][0]
    return task
