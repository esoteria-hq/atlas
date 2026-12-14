"""Cost cards (`credits.spend` on the wire): spending the user's credits in an app on a prospect
list, after Approve (docs/adr/2026-10-10-a-campaigns-launch-approval-covers-its-record-keeping.md).
"""

import logging
import math
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, cast

import httpx

from atlas.approvals import app_spends, clay_research
from atlas.approvals.spent import Spent, credits, left_out_since, people
from atlas.connections import apollo_emails, prospect_waterfall
from atlas.connections.reach import Reach, reach_by_id
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.store.approvals import Card, JsonObject
from atlas.store.prospects import drop_left_out, rows_without_email, write_emails

logger = logging.getLogger(__name__)

UNKNOWN_SPEND = (
    "Atlas can't tell how many credits were spent: check your credit usage in the app before"
    " asking again."
)


def warnings(payload: JsonObject) -> list[str]:
    """What the user should know before approving: a balance the app wouldn't say, an estimate over
    the balance, or more than the app's `actions` left (Clay's is a plan limit no top-up lifts)."""
    if payload["work"] == app_spends.WORK:
        return app_spends.warnings(payload)
    app, balance = str(payload["app"]), payload.get("balance")
    if balance is None:
        said = payload.get("balance_problem") or f"{app} didn't say how many credits you have left."
        return [str(said), *_over_actions(payload)]
    return _over(payload)


def _over(payload: JsonObject) -> list[str]:
    over = _over_actions(payload)
    balance = payload.get("balance")
    if balance is None or float(payload["estimated_credits"]) <= float(balance):
        return over
    app, affordable = str(payload["app"]), _affordable(payload)
    if affordable == 0:
        return [f"You have no {app} credits left.", *over]
    return [
        f"That's more than the {credits(float(balance))} credits you have left: cut it to"
        f" {affordable:,} {payload['unit']} or fewer to approve.",
        *over,
    ]


def _over_actions(payload: JsonObject) -> list[str]:
    actions = payload.get("actions")
    if actions is None or int(payload["count"]) <= float(actions):
        return []
    left = math.floor(float(actions))
    unit = str(payload["unit"])
    cut = f"{left:,} {_ONE.get(unit, unit) if left == 1 else unit}"
    return [
        f"{payload['app']} says you have {left:,} action{'' if left == 1 else 's'} left this"
        f" month: cut it to {cut} or fewer to approve, or upgrade your {payload['app']} plan."
    ]


_ONE = {"people": "person", "companies": "company"}


def approved(payload: JsonObject, edits: JsonObject) -> JsonObject:
    """The spend as the user approved it, with their `edits`. Raises ValueError, in the user's
    words, for an edit the card can't take."""
    if payload["work"] == app_spends.WORK:
        return app_spends.approved(payload, edits)
    return counted(payload, edits.get("count", payload["count"]))


def counted(payload: JsonObject, count: object) -> JsonObject:
    """The spend covering `count`, its estimate worked out again. Raises ValueError, in the user's
    words, for a count that isn't 1 to `most`, an estimate over the balance the app gave, or more
    than its actions left."""
    most = int(payload["most"])
    if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= most:
        raise ValueError(f"Say how many: 1 to {most:,}.")
    spend = {
        **payload,
        "count": count,
        "estimated_credits": count * float(payload["credits_each"]),
    }
    if over := _over(spend):
        raise ValueError(over[0])
    return spend


