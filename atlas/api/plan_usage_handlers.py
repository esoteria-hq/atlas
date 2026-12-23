"""How much of what the user's AI runs on is left (`model_key.usage`): each connected plan's limits,
and what their own key has spent today."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from atlas.api.contracts.plan_usage import (
    KeySpendView,
    ModelKeyUsageParams,
    ModelKeyUsageView,
    PlanUsageView,
    PlanWindowView,
)
from atlas.api.method_answers import MethodAnswer, rpc
from atlas.harness import (
    claude_subscription,
    codex_subscription,
    plan_usage,
    subscription_waterfall,
)
from atlas.model_providers import PROVIDERS
from atlas.store import model_keys, spend_limits
from atlas.store import subscription_waterfall as waterfall_store

if TYPE_CHECKING:
    import sqlite3

    from atlas.api.contracts.plan_usage import PlanRole
    from atlas.api.ws import RpcConnection
    from atlas.harness.claude_subscription import ClaudeSignIn
    from atlas.harness.plan_usage import PlanName
    from atlas.store.model_keys import SubscriptionName


async def usage(connection: RpcConnection, params: ModelKeyUsageParams) -> ModelKeyUsageView:
    database, now = connection.database, connection.accounts.clock().timestamp
    connected = subscription_waterfall.connected_subscriptions(database)
    asked: list[tuple[PlanName, PlanRole, ClaudeSignIn]] = []
    for name in connected:
        role: PlanRole = "backup" if asked else "primary"
        asked.append((name, role, _signed_in_with(database, name)))
    # An Atlas Code program works on its own sign-in, whichever the chats use.
    own = {name for name, _, signed in asked if signed == "program"}
    programs: list[PlanName] = [each for each in params.programs if each not in own]
    asked.extend((name, "program", "program") for name in dict.fromkeys(programs))
    readings = await asyncio.gather(
        *(plan_usage.read(name, signed, now=now) for name, _, signed in asked)
    )
    cooling = waterfall_store.active_cooldowns(database, now=now())
    return ModelKeyUsageView(
        plans=[
            PlanUsageView(
                name=name,
                role=role,
                windows=[
                    PlanWindowView(
                        label=window.label,
                        used_percent=window.used_percent,
                        resets_at=window.resets_at,
                        model=window.model,
                    )
                    for window in (reading.windows if reading is not None else ())
                    # Past its reset, how much was used says nothing of what is left.
                    if window.resets_at is None or window.resets_at > now()
                ],
                read_at=reading.read_at if reading is not None else None,
                limited_until=cooling[name].effective_reset()
                if role != "program" and name in cooling
                else None,
            )
            for (name, role, _), reading in zip(asked, readings, strict=True)
        ],
        key=_key_spend(database, now=now()),
    )


def _signed_in_with(database: sqlite3.Connection, name: SubscriptionName) -> ClaudeSignIn:
    if name == "claude":
        return claude_subscription.signed_in_with(database)
    return codex_subscription.signed_in_with(database)


def _key_spend(database: sqlite3.Connection, *, now: float) -> KeySpendView | None:
    own = model_keys.saved(database)
    if own is None or own.server is not None:
        return None
    spent = spend_limits.snapshot(database, now=now)
    return KeySpendView(
        shown=PROVIDERS[own.provider].shown,
        today_usd=spent.daily_spent_usd,
        daily_cap_usd=spent.daily_cap_usd,
    )


USAGE_ANSWERS: tuple[MethodAnswer, ...] = (
    rpc(
        "model_key.usage",
        usage,
        (
            "How much of each connected plan is used, as its own program says it with no turn"
            " spent, at most a minute old; `programs` adds the plan a coding program on the"
            " engine's computer is signed in to. And what the user's own key spent in the last day."
        ),
    ),
)
