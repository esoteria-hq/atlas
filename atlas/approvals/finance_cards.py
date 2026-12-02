"""Finance cards (`finance.write` on the wire): a change in one of the rep's money apps, one action
of the provider's catalogue, made only on the rep's Approve, inside a task and a routine alike
(docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md). The card's payload holds
the provider, the app's name, the action and its arguments exactly as they go, what the card shows
(its lines, the money involved, warnings: the action's `Shown`) and what of the record must still
hold (`held`: the action's `holds` fields as its guard read them when Atlas proposed it). Nothing
on it can be edited: the rep asks Atlas for a new card.

Proposing reads the record the change touches (the action's guard), so the card shows it as it
stands. Approve reads it again: an app the profile switched off since, a read that fails, a
record gone, or a held field changed since stops the card without changing anything, saying why.
Otherwise the change is made once, never
through the model and never retried, the card's id given to a provider that tells a request sent
again by it (Stripe's Idempotency-Key): the provider refusing fails the card in its words; a
request cut off, or the provider failing on its side (a 5xx), ends it `unknown`, since it may have
made the change; a provider holding it for one of its own approvers (Stripe's approval rules)
ends it sent, saying so. Its outcome is what the app made, in the action's `made` words.
"""

import logging
import re
import sqlite3
from dataclasses import dataclass
from typing import Any, Literal, cast

import httpx

from atlas.config import finance_switched_on
from atlas.connections.reach import Reach
from atlas.integrations.errors import HeldForApproval, ProviderError, may_have_done
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction
from atlas.store.approvals import Card, JsonObject
from atlas.store.connections import PROVIDER_NAMES

logger = logging.getLogger(__name__)

UNKNOWN_FINANCE = (
    "Atlas can't tell whether the change was made: check it in the app before asking again."
)


class NothingToChange(Exception):
    """The record the change would touch can't be read as it stands; says why, for the model."""


@dataclass(frozen=True)
class Changed:
    """How a change ended, why when it didn't, and what the app says (`outcome`: `said`)."""

    status: Literal["sent", "failed", "unknown"]
    outcome: JsonObject | None = None
    problem: str | None = None


async def proposing(reach: Reach, action: FinanceAction, arguments: JsonObject) -> JsonObject:
    """The payload of a card making `action` with `arguments` (checked against its schema) in
    `reach`'s account, showing the record its guard reads now. Raises NothingToChange when the
    guard finds nothing, BadArguments when the change can't be shown as asked (a refund in
    another currency than its charge), ProviderError and httpx errors when the read fails."""
    provider = reach.connection.provider
    current = await reach.finance().current(reach, action.name, arguments)
    app = PROVIDER_NAMES[provider]
    if action.guard is not None and not current:
        raise NothingToChange(f"{app} found nothing for {action.name} to change.")
    shown = action.shown(arguments, current)
    return {
        "provider": provider,
        "app": app,
        "action": action.name,
        "arguments": arguments,
        "summary": action.card.format_map(_Blank({**arguments, "record": shown.record})),
        "lines": [[label, value] for label, value in shown.lines],
        "money": shown.money,
        "warnings": list(shown.warnings),
        "held": {field: current.get(field) for field in action.holds},
    }


def summary(payload: JsonObject) -> str:
    """The card's one line."""
    return str(payload["summary"])


async def execute(card: Card, reach: Reach, database: sqlite3.Connection) -> Changed:
    """Read the record again and, while the card holds, make the change once, through `reach`.
    Never raises for the app's sake."""
    payload = card.payload
    app, action = str(payload["app"]), str(payload["action"])
    arguments = cast(JsonObject, payload["arguments"])
    if not finance_switched_on(str(payload["provider"])):
        return Changed("failed", problem=f"{app} was switched off, so nothing was changed.")
    finance = reach.finance()
    try:
        current = await finance.current(reach, action, arguments)
    except (ProviderError, httpx.HTTPError) as error:
        said = str(error) if isinstance(error, ProviderError) else f"{app} didn't answer."
        problem = f"Atlas couldn't read it again in {app} before changing it: {said}"
        return Changed("failed", problem=f"{problem} Nothing was changed.")
    if (stopped := _no_longer_holds(payload, current, finance.catalogue)) is not None:
        return Changed("failed", problem=stopped)
    try:
        answer = await finance.change(reach, action, arguments, once=card.id)
    except HeldForApproval as held:
        return Changed("sent", {"said": str(held)})
    except ProviderError as error:
        if may_have_done(error):
            logger.warning("%s failed on its side during a finance.write card", app)
            problem = f"{error} {_unknown(app)}" if error.uncertain else _unknown(app)
            return Changed("unknown", problem=problem)
        return Changed("failed", problem=f"{error} Nothing was changed.")
    except httpx.HTTPError as error:
        logger.warning("a finance.write card was cut off: %s", type(error).__name__)
        return Changed("unknown", problem=_unknown(app))
    made = finance.catalogue.action(action)
    said = made.made(arguments, answer) if made and made.made else f"{app} made the change."
    return Changed("sent", {"said": said})


def _no_longer_holds(payload: JsonObject, current: JsonObject, catalogue: Catalogue) -> str | None:
    """Why the card no longer holds, read from the app now: the record gone, or a field the card
    shows as it stood changed since. None when it holds."""
    app = str(payload["app"])
    action = catalogue.action(str(payload["action"]))
    if action is not None and action.guard is not None and not current:
        return f"{app} no longer has what the card changes, so nothing was changed."
    held = cast(JsonObject, payload.get("held") or {})
    changed = [field for field, value in held.items() if current.get(field) != value]
    if changed:
        # A field named in plain words (memo, status) is said; one in the app's API's own names
        # (SyncToken, amount_due) isn't.
        plain = [field for field in changed if re.fullmatch(r"[a-z]+(?: [a-z]+)*", field)]
        what = f"its {', '.join(plain)}" if plain else "it"
        return (
            f"In {app}, {what} changed after the card was made, so nothing was changed. Ask Atlas"
            " for a new card."
        )
    return None


def _unknown(app: str) -> str:
    return f"Atlas can't tell whether {app} made the change: check it in {app} before asking again."


class _Blank(dict[str, Any]):
    """Format arguments where one the card's line names but the call left out reads as nothing."""

    def __missing__(self, key: str) -> str:
        return ""
