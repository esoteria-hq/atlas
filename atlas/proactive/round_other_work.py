"""The parts of a round's first message about other work, so the round builds on it rather than
redoing it: the Wake-ups rounds started, each with its Open item, the round's reason and how it
ended, then the other Wake-ups and Open item checks with what each ended with, each that began,
ended or changed since the last round (so one still at work then is told again when it ends),
the Open item changes made since and by what work, and Atlas's cards in front of the user, set
aside or dismissed lately. Each part is bounded, newest first, and says what it left out and how
to read it."""

import sqlite3
from collections.abc import Callable
from zoneinfo import ZoneInfo

from atlas.harness.rep_time import on_rep_clock_at
from atlas.store import other_work, round_wake_ups
from atlas.store.lifecycles import TASKS
from atlas.store.waits import WAIT_MEANINGS

# The most of the message each part takes; past it, the part says how many older ones it left out.
PART_CHARS = 10_000
# The most of a run's result, or a change's evidence, one line quotes.
_QUOTE = 400

_WORK: dict[other_work.Kind, str] = {
    "chat": "chat",
    "compose": "Compose",
    "wake_up": "a Wake-up",
    "check": "an Open item check",
    "routine": "a routine",
    "round": "a round",
}


def other_work_since(
    database: sqlite3.Connection, since: float, zone: ZoneInfo | None, *, first: bool
) -> str:
    """The Wake-ups and checks that began, ended or changed since `since`, then the Open item
    changes made since."""
    when = "in the last few days" if first else "since the last round"
    started = [_started(each, zone) for each in round_wake_ups.started_since(database, since)]
    runs = [_run(run, zone) for run in other_work.runs_since(database, since)]
    changes = [
        _change(database, change, zone) for change in other_work.changes_since(database, since)
    ]
    return "\n\n".join(
        [
            _bounded(
                f"Wake-ups the rounds started that began, ended or changed {when}, newest first:",
                started,
                f"No Wake-up a round started began, ended or changed {when}.",
                "older ones left out; their Open item changes are below",
            ),
            _bounded(
                f"Other Wake-ups and Open item checks that began, ended or changed {when}, newest "
                "first:",
                runs,
                f"No other Wake-up or Open item check began, ended or changed {when}.",
                "older runs left out; their Open item changes are below",
            ),
            _bounded(
                f"Open item changes {when}, newest first:",
                changes,
                f"No Open item changed {when}.",
                "older changes left out; UpdateOpenItems read shows every item as it stands",
            ),
        ]
    )


def cards(database: sqlite3.Connection, since: float, zone: ZoneInfo | None) -> str:
    """Atlas's cards in front of the user since `since`, set aside now, or dismissed or withdrawn
    since `since`."""
    lines = [_card(card, zone) for card in other_work.recent_cards(database, since)]
    return _bounded(
        "Atlas's cards in the last few days, newest first:",
        lines,
        "No card of Atlas's was in front of the user, set aside or dismissed in the last few days.",
        "older cards left out",
    )


def _started(started: round_wake_ups.Started, zone: ZoneInfo | None) -> str:
    ended = f": {_quote(started.result)}" if started.result.strip() else ""
    by = " (by the tidy-up, redoing its card)" if started.by == "tidy_up" else ""
    return (
        f'- Open item {started.item_id}{by}, "{_quote(started.why)}", started '
        f"{on_rep_clock_at(started.at, zone)}{_ended_at(started.status, started.changed_at, zone)}"
        f" · {_stands(started)}{ended}"
    )


def _ended_at(status: str | None, changed_at: float | None, zone: ZoneInfo | None) -> str:
    """When work that has ended ended, so the round sees it ended since the last round."""
    if status not in TASKS.group("finished") or changed_at is None:
        return ""
    return f", ended {on_rep_clock_at(changed_at, zone)}"


def _stands(started: round_wake_ups.Started) -> str:
    """How a round's Wake-up ended, or where it stands: done (with a card for the user, or
    quietly), stuck, held, failed, stopped, waiting on the user's answer, still running, or not
    started."""
    task = f" (task {started.task_id})" if started.task_id else ""
    if started.status is None:
        return f"not started: {started.not_started or 'its Open item was no longer followed'}"
    if started.status == "ready":
        return f"waiting to start, behind other work on its Open item or for a free place{task}"
    if started.status == "completed":
        return ("done, with a card for the user" if started.carded else "done quietly, no card") + (
            task
        )
    if started.status in TASKS.group("not_done"):
        why = f": {started.not_started}" if started.not_started else ""
        return started.status + task + why
    meaning = WAIT_MEANINGS.get(started.wait_reason or "", "working")
    if started.status != "waiting" or meaning == "working":
        return f"still running{task}"
    stands = {"stuck": "stuck", "held": "held"}.get(meaning, "waiting on the user's answer")
    return f"{stands} ({started.wait_reason}){task}"


def _run(run: other_work.Run, zone: ZoneInfo | None) -> str:
    kind = "Wake-up" if run.kind == "wake_up" else "Open item check"
    item = f"Open item {run.item_id}" if run.item_id else "no Open item"
    ended = f": {_quote(run.result)}" if run.result.strip() else ""
    return (
        f'- {kind} "{run.title}" (task {run.task_id}, {run.status}), started '
        f"{on_rep_clock_at(run.started_at, zone)}{_ended_at(run.status, run.changed_at, zone)}"
        f" · {item}{ended}"
    )


def _change(database: sqlite3.Connection, change: other_work.Change, zone: ZoneInfo | None) -> str:
    made = other_work.made_by(database, change.task_id) if change.task_id else None
    by = f"{_WORK[made[0]]} (task {made[1]})" if made else "the user"
    status = str(change.snapshot.get("status", "open"))
    stands = f"next: {change.snapshot.get('next', '')}" if status == "open" else f"now {status}"
    at = on_rep_clock_at(change.at, zone)
    return (
        f"- {change.item_id} revision {change.revision}, {at}, by {by}: "
        f"{_quote(change.evidence)} · {stands}"
    )


def _card(card: other_work.Card, zone: ZoneInfo | None) -> str:
    item = f"Open item {card.item_id}" if card.item_id else "no Open item"
    if card.state == "live":
        stands = f"in front of the user since {on_rep_clock_at(card.at, zone)}"
    elif card.state == "set_aside" and card.until_at is not None:
        stands = f"set aside by the user until {on_rep_clock_at(card.until_at, zone)}"
    elif card.state == "withdrawn":
        stands = f"withdrawn by Atlas {on_rep_clock_at(card.at, zone)}: {card.withdrawn_reason}"
    else:
        stands = f"dismissed by the user {on_rep_clock_at(card.at, zone)}"
    return f'- "{card.title}" (task {card.task_id}) · {item} · {stands}'


def within(lines: list[str], chars: int, left_out: Callable[[int], str]) -> list[str]:
    """The first of `lines` that fit in `chars` characters; when some don't, they end with
    `left_out` of how many were kept."""
    kept: list[str] = []
    used = 0
    for line in lines:
        if used + len(line) > chars:
            return [*kept, left_out(len(kept))]
        kept.append(line)
        used += len(line) + 1
    return kept


def _bounded(heading: str, lines: list[str], none: str, left_out: str) -> str:
    if not lines:
        return none
    kept = within(lines, PART_CHARS, lambda count: f"({len(lines) - count} {left_out}.)")
    return heading + "\n" + "\n".join(kept)


def _quote(text: str) -> str:
    said = " ".join(text.split())
    return said if len(said) <= _QUOTE else said[: _QUOTE - 1] + "…"
