"""The composer's usage ring over /ws (`model_key.usage`, answered in `model_key_handlers`): what
the model calls of the last day, week and session used and cost, and the live windows of the
user's ChatGPT or Claude plan, with a limit that holds work said plainly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.model_key import (
    ModelKeyUsageParams,
    ModelKeyUsageView,
    ModelKeyView,
    ModelUsageLimitView,
    ModelUsageSourceView,
    ModelUsageTotalsView,
    ModelUsageWindowView,
)
from atlas.harness import codex_program
from atlas.store import model_holds, subscription_limits
from atlas.store.usage import Totals, usage_totals

if TYPE_CHECKING:
    import sqlite3

    from atlas.api.ws import RpcConnection
    from atlas.store.model_keys import SubscriptionName

_DAY = 24 * 60 * 60.0
_LIMIT_KINDS = frozenset({"plan_limit", "allowance_used", "spend_limit"})
_PLAN_NAMES: dict[SubscriptionName, str] = {"chatgpt": "ChatGPT", "claude": "Claude"}


def summary(
    connection: RpcConnection, current: ModelKeyView, params: ModelKeyUsageParams
) -> ModelKeyUsageView:
    """What the model calls of the last day, week and the session named used and cost
    (`store.usage`), the live windows of the user's ChatGPT or Claude plan when the chats run on
    one (`store.subscription_limits`), and whether a limit holds work now (`store.model_holds`,
    else a window used up)."""
    database = connection.database
    now = connection.accounts.clock().timestamp()
    on = current.subscription.name if current.subscription else None
    windows = subscription_limits.read_windows(database, on, now=now) if on else []
    limit = _limit(database, windows, on, now=now)
    return ModelKeyUsageView(
        use=current.use,
        source=ModelUsageSourceView(
            provider=None if on else current.provider,
            model=_model_shown(current),
            effort=current.effort,
            subscription_plan=_PLAN_NAMES[on] if on else None,
        ),
        windows=[
            ModelUsageWindowView(
                key=each.key,
                label=each.label,
                used_percent=each.used_percent,
                resets_at=each.resets_at,
                status=each.status,
                window_minutes=each.window_minutes,
                updated_at=each.updated_at,
            )
            for each in windows
        ],
        today=_totals(usage_totals(database, since=now - _DAY)),
        week=_totals(usage_totals(database, since=now - 7 * _DAY)),
        session=_totals(usage_totals(database, session_id=params.session_id))
        if params.session_id
        else None,
        limit=limit,
    )


def _model_shown(current: ModelKeyView) -> str | None:
    """The model the user's chats run on now: the subscription's chosen one (Codex's default on
    ChatGPT), the saved key's, or Atlas's own."""
    if current.subscription is not None:
        if current.subscription.name == "chatgpt":
            return codex_program.model(current.subscription.model)
        return current.subscription.model
    if current.use == "atlas-key":
        return config.language_model().model
    return current.model


def _limit(
    database: sqlite3.Connection,
    windows: list[subscription_limits.LimitWindow],
    on: SubscriptionName | None,
    *,
    now: float,
) -> ModelUsageLimitView | None:
    found = model_holds.problem(database)
    if (
        found is not None
        and (found.kind in _LIMIT_KINDS or found.allowance_used)
        and (found.resets_at is None or found.resets_at > now)
    ):
        return ModelUsageLimitView(resets_at=found.resets_at, message=found.words)
    used_up = [each for each in windows if each.status == "reached"]
    if on is None or not used_up:
        return None
    latest = max(used_up, key=lambda each: each.resets_at or 0.0)
    return ModelUsageLimitView(
        resets_at=latest.resets_at,
        message=f"Your {_PLAN_NAMES[on]} plan's {latest.label.lower()} is used up.",
    )


def _totals(found: Totals) -> ModelUsageTotalsView:
    return ModelUsageTotalsView(
        input_tokens=found.input_tokens,
        cached_tokens=found.cached_tokens,
        output_tokens=found.output_tokens,
        cost_usd=round(found.cost_usd, 6),
        calls=found.calls,
    )
