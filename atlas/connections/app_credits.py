"""The rep's credits left in an app of the apps table, read through one connection by the free
balance read its sheet names (`atlas.apps.BalanceRead`): the app's own, or the one an action that
spends another of its balances names (Tomba's verifier spends verification credits). An app with
no free read (`atlas.apps.BalanceInAnswers`, Coresignal's) says its credits in each answer
instead: its balance is what the answer of the last action the rep approved there said, as of
then, and unknown when that answer said none. The credits may be a number or words holding one
(Coresignal's come in an answer header); a negative number is no balance (ZeroBounce answers -1
for a key it no longer takes)."""

from typing import Any

import httpx

from atlas.apps import App, BalanceInAnswers, BalanceRead
from atlas.connections.reach import Reach
from atlas.integrations.app_actions import value_at
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import settled_cards


async def credits_left(reach: Reach, app: App, action: str | None = None) -> float | None:
    """The credits left in `app` that `action` spends (the app's balance when its sheet names no
    other for it, or no action is named), as the balance read answers through `reach`, less
    what it says was used where it says so, or, for an app whose answers say it, as the last
    action the rep approved there left it (`as_of_last_approved`); None when its sheet names no
    such read, the app refuses it or doesn't answer, or the answer holds no number where the
    sheet says, or a negative one, or that last action's answer said none. Never raises for the
    app's sake."""
    read = _read(app, action)
    if read is None:
        return None
    if isinstance(read, BalanceInAnswers):
        return _last_approved(reach, app)
    try:
        answer = await reach.apps().run(reach, read.action, {})
    except (ProviderError, httpx.HTTPError):
        return None
    left = _number(value_at(answer, read.credits_left))
    if left is None or left < 0:
        return None
    if read.used is None:
        return left
    used = _number(value_at(answer, read.used))
    return None if used is None else left - used


def as_of_last_approved(app: App, action: str | None = None) -> bool:
    """Whether `app`'s balance for `action` is as the last action the rep approved there left it,
    not read now."""
    return isinstance(_read(app, action), BalanceInAnswers)


def credits_in(app: App, answer: dict[str, Any]) -> float | None:
    """The credits left that `answer`, from `app`, says; None for an app whose answers don't say
    them, or one that doesn't."""
    read = app.balance
    if not isinstance(read, BalanceInAnswers):
        return None
    left = _number(value_at(answer, read.credits_left))
    return None if left is None or left < 0 else left


def _last_approved(reach: Reach, app: App) -> float | None:
    """What the answer of the last action the rep approved in `app` said; None when it said
    nothing (refused, or cut off and may have spent), since a balance said before it may be gone."""
    for card in settled_cards(reach.using.database, reach.connection.id, "credits.spend"):
        if card.payload.get("app_id") == app.id and card.outcome is not None:
            return _number(card.outcome.get("balance"))
    return None


def _read(app: App, action: str | None) -> BalanceRead | BalanceInAnswers | None:
    spends = next((spends for spends in app.credits if spends.action == action), None)
    return spends.balance if spends is not None and spends.balance is not None else app.balance


def _number(value: object) -> float | None:
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)
