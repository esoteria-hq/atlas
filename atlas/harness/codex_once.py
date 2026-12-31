"""A model call beside a run made on the user's own ChatGPT subscription
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from atlas import config
from atlas.harness import codex_program, codex_subscription, codex_wire, subscription_choice
from atlas.harness.claude_history import one_shot
from atlas.harness.codex_app_server import CodexBroke, Connection
from atlas.harness.codex_turns import (
    AT_ITS_LIMIT,
    NOT_FINISHED,
    error_kind,
    failure,
    refused_words,
    resets_at,
    turn_inputs,
    usage_of,
)
from atlas.harness.fast_side_calls import uses_warm_side_worker
from atlas.harness.model_call_limits import Limits
from atlas.harness.model_errors import ModelError, ModelTooSlow, PlanLimitHit, YourKeyNeeded
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.pictures import Picture
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from atlas.harness.side_workers import SideCallPool

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CodexTarget:
    codex: Path
    sign_in: SignInFolder
    chosen_model: str | None = None
    side_pool: SideCallPool | None = None


async def reply(
    request: ModelRequest,
    body: dict[str, Any],
    codex: Path,
    sign_in: SignInFolder,
    *,
    chosen_model: str | None = None,
) -> ModelReply:
    """The request's reply from Codex, `codex` the user's own, signed in from the folder `sign_in`
    names, and `body` the Responses API call the request makes (`responses_body`), whose
    instructions and input Codex is told. Raises YourKeyNeeded when Codex is gone or isn't signed in
    with ChatGPT, and ModelError for anything else that kept Codex from answering: a retryable one
    when the plan is at its limit."""
    return await reply_to(request, body, CodexTarget(codex, sign_in, chosen_model=chosen_model))


async def reply_to(request: ModelRequest, body: dict[str, Any], target: CodexTarget) -> ModelReply:
    """Same as `reply`, optionally reusing `target.side_pool` for fast side calls."""
    answer = _answer_tool(request)
    schema = _schema(request, answer)
    if subscription_choice.atlas_folder_gone("chatgpt", target.sign_in):
        words = codex_subscription.SIGN_IN_WORDS["atlas-signed-out"]
        raise YourKeyNeeded(words, cause="Atlas's own Codex folder is gone")
    model, text, usage = await _run_turn(request, body, schema, target)
    if schema is None:
        return ModelReply(model, text, usage=usage)
    said = _as_asked(text, schema)
    if answer is None:
        return ModelReply(model, said, usage=usage)
    call = ToolCall(f"codex_{uuid.uuid4().hex}", answer, said)
    return ModelReply(model, "", tool_calls=[call], usage=usage)


async def _run_turn(
    request: ModelRequest,
    body: dict[str, Any],
    schema: JsonObject | None,
    target: CodexTarget,
) -> tuple[str, str, Usage]:
    try:
        if target.side_pool is not None and uses_warm_side_worker(request):
            from atlas.harness.side_workers import CodexSlotKey

            key = CodexSlotKey(
                codex=target.codex,
                sign_in=target.sign_in,
                model=target.chosen_model,
                effort=request.effort,
                scope=request.cache_scope,
            )
            return await target.side_pool.run_codex_turn(
                key,
                runner=lambda opened, disabled: _turn(
                    (opened, disabled), request, body, schema, target.sign_in
                ),
            )
        folder = codex_subscription.work_folder()
        try:
            async with codex_program.opened(
                target.codex,
                Path(folder.name),
                target.sign_in,
                chosen_model=target.chosen_model,
                effort=request.effort,
            ) as opened:
                if (words := refused_words(opened.account, target.sign_in)) is not None:
                    raise YourKeyNeeded(words, cause=f"Codex is signed in as {opened.account}")
                return await _turn((opened, None), request, body, schema, target.sign_in)
        finally:
            folder.cleanup()
    except TimeoutError as stalled:
        logger.warning("a call on Codex timed out waiting for output")
        raise ModelTooSlow() from stalled
    except OSError as gone:
        said = codex_subscription.not_installed(target.sign_in)
        raise YourKeyNeeded(said, cause="Codex is not installed") from gone
    except CodexBroke as broke:
        logger.warning("a call on Codex failed: %s", broke)
        raise ModelError(NOT_FINISHED) from broke


async def _turn(
    session: tuple[codex_program.Opened, JsonObject | None],
    request: ModelRequest,
    body: dict[str, Any],
    schema: JsonObject | None,
    sign_in: SignInFolder,
) -> tuple[str, str, Usage]:
    opened, disabled = session
    connection = opened.connection
    thread, model = await codex_program.start_thread(
        opened, [], str(body["instructions"]), disabled=disabled
    )
    parts = list(one_shot(cast(list[JsonObject], body["input"])))
    if request.picture is not None and not any(isinstance(part, Picture) for part in parts):
        parts.append(request.picture)
    inputs = turn_inputs(parts)
    turn: JsonObject = {
        "threadId": thread,
        "input": inputs,
    }
    if schema is not None:
        turn["outputSchema"] = _strict(schema)
    started = await connection.request("turn/start", turn)
    turn_id = str(cast(JsonObject, started.get("turn") or {}).get("id") or "")
    limits = Limits.of(config.execution_policy(), quiet_thinking=True)
    wait = limits.first_token
    state = _TurnState()
    while True:
        async with asyncio.timeout(wait):
            message = await connection.next()
        if message is None:
            break
        wait = limits.longest
        done = await _take_message(connection, message, thread, turn_id, state)
        if done is not None:
            _finished(
                request,
                done,
                sign_in,
                resets_at_value=state.resets_at,
                fallback_error=state.last_error,
            )
            return model, state.words, state.usage
    raise CodexBroke("Codex ended before its turn completed")


@dataclass
class _TurnState:
    words: str = ""
    usage: Usage = Usage()
    resets_at: float | None = None
    last_error: str | None = None


async def _take_message(
    connection: Connection,
    message: JsonObject,
    thread: str,
    turn_id: str,
    state: _TurnState,
) -> JsonObject | None:
    match message:
        case {"method": str() as method, "id": asked}:
            await _decline(connection, method, asked)
        case {
            "method": "item/completed",
            "params": {"item": {"type": "agentMessage", **item}, **params},
        } if _matches_turn(cast(JsonObject, params), thread, turn_id):
            state.words = str(item.get("text") or "")
        case {
            "method": "item/started",
            "params": {"item": {"type": str() as kind, **rest}, **params},
        } if kind not in codex_program.CODEX_MAY and _matches_turn(
            cast(JsonObject, params), thread, turn_id
        ):
            logger.warning(
                "Codex started a tool of its own in a call: %s",
                codex_program.own_tool_label({"type": kind, **rest}),
            )
            raise ModelError(NOT_FINISHED)
        case {
            "method": "thread/tokenUsage/updated",
            "params": {"tokenUsage": {**reported}, **params},
        } if _matches_turn(cast(JsonObject, params), thread, turn_id):
            state.usage += usage_of(cast(JsonObject, reported.get("last") or {}))
        case {"method": "account/rateLimits/updated", "params": {**params}}:
            state.resets_at = (
                codex_wire.rate_limit_reset(
                    cast(JsonObject, params),
                    now=time.time(),  # noqa: TID251 - filters past rate-limit reset timestamps
                    read_resets=resets_at,
                )
                or state.resets_at
            )
        case {"method": "error", "params": {"error": {**err}, "willRetry": False}}:
            state.last_error = error_kind(cast(JsonObject, err))
        case {
            "method": "turn/completed",
            "params": {"turn": {**ended}, **params},
        } if _matches_turn(
            cast(JsonObject, params), thread, turn_id, ended_turn=cast(JsonObject, ended)
        ):
            return cast(JsonObject, ended)
        case _:
            pass
    return None


def _matches_turn(
    params: JsonObject,
    thread: str,
    turn_id: str,
    *,
    ended_turn: JsonObject | None = None,
) -> bool:
    msg_thread = params.get("threadId")
    if isinstance(msg_thread, str) and msg_thread and thread and msg_thread != thread:
        return False
    msg_turn = ended_turn.get("id") if ended_turn is not None else params.get("turnId")
    return not (isinstance(msg_turn, str) and msg_turn and turn_id and msg_turn != turn_id)


async def _decline(connection: Connection, method: str, asked: object) -> None:
    logger.warning("declined Codex's %s in a call", method)
    if (declined := codex_program.DECLINE.get(method)) is not None:
        await connection.answer(asked, declined)
    else:
        await connection.refuse(asked, codex_program.DECLINED)


def _finished(
    request: ModelRequest,
    turn: JsonObject,
    sign_in: SignInFolder,
    *,
    resets_at_value: float | None = None,
    fallback_error: str | None = None,
) -> None:
    if turn.get("status") == "completed":
        return
    error = turn.get("error")
    kind = (
        error_kind(cast(JsonObject, error)) if isinstance(error, dict) else None
    ) or fallback_error
    logger.warning("a call on Codex for %s failed: %s %s", request.cache_scope, turn, kind)
    said, why = failure(kind, sign_in)
    if why == "your_key":
        raise YourKeyNeeded(said, cause=f"Codex refused the call: {kind}")
    if said == AT_ITS_LIMIT:
        raise PlanLimitHit(said, resets_at=resets_at_value)
    raise ModelError(said, status=None)


def _answer_tool(request: ModelRequest) -> str | None:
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
    """OpenAI takes only a strict schema: every property required, an optional one nullable."""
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
