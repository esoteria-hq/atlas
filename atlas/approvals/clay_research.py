"""A research card's work after Approve (`credits.spend`, work `clay.research`): the list's
companies sent to the rep's research function in Clay in runs of up to 100, each run's id kept as
soon as Clay gives it, then each run checked every `clay.poll_every` (longer when Clay asks) until
it is done, its answers written on every row of each company. Never through the model.

The function run is the one the card was proposed with (its payload's `function_id`), and anyone
on the list the rep left out since is dropped before Clay is asked, the outcome saying how many.
A run is started at most once: a start whose answer was lost, or that Clay failed on its side (a
5xx), may have spent, so it ends `unknown` and no later run is started; nor are any after Clay
refuses one. A run still going
after `clay.give_up_after` is stopped being checked and ends `unknown`. An engine started again
carries on checking the runs already started (`carry_on`), never starting them again. The outcome
counts the companies answered, failed and not run, with the credits spent as the balance's drop.
"""

import logging
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, replace
from typing import cast

import httpx

from atlas import config
from atlas.approvals.spent import Spent, credits, left_out_since
from atlas.authority import AuthorityChanged
from atlas.connections.clay_research import (
    PER_RUN,
    Company,
    RunState,
    balance,
    companies,
    run_state,
    start_run,
)
from atlas.connections.reach import Reach
from atlas.integrations.clay import FUNCTION_NOT_FOUND
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.store.approvals import Card, JsonObject
from atlas.store.lifecycles import RESEARCH_RUNS
from atlas.store.prospects import Research as RowResearch
from atlas.store.prospects import drop_left_out, list_rows, rows_to_research, write_research
from atlas.store.research_runs import (
    Research,
    ResearchRun,
    begin_research,
    record_run,
    research_of,
    researches_under_way,
    revise_waiting_run,
)

logger = logging.getLogger(__name__)

CHECK_CLAY = "Check the function's runs in Clay before asking again."


