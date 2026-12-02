"""Cost cards (`credits.spend` on the wire): spending the rep's credits in an app on a prospect
list, after Approve (docs/adr/2026-10-10-a-campaigns-launch-approval-covers-its-record-keeping.md).
The card's payload holds the app, what it does (`work`), the list, how many it covers (`count`, the
first that many still to do; at most `most`), the estimate (`credits_each` for each) and the balance
when Atlas proposed it (with Clay, its actions left too). The rep may change only the count; an
estimate over a known balance, or more than the actions left, can't be approved until the count is
cut. A cost card whose work is an app action runs one action of an app of the apps table instead,
and can't be changed (`app_spends`).

Executing one never calls the model and never retries: each piece of work is done once, written
onto the list as it comes back, and the outcome says what came back and the credits spent (as
the app reported them, else as the balance dropped). Anyone on the list the rep left out is
dropped from it first, at proposal and again before spending, and the card and its outcome say how
many. A piece cut off mid-way, or failing on the app's side (a 5xx), ends the card `unknown`,
since the app may have spent on it; only a clear refusal fails it.
"""

import logging
import math
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace

import httpx

from atlas.approvals import app_spends, clay_research
from atlas.approvals.spent import Spent, credits, left_out_since, people
from atlas.connections import apollo_emails
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.store.approvals import Card, JsonObject
from atlas.store.prospects import drop_left_out, rows_without_email, write_emails

logger = logging.getLogger(__name__)

UNKNOWN_SPEND = (
    "Atlas can't tell how many credits were spent: check your credit usage in the app before"
    " asking again."
)


def warnings(payload: JsonObject) -> list[str]:
    """What the rep should know before approving: a balance the app wouldn't say (in its
    `balance_problem` words when it refused), an estimate over the balance, or more than the
    app's `actions` left (Clay's, a plan limit no top-up lifts); for an app action, an estimate
    Atlas can't make."""
    if payload["work"] == app_spends.WORK:
        return app_spends.warnings(payload)
    app, balance = str(payload["app"]), payload.get("balance")
    if balance is None:
        said = payload.get("balance_problem") or f"{app} didn't say how many credits you have left."
        return [str(said), *_over_actions(payload)]
    return _over(payload)


def _over(payload: JsonObject) -> list[str]:
    """Why the spend can't be approved as it stands: an estimate over the balance the app gave,
    or more than its actions left."""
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


# Each unit a spend counts, said of one.
_ONE = {"people": "person", "companies": "company"}


def approved(payload: JsonObject, edits: JsonObject) -> JsonObject:
    """The spend as the rep approved it, with their `edits`: an app action exactly as proposed,
    else covering the count (`counted`). Raises ValueError, in the rep's words, for an edit the
    card can't take."""
    if payload["work"] == app_spends.WORK:
        return app_spends.approved(payload, edits)
    return counted(payload, edits.get("count", payload["count"]))


def counted(payload: JsonObject, count: object) -> JsonObject:
    """The spend covering `count` (the rep's edit, or as proposed), its estimate worked out again.
    Raises ValueError, in the rep's words, for a count that isn't 1 to `most`, an estimate over
    the balance the app gave, or more than its actions left."""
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
    """Do the spend the approved card says, through `reach`. Never raises for the app's sake."""
    work = _WORK[str(card.payload["work"])]
    return await work(card, reach, database)


def under_way(database: sqlite3.Connection) -> list[str]:
    """Approved spends a previous engine left part way that can be carried on (a research whose
    runs Clay may still be working on), by card id."""
    return clay_research.under_way(database)


async def carry_on(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    """Carry on a spend `under_way` named, after the engine started again: never redoing what
    may have been done. Never raises for the app's sake."""
    return await clay_research.carry_on(card, reach, database)


async def _apollo_emails(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    """Apollo's bulk match on the first `count` kept rows without an email, ten at a time, each
    ten's emails written onto the list as they come back."""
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
    """What a spend did so far, and how many it covered were dropped first as left out."""

    count: int
    dropped: int = 0
    looked_up: int = 0
    found: int = 0
    reported: float = 0.0
    # Every piece done said what it spent.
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


# Each piece of work a cost card may do, by its payload's `work`.
_WORK: Mapping[str, Callable[[Card, Reach, sqlite3.Connection], Awaitable[Spent]]] = {
    "apollo.emails": _apollo_emails,
    "clay.research": clay_research.research,
    app_spends.WORK: app_spends.run,
}
