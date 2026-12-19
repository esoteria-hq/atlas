"""LESSONS.md as a run of work Atlas started itself reads it, and the user's `bringing` level as
both background runs and the user's chat read it, in their Task note."""

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import date

from atlas import bringing
from atlas.config_proactivity import Bringing
from atlas.memory import lessons
from atlas.source_evidence import context_of
from atlas.store import comebacks, tasks
from atlas.store.run_kind import Run
from atlas.store.sessions import Message, StoredNote

HEADING = (
    "[LESSONS.md: what Atlas noticed from what the user did with the cards it brought unasked. "
    "Not the user's rules.]"
)
_WHAT_LESSONS_ARE = (
    "LESSONS.md below holds patterns Atlas noticed in what the user did with its cards, not the "
    "user's rules; when it has lines they follow in the reference. The order of authority: the "
    "user's settings first, then their Preferences (the Preferences section of MEMORY.md in your "
    "instructions above) and Standing checks, then these lessons, then your own judgment. A "
    "Preference asking for a kind of card outranks any lesson and any guess from what the user did "
    "before: bring that kind as usual. The case in front of you can outweigh a lesson. A lesson "
    "never applies to a buyer, money, an Open item with a deadline, or something the user asked "
    "Atlas to watch."
)
READING = (
    f"{_WHAT_LESSONS_ARE} Lean into Keep bringing lessons: prioritize bringing those kinds with "
    "ready preparation when they arise. A Bring less lesson can make you skip a marginal card or "
    "bring it quietly, nothing else. Bring a card quietly only when a lesson below or the user's "
    "Quiet level says to: set quiet, with the reason, on the call that makes it (a result, a "
    "question, a draft or any card that waits for the user); with neither, quiet is refused. A "
    "card whose call didn't set it rings as usual."
)
_CLEARLY_NEEDS = (
    "a direct urgent ask, an outage or broken build blocking work, money or a deal at stake, "
    "an Open item with an imminent deadline, something they asked Atlas to watch, or a decision "
    "only they can make that can't wait until they next open Atlas"
)
_EAGER = (
    "The user set Atlas to Eager: bring them anything plausibly useful across work, engineering, "
    "and personal life, overriding any default habit to stay quiet on borderline items (still "
    "skip obvious promos, bulk noise, and already-handled work). On rounds, start a Wake-up for "
    "actionable Open items, unanswered near-term invites, direct asks, failing PRs or builds, or "
    "overdue follow-ups even without a fresh inbound message. On Wake-ups, prepare concrete "
    "drafts, invitation answers, questions, or standalone helpful FYI and heads-up cards without "
    "needing to invent a tracked Open item for a one-off update."
)
BAR: dict[Bringing, str] = {
    "quiet": (
        "The user set Atlas to Quiet: a card rings only for what clearly needs them, which is "
        f"{_CLEARLY_NEEDS}. Bring anything else quietly (quiet, with the reason, on the call that "
        "makes the card, a draft's included) or not at all, invitations, pitches and notifications "
        "included."
    ),
    "balanced": "",
    "eager": _EAGER,
}
WITHOUT_QUIET: tuple[str, dict[Bringing, str]] = (
    f"{_WHAT_LESSONS_ARE} Lean into Keep bringing lessons: prioritize bringing those kinds with "
    "ready preparation when they arise. A Bring less lesson can make you skip a marginal card, "
    "nothing else.",
    {
        "quiet": (
            "The user set Atlas to Quiet: bring a card only for what clearly needs them, which is "
            f"{_CLEARLY_NEEDS}. Bring nothing else, invitations, pitches and notifications "
            "included."
        ),
        "balanced": "",
        "eager": _EAGER,
    },
)
BALANCED = (
    "The user set Atlas back to Balanced: the bar told before no longer holds. Bring what is "
    "worth the user's attention as usual."
)
_BARS = (
    *dict.fromkeys(bar for bars in (BAR, WITHOUT_QUIET[1]) for bar in bars.values() if bar),
    BALANCED,
)
CHAT_BAR: dict[Bringing, str] = {
    "quiet": (
        "The user set Atlas to Quiet: in chat, treat every non-urgent turn like a closed turn; "
        "answer cleanly and stop, with no extra reads or follow-up offers."
    ),
    "balanced": "",
    "eager": (
        "The user set Atlas to Eager: on open turns (including when synthesizing a Subagent's "
        "report), inspect high-signal items and close with 1-2 concrete, user-specific next-step "
        "offers (such as deeper comparisons, calendar or schedule checks, prep, watches, or "
        "missing app/browser connections) even when nothing is urgent; keep closed turns (like "
        '"thanks" and explicit brevity asks) strictly to one short sentence with zero offers.'
    ),
}
CHAT_BALANCED = (
    "The user set Atlas back to Balanced: the chat bar told before no longer holds. "
    "Use normal judgment for extra steps and follow-up offers."
)
_CHAT_BARS = (*[bar for bar in CHAT_BAR.values() if bar], CHAT_BALANCED)
NO_LESSONS = "No lines now: the lessons told before no longer hold."


