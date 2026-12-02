"""How each row of the Wake-up inbox ended (GLOSSARY: Wake-up's end), read from the row and the work
it started, with no state of its own (.scratch/one-inbox/spec.md, rule 3): still new, waiting (why
and since when), asleep (the Decision model's why), held behind another run on its Open item or
thread, working, done (did it, asked, told or nothing), dropped (why) or failed. "Did it" is the
Results its work produced (`trail_cards`, `trail_reviewed`); a Comeback that sent a message told
the user, in its first words; the rest is its stage, its task's status and wait, and its last
run's Run outcome (`run_outcomes`). Several rows that one task owns (a routine's run they joined)
end alike."""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.store import comebacks, open_item_runs, runs, tasks, trail_cards, trail_reviewed, waits
from atlas.store.proactive_lifecycles import WakeUpStage

type Ending = Literal["new", "waiting", "asleep", "held", "working", "done", "dropped", "failed"]
type Done = Literal["did it", "asked", "told", "nothing"]


@dataclass(frozen=True)
class End:
    """A row's end. `how` says how work that is done ended, and is None for every other ending;
    `since` is when a waiting row began to wait; `task_id` and `run_id` name the work it started
    and its last run, for `atlas trace show`."""

    ending: Ending
    why: str = ""
    how: Done | None = None
    since: float | None = None
    task_id: str | None = None
    run_id: str | None = None

    @property
    def said(self) -> str:
        head = f"{self.ending}, {self.how}" if self.how else self.ending
        return f"{head}: {self.why}" if self.why else head


# What the work asked of the user, by what its wait needs of them (`waits.need`).
_ASKED: dict[waits.Need, str] = {
    "approval": "a yes on its card",
    "question": "an answer to its question",
    "stuck": "the user's fix on its stuck card",
}

# How work whose run ended reads, by that run's Run outcome, when neither its wait nor its Results
# already said: a card the user has (shown, or held for its moment) told them; a quiet end or a
# refused card told them nothing.
_BY_OUTCOME: dict[str, tuple[Ending, Done | None, str]] = {
    "card shown": ("done", "told", "its card was shown"),
    "card held": ("done", "told", "its card is held"),
    "quiet": ("done", "nothing", ""),
    "card refused": ("done", "nothing", "its card was refused"),
    "waiting": ("waiting", None, ""),
    "stuck": ("done", "asked", "its card is stuck"),
    "fenced": ("dropped", None, ""),
    "stopped": ("dropped", None, "stopped"),
    "failed": ("failed", None, ""),
}

# The most of a Comeback's message its end repeats.
_SAID_CHARS = 120

type _Results = Callable[[], dict[str, list[str]]]


def of(database: sqlite3.Connection, receipt_ids: Sequence[str], *, now: float) -> dict[str, End]:
    """Each kept row's end by its id, as of `now`; a row no longer kept is left out."""
    if not receipt_ids:
        return {}
    marks = ",".join("?" * len(receipt_ids))
    rows = database.execute(
        "SELECT o.id,o.stage,o.task_id,o.closed_reason,o.waiting_reason,o.waiting_since,d.woke"
        " FROM proactive_observations o LEFT JOIN ambient_decisions d ON d.observation_id=o.id"
        f" WHERE o.id IN ({marks})",
        list(receipt_ids),
    ).fetchall()
    found: dict[str, list[str]] | None = None

    def results() -> dict[str, list[str]]:
        nonlocal found
        if found is None:
            found = _results(database)
        return found

    return {
        row[0]: _row(database, row[1], row[2], row[3], row[4], row[5], row[6], now, results)
        for row in rows
    }