async def execute(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    """Do the spend the approved card says. Never raises for the app's sake."""
    work = _WORK[str(card.payload["work"])]
    return await work(card, reach, database)


def under_way(database: sqlite3.Connection) -> list[str]:
    return clay_research.under_way(database)


async def carry_on(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    """Carry on a spend `under_way` named after a restart, never redoing what may have been done.
    Never raises for the app's sake."""
    return await clay_research.carry_on(card, reach, database)


async def _apollo_emails(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    payload = card.payload
    list_id, count = str(payload["list_id"]), int(payload["count"])
    selected = [int(row) for row in payload.get("rows", [])]
    covered = rows_without_email(database, list_id, rows=selected)[:count]
    dropped = set(drop_left_out(database, list_id))
    rows = [row for row in covered if row.row not in dropped]
    before = await _apollo_balance(reach)
    tally = _Tally(len(rows), dropped=len(covered) - len(rows))
    for start in range(0, len(rows), apollo_emails.PER_MATCH):
        batch = rows[start : start + apollo_emails.PER_MATCH]
        try:
            matched = await apollo_emails.match_emails(reach, [row.prospect for row in batch])
        except ProviderError as error:
            if may_have_done(error):
                return await _apollo_cut_off(reach, tally, before, len(batch))
            outcome = tally.outcome(before, await _apollo_balance(reach))
            done = outcome["said"] if tally.looked_up else "No credits were spent."
            return Spent("failed", outcome, f"{error} {done}")
        except httpx.HTTPError as error:
            logger.warning("an Apollo email lookup was cut off: %s", type(error).__name__)
            return await _apollo_cut_off(reach, tally, before, len(batch))
        write_emails(
            database,
            list_id,
            [
                (row.row, replace(found.person, email=found.email, email_status=found.status))
                for row, found in zip(batch, matched.found, strict=True)
            ],
        )
        tally.add(len(batch), sum(1 for found in matched.found if found.email), matched.credits)
    return Spent("sent", tally.outcome(before, await _apollo_balance(reach)))


@dataclass
class _Tally:
    count: int
    dropped: int = 0
    looked_up: int = 0
    found: int = 0
    reported: float = 0.0
    all_reported: bool = True
    cut_off: bool = False

    def add(self, looked_up: int, found: int, spent: float | None) -> None:
        self.looked_up += looked_up
        self.found += found
        if spent is None:
            self.all_reported = False
        else:
            self.reported += spent

    def outcome(self, before: float | None, after: float | None) -> JsonObject:
        spent, about = self.reported, False
        if not self.all_reported or self.cut_off:
            dropped = None if before is None or after is None else max(before - after, 0.0)
            spent, about = (dropped, True) if dropped is not None else (None, False)
        if spent is None:
            spent_words = "Apollo didn't say how many credits were spent"
        else:
            unit = "credit" if spent == 1 else "credits"
            spent_words = f"{'about ' if about else ''}{credits(spent)} {unit} spent"
        looked = (
            people(self.looked_up)
            if self.looked_up == self.count
            else f"{self.looked_up:,} of {people(self.count)}"
        )
        emails = "1 email" if self.found == 1 else f"{self.found:,} emails"
        said = f"Looked up {looked}: found {emails}, {spent_words}."
        if self.dropped:
            said += f" {left_out_since(self.dropped)}, not looked up."
        return {
            "said": said,
            "credits_spent": spent,
            "balance": after,
        }


async def _apollo_cut_off(reach: Reach, tally: _Tally, before: float | None, lost: int) -> Spent:
    """A bulk match cut off, or failed on Apollo's side: it may have spent on the last `lost`."""
    tally.cut_off = True
    outcome = tally.outcome(before, await _apollo_balance(reach))
    said = (
        f"Atlas can't tell whether Apollo found emails and spent credits for the last {lost:,}"
        " people: check Credit usage in Apollo's settings before asking again."
    )
    return Spent("unknown", outcome, f"{said} {outcome['said']}" if tally.looked_up else said)


async def _apollo_balance(reach: Reach) -> float | None:
    try:
        return await apollo_emails.credits_left(reach)
    except (ProviderError, httpx.HTTPError):
        return None


def _affordable(payload: JsonObject) -> int:
    return math.floor(float(payload["balance"]) / float(payload["credits_each"]))


async def _prospect_waterfall(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    payload = card.payload
    list_id, count = str(payload["list_id"]), int(payload["count"])
    selected = [int(row) for row in payload.get("rows", [])]
    covered = rows_without_email(database, list_id, rows=selected)[:count]
    dropped = set(drop_left_out(database, list_id))
    rows = [row for row in covered if row.row not in dropped]
    raw_providers = payload.get("providers")
    entries = (
        [
            cast(dict[str, Any], item)
            for item in cast(list[object], raw_providers)
            if isinstance(item, dict)
        ]
        if isinstance(raw_providers, list)
        else []
    )
    steps: list[prospect_waterfall.WaterfallStep] = []
    for entry in entries:
        conn_id = str(entry.get("connection_id") or "")
        provider_id = str(entry.get("provider") or "")
        name = str(entry.get("name") or provider_id)
        resolved = reach if conn_id == reach.connection.id else reach_by_id(reach.using, conn_id)
        if resolved is not None and provider_id in prospect_waterfall.PROVIDERS:
            steps.append(prospect_waterfall.WaterfallStep(provider_id, name, resolved))
    if not steps:
        return Spent(
            "failed",
            {
                "said": "No waterfall providers are still connected.",
                "credits_spent": 0.0,
                "balance": None,
            },
            "The connected email-finder providers were disconnected before the waterfall ran.",
        )
    outcome = await prospect_waterfall.run_waterfall(rows, steps)
    updates = [*outcome.found_rows, *outcome.not_found_rows]
    if updates:
        write_emails(database, list_id, updates)
    after_balances = [await prospect_waterfall.provider_balance(step) for step in steps]
    after = (
        sum(b for b in after_balances if b is not None)
        if after_balances and all(b is not None for b in after_balances)
        else None
    )
    emails = "1 email" if outcome.found == 1 else f"{outcome.found:,} emails"
    parts = [f"{step.name}: {step.found}" for step in outcome.steps if step.found or not step.error]
    breakdown = f" ({', '.join(parts)})" if parts else ""
    errors = [f"{step.name}: {step.error}" for step in outcome.steps if step.error]
    dropped_count = len(covered) - len(rows)
    said = f"Looked up {people(outcome.looked_up)}: found {emails}{breakdown}."
    if dropped_count:
        said += f" {left_out_since(dropped_count)}, not looked up."
    if errors and not outcome.found and all(step.error for step in outcome.steps):
        return Spent(
            "failed",
            {"said": said, "credits_spent": outcome.credits_spent, "balance": after},
            f"Waterfall failed: {'; '.join(errors)}.",
        )
    if errors:
        said += f" Skipped failed provider(s): {'; '.join(errors)}."
    return Spent(
        "sent",
        {"said": said, "credits_spent": outcome.credits_spent, "balance": after},
    )


_WORK: Mapping[str, Callable[[Card, Reach, sqlite3.Connection], Awaitable[Spent]]] = {
    "apollo.emails": _apollo_emails,
    "clay.research": clay_research.research,
    "prospects.waterfall": _prospect_waterfall,
    app_spends.WORK: app_spends.run,
}