async def research(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    """Research the first `count` companies of the card's list not yet answered for its
    question, as the card says."""
    payload = card.payload
    list_id, question = str(payload["list_id"]), str(payload["question"])
    chosen = [int(n) for n in cast(list[int], payload.get("rows") or [])]
    found, _ = companies(rows_to_research(database, list_id, question, rows=chosen))
    covered = found[: int(payload["count"])]
    if not covered:
        said = "Every company was answered already, so nothing was sent to Clay."
        return Spent("sent", {"said": said, "credits_spent": 0.0, "balance": None})
    dropped = set(drop_left_out(database, list_id))
    remaining = (replace(c, rows=tuple(r for r in c.rows if r not in dropped)) for c in covered)
    researching = [company for company in remaining if company.rows]
    left_out = sum(len(c.rows) for c in covered) - sum(len(c.rows) for c in researching)
    if not researching:
        said = f"{left_out_since(left_out)}, so nothing was sent to Clay."
        return Spent("sent", {"said": said, "credits_spent": 0.0, "balance": None})
    before = await _credits_left(reach)
    begin_research(
        database,
        card.id,
        list_id=list_id,
        question=question,
        # The function the card was proposed with, never the connection's setting now.
        function_id=str(payload["function_id"]),
        balance_before=before,
        runs=[
            [asdict(company) for company in researching[start : start + PER_RUN]]
            for start in range(0, len(researching), PER_RUN)
        ],
        left_out=left_out,
        now=reach.using.clock().timestamp(),
    )
    return await _carry_on(card.id, reach, database)


def under_way(database: sqlite3.Connection) -> list[str]:
    """Approved research cards a previous engine left part way, by id."""
    return researches_under_way(database)


async def carry_on(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    """Carry on a research after the engine started again: a run it was starting may have
    started, so it is never started again and ends unknown; runs Clay gave an id are checked."""
    found = research_of(database, card.id)
    assert found is not None, "only a research under way is carried on"
    for run in found.runs:
        if run.status == "starting":
            record_run(database, card.id, run.part, "unknown", problem=_lost(run))
    return await _carry_on(card.id, reach, database)


async def _carry_on(approval_id: str, reach: Reach, database: sqlite3.Connection) -> Spent:
    await _start_waiting(approval_id, reach, database)
    await _check_until_done(approval_id, reach, database)
    found = research_of(database, approval_id)
    assert found is not None
    return _ended(found, await _credits_left(reach))


async def _start_waiting(approval_id: str, reach: Reach, database: sqlite3.Connection) -> None:
    """Start each run not started yet, in order; once one is refused or its start lost, none
    after it."""
    found = research_of(database, approval_id)
    assert found is not None
    stopped = any(run.status in RESEARCH_RUNS.group("stops_the_rest") for run in found.runs)
    for run in found.runs:
        if run.status != "waiting":
            continue
        if stopped:
            record_run(database, approval_id, run.part, "not_run")
            continue
        dropped = set(drop_left_out(database, found.list_id))
        kept = {row.row for row in list_rows(database, found.list_id, kept=True, limit=-1).rows}
        researching = [
            replace(Company(**company), rows=tuple(r for r in company["rows"] if r in kept))
            for company in _companies(run)
        ]
        researching = [company for company in researching if company.rows]
        revise_waiting_run(
            database,
            approval_id,
            run.part,
            [asdict(company) for company in researching],
            sum(row in dropped for company in run.companies for row in company["rows"]),
        )
        if not researching:
            record_run(database, approval_id, run.part, "not_run")
            continue
        record_run(database, approval_id, run.part, "starting")
        try:
            run_id = await start_run(
                _batch_reach(reach, database, found.list_id, researching),
                found.function_id,
                found.question,
                researching,
            )
        except ProviderError as error:
            if may_have_done(error):
                logger.warning("Clay failed on its side as a run started")
                record_run(database, approval_id, run.part, "unknown", problem=_lost(run))
                stopped = True
                continue
            refused = FUNCTION_NOT_FOUND if error.kind == "not_found" else str(error)
            record_run(database, approval_id, run.part, "refused", problem=refused)
            stopped = True
            continue
        except httpx.HTTPError as error:
            logger.warning("a Clay run start was cut off: %s", type(error).__name__)
            record_run(database, approval_id, run.part, "unknown", problem=_lost(run))
            stopped = True
            continue
        now = reach.using.clock().timestamp()
        record_run(database, approval_id, run.part, "running", run_id=run_id, started_at=now)


async def _check_until_done(approval_id: str, reach: Reach, database: sqlite3.Connection) -> None:
    """Check each running run every `poll_every` (or as long as Clay asks, when longer) until
    each is done or past `give_up_after`."""
    settings = config.clay()
    wait = settings.poll_every
    while True:
        found = research_of(database, approval_id)
        assert found is not None
        running = [run for run in found.runs if run.status == "running"]
        if not running:
            return
        await reach.using.providers.wait(wait)
        wait = settings.poll_every
        for run in running:
            now = reach.using.clock().timestamp()
            if now - (run.started_at or now) > settings.give_up_after:
                record_run(database, approval_id, run.part, "unknown", problem=_gave_up(run))
                continue
            try:
                state = await run_state(reach, str(run.run_id))
            except ProviderError as error:
                if error.kind in ("rate_limited", "failed"):
                    wait = max(wait, _asked_to_wait(error))
                    continue
                problem = f"Atlas couldn't read a run's results: {error}"
                record_run(database, approval_id, run.part, "unknown", problem=problem)
                continue
            except httpx.HTTPError:
                continue
            _record_state(database, found, run, state, now=now)


def _record_state(
    database: sqlite3.Connection, found: Research, run: ResearchRun, state: RunState, *, now: float
) -> None:
    if state.status == "running":
        return
    if state.status == "other":
        problem = f"Clay ended a run as “{state.said}”, which Atlas doesn't know."
        record_run(database, found.approval_id, run.part, "unknown", problem=problem)
        return
    by_item = {str(company["item"]): company for company in run.companies}
    answers: list[tuple[int, RowResearch]] = []
    answered, failures = 0, [result for result in state.results if result.outputs is None]
    for result in state.results:
        company = by_item.get(result.item)
        if result.outputs is None or company is None:
            continue
        answered += 1
        said = RowResearch(found.question, **result.outputs)
        answers.extend((int(row), said) for row in company["rows"])
    write_research(database, found.list_id, answers, now=now)
    record_run(
        database,
        found.approval_id,
        run.part,
        "done",
        answered=answered,
        failed=len(run.companies) - answered,
        problem=failures[0].problem if failures else None,
    )


def _ended(found: Research, after: float | None) -> Spent:
    """How the research ended, from its runs, and what it did."""
    runs = found.runs
    outcome = _outcome(found, after)
    said = str(outcome["said"])
    unknown = next((run for run in runs if run.status == "unknown"), None)
    if unknown is not None:
        return Spent("unknown", outcome, f"{unknown.problem} {CHECK_CLAY} {said}")
    refused = next((run for run in runs if run.status == "refused"), None)
    if refused is not None:
        done = said if any(run.status == "done" for run in runs) else "No credits were spent."
        return Spent("failed", outcome, f"{refused.problem} {done}")
    return Spent("sent", outcome)


def _outcome(found: Research, after: float | None) -> JsonObject:
    runs = found.runs
    total = sum(len(run.companies) for run in runs)
    answered = sum(run.answered for run in runs)
    failed = sum(run.failed for run in runs)
    not_run = sum(
        len(run.companies) for run in runs if run.status in RESEARCH_RUNS.group("never_ran")
    )
    unknown = sum(len(run.companies) for run in runs if run.status == "unknown")
    parts = [f"{answered:,} answered"]
    if failed:
        why = next((run.problem for run in runs if run.status == "done" and run.problem), "")
        parts.append(f"{failed:,} failed" + (f" (Clay said: {why})" if why else ""))
    if not_run:
        parts.append(f"{not_run:,} not run")
    if unknown:
        parts.append(f"{unknown:,} not known")
    before = found.balance_before
    spent = None if before is None or after is None else max(before - after, 0.0)
    if spent is None or before is None or after is None:
        spent_words = "Clay didn't say how many credits were spent"
    else:
        unit = "credit" if spent == 1 else "credits"
        spent_words = (
            f"about {credits(spent)} {unit} spent (your Clay balance went from"
            f" {credits(before)} to {credits(after)})"
        )
    companies_words = "1 company" if total == 1 else f"{total:,} companies"
    said = f"Researched {companies_words}: {', '.join(parts)}, {spent_words}."
    if found.left_out:
        said += f" {left_out_since(found.left_out)}, not researched."
    return {
        "said": said,
        "credits_spent": spent,
        "balance": after,
    }


def _companies(run: ResearchRun) -> Sequence[JsonObject]:
    return [{**company, "rows": tuple(company["rows"])} for company in run.companies]


def _lost(run: ResearchRun) -> str:
    n = len(run.companies)
    which = "1 company" if n == 1 else f"{n:,} companies"
    return f"Atlas can't tell whether Clay started researching {which}: the answer was lost."


def _gave_up(run: ResearchRun) -> str:
    hours = config.clay().give_up_after / 3600
    after = f"{hours:g} hours" if hours >= 1 else f"{hours * 60:g} minutes"
    n = len(run.companies)
    which = "1 company" if n == 1 else f"{n:,} companies"
    return f"Clay was still researching {which} after {after}, so Atlas stopped checking."


def _asked_to_wait(error: ProviderError) -> float:
    """How long Clay asked Atlas to wait, when it said; Reach's own patience gives up first on a
    long Retry-After, keeping Clay's on the error it gave up on."""
    cause = error.__cause__
    asked = error.retry_after or (cause.retry_after if isinstance(cause, ProviderError) else None)
    return asked or 0.0


async def _credits_left(reach: Reach) -> float | None:
    try:
        return (await balance(reach)).credits
    except (ProviderError, httpx.HTTPError):
        return None


def _batch_reach(
    reach: Reach, database: sqlite3.Connection, list_id: str, researching: Sequence[Company]
) -> Reach:
    original = reach.using.before_request

    def guard() -> None:
        if original:
            original()
        drop_left_out(database, list_id)
        kept = {row.row for row in list_rows(database, list_id, kept=True, limit=-1).rows}
        if any(not any(row in kept for row in company.rows) for company in researching):
            raise AuthorityChanged("Current exclusions changed this Clay batch before dispatch.")

    return replace(reach, using=replace(reach.using, before_request=guard))
