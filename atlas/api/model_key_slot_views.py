"""View builders for the Background and Subagent model/effort slots in Settings › Language."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.model_key import (
    BackgroundInheritView,
    BackgroundModelView,
    BackgroundProviderView,
    BackgroundSubscriptionView,
    ModelProviderName,
    SubagentInheritView,
    SubagentModelView,
    SubagentProviderView,
    SubagentSubscriptionView,
)
from atlas.harness import model_server, own_model, subscription_choice
from atlas.model_providers import provider
from atlas.store import model_keys

if TYPE_CHECKING:
    import sqlite3


def _primary_target(database: sqlite3.Connection) -> tuple[str | None, ModelProviderName | None]:
    on = subscription_choice.chosen(database)
    if on is not None:
        chosen = model_keys.subscription(database)
        return (chosen.model if chosen and chosen.name == on else None), None
    own = model_keys.saved(database)
    if own is not None and own.refused_at is None:
        return own.model, own.provider
    return config.language_model().model, None


def background_view(database: sqlite3.Connection) -> BackgroundModelView:
    """Build the Background slot view for `model_key.get`."""
    primary_model, primary_provider = _primary_target(database)
    default_effort = model_keys.default_slot_effort(
        "background_run", model=primary_model, provider_name=primary_provider
    )
    bg = model_keys.saved_background_setting(database)
    if bg is None:
        return BackgroundInheritView(effort=default_effort)
    if bg.mode == "inherit":
        return BackgroundInheritView(effort=bg.effort or default_effort, saved_at=bg.saved_at)
    if bg.mode == "subscription":
        slot_default = model_keys.default_slot_effort("background_run", model=bg.model)
        return BackgroundSubscriptionView(
            subscription=bg.subscription,
            model=bg.model,
            saved_at=bg.saved_at,
            effort=bg.effort or slot_default,
        )
    chosen = provider(bg.provider)
    slot_default = model_keys.default_slot_effort(
        "background_run", model=bg.model, provider_name=bg.provider
    )
    return BackgroundProviderView(
        provider=bg.provider,
        model=bg.model,
        saved_at=bg.saved_at,
        refused=own_model.refused_words(chosen) if chosen and bg.refused_at else None,
        address=bg.server.address if bg.server else None,
        notes=model_server.notes(bg.model, bg.server) if bg.server else [],
        effort=bg.effort or slot_default,
    )


def subagent_view(database: sqlite3.Connection) -> SubagentModelView:
    """Build the Subagent slot view for `model_key.get`."""
    primary_model, primary_provider = _primary_target(database)
    default_effort = model_keys.default_slot_effort(
        "subagent_run", model=primary_model, provider_name=primary_provider
    )
    sub = model_keys.saved_subagent(database)
    if sub is None:
        return SubagentInheritView(effort=default_effort)
    if sub.mode == "subscription":
        slot_default = model_keys.default_slot_effort("subagent_run", model=sub.model)
        return SubagentSubscriptionView(
            subscription=sub.subscription,
            model=sub.model,
            saved_at=sub.saved_at,
            effort=sub.effort or slot_default,
        )
    chosen = provider(sub.provider)
    slot_default = model_keys.default_slot_effort(
        "subagent_run", model=sub.model, provider_name=sub.provider
    )
    return SubagentProviderView(
        provider=sub.provider,
        model=sub.model,
        saved_at=sub.saved_at,
        refused=own_model.refused_words(chosen) if chosen and sub.refused_at else None,
        address=sub.server.address if sub.server else None,
        notes=model_server.notes(sub.model, sub.server) if sub.server else [],
        effort=sub.effort or slot_default,
    )
