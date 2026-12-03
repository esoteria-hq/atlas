"""A model call beside a run (a title, a summary, a review, a side model's answer) made on the
user's own ChatGPT subscription: one Codex turn on a fresh thread with no tools at all, told the
request's instructions and messages, its words returned as the transport's reply. A call that asks
for JSON gets it through the turn's output schema; one offered a single answer tool (Auto Review's)
gets that tool's arguments the same way, returned as its call. OpenAI takes only a strict schema
there, so each is made strict on the way in (every property required, an optional one nullable)
and the nulls that stand for a property left out are taken out of the answer. Usage is kept at no
cost, as a run's turn on Codex keeps it
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md).

Each call starts the user's own Codex: about 1.1 s of a title's 4.1 s, measured on a real ChatGPT
Pro sign-in on 2026-11-29; the rest is the model's answer."""

import json
import logging
import uuid
from pathlib import Path
from typing import Any, cast

from atlas.harness import codex_program, codex_subscription
from atlas.harness.claude_history import one_shot
from atlas.harness.codex_app_server import CodexBroke, Connection
from atlas.harness.codex_turns import (
    AT_ITS_LIMIT,
    FAILURES,
    NOT_FINISHED,
    error_kind,
    refused_words,
    usage_of,
)
from atlas.harness.model_errors import ModelError, YourKeyNeeded
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage

logger = logging.getLogger(__name__)

# Codex's usage limits, as an HTTP status a caller reads as a busy model.
_BUSY = 429


async def reply(request: ModelRequest, body: dict[str, Any], codex: Path) -> ModelReply:
    """The request's reply from Codex, `codex` the user's own, and `body` the Responses API call
    the request makes (`responses_body`), whose instructions and input Codex is told.

    Raises YourKeyNeeded when Codex is gone or isn't signed in with ChatGPT, and ModelError for
    anything else that kept Codex from answering: a retryable one when the plan is at its limit."""
    answer = _answer_tool(request)
    schema = _schema(request, answer)
    folder = codex_subscription.work_folder()
    try:
        async with codex_program.opened(codex, Path(folder.name)) as opened:
            if (words := refused_words(opened.account)) is not None:
                raise YourKeyNeeded(words, cause=f"Codex is signed in as {opened.account}")
            model, text, usage = await _turn(opened, request, body, schema)
    except OSError as gone:
        raise YourKeyNeeded(
            codex_subscription.NOT_INSTALLED, cause="Codex is not installed"
        ) from gone
    except CodexBroke as broke:
        logger.warning("a call on Codex failed: %s", broke)
        raise ModelError(NOT_FINISHED) from broke
    finally:
        folder.cleanup()
    if schema is None:
        return ModelReply(model, text, usage=usage)
    said = _as_asked(text, schema)
    if answer is None:
        return ModelReply(model, said, usage=usage)
    call = ToolCall(f"codex_{uuid.uuid4().hex}", answer, said)
    return ModelReply(model, "", tool_calls=[call], usage=usage)


async def _turn(
    opened: codex_program.Opened,
    request: ModelRequest,
    body: dict[str, Any],
    schema: JsonObject | None,
) -> tuple[str, str, Usage]:
    """One turn on a fresh thread with no tools: the model, its last words and the usage."""
    connection = opened.connection
    thread, model = await codex_program.start_thread(opened, [], str(body["instructions"]))
    turn: JsonObject = {
        "threadId": thread,
        "input": [
            {
                "type": "text",
                "text": one_shot(cast(list[JsonObject], body["input"])),
                "text_elements": [],
            }
        ],
    }
    if schema is not None:
        turn["outputSchema"] = _strict(schema)
    await connection.request("turn/start", turn)
    words, usage = "", Usage()
    while (message := await connection.next()) is not None:
        match message:
            case {"method": str() as method, "id": asked}:
                await _decline(connection, method, asked)
            case {"method": "item/completed", "params": {"item": {"type": "agentMessage", **item}}}:
                words = str(item.get("text") or "")
            case {"method": "item/started", "params": {"item": {"type": str() as kind}}} if (
                kind not in codex_program.CODEX_MAY
            ):
                logger.warning("Codex started a tool of its own in a call: %s", kind)
                raise ModelError(NOT_FINISHED)
            case {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {**reported}}}:
                usage += usage_of(cast(JsonObject, reported.get("last") or {}))
            case {"method": "turn/completed", "params": {"turn": {**ended}}}:
                _finished(request, cast(JsonObject, ended))
                return model, words, usage
            case _:
                pass
    raise CodexBroke("Codex ended before its turn completed")


