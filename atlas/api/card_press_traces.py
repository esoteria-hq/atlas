"""What a card's press carried out, kept as a tool call in the Trace of the run that proposed the
card: a press runs from an API handler, outside any run, so without this a run's Trace ends at the
proposal. Its name is the card's kind, its arguments the card as carried out, its result how it
ended (sent, the provider's refusal, the user's no, expired), from when it was decided until now.
A refused send marks the run `tool_failure`. The worker alone sends the step to the run's trace in
Langfuse, once it is final and the run's own copy has gone (`trace_outbox.queue_card_presses`;
`.scratch/langfuse-live/issues/19-a-card-press-is-in-its-runs-trace.md`)."""

import json
import logging
import sqlite3

from atlas.store import run_marks, runs, traces
from atlas.store.approvals import Card, find_card
from atlas.store.card_outcomes import OutcomeState, card_outcome, endings

logger = logging.getLogger(__name__)

# Where a card stands that no press has ended yet, or that Atlas withdrew itself: nothing to keep.
_NOT_ENDED: frozenset[OutcomeState] = frozenset({"waiting", "working", "withdrawn"})
# How a card ends without anyone deciding it.
_ENDED_BY_ITSELF: frozenset[OutcomeState] = frozenset({"expired", "cancelled"})
# Ended without Atlas carrying anything out, a card the user took to send themselves included.
_NEVER_RAN: frozenset[OutcomeState] = frozenset(
    {"denied", "dismissed", "expired", "cancelled", "handed_back"}
)
_WORKED: frozenset[OutcomeState] = frozenset({"went", "saved"})


def record(database: sqlite3.Connection, card_id: str, *, now: float) -> None:
    """Keep how the card stands now in its proposing run's Trace, once it was pressed (or expired
    or was cancelled) and ended; again as it changes while Atlas can't tell whether it went. A
    card no run proposed, or whose run went with its session, keeps nothing. Never raises."""
    try:
        card = find_card(database, card_id)
        if card is not None and card.decided_at is not None:
            _record(database, card, card.decided_at, now=now)
    except Exception:
        logger.exception("couldn't keep card %s's press in its run's Trace", card_id)


def _record(database: sqlite3.Connection, card: Card, decided_at: float, *, now: float) -> None:
    state = card_outcome(card, endings(database, [card]).get(card.id)).state
    if state in _NOT_ENDED or (card.decided_by is None and state not in _ENDED_BY_ITSELF):
        return
    run_id = _proposing_run(database, card)
    if run_id is None:
        return
    # One per execution: a Try again is decided again.
    call_id = f"{traces.CARD_PRESS}{card.id}:{decided_at}"
    ran = state not in _NEVER_RAN
    final = traces.card_pressed(
        database,
        run_id,
        call_id=call_id,
        name=card.kind,
        arguments=json.dumps(card.payload, ensure_ascii=False),
        output=json.dumps(
            {
                "status": card.status,
                "outcome": state,
                "decided_by": card.decided_by,
                "problem": card.problem,
                "result_id": card.result_id,
                "result_link": card.result_link,
                "ran": ran,
            },
            ensure_ascii=False,
        ),
        ok=state in _WORKED,
        summary=_summary(card, state),
        started_at=decided_at,
        now=now,
        final=state != "cant_tell",
    )
    if not final:
        return
    ended = runs.find(database, run_id)
    if ran and state not in _WORKED and ended is not None and ended.ended_at is not None:
        run_marks.flag_tool_failure(database, run_id, now=now)


def _summary(card: Card, state: OutcomeState) -> str:
    problem = f": {card.problem}" if card.problem else ""
    match state:
        case "went" | "saved":
            return f"Carried out on its card's press: {card.summary}"
        case "failed":
            return f"Failed on its card's press{problem}"
        case "cant_tell":
            return f"Atlas can't tell whether it went{problem}"
        case "handed_back":
            return f"Handed back by the user, who chose to do it themselves: {card.summary}"
        case _:
            return f"{state.capitalize()}: {card.summary}"


def _proposing_run(database: sqlite3.Connection, card: Card) -> str | None:
    """The run whose tool call proposed the card (a Subagent's card can wait in its root's chat,
    still bound to the Subagent's task); else, while that call has no result yet, the run of the
    card's session or task going when the card was made; None when no run made it."""
    sessions_runs = (
        "SELECT id FROM runs WHERE session_id = ?"
        " UNION SELECT id FROM runs WHERE task_id ="
        " (SELECT task_id FROM action_reviews WHERE card_id = ?)"
    )
    found = database.execute(
        f"SELECT run_id FROM trace_tool_calls WHERE run_id IN ({sessions_runs})"
        " AND call_id = ? ORDER BY ended_at LIMIT 1",
        (card.session_id, card.id, card.tool_call_id),
    ).fetchone()
    if found is None:
        found = database.execute(
            f"SELECT id FROM runs WHERE id IN ({sessions_runs}) AND started_at <= ?"
            " AND (ended_at IS NULL OR ended_at >= ?) ORDER BY started_at DESC LIMIT 1",
            (card.session_id, card.id, card.created_at, card.created_at),
        ).fetchone()
    return None if found is None else str(found[0])
