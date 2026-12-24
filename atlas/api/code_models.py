"""Build the list of models available for 1-click mid-task switching in Atlas Code
(`code_session.models`), combining connected $0 subscriptions, saved user API keys,
configured engine API keys, and the profile default."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable

from atlas import config, config_coding_agents
from atlas.api.contracts.code_sessions import (
    CodeModelChoice,
    CodeModelFamily,
    CodeModelSource,
    CodeSessionModelsResult,
    CodeSubscriptionCapability,
)
from atlas.coding_agent_kinds import ANTIGRAVITY
from atlas.harness import codex_program, gemini_usage, subscription_waterfall
from atlas.harness.code_advisor_pairing import (
    connected_subscription_records,
    effective_writer_model,
    model_family,
    suggest_fusion_advisor,
)
from atlas.harness.code_program_limits import takes_model
from atlas.model_providers import PROVIDERS, ProviderName
from atlas.store import code_sessions, model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.code_sessions import DEFAULT_CODE_HARNESS
from atlas.store.model_keys import SubscriptionName

_FRIENDLY_LABELS: dict[str, str] = {
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-haiku-5-5": "Claude Haiku 5.5",
    "anthropic/claude-opus-5.5": "Claude Opus 5.5",
    "anthropic/claude-sonnet-5.5": "Claude Sonnet 5.5",
    "gpt-6-luna": "GPT-6 Luna",
    "gpt-5.6-luna": "GPT-5.6 Luna",
    "gpt-5.4": "GPT-5.4",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen",
    "gemini-3.8-flash": "Gemini 3.8 Flash",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash Lite",
    "gemini-3.1-pro": "Gemini 3.1 Pro",
    "deepseek-flash": f"{PROVIDERS['deepseek'].shown} Flash",
    "deepseek-v4-pro": f"{PROVIDERS['deepseek'].shown} V4 Pro",
    "kimi-k3.1-pro": "Kimi K3.1 Pro",
    "kimi-k3.1-pro-highspeed": "Kimi K3.1 Pro Fast",
    "kimi-k3": "Kimi K3",
}

_ENV_PROVIDERS: tuple[tuple[str, ProviderName], ...] = (
    ("ANTHROPIC_API_KEY", "anthropic"),
    ("OPENAI_API_KEY", "openai"),
    ("GEMINI_API_KEY", "gemini"),
    ("MOONSHOT_API_KEY", "kimi"),
    ("DEEPSEEK_API_KEY", "deepseek"),
)


def _friendly_model_label(model_id: str) -> str:
    """Return a clean human-readable label for a known model id, else the id itself."""
    cleaned = model_id.strip()
    return _FRIENDLY_LABELS.get(cleaned.lower(), cleaned)


def _family_of(model_id: str) -> CodeModelFamily:
    family = model_family(model_id)
    if family in ("claude", "openai", "gemini", "deepseek", "kimi"):
        return family
    return "other"


class _CatalogBuilder:
    """Deduplicating accumulator for selectable Atlas Code models."""

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self.items: list[CodeModelChoice] = []

    def add(self, model_id: str, source: CodeModelSource, source_label: str) -> None:
        cleaned = model_id.strip()
        if not cleaned:
            return
        key = cleaned.lower()
        if key in self._seen:
            return
        self._seen.add(key)
        self.items.append(
            CodeModelChoice(
                id=cleaned,
                label=_friendly_model_label(cleaned),
                family=_family_of(cleaned),
                source=source,
                source_label=source_label,
            )
        )


def _subscription_label(name: SubscriptionName, *, cooling_down: bool) -> str:
    base = "Claude plan" if name == "claude" else "ChatGPT plan"
    return f"{base} (cooling down)" if cooling_down else base


def _add_subscriptions(
    builder: _CatalogBuilder,
    database: sqlite3.Connection,
    *,
    cooling: set[SubscriptionName],
) -> None:
    records = connected_subscription_records(database)
    records_by_name = {record.name: record for record in records}
    ordered: list[SubscriptionName] = list(subscription_waterfall.connected_subscriptions(database))
    for record in records:
        if record.name not in ordered:
            ordered.append(record.name)
    for name in ordered:
        record = records_by_name.get(name)
        label = _subscription_label(name, cooling_down=name in cooling)
        if name == "claude":
            if record is not None and record.model:
                builder.add(record.model, "subscription_claude", label)
            for model_id in PROVIDERS["anthropic"].models:
                builder.add(model_id, "subscription_claude", label)
        else:
            chosen_model = record.model if record is not None else None
            builder.add(codex_program.model(chosen_model), "subscription_chatgpt", label)
            for model_id in PROVIDERS["openai"].models:
                builder.add(model_id, "subscription_chatgpt", label)


def _add_antigravity_gemini_models(builder: _CatalogBuilder) -> None:
    for model_id in PROVIDERS["gemini"].models:
        builder.add(model_id, "subscription_gemini", "Gemini plan (Antigravity)")


def _subscription_views(
    database: sqlite3.Connection, *, now: float
) -> list[CodeSubscriptionCapability]:
    return [
        CodeSubscriptionCapability(
            name=cap.name,
            role=cap.role or "program",
            cli_available=cap.cli_available,
            native_harness=cap.native_harness,
            external_harness=cap.external_harness,
            cooling_down=cap.cooling_down,
            resets_at=cap.resets_at,
            active_fallback=cap.active_fallback,
        )
        for cap in subscription_waterfall.subscription_capabilities(database, now=now)
    ]


def _add_saved_keys(builder: _CatalogBuilder, database: sqlite3.Connection) -> None:
    for saved in (model_keys.saved(database), model_keys.saved_background(database)):
        if saved is None or saved.refused_at is not None:
            continue
        provider = PROVIDERS.get(saved.provider)
        label = f"{provider.shown} key" if provider is not None else "Saved key"
        builder.add(saved.model, "saved_key", label)
        if provider is not None:
            for model_id in provider.models:
                builder.add(model_id, "saved_key", label)


def _add_env_keys(
    builder: _CatalogBuilder,
    secret_lookup: Callable[[str], str | None],
) -> None:
    for env_key, provider_name in _ENV_PROVIDERS:
        if not (secret_lookup(env_key) or "").strip():
            continue
        provider = PROVIDERS[provider_name]
        label = f"{provider.shown} API"
        for model_id in provider.models:
            builder.add(model_id, "api_key", label)


def list_code_models(
    database: sqlite3.Connection,
    *,
    session_id: str | None = None,
    secret_lookup: Callable[[str], str | None] | None = None,
    now: float | None = None,
) -> CodeSessionModelsResult:
    """List selectable models for an Atlas Code session from connected subscriptions, saved keys,
    configured API keys, and the profile default."""
    current_now = (
        now if now is not None else time.time()  # noqa: TID251 - read-only cooldown snapshot when caller omits clock
    )
    lookup = secret_lookup or config.secret
    bound = code_sessions.get(database, session_id) if session_id else None
    harness = bound.harness if bound is not None else DEFAULT_CODE_HARNESS
    cooling = set(waterfall_store.active_cooldowns(database, now=current_now))
    agy_installed = gemini_usage.installed()
    builder = _CatalogBuilder()
    _add_subscriptions(builder, database, cooling=cooling)
    if harness == ANTIGRAVITY and agy_installed:
        _add_antigravity_gemini_models(builder)
    _add_saved_keys(builder, database)
    _add_env_keys(builder, lookup)

    default_model = effective_writer_model(database, None) or config.language_model().model
    builder.add(default_model, "profile_default", "Profile default")
    profile_model = config.language_model().model
    if profile_model:
        builder.add(profile_model, "profile_default", "Profile default")

    default_key = default_model.strip().lower()
    default_label = _friendly_model_label(default_model)
    default_source_label = "Profile default"
    final_models: list[CodeModelChoice] = []
    for item in builder.items:
        is_default = item.id.lower() == default_key
        if is_default:
            default_label = item.label
            default_source_label = item.source_label
        final_models.append(item.model_copy(update={"is_default": is_default}))

    writer_override = bound.model_override if bound is not None else None
    suggested = (
        suggest_fusion_advisor(
            database,
            writer_model=writer_override,
            harness=harness,
            secret_lookup=lambda key: lookup(key) or "",
        ).model
        or ""
    )

    program = config_coding_agents.resolve_code_harness(harness)
    if program is not None and program.id != DEFAULT_CODE_HARNESS:
        # Another program starts on its own model, and runs only those it has.
        default_model = ""
        default_source_label = (
            "Gemini plan (Antigravity)" if harness == ANTIGRAVITY and agy_installed else ""
        )
        default_label = f"{program.name}'s own"
        final_models = [
            item.model_copy(update={"is_default": False})
            for item in final_models
            if takes_model(harness, item.id)
        ]

    return CodeSessionModelsResult(
        default_model=default_model,
        default_label=default_label,
        default_source_label=default_source_label,
        suggested_advisor_model=suggested,
        models=final_models,
        subscriptions=_subscription_views(database, now=current_now),
    )
