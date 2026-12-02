"""A tool call's result for the model and the user, including recorded Rerun evidence; how a
tool says it failed (`tool_error`), refused its arguments or repeated a card (`already`); and an
output read as its outcome (`outcome_of`)."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from pydantic import ValidationError

from atlas.browser_state import FILLED_FIELDS, FILLED_FIELDS_CATEGORY
from atlas.source_refs import SourceRef
from atlas.text_security import redact
from atlas.tools.step_words import shown_summary

type JsonObject = dict[str, Any]

# The most of a step's summary the user sees.
_SUMMARY_CHARS = 200


@dataclass(frozen=True)
class ToolOutcome:
    """One call's result: `output` goes back to the model, `ok` and `summary` to the rep.

    `ends_run`: the call ends the run once the round's calls are done (`EndsRun`).
    `parks`: the call didn't run, because other work is at work on an Open item it names
    (`store.open_item_runs.touch`): the run gives its task back ready at once, its later calls
    not run, and pickup holds it until that work ends.
    """

    output: str
    ok: bool
    summary: str
    ends_run: bool = False
    parks: bool = False
    source_refs: tuple[SourceRef, ...] = ()
    # A Rerun alone supplies the exact model-visible result already recorded by its Trace.
    recorded_output: str | None = None


@dataclass(frozen=True)
class FinishedCall:
    """A call that ran, as its tool's `ends_run` reads it to say whether the run ends there."""

    args: dict[str, Any]
    # The result's JSON object, with "error" when the call failed; empty when it isn't one.
    result: dict[str, Any]
    ok: bool


# Whether a tool's call ends the run once the round's calls are done: True for every call that
# works, or read from the call and its result.
type EndsRun = bool | Callable[[FinishedCall], bool]


def parse_arguments(arguments: str) -> JsonObject | None:
    """The call's arguments as a JSON object, or None when they are not one."""
    try:
        parsed: object = json.loads(arguments)
    except json.JSONDecodeError:
        return None
    return _object(parsed)


def tool_error(message: str, **extra: Any) -> str:
    """A failed call's result: `{"error": message, ...extra}`; a page holding filled private
    fields, whichever tool met it, in its own category."""
    if extra.get("uncertain") is False:
        extra.pop("uncertain")
    if message == FILLED_FIELDS:
        extra.setdefault("category", FILLED_FIELDS_CATEGORY)
    return json.dumps({"error": message, **extra}, ensure_ascii=False)


def invalid_arguments(error: ValidationError) -> str:
    """A failed call's result for arguments the tool's model refused: each problem as its field
    and message, `arguments` for one about them all."""
    return tool_error(
        "; ".join(
            f"{'.'.join(str(part) for part in problem['loc']) or 'arguments'}: {problem['msg']}"
            for problem in error.errors()
        )
    )


def _object(value: object) -> JsonObject | None:
    # JSON object keys are always strings.
    return cast(JsonObject, value) if isinstance(value, dict) else None


# A repeat as the user reads it in the chat's step: what became of the card it repeats.
_ALREADY = {
    "pending": "Already prepared: it waits for your yes.",
    "sending": "Already under way.",
    "sent": "Already done.",
    "failed": "Already tried: it didn't go.",
    "unknown": "Already tried: Atlas can't tell whether it went.",
    "dismissed": "Already set aside: you dismissed it.",
}


def already(status: str) -> str:
    """A repeat of an effect a card already holds: a finding, not a failed step (the user,
    2026-10-26: "Failed" read as broken), its words for the user and its direction for Atlas."""
    return json.dumps(
        {
            "message": _ALREADY.get(status, "Already prepared."),
            "next": f"This action already has a {status} card. Read its outcome; do not repeat it.",
        }
    )


# A send Atlas didn't make again, by what became of the one it repeats (`send_repeats`): whether
# that one went or still waits, named by its card's summary.
_SENT_BEFORE = {
    "pending": "Already prepared: “{}” waits for your yes, so no second one was made.",
    "sending": "Already under way: “{}” is going, so it wasn't sent again.",
    "sent": "Already done: “{}” went, so it wasn't sent again.",
    "unknown": "Already tried: Atlas can't tell whether “{}” went, so it wasn't sent again.",
}


def already_sent(card_id: str, summary: str, status: str) -> str:
    """A send skipped as a repeat of the card `card_id` (`summary`, in `status`): its words for
    the user, naming that send and whether it went, which the step keeps, and its direction for
    Atlas."""
    return json.dumps(
        {
            "message": _SENT_BEFORE.get(status, "Already prepared: “{}”.").format(summary),
            "repeats": card_id,
            "next": f"This repeats a send made in the last day (card {card_id}, {status}). Read"
            " its outcome; do not send it again.",
        },
        ensure_ascii=False,
    )


def outcome_of(output: str) -> ToolOutcome:
    """A call's output as its outcome: redacted, failed when it is an error (ending the run when
    the error says it is uncertain), with a short summary for the user."""
    output = redact(output)
    try:
        result = _object(json.loads(output))
    except json.JSONDecodeError:
        result = None
    match result:
        case {"error": str() as error}:
            return ToolOutcome(
                output,
                ok=False,
                summary=_short(shown_summary(error)),
                ends_run=result.get("uncertain") is True,
            )
        case {"approval_id": str(), "message": str()}:
            # A card's state lives on the card, which changes when the user decides it; the step
            # keeps its own words ("Drafted an email to …"), never the tool's "It has not been
            # sent", which went stale beside a sent card (live 2026-10-20).
            return ToolOutcome(output, ok=True, summary="")
        case {"message": str() as message}:
            return ToolOutcome(output, ok=True, summary=_short(shown_summary(message)))
        case _:
            return ToolOutcome(output, ok=True, summary="")


def _short(text: str) -> str:
    return text if len(text) <= _SUMMARY_CHARS else text[: _SUMMARY_CHARS - 1].rstrip() + "…"
