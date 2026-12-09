"""A cost card whose work is an app action (`app.action`): spending the user's credits by running
one action of an app of the apps table exactly as the receipt shows it."""

import logging
import sqlite3
from dataclasses import replace
from typing import Any

import httpx

from atlas.approvals import sales_exclusions
from atlas.approvals.app_answers import kept, saved_words
from atlas.approvals.spent import Spent, credits
from atlas.apps import App, app_named
from atlas.authority import AuthorityChanged
from atlas.connections.app_credits import as_of_last_approved, credits_in, credits_left
from atlas.connections.reach import Reach
from atlas.integrations import api_request_identity
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.store.approvals import Card, JsonObject

logger = logging.getLogger(__name__)

WORK = "app.action"


def warnings(payload: JsonObject) -> list[str]:
    app, said = str(payload["app"]), list[str]()
    in_words = payload.get("cost_in_words")
    estimate, balance = payload.get("estimated_credits"), payload.get("balance")
    if estimate is None and in_words:
        said.append(f"{app}'s {payload['action']} costs no one figure: {in_words}.")
    elif estimate is None:
        said.append(
            f"Atlas doesn't know what {app}'s {payload['action']} costs, so it can't estimate it."
        )
    if balance is not None and payload.get("balance_as_of_last_approved"):
        said.append(
            f"That's your {app} balance as its answer gave it after the last action you approved"
            " there: it may have changed since."
        )
    if balance is None:
        said.append(f"{app} didn't say how many credits you have left.")
    elif estimate is not None and float(estimate) > float(balance):
        said.append(
            f"That's up to {credits(float(estimate))} credit{'' if estimate == 1 else 's'}, more"
            f" than the {credits(float(balance))} credits you have left: {app} charges only when"
            " it finds something, so it may cost less."
        )
    return said


def approved(payload: JsonObject, edits: JsonObject) -> JsonObject:
    """The card exactly as proposed. Raises ValueError, in the user's words, for any edit."""
    if edits:
        raise ValueError("Nothing on this card can be changed: ask Atlas again instead.")
    return payload


async def run(card: Card, reach: Reach, database: sqlite3.Connection) -> Spent:
    """Run the card's app action once. Never raises for the app's failures."""
    payload = card.payload
    named, action = str(payload["app"]), str(payload["action"])
    original_guard = reach.using.before_request

    def guard() -> None:
        if original_guard:
            original_guard()
        if problem := sales_exclusions.lookup_problem(
            database,
            payload["arguments"],
            app_id=str(payload["app_id"]),
            action=str(payload["action"]),
        ):
            raise AuthorityChanged(problem)

    if problem := sales_exclusions.lookup_problem(
        database, payload["arguments"], app_id=str(payload["app_id"]), action=str(payload["action"])
    ):
        return Spent("failed", _outcome(problem, None, 0.0, None), problem)
    reach = replace(reach, using=replace(reach.using, before_request=guard))
    app = app_named(str(payload["app_id"]))
    if app is None:
        problem = f"Atlas no longer reaches {named}, so no credits were spent."
        return Spent("failed", _outcome(problem, None, None, None), problem)
    # An earlier answer's balance is no start: the drop since holds the account's other use.
    before = None if as_of_last_approved(app, action) else await credits_left(reach, app, action)
    arguments = dict(payload["arguments"])
    if app.confirms_spending is not None:
        arguments[app.confirms_spending] = True
    try:
        with api_request_identity.exact_call(card.id, reach.connection.id):
            answer = await reach.apps().run(reach, action, arguments)
    except ProviderError as error:
        after = await _after(reach, app, action, None)
        if may_have_done(error):
            return _cut_off(app, action, before, after)
        spent = _spent(before, after)
        problem = f"{error} {_spent_sentence(app, spent)}"
        return Spent("failed", _outcome(problem, None, spent, after), problem)
    except httpx.HTTPError as error:
        logger.warning("an app action on a cost card was cut off: %s", type(error).__name__)
        return _cut_off(app, action, before, await _after(reach, app, action, None))
    after = await _after(reach, app, action, answer)
    spent = _spent(before, after)
    shown, saved_as = kept(card, reach, database, f"{app.name} {action}", answer)
    said = f"Ran {action} in {app.name}: {_spent_words(app, spent)}.{saved_words(saved_as)}"
    return Spent("sent", _outcome(said, shown, spent, after))


async def _after(
    reach: Reach, app: App, action: str, answer: dict[str, Any] | None
) -> float | None:
    if not as_of_last_approved(app, action):
        return await credits_left(reach, app, action)
    return None if answer is None else credits_in(app, answer)


def _cut_off(app: App, action: str, before: float | None, after: float | None) -> Spent:
    """A run cut off, or failed on the app's side: the app may have run it and spent."""
    problem = (
        f"Atlas can't tell whether {app.name} ran {action}: check your credit usage in"
        f" {app.name} before asking again."
    )
    return Spent("unknown", _outcome(problem, None, _spent(before, after), after), problem)


def _outcome(
    said: str, answer: str | None, spent: float | None, balance: float | None
) -> JsonObject:
    return {"said": said, "answer": answer, "credits_spent": spent, "balance": balance}


def _spent(before: float | None, after: float | None) -> float | None:
    if before is None or after is None:
        return None
    return round(max(before - after, 0.0), 4)


def _spent_words(app: App, spent: float | None) -> str:
    if spent is None:
        return f"{app.name} didn't say how many credits were spent"
    if spent == 0:
        return "no credits spent"
    return f"about {credits(spent)} credit{'' if spent == 1 else 's'} spent"


def _spent_sentence(app: App, spent: float | None) -> str:
    if spent is None:
        return f"{app.name} didn't say whether any credits were spent."
    if spent == 0:
        return "No credits were spent."
    return f"About {credits(spent)} credit{' was' if spent == 1 else 's were'} spent."
