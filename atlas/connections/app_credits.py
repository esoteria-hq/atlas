"""The user's credits left in an app of the apps table, read through one connection by the free
balance read its sheet names. A negative number is no balance (ZeroBounce answers -1 for a key it
no longer takes)."""

from typing import Any

import httpx

from atlas.apps import App, BalanceInAnswers, BalanceRead
from atlas.connections.reach import Reach
from atlas.integrations.app_actions import value_at
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import settled_cards


async def credits_left(reach: Reach, app: App, action: str | None = None) -> float | None:
    """For an app whose answers say its credits, as the last action the user approved there left
    them (`as_of_last_approved`). None when there is no such read, no answer, or no number or a
    negative one in it. Never raises for the app's sake."""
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
    return isinstance(_read(app, action), BalanceInAnswers)


def credits_in(app: App, answer: dict[str, Any]) -> float | None:
    """None for an app whose answers don't say its credits, or an answer that doesn't."""
    read = app.balance
    if not isinstance(read, BalanceInAnswers):
        return None
    left = _number(value_at(answer, read.credits_left))
    return None if left is None or left < 0 else left


def _last_approved(reach: Reach, app: App) -> float | None:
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
