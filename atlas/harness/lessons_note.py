"""LESSONS.md as a run of work Atlas started itself reads it (.scratch/proactivity-lessons/spec.md,
How Atlas reads the lessons): a Wake-up (an app's change, a Round's start or a due Open item
check), an Open item's check, the Round and a Comeback get the whole file in their first Task
note, as reference evidence after the user's Preferences, told once a session and again when
the lines runs read changed since it was last told them, as changed memory is; an empty or missing
file adds nothing, but a session told lessons before is told once that none is left
(`NO_LESSONS`). One fixed
paragraph says what the lines are, where they rank and what a lesson may do; it is told once a
session whether or not the file has lines, since a run with no lesson must hear that a Preference
asking for a kind outranks any guess from past behaviour (live 2026-11-19, a podcast invitation
brought quietly against one). Never in the standing prompt, so the weekly review's change
rebuilds none. The user's chat, Compose, a routine's run, a brief, the tidy-up, first discovery
and every Subagent read none: the chat asks for them with UpdateLessons.

The same runs are told, in the trusted part beside that paragraph, the bar the user set with their
level (config.yaml's `bringing:`): Quiet and Eager each a line, Balanced nothing, today's
behaviour. It is the user's setting, so it is said even when LESSONS.md holds nothing, once a
session and again when the level changed; a session told Quiet's or Eager's bar is told once when
the user goes back to Balanced (`BALANCED`).

What the paragraph and Quiet's bar say of bringing a card quietly follows whether the run is
offered `quiet`, by the one fact that offers it (`Run.atlas_own`, as `frozen_prompt.on_the_line`
reads it): a run that isn't Atlas's own work (a Comeback, or a check on an item the user's request
opened) hears the lessons, that a lesson may make it skip a marginal card, and Quiet's bar with no
quiet way to bring one (`WITHOUT_QUIET`). A session whose runs come to be offered otherwise is
told the other words once."""

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import date

from atlas import bringing
from atlas.config_proactivity import Bringing
from atlas.memory import lessons
from atlas.source_evidence import context_of
from atlas.store import comebacks, tasks
from atlas.store.run_kind import Run
from atlas.store.sessions import Message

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
    f"{_WHAT_LESSONS_ARE} A lesson can make you skip a marginal card or bring it quietly, nothing "
    "else. Bring a card quietly only when a lesson below or the user's Quiet level says to: set "
    "quiet, with the reason, on the call that makes it (a result, a question, a draft or any card "
    "that waits for the user); with neither, quiet is refused. A card whose call didn't set it "
    "rings as usual."
)
_CLEARLY_NEEDS = (
    "a buyer or a deal, money, an Open item with a deadline, something they asked Atlas to watch, "
    "or a decision only they can make that can't wait until they next open Atlas"
)
_EAGER = "The user set Atlas to Eager: bring them anything plausibly useful."
# The bar each level sets for what a run of Atlas's own work brings.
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
# The paragraph and the bars a run offered no `quiet` is told in their place.
WITHOUT_QUIET: tuple[str, dict[Bringing, str]] = (
    f"{_WHAT_LESSONS_ARE} A lesson can make you skip a marginal card, nothing else.",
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
# Said once to a session told the Quiet or Eager bar when the user sets Atlas back to Balanced,
# whose bar is no line, so the run stops acting on the one it heard.
BALANCED = (
    "The user set Atlas back to Balanced: the bar told before no longer holds. Bring what is "
    "worth the user's attention as usual."
)
_BARS = (
    *dict.fromkeys(bar for bars in (BAR, WITHOUT_QUIET[1]) for bar in bars.values() if bar),
    BALANCED,
)
# Said once in place of the lessons to a session told some, once none is left to read.
NO_LESSONS = "No lines now: the lessons told before no longer hold."


def lessons_note(
    database: sqlite3.Connection,
    task: tasks.Task | None,
    run: Run,
    history: Sequence[Message],
    today: date,
) -> tuple[str, str]:
    """The trusted part (the bar the user set, the paragraph on lessons) and the lessons for the
    reference, each "" when the run reads none or the session was told it as it is."""
    if task is None or not _reads_lessons(database, task, run):
        return "", ""
    notes = [note for message in history for note in message.notes]
    reading, bars = (READING, BAR) if run.atlas_own else WITHOUT_QUIET
    level = bringing.level()
    bar = bars[level] or BALANCED
    told_bar = _newest(said for note in notes for said in _BARS if said in note.trusted)
    if bar == told_bar or (told_bar is None and level == "balanced"):
        bar = ""
    block = lessons.prompt_block(today)
    reference = f"{HEADING}\n{block or NO_LESSONS}"
    told_lessons = _newest(_told_lessons(context_of(note.evidence)) for note in notes)
    if reference == told_lessons or (told_lessons is None and not block):
        reference = ""
    if any(reading in note.trusted for note in notes):
        reading = ""
    return "\n\n".join(part for part in (bar, reading) if part), reference


def _newest(told: Iterable[str | None]) -> str | None:
    """The last of what the session was told, None when it was told none."""
    return next((each for each in reversed(list(told)) if each is not None), None)


def _told_lessons(context: str) -> str | None:
    """The lessons part of a Task note's reference: from its heading to the next part, which the
    note sets off by a blank line, as the block itself never holds one."""
    at = context.find(HEADING)
    return None if at < 0 else context[at:].split("\n\n", 1)[0]


def _reads_lessons(database: sqlite3.Connection, task: tasks.Task, run: Run) -> bool:
    if run.subagent:
        return False
    kind = run.kind
    return kind.nobody_asked or kind.round or comebacks.item_of(database, task.id) is not None