def _row(
    database: sqlite3.Connection,
    stage: WakeUpStage,
    task_id: str | None,
    closed: str | None,
    waiting: str | None,
    since: float | None,
    woke: int | None,
    now: float,
    results: _Results,
) -> End:
    match stage:
        case "pending":
            return End("new")
        case "waiting":
            return End("waiting", waiting or "", since=since)
        case "held":
            return End("waiting", waiting or "its routine is paused", since=since)
        case "cancelled":
            return End("asleep" if woke == 0 else "dropped", closed or "")
        case "admitted":
            if task_id is None and closed:
                # Its work went with what held it: a Comeback's chat, deleted.
                return End("dropped", closed)
            if task_id is None:
                # A promise's settling, kept already admitted: a record with no work of its own.
                return End("done", "kept as a record, with no work of its own", how="nothing")
            return _worked(database, task_id, now, results)


def _worked(database: sqlite3.Connection, task_id: str, now: float, results: _Results) -> End:
    task = tasks.find(database, task_id)
    if task is None:
        return End("done", "its work is no longer kept", task_id=task_id)
    ran = runs.of_task(database, task_id)
    last = ran[-1] if ran else None

    def end(ending: Ending, why: str = "", how: Done | None = None) -> End:
        return End(ending, why, how, task_id=task_id, run_id=last.id if last else None)

    if task.status == "running":
        return end("working", "its run is going")
    if task.status == "ready":
        ahead = open_item_runs.held_by(database, task, now=now, owner="")
        if ahead is not None:
            return end("held", f"behind task {ahead}, at work on its Open item or thread")
        return end("working", "queued to carry on" if ran else "queued for its run")
    wait = task.wait_reason if task.status == "waiting" else None
    if (need := waits.need(wait)) is not None:
        return end("done", _ASKED[need], "asked")
    if wait is not None and waits.meaning(wait) == "working":
        return end("working", f"waiting on {wait}")
    if did := results().get(task_id):
        return end("done", "; ".join(did), "did it")
    if comebacks.item_of(database, task_id) and (told := _comeback_told(database, task_id)):
        return end("done", told, "told")
    if last is not None and last.outcome in _BY_OUTCOME:
        ending, how, said = _BY_OUTCOME[last.outcome]
        reason = last.outcome_reason or ""
        return end(ending, f"{said}: {reason}" if said and reason else said or reason, how)
    if task.status == "failed":
        return end("failed", task.result)
    if task.status == "stopped":
        return end("dropped", tasks.fenced_because(database, task_id) or "stopped")
    if wait is not None:
        return end("waiting", wait)
    return end("done", task.result, "nothing")


def _comeback_told(database: sqlite3.Connection, task_id: str) -> str:
    """What a Comeback put in front of the user in its chat: its first words, a card it left
    there, or both; "" for neither."""
    words = comebacks.said(database, task_id)
    carded = database.execute(
        "SELECT 1 FROM action_reviews WHERE task_id=? LIMIT 1", (task_id,)
    ).fetchone()
    card = "left a card in its chat" if carded else ""
    if not words:
        return f"it {card}" if card else ""
    said = f"it said “{_first(words)}”"
    return f"{said} and {card}" if card else said


def _first(words: str) -> str:
    """The first words of a message a Comeback sent, cut at a whole word."""
    line = " ".join(words.split())
    if len(line) <= _SAID_CHARS:
        return line
    return line[:_SAID_CHARS].rsplit(" ", 1)[0] + "…"


def _results(database: sqlite3.Connection) -> dict[str, list[str]]:
    """The Results each root task's work produced, helpers' included, by that task: what each
    did, as What Atlas did words it."""
    done: dict[str, list[str]] = {}
    for entry in (*trail_cards.decided_cards(database), *trail_reviewed.receipts(database)):
        if entry.went_without_card and entry.task_id:
            done.setdefault(_root(database, entry.task_id), []).append(entry.text)
    return done


def _root(database: sqlite3.Connection, task_id: str) -> str:
    row = database.execute(
        "WITH RECURSIVE up(id,parent_id) AS (SELECT id,parent_id FROM tasks WHERE id=? "
        "UNION SELECT t.id,t.parent_id FROM tasks t JOIN up ON t.id=up.parent_id) "
        "SELECT id FROM up WHERE parent_id IS NULL",
        (task_id,),
    ).fetchone()
    return str(row[0]) if row else task_id
