"""A paid call that isn't a model's reply (a picture made, a voice memo's speech), recorded as a
traced call of its kind (`trace_calls`, `traces.begin`) under the run it was made in, else as a
side call, so a run's Trace (`atlas trace show`), `atlas cost` and the spend alarm (`run_metrics`,
which sums `trace_calls.cost_usd`) count what it cost. It records and never charges: the task's
spending is settled apart, as before (`allowances.settle`). A failure also leaves a WARNING line,
stamped with the run it was in (`log_lines`)."""

import logging
import sqlite3
from dataclasses import dataclass
from typing import Literal, get_args

from atlas.store import trace_texts, traced_call, traces
from atlas.store.db import transaction
from atlas.store.usage import Usage

logger = logging.getLogger(__name__)

type PaidKind = Literal["image", "speech"]
# Every PaidKind: a traced call of one of them isn't a model call, so a run's own total leaves it
# out (`run_record`) and a Rerun refuses it (`rerun`).
KINDS: frozenset[str] = frozenset(get_args(PaidKind.__value__))


@dataclass(frozen=True)
class PaidCall:
    """A paid call being recorded, for `answered`, `failed` or `cut`."""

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
    """Record a call to `provider`'s `model` about to be sent what `words` say (scrubbed as a
    Trace's input is), under the run the code is in, else as a side call in `database`. A side
    call has no session and outlives the chat it served, so its `words` describe what was sent
    (a memo's length and voice), never the user's own words; a call in a run goes with its
    session, as its run's tool arguments do, so it may keep them (a picture's description)."""
    # This call's cost is recorded here, never by `usage.record_usage`: the model call before it
    # stays the one a usage record labels.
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
    """It answered `made` (what came back, in a few words), at the cost `usage` carries."""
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
    """It failed with the provider's `status` (None when no answer came) and `message`: a
    WARNING line says so, and the call is recorded failed at `cost_usd`."""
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
    """It was cut short (a Stop, the engine stopping): whether it was charged isn't known, so it
    is recorded at no cost, as a model call cut short is."""
    traces.ended(
        call.begun,
        status="cut",
        output=traces.Output(),
        usage=Usage(),
        first_token_at=None,
        now=now,
    )
