"""Subscription fallback waterfall RPC handlers and view builders."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.model_key import (
    ModelKeyApprovePaidFallbackParams,
    ModelKeyRevokePaidFallbackParams,
    ModelKeySetAtLimitParams,
    ModelKeySwapSubscriptionsParams,
    ModelKeyView,
    PaidFallbackView,
    SubscriptionFallbackView,
    SubscriptionRole,
    SubscriptionView,
    SubscriptionWaterfallView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import MethodAnswer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.config_supplies import at_plan_limit
from atlas.harness import (
    codex_program,
    plan_usage,
    subscription_choice,
    subscription_waterfall,
    who_answers,
)
from atlas.store import model_holds, model_keys, plan_limit_waits
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import KeyRefused
from atlas.store.subscription_waterfall import SubscriptionSpec
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    import sqlite3

    from atlas.api.ws import RpcConnection


def waterfall_view(database: sqlite3.Connection, *, now: float) -> SubscriptionWaterfallView:
    """Build the composite waterfall status view for `model_key.get`."""
    saved = waterfall_store.backup(database)
    backup = (
        SubscriptionView(
            name=saved.name,
            since=saved.chosen_at,
            sign_in=saved.sign_in,
            in_config=False,
            note=codex_program.version_note(saved.version) if saved.name == "chatgpt" else None,
            model=saved.model,
        )
        if saved is not None
        else None
    )
    active = subscription_waterfall.active_fallback(database, now=now)
    active_view = (
        SubscriptionFallbackView(
            primary=active.primary, active=active.active, resets_at=active.resets_at
        )
        if active is not None
        else None
    )
    approved = waterfall_store.active_paid_fallback(database, now=now)
    own = model_keys.saved(database)
    paid_view = (
        PaidFallbackView(approved_until=approved.until_at, provider=own.provider, model=own.model)
        if approved is not None and own is not None and own.refused_at is None
        else None
    )
    limited_until = (
        subscription_waterfall.earliest_reset(database, now=now)
        if subscription_waterfall.all_limited(database, now=now)
        else None
    )
    return SubscriptionWaterfallView(
        backup=backup,
        active_fallback=active_view,
        paid_fallback=paid_view,
        limited_until=limited_until,
        at_limit=at_plan_limit(),
    )


def save_subscription_for_role(
    database: sqlite3.Connection,
    role: SubscriptionRole,
    spec: SubscriptionSpec,
    *,
    now: float,
) -> None:
    """Persist a checked subscription as either primary or backup."""
    try:
        if role == "backup":
            waterfall_store.save_backup(database, spec, now=now)
        else:
            model_keys.choose_subscription(
                database,
                spec.name,
                spec.token,
                sign_in=spec.sign_in,
                version=spec.version,
                model=spec.model,
                now=now,
            )
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


_SUBSCRIPTION_LIMIT_CAUSES = frozenset(
    {"chatgpt plan limit", "claude plan limit", "subscription plan limit"}
)


def _limited_subscription_labels(database: sqlite3.Connection, *, now: float) -> set[str]:
    """Labels (`ChatGPT`, `Claude`) of connected subscriptions still blocking waits at `now`; empty
    when no subscription is active or an uncooled subscription can serve."""
    connected = subscription_waterfall.connected_subscriptions(database)
    if not connected or subscription_waterfall.ordered_subscriptions(database, now=now):
        return set()
    cooldowns = waterfall_store.active_cooldowns(database, now=now)
    return {who_answers.PLAN_LABEL[name] for name in connected if name in cooldowns}


def clear_holds(connection: RpcConnection) -> None:
    """Clear model holds after a model-key or subscription change, preserving active subscription
    `plan_limit` holds and waits while still releasing `model` holds and non-subscription waits."""
    connection.agent.warm_chats.evict_all()
    plan_usage.forget_readings()
    now = connection.accounts.clock().timestamp()
    database = connection.database
    limited = _limited_subscription_labels(database, now=now)
    if not limited:
        model_holds.works(database, now=now, release_plan_limit=True)
        return
    kept = plan_limit_waits.waiting_on(database, limited)
    found = model_holds.problem(database)
    if (
        found is not None
        and found.kind == "plan_limit"
        and found.cause in _SUBSCRIPTION_LIMIT_CAUSES
    ):
        model_holds.release_held(database, now=now)
        model_holds.release_plan_limit_waits(database, now=now, keep=kept)
        return
    model_holds.works(database, now=now, release_plan_limit=True, keep=kept)


def make_answers(
    view_of: Callable[[RpcConnection], ModelKeyView],
) -> tuple[MethodAnswer, ...]:
    """Build RPC registrations for subscription waterfall operations."""

    async def swap_subscriptions(
        connection: RpcConnection, _: ModelKeySwapSubscriptionsParams
    ) -> ModelKeyView:
        if subscription_choice.in_config() is not None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Remove the model line from config.yaml before swapping subscriptions.",
            )
        now = connection.accounts.clock().timestamp()
        if waterfall_store.swap(connection.database, now=now) is None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Connect both Claude and ChatGPT subscriptions before swapping them.",
            )
        clear_holds(connection)
        return view_of(connection)

    async def approve_paid_fallback(
        connection: RpcConnection, params: ModelKeyApprovePaidFallbackParams
    ) -> ModelKeyView:
        database = connection.database
        now = connection.accounts.clock().timestamp()
        own = model_keys.saved(database)
        if own is None or own.refused_at is not None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Save a working API key in Settings › Models before using paid fallback.",
            )
        until = subscription_waterfall.earliest_reset(database, now=now) or (
            now + waterfall_store.DEFAULT_COOLDOWN_SECONDS
        )
        waterfall_store.approve_paid_fallback(database, now=now, until_at=until)
        others = plan_limit_waits.chats(database) - {params.task_id} if params.task_id else ()
        model_holds.works(database, now=now, release_plan_limit=True, keep=others)
        connection.agent.warm_chats.evict_all()
        return view_of(connection)

    async def set_at_limit(
        connection: RpcConnection, params: ModelKeySetAtLimitParams
    ) -> ModelKeyView:
        config.save_value("at_plan_limit", params.at_limit)
        now = connection.accounts.clock().timestamp()
        plans = who_answers.PLAN_LABEL.values()
        plan_limit_waits.choice_made(connection.database, params.at_limit, plans, now=now)
        return view_of(connection)

    async def revoke_paid_fallback(
        connection: RpcConnection, _: ModelKeyRevokePaidFallbackParams
    ) -> ModelKeyView:
        waterfall_store.clear_paid_fallback(connection.database)
        return view_of(connection)

    return (
        rpc(
            "model_key.set_at_limit",
            set_at_limit,
            "Choose what Atlas does when the plan its work runs on is used up.",
        ),
        rpc(
            "model_key.swap_subscriptions",
            swap_subscriptions,
            "Swap the primary and backup subscriptions so the backup becomes primary.",
        ),
        rpc(
            "model_key.approve_paid_fallback",
            approve_paid_fallback,
            (
                "Explicitly allow Atlas to use the saved paid API key while connected $0"
                " subscriptions are at their usage limits, until the earliest limit resets."
            ),
        ),
        rpc(
            "model_key.revoke_paid_fallback",
            revoke_paid_fallback,
            "Stop using the saved paid API key as a fallback for limited subscriptions.",
        ),
    )
