"""Forget everything in the store: every store's declaration (`FORGETTING`), run phase by phase."""

import asyncio
import datetime
import inspect
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field

from atlas.store import (
    answered_requests,
    attention_budget,
    card_dismissals,
    coordinator_reports,
    coordinator_runs,
    day_starters,
    demonstrations,
    desktop_sends,
    environment_problems,
    financial_forget,
    first_discovery,
    github_events,
    glances,
    heartbeat_file,
    linear_events,
    memory_upkeep,
    messaging_events,
    model_keys,
    observations,
    open_item_checks,
    page_asks,
    page_suggestions,
    parsed_sidecars,
    passed_over,
    references,
    reps_words,
    rolodex_forget,
    rolodex_readings,
    rounds,
    routine_memory,
    routine_proposals,
    routines,
    search_embeddings,
    self_improvement_forget,
    sessions,
    suggestion_events,
    takes,
    teammates,
    traces,
    wake_ups,
)
from atlas.store.db import open_database
from atlas.store.forgetting import Declaration, Forgetting, Phase, Sessions, Step, Stopping

DECLARED: tuple[Declaration, ...] = (
    *routine_memory.FORGETTING,
    *sessions.FORGETTING,
    *page_asks.FORGETTING,
    *reps_words.FORGETTING,
    *rolodex_readings.FORGETTING,
    *wake_ups.FORGETTING,
    *coordinator_runs.FORGETTING,
    *rounds.FORGETTING,
    *first_discovery.FORGETTING,
    *routines.FORGETTING,
    *passed_over.FORGETTING,
    *open_item_checks.FORGETTING,
    *heartbeat_file.FORGETTING,
    *desktop_sends.FORGETTING,
    *observations.FORGETTING,
    *glances.FORGETTING,
    *coordinator_reports.FORGETTING,
    *page_suggestions.FORGETTING,
    *day_starters.FORGETTING,
    *suggestion_events.FORGETTING,
    *takes.FORGETTING,
    *demonstrations.FORGETTING,
    *card_dismissals.FORGETTING,
    *routine_proposals.FORGETTING,
    *linear_events.FORGETTING,
    *github_events.FORGETTING,
    *messaging_events.FORGETTING,
    *rolodex_forget.FORGETTING,
    *financial_forget.FORGETTING,
    *traces.FORGETTING,
    *environment_problems.FORGETTING,
    *memory_upkeep.FORGETTING,
    *answered_requests.FORGETTING,
    *attention_budget.FORGETTING,
    *model_keys.FORGETTING,
    *search_embeddings.FORGETTING,
    *self_improvement_forget.FORGETTING,
    *references.FORGETTING,
    *parsed_sidecars.FORGETTING,
    *teammates.FORGETTING,
)


@dataclass(frozen=True)
class Forgot:
    sessions: int
    """How many of the user's own sessions went."""
    kept_left_out: int
    """How many Left out people the Rolodex kept by their handles alone."""
    not_finished: list[str] = field(default_factory=list[str])
    """What a step left to finish when Forget everything runs again, in the user's words."""


async def forget_everything(
    database: sqlite3.Connection,
    stopping: Stopping,
    *,
    now: float,
    today: datetime.date,
    profile: str,
    also: tuple[Declaration, ...] = (),
) -> Forgot:
    """Run every declared step phase by phase, `also`'s after the stores' own; sessions go through
    `stopping` in the order named. A step that raises stops the rest, what went before stays gone,
    and running it again ends the same."""
    forgetting = Forgetting(database, stopping, now, today, profile)
    counted = 0
    for phase in Phase:
        if phase is Phase.THE_SESSIONS:
            counted = await _forget_the_sessions(forgetting, also)
        for step in steps(phase, also):
            outcome = step.run(forgetting)
            if inspect.isawaitable(outcome):
                await outcome
    return Forgot(
        sessions=counted,
        kept_left_out=forgetting.kept_left_out,
        not_finished=forgetting.not_finished,
    )


class LeftOnDisk(Exception): ...


def off_the_disk() -> None:
    """Take deleted rows' bytes off the disk, which SQLite keeps in free pages, the WAL and search
    index segments until rebuilt. Runs on a connection of its own; raises LeftOnDisk when VACUUM
    fails or a read keeps the log from emptying."""
    with closing(open_database()) as database:
        indexes = database.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE '%USING fts5%'"
        ).fetchall()
        try:
            for (index,) in indexes:
                database.execute(f'INSERT INTO "{index}"("{index}") VALUES (\'rebuild\')')
            database.execute("VACUUM")
        except sqlite3.OperationalError as error:
            raise LeftOnDisk(f"the database wasn't rebuilt: {error}") from error
        busy, _, _ = database.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if busy:
            raise LeftOnDisk("another connection's read kept the database's log from emptying")


def steps(phase: Phase, also: tuple[Declaration, ...] = ()) -> list[Step]:
    """The steps of `phase`, in the order they run: the stores' own, then those `also` declares."""
    return [each for each in (*DECLARED, *also) if isinstance(each, Step) and each.phase is phase]


async def _forget_the_sessions(forgetting: Forgetting, also: tuple[Declaration, ...]) -> int:
    named = [each for each in (*DECLARED, *also) if isinstance(each, Sessions)]
    found = [(each, each.of(forgetting.database)) for each in named]
    for _, session_ids in found:
        for session_id in session_ids:
            await forgetting.stopping.forget_session(session_id)
            await asyncio.sleep(0)  # noqa: TID251 - yields to the event loop, waits for nothing
    return sum(len(session_ids) for each, session_ids in found if each.the_users)
