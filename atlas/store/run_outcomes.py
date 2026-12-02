"""How a proactive run ended for the user (GLOSSARY: Run outcome), decided as it ends from its
ending, its task's card and that card's holds, and the card refusals in its Trace: card shown,
card held (and which hold), card refused (the last refusal), quiet (its last private reply),
waiting, fenced (why the work was stopped before anyone saw it), stopped, failed or stuck. Chat
and Compose runs, and Subagents (whose card is their parent's), have none
(.scratch/proactivity-explained/spec.md)."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import cast

from atlas.store import (
    coordinator_reports,
    execution_attention,
    execution_cards,
    rounds,
    runs,
    stuck_cards,
    tasks,
    traces,
)

# The triggers of the runs Atlas starts itself; a Subagent's toolset.
_PROACTIVE = frozenset({"event", "round", "job"})
_SUBAGENT = "child"
_CARD_TOOL = "PublishResultCard"
_SAID_AT_MOST = 300


def decided(database: sqlite3.Connection, run: runs.Run, *, now: float) -> tuple[str, str] | None:
    """The ended run's outcome and why; None for a run that has none. A Round that ended
    without leaving its note for the next one says so first."""
    if run.trigger not in _PROACTIVE or run.toolset == _SUBAGENT or run.task_id is None:
        return None
    if run.ending in ("yielded", "superseded"):
        # The work goes on in a later run, whose own end says how it came out.
        return None
    outcome, reason = _decided(database, run, now=now)
    held = rounds.of_task(database, run.task_id) if run.trigger == "round" else None
    if held is not None and not held.note and run.ending not in ("waiting", "yielded"):
        reason = "it left no Round note" + (f"; {reason}" if reason else "")
    return outcome, reason


def _decided(database: sqlite3.Connection, run: runs.Run, *, now: float) -> tuple[str, str]:
    assert run.task_id is not None
    task = tasks.find(database, run.task_id)
    if run.ending in ("failed", "crashed"):
        return "failed", run.detail or (task.result if task else "") or ""
    if stuck_cards.holds(database, run.task_id):
        stuck = stuck_cards.find(database, _card_id(database, run.task_id))
        return "stuck", stuck.reason if stuck else ""
    if run.ending in ("stopped", "cancelled"):
        fenced = tasks.fenced_because(database, run.task_id)
        if fenced is not None:
            return "fenced", fenced
        return "stopped", run.detail or ""
    if (blocker := coordinator_reports.blocker(database, run.task_id)) and (
        coordinator_reports.held_because(database, run.task_id) is None
        and not coordinator_reports.shown(database, run.task_id)
    ):
        return "stuck", blocker.reason
    coordinated = coordinator_reports.held_because(database, run.task_id)
    if coordinated is not None:
        return "card held", coordinated
    card = execution_cards.find(database, _card_id(database, run.task_id))
    if card is not None and card.communication:
        return _carded(database, card, now=now)
    if run.ending == "waiting":
        return "waiting", run.detail or ""
    refusal = _last_refusal(database, run.id)
    if refusal is not None:
        return "card refused", refusal
    return "quiet", _said(task.result if task else "")


def redecided(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """In the caller's transaction: decide the task's last run's outcome again, after a decision
    that came once it ended (the Coordinator's)."""
    ended = runs.of_task(database, task_id)
    outcome = decided(database, ended[-1], now=now) if ended else None
    if outcome is not None:
        runs.concluded(database, ended[-1].id, *outcome)


def _card_id(database: sqlite3.Connection, task_id: str) -> str:
    return execution_cards.owning_card(database, task_id) or task_id


def _carded(
    database: sqlite3.Connection, card: execution_cards.Card, *, now: float
) -> tuple[str, str]:
    attention = execution_attention.find(database, card.task_id)
    if attention.dismissed and attention.optional_opportunity:
        return "card held", "the user dismissed this opportunity before, on the same evidence"
    if attention.until_at is not None and attention.until_at > now:
        return "card held", f"the user set the card aside until {_when(attention.until_at)}"
    if card.deliver_at is not None and card.deliver_at > now and not card.visible:
        return "card held", f"until its delivery time, {_when(card.deliver_at)}"
    return "card shown", ""


def _last_refusal(database: sqlite3.Connection, run_id: str) -> str | None:
    """What the card tool last answered refusing this run's card, when none got through."""
    calls = [tool for tool in traces.tool_calls(database, run_id) if tool.name == _CARD_TOOL]
    if not calls or any(tool.ok and not tool.failed_in_its_result for tool in calls):
        return None
    output = calls[-1].output
    try:
        said: object = json.loads(output)
    except ValueError:
        return _said(output)
    if isinstance(said, dict):
        return _said(str(cast(dict[str, object], said).get("error", output)))
    return _said(output)


def _said(text: str | None) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= _SAID_AT_MOST else text[: _SAID_AT_MOST - 1] + "…"


def _when(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%d %H:%M UTC")