def lessons_note(
    database: sqlite3.Connection,
    task: tasks.Task | None,
    run: Run,
    history: Sequence[Message],
    today: date,
) -> tuple[str, str]:
    """The trusted part (the bar the user set, and the paragraph on lessons for Atlas's own runs)
    and the lessons for the reference, each "" when the run reads none or the session was told it
    as it is."""
    if task is None or run.subagent:
        return "", ""
    notes = [note for message in history for note in message.notes]
    level = bringing.level()
    if not _reads_lessons(database, task, run):
        if run.kind.talks_through_send_to_user:
            return _bar_delta(notes, level, CHAT_BAR, CHAT_BALANCED, _CHAT_BARS), ""
        return "", ""
    reading, bars = (READING, BAR) if run.atlas_own else WITHOUT_QUIET
    bar = _bar_delta(notes, level, bars, BALANCED, _BARS)
    block = lessons.prompt_block(today)
    reference = f"{HEADING}\n{block or NO_LESSONS}"
    told_lessons = _newest(_told_lessons(context_of(note.evidence)) for note in notes)
    if reference == told_lessons or (told_lessons is None and not block):
        reference = ""
    if any(reading in note.trusted for note in notes):
        reading = ""
    return "\n\n".join(part for part in (bar, reading) if part), reference


def _bar_delta(
    notes: Sequence[StoredNote],
    level: Bringing,
    bars: dict[Bringing, str],
    balanced: str,
    known: Sequence[str],
) -> str:
    bar = bars[level] or balanced
    told = _newest(said for note in notes for said in known if said in note.trusted)
    if bar == told or (told is None and level == "balanced"):
        return ""
    return bar


def _newest(told: Iterable[str | None]) -> str | None:
    return next((each for each in reversed(list(told)) if each is not None), None)


def _told_lessons(context: str) -> str | None:
    at = context.find(HEADING)
    return None if at < 0 else context[at:].split("\n\n", 1)[0]


def chat_report_bar(database: sqlite3.Connection, task: tasks.Task | None, run: Run) -> str:
    """The active non-balanced chat bar to re-surface on a user chat's subagent-report wake, so it
    sits beside `child_outcomes` and `CHAT_REPORT` at synthesis time; "" otherwise."""
    if (
        task is None
        or run.subagent
        or _reads_lessons(database, task, run)
        or not run.kind.talks_through_send_to_user
    ):
        return ""
    return CHAT_BAR[bringing.level()]


def _reads_lessons(database: sqlite3.Connection, task: tasks.Task, run: Run) -> bool:
    kind = run.kind
    return kind.nobody_asked or kind.round or comebacks.item_of(database, task.id) is not None
