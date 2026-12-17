"""Subscription fallback waterfall RPC handlers and view builders."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from pydantic import SecretStr

from atlas.api.contracts.model_key import (
    ModelKeyApprovePaidFallbackParams,
    ModelKeyRevokePaidFallbackParams,
    ModelKeySwapSubscriptionsParams,
    ModelKeyView,
    PaidFallbackView,
    SubscriptionFallbackView,
    SubscriptionRole,
    SubscriptionView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import MethodAnswer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness import codex_program, subscription_waterfall
from atlas.store import model_holds, model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import KeyRefused, SignInFolder, SubscriptionName
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    import sqlite3

    from atlas.api.ws import RpcConnection


def backup_subscription_view(database: sqlite3.Connection) -> SubscriptionView | None:
    """View for the optional backup subscription, or None when absent."""
    saved = waterfall_store.backup(database)
    if saved is None:
        return None
    note = codex_program.version_note(saved.version) if saved.name == "chatgpt" else None
    return SubscriptionView(
        name=saved.name,
        since=saved.chosen_at,
        sign_in=saved.sign_in,
        in_config=False,
        note=note,
        model=saved.model,
    )


def active_fallback_view(
    database: sqlite3.Connection, *, now: float
) -> SubscriptionFallbackView | None:
    """Active $0 subscription failover banner info, or None when primary is serving."""
    active = subscription_waterfall.active_fallback(database, now=now)
    if active is None:
        return None
    return SubscriptionFallbackView(
        primary=active.primary,
        active=active.active,
        resets_at=active.resets_at,
    )


def paid_fallback_view(database: sqlite3.Connection, *, now: float) -> PaidFallbackView | None:
    """Explicitly approved paid API-key fallback state, or None when inactive or expired."""
    approved = waterfall_store.active_paid_fallback(database, now=now)
    own = model_keys.saved(database)
    if approved is None or own is None or own.refused_at is not None:
        return None
    return PaidFallbackView(
        approved_until=approved.until_at,
        provider=own.provider,
        model=own.model,
    )


def subscriptions_limited_until(database: sqlite3.Connection, *, now: float) -> float | None:
    """Earliest reset timestamp when every connected $0 subscription is at its usage limit."""
    if not subscription_waterfall.all_limited(database, now=now):
        return None
    return subscription_waterfall.earliest_reset(database, now=now)


def save_subscription_for_role(
    database: sqlite3.Connection,
    *,
    role: SubscriptionRole,
    name: SubscriptionName,
    token: SecretStr | None = None,
    sign_in: SignInFolder | None = None,
    version: str | None = None,
    model: str | None = None,
    now: float,
) -> None:
    """Persist a checked subscription as either primary or backup."""
    try:
        if role == "backup":
            waterfall_store.save_backup(
                database,
                name,
                token,
                sign_in=sign_in,
                version=version,
                model=model,
                now=now,
            )
        else:
            model_keys.choose_subscription(
                database,
                name,
                token,
                sign_in=sign_in,
                version=version,
                model=model,
                now=now,
            )
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


def make_answers(
    view_of: Callable[[RpcConnection], ModelKeyView],
) -> tuple[MethodAnswer, ...]:
    """Build RPC registrations for subscription waterfall operations."""

    async def swap_subscriptions(
        connection: RpcConnection, _: ModelKeySwapSubscriptionsParams
    ) -> ModelKeyView:
        now = connection.accounts.clock().timestamp()
        if waterfall_store.swap(connection.database, now=now) is None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Connect both Claude and ChatGPT subscriptions before swapping them.",
            )
        model_holds.works(connection.database, now=now, release_plan_limit=True)
        return view_of(connection)

    async def approve_paid_fallback(
        connection: RpcConnection, _: ModelKeyApprovePaidFallbackParams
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
        model_holds.works(database, now=now, release_plan_limit=True)
        return view_of(connection)

    async def revoke_paid_fallback(
        connection: RpcConnection, _: ModelKeyRevokePaidFallbackParams
    ) -> ModelKeyView:
        waterfall_store.clear_paid_fallback(connection.database)
        return view_of(connection)

    return (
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