async def _decline(connection: Connection, method: str, asked: object) -> None:
    logger.warning("declined Codex's %s in a call", method)
    if (declined := codex_program.DECLINE.get(method)) is not None:
        await connection.answer(asked, declined)
    else:
        await connection.refuse(asked, codex_program.DECLINED)


def _finished(request: ModelRequest, turn: JsonObject) -> None:
    """Raise what kept a turn from completing, as a caller reads a model's failure."""
    if turn.get("status") == "completed":
        return
    failure = turn.get("error")
    kind = error_kind(cast(JsonObject, failure)) if isinstance(failure, dict) else None
    logger.warning("a call on Codex for %s failed: %s %s", request.cache_scope, turn, kind)
    said, why = FAILURES.get(kind or "", (NOT_FINISHED, "other"))
    if why == "your_key":
        raise YourKeyNeeded(said, cause=f"Codex refused the call: {kind}")
    raise ModelError(said, status=_BUSY if said == AT_ITS_LIMIT else None)


def _answer_tool(request: ModelRequest) -> str | None:
    """The one tool a call may answer with (Auto Review's), or None for a call answered in words:
    one that offers none, or whose tools it may not call (a wrap-up)."""
    if not request.calls_allowed:
        return None
    named = [tool for tool in request.tools if tool.get("type") == "function"]
    return str(named[0]["name"]) if len(named) == 1 else None


def _schema(request: ModelRequest, answer: str | None) -> JsonObject | None:
    if request.output is not None:
        return request.output.schema
    if answer is None:
        return None
    [tool] = [tool for tool in request.tools if tool.get("name") == answer]
    return cast(JsonObject, tool["parameters"])


def _strict(schema: JsonObject) -> JsonObject:
    """`schema` as OpenAI's strict structured output takes it: each object closed with every
    property required, one that wasn't made nullable."""
    shaped = dict(schema)
    if isinstance(properties := shaped.get("properties"), dict):
        required = set(cast(list[str], shaped.get("required") or []))
        shaped["properties"] = {
            name: _strict(cast(JsonObject, value))
            if name in required
            else {"anyOf": [_strict(cast(JsonObject, value)), {"type": "null"}]}
            for name, value in cast(JsonObject, properties).items()
        }
        shaped["required"] = list(cast(JsonObject, properties))
        shaped["additionalProperties"] = False
    if isinstance(items := shaped.get("items"), dict):
        shaped["items"] = _strict(cast(JsonObject, items))
    return shaped


def _as_asked(text: str, schema: JsonObject) -> str:
    """The model's JSON with each null that stands for a property left out taken out, as the
    caller's own schema has it. Raises ModelError when the words aren't JSON."""
    try:
        answer = json.loads(text)
    except ValueError as error:
        raise ModelError(NOT_FINISHED) from error
    return json.dumps(_left_out(answer, schema), ensure_ascii=False)


def _left_out(value: object, schema: JsonObject) -> object:
    properties = schema.get("properties")
    if isinstance(value, dict) and isinstance(properties, dict):
        required = set(cast(list[str], schema.get("required") or []))
        shapes = cast(JsonObject, properties)
        return {
            name: _left_out(item, cast(JsonObject, shapes.get(name) or {}))
            for name, item in cast(JsonObject, value).items()
            if item is not None or name in required
        }
    items = schema.get("items")
    if isinstance(value, list) and isinstance(items, dict):
        return [_left_out(item, cast(JsonObject, items)) for item in cast(list[object], value)]
    return cast(object, value)
