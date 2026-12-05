"""A paid call that isn't a model's reply (a picture made, a voice memo's speech), recorded as a
traced call of its kind under the run it was made in, else as a side call."""

import logging
import sqlite3
from dataclasses import dataclass
from typing import Literal, get_args

from atlas.store import trace_texts, traced_call, traces
from atlas.store.db import transaction
from atlas.store.usage import Usage

logger = logging.getLogger(__name__)

type PaidKind = Literal["image", "speech"]
KINDS: frozenset[str] = frozenset(get_args(PaidKind.__value__))


@dataclass(frozen=True)
class PaidCall:
    begun: traces.Begun | None
    kind: PaidKind
    provider: str


def begin(
    database: sqlite3.Connection,
    *,
    kind: PaidKind,
    provider: str,
    model: str,
    words: str,
    now: float,
) -> PaidCall:
    """Record a call to `provider`'s `model` about to be sent what `words` say, under the run the
    code is in, else as a side call. A side call outlives its chat, so its `words` must never be
    the user's own."""
    labelled = traced_call.last.get()
    begun = traces.begin(
        database,
        {"model": model, "input": [{"role": "user", "content": words}]},
        model=model,
        now=now,
    )
    traced_call.last.set(labelled)
    if begun is not None:
        try:
            with transaction(begun.database):
                begun.database.execute(
                    "UPDATE trace_calls SET kind = ? WHERE id = ?", (kind, begun.id)
                )
        except sqlite3.Error:
            logger.exception("Could not label the %s call %s", kind, begun.id)
    return PaidCall(begun, kind, provider)


def answered(call: PaidCall, *, made: str, usage: Usage, now: float) -> None:
    """`made` says what came back, in a few words."""
    traces.ended(
        call.begun,
        status="answered",
        output=traces.Output(text=made),
        usage=usage,
        first_token_at=None,
        now=now,
    )


def failed(
    call: PaidCall, *, status: int | None, message: str, cost_usd: float, now: float
) -> None:
    """`status` is None when no answer came; a WARNING line says so too."""
    said = trace_texts.scrubbed(message)
    logger.warning(
        "%s %s failed: %s, %s",
        call.provider,
        call.kind,
        f"status {status}" if status is not None else "no answer",
        said,
    )
    traces.ended(
        call.begun,
        status="failed",
        output=traces.Output(),
        usage=Usage(cost_usd=cost_usd),
        first_token_at=None,
        now=now,
        error=(status, None, said),
    )


def cut(call: PaidCall, *, now: float) -> None:
    """Recorded at no cost: whether a call cut short was charged isn't known."""
    traces.ended(
        call.begun,
        status="cut",
        output=traces.Output(),
        usage=Usage(),
        first_token_at=None,
        now=now,
    )
