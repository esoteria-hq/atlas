"""Rerun one model call (GLOSSARY: Rerun): the request its Trace recorded, sent again exactly, or
with other main instructions, so an Admin sees whether the model is the cause.

It reads the Trace and writes nothing: no message, usage, cost or Trace of the user's changes, and
the spend is the Rerun's own, never the user's. A picture is never kept, so a call that carried
one is sent without it and says so. A picture made or speech spoken isn't a model call, so it is
refused (`NotRerunnable`).
"""

import sqlite3
from dataclasses import dataclass, field
from typing import Any, cast

from openai import AsyncOpenAI

from atlas.store import traces


class NoSuchCall(Exception):
    """The run has no model call of that number."""


class NotRerunnable(Exception):
    """The call can't be sent again: it went to an API a Rerun doesn't send to (Gemini's), or it
    was a paid call that isn't a model's reply (a picture, speech; `store.paid_calls`)."""


# The paid calls that aren't a model's reply, by kind (`paid_calls.PaidKind`), as a refusal names
# them.
_NOT_MODEL_CALLS = {"image": "a picture OpenAI made", "speech": "speech Deepgram made"}


@dataclass(frozen=True)
class Rerun:
    """One call sent again: what it was for, what it answered then and now, and whether what was
    sent is exactly what was recorded (`missing` says what could not be sent again)."""

    kind: str | None
    recorded: str
    now: str
    exact: bool
    missing: list[str] = field(default_factory=list[str])


async def call(
    database: sqlite3.Connection,
    run_id: str,
    number: int,
    client: AsyncOpenAI,
    *,
    instructions: str | None = None,
) -> Rerun:
    """Send the run's call `number` (as `atlas trace show` numbers them, from 1) again, with
    `instructions` in place of its own when given. Raises NoSuchCall, NotRerunnable; the SDK's
    errors pass."""
    traced = _traced(database, run_id, number)
    if traced.kind in _NOT_MODEL_CALLS:
        raise NotRerunnable(
            f"Call {number} of run {run_id} is {_NOT_MODEL_CALLS[traced.kind]}, not a model's"
            " reply: a Rerun sends only model calls again."
        )
    body = traces.sent(database, traced.id)
    if "generationConfig" in body:
        raise NotRerunnable(
            f"Call {number} of run {run_id} went to Gemini (a video Subagent's), which a Rerun"
            " can't send to, and its video was never kept."
        )
    missing: list[str] = []
    body["input"] = [_sendable(item, missing) for item in body.get("input", [])]
    if instructions is not None:
        body["instructions"] = instructions
    body.pop("stream", None)
    answer = await client.responses.create(**body, stream=False)
    return Rerun(
        traced.kind,
        traced.output.text or _calls_said(traced.output.tool_calls),
        answer.output_text or _calls_said(_answered_calls(answer.output)),
        exact=not missing and instructions is None,
        missing=missing,
    )


def model_of(database: sqlite3.Connection, run_id: str, number: int) -> str | None:
    """The model the run's call `number` was sent to, whose API a Rerun of it goes to (a Trace
    from before a model switch names the model it ran on). Raises NoSuchCall."""
    model = traces.sent(database, _traced(database, run_id, number).id).get("model")
    return model if isinstance(model, str) else None


def _traced(database: sqlite3.Connection, run_id: str, number: int) -> traces.Call:
    recorded = traces.calls(database, run_id)
    if not 1 <= number <= len(recorded):
        raise NoSuchCall(f"Run {run_id} has no call {number}; it made {len(recorded)}.")
    return recorded[number - 1]


def _sendable(item: dict[str, Any], missing: list[str]) -> dict[str, Any]:
    """The item as it can be sent again: a picture its Trace kept only the fingerprint of is left
    out, and said in `missing`."""
    content = item.get("content")
    if not isinstance(content, list):
        return item
    kept: list[dict[str, Any]] = []
    for part in cast(list[dict[str, Any]], content):
        if part.get("type") == "input_image" and "picture" in part:
            media_type = cast(dict[str, Any], part["picture"]).get("media_type")
            missing.append(f"a picture ({media_type}, not kept)")
        else:
            kept.append(part)
    return {**item, "content": kept}


def _answered_calls(output: list[Any]) -> list[tuple[str, str, Any]]:
    return [
        (each.call_id, each.name, each.arguments)
        for each in output
        if getattr(each, "type", None) == "function_call"
    ]


def _calls_said(calls: list[tuple[str, str, Any]]) -> str:
    return "\n".join(f"call {name}: {arguments}" for _, name, arguments in calls)
