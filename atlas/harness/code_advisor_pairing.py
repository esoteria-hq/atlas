"""Smart cross-family Fusion Pairing resolver for `CodeAdvisor`.

Selects the strongest available reviewer model from a *different* model family than the active
writer whenever multiple providers, subscriptions, or API keys are configured, falling back cleanly
to the configured reviewer or profile model when only one provider is available."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from atlas import config
from atlas.harness import subscription_choice
from atlas.store import model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.code_sessions import AUTO_ADVISOR_MODEL

type ModelFamily = Literal["claude", "openai", "gemini", "deepseek", "kimi", "other"]

_STRONG_CRITIC_BY_KEY: tuple[tuple[str, str], ...] = (
    ("ANTHROPIC_API_KEY", "claude-opus-5-5"),
    ("OPENAI_API_KEY", "gpt-6-luna"),
    ("GEMINI_API_KEY", "gemini-3.1-pro"),
    ("MOONSHOT_API_KEY", "kimi-k3.1-pro"),
    ("DEEPSEEK_API_KEY", "deepseek-flash"),
)

_FAMILY_SECRET_KEY: dict[ModelFamily, str] = {
    "claude": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "kimi": "MOONSHOT_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
}

_SUBSCRIPTION_FAMILY: dict[model_keys.SubscriptionName, ModelFamily] = {
    "claude": "claude",
    "chatgpt": "openai",
}

_PROVIDER_CRITIC_DEFAULT: dict[str, str] = {
    "anthropic": "claude-opus-5-5",
    "openrouter": "anthropic/claude-opus-5.5",
    "openai": "gpt-6-luna",
    "gemini": "gemini-4-hydrogen",
    "kimi": "kimi-k3.1-pro",
    "deepseek": "deepseek-v4-pro",
}

_SUBSCRIPTION_CRITIC_DEFAULT: dict[str, str] = {
    "claude": "claude-opus-5-5",
    "chatgpt": "gpt-6-luna",
}

_HARNESS_DEFAULT_WRITER: dict[str, str] = {
    "claude_code": "claude-opus-5-5",
    "codex": "gpt-6-luna",
    "antigravity": "gemini-4-hydrogen",
}

# Preferred critic family ranking per writer family: cross-family frontier critics come first so
# writer and critic do not share the same blind spots.
_FAMILY_PRIORITY: dict[ModelFamily, tuple[ModelFamily, ...]] = {
    "gemini": ("claude", "openai", "kimi", "deepseek", "other"),
    "openai": ("claude", "gemini", "kimi", "deepseek", "other"),
    "deepseek": ("claude", "openai", "gemini", "kimi", "other"),
    "kimi": ("claude", "openai", "gemini", "deepseek", "other"),
    "claude": ("openai", "gemini", "kimi", "deepseek", "other"),
    "other": ("claude", "openai", "gemini", "kimi", "deepseek"),
}


@dataclass(frozen=True)
class FusionCandidate:
    """One available critic model discovered from profile config, subscriptions, or keys."""

    model: str
    family: ModelFamily
    source: str


@dataclass(frozen=True)
class ResolvedFusionAdvisor:
    """Resolved reviewer target for an Atlas Code session."""

    model: str | None
    family: ModelFamily
    cross_family: bool
    source: str
    auto_selected: bool


_PREFIX_FAMILIES: tuple[tuple[str, ModelFamily], ...] = (
    ("anthropic", "claude"),
    ("openai", "openai"),
    ("google", "gemini"),
    ("deepseek", "deepseek"),
    ("moonshot", "kimi"),
)

_TOKEN_FAMILIES: tuple[tuple[tuple[str, ...], ModelFamily], ...] = (
    (("claude", "opus", "sonnet", "haiku"), "claude"),
    (("gemini",), "gemini"),
    (("deepseek",), "deepseek"),
    (("kimi", "moonshot"), "kimi"),
)

_OPENAI_PREFIXES: tuple[str, ...] = ("gpt-", "gpt5", "gpt6", "o1", "o3", "o4", "codex")


def _match_token_family(text: str) -> ModelFamily:
    for tokens, family in _TOKEN_FAMILIES:
        if any(token in text for token in tokens):
            return family
    if text.startswith(_OPENAI_PREFIXES):
        return "openai"
    return "other"


def model_family(model: str | None) -> ModelFamily:
    """Classify a model id into its provider/architecture family."""
    if not model:
        return "other"
    lowered = model.strip().lower()
    if "/" in lowered:
        prefix, _, tail = lowered.partition("/")
        for key, family in _PREFIX_FAMILIES:
            if key in prefix:
                return family
        return _match_token_family(tail)
    return _match_token_family(lowered)


def _add_candidate(
    items: list[FusionCandidate], seen: set[str], model: str | None, source: str
) -> None:
    cleaned = (model or "").strip()
    if not cleaned or cleaned.lower() == AUTO_ADVISOR_MODEL:
        return
    key = cleaned.lower()
    if key in seen:
        return
    seen.add(key)
    items.append(FusionCandidate(model=cleaned, family=model_family(cleaned), source=source))


def connected_subscription_records(
    connection: sqlite3.Connection,
) -> tuple[model_keys.Subscription, ...]:
    """All connected $0 subscriptions on this profile (primary first, then optional backup)."""
    records: list[model_keys.Subscription] = []
    seen: set[str] = set()
    for sub in (model_keys.subscription(connection), waterfall_store.backup(connection)):
        if sub is not None and sub.name not in seen:
            seen.add(sub.name)
            records.append(sub)
    return tuple(records)


def _connected_subscription_entries(
    connection: sqlite3.Connection,
) -> tuple[tuple[model_keys.SubscriptionName, str | None], ...]:
    """Connected $0 subscriptions (config.yaml first, then primary and backup DB records)."""
    records = connected_subscription_records(connection)
    by_name = {sub.name: sub for sub in records}
    ordered: list[model_keys.SubscriptionName] = []
    if (configured := subscription_choice.in_config()) is not None:
        ordered.append(configured)
    for sub in records:
        if sub.name not in ordered:
            ordered.append(sub.name)
    return tuple((name, by_name[name].model if name in by_name else None) for name in ordered)


def effective_writer_model(
    connection: sqlite3.Connection,
    writer_model: str | None = None,
    harness: str | None = None,
) -> str:
    """Resolve the active writer model across session override, external harness default,
    primary subscription, saved key, or profile default."""
    if writer_model and writer_model.strip():
        return writer_model.strip()
    if harness and (harness_default := _HARNESS_DEFAULT_WRITER.get(harness.strip())):
        return harness_default
    for name, chosen_model in _connected_subscription_entries(connection):
        if chosen_model and chosen_model.strip():
            return chosen_model.strip()
        if fallback := _SUBSCRIPTION_CRITIC_DEFAULT.get(name):
            return fallback
    saved = model_keys.saved(connection)
    if saved is not None and saved.refused_at is None and saved.model.strip():
        return saved.model.strip()
    return config.language_model().model


def _saved_key_backs(saved: model_keys.OwnKey | None, model: str, fam: ModelFamily) -> bool:
    if saved is None or saved.refused_at is not None:
        return False
    if saved.model.strip().lower() == model.strip().lower():
        return True
    if saved.provider == "openrouter" and "/" in model:
        return True
    return model_family(_PROVIDER_CRITIC_DEFAULT.get(saved.provider, saved.model)) == fam


def _is_model_backed(
    connection: sqlite3.Connection,
    model: str,
    secret_lookup: Callable[[str], str | None],
) -> bool:
    fam = model_family(model)
    for sub_name, _ in _connected_subscription_entries(connection):
        if _SUBSCRIPTION_FAMILY.get(sub_name) == fam:
            return True
    if _saved_key_backs(model_keys.saved(connection), model, fam):
        return True
    if _saved_key_backs(model_keys.saved_background(connection), model, fam):
        return True
    env_key = _FAMILY_SECRET_KEY.get(fam)
    if env_key and (secret_lookup(env_key) or "").strip():
        return True
    return "/" in model and bool((secret_lookup("OPENROUTER_API_KEY") or "").strip())


def _add_saved_key_candidates(
    items: list[FusionCandidate],
    seen: set[str],
    connection: sqlite3.Connection,
) -> None:
    saved = model_keys.saved(connection)
    if saved is not None and saved.refused_at is None:
        preferred = _PROVIDER_CRITIC_DEFAULT.get(saved.provider, saved.model)
        _add_candidate(items, seen, preferred, f"saved_key:{saved.provider}")
        _add_candidate(items, seen, saved.model, f"saved_key:{saved.provider}")

    saved_bg = model_keys.saved_background(connection)
    if saved_bg is not None and saved_bg.refused_at is None:
        _add_candidate(items, seen, saved_bg.model, f"background_key:{saved_bg.provider}")


def _available_critic_candidates(
    connection: sqlite3.Connection,
    *,
    secret_lookup: Callable[[str], str | None] = config.secret,
    configured_reviewer: str | None = None,
    profile_model: str | None = None,
) -> tuple[FusionCandidate, ...]:
    """Collect critic candidates backed by active subscriptions, saved keys, or engine secrets."""
    items: list[FusionCandidate] = []
    seen: set[str] = set()

    reviewer_backed = bool(
        configured_reviewer and _is_model_backed(connection, configured_reviewer, secret_lookup)
    )
    if configured_reviewer and reviewer_backed:
        _add_candidate(items, seen, configured_reviewer, "reviewer_config")

    for name, chosen_model in _connected_subscription_entries(connection):
        _add_candidate(items, seen, chosen_model, f"subscription:{name}")
        _add_candidate(items, seen, _SUBSCRIPTION_CRITIC_DEFAULT.get(name), f"subscription:{name}")

    _add_saved_key_candidates(items, seen, connection)

    for env_key, model_name in _STRONG_CRITIC_BY_KEY:
        if (secret_lookup(env_key) or "").strip():
            _add_candidate(items, seen, model_name, f"secret:{env_key}")

    if configured_reviewer and not reviewer_backed:
        _add_candidate(items, seen, configured_reviewer, "profile_default")
    _add_candidate(items, seen, profile_model, "profile_default")

    return tuple(items)


def _pick_cross_family(
    candidates: Sequence[FusionCandidate],
    writer_fam: ModelFamily,
) -> FusionCandidate | None:
    priority = _FAMILY_PRIORITY.get(writer_fam, _FAMILY_PRIORITY["other"])
    for fam in priority:
        if fam == writer_fam:
            continue
        for candidate in candidates:
            if candidate.family == fam:
                return candidate
    return None


def pick_fusion_candidate(
    writer_model: str | None,
    candidates: Sequence[FusionCandidate],
) -> ResolvedFusionAdvisor:
    """Choose the highest-priority backed cross-family critic, else best available backed critic,
    falling back to unbacked `profile_default` only when no backed candidate exists."""
    writer_fam = model_family(writer_model)
    writer_norm = (writer_model or "").strip().lower()
    backed = [c for c in candidates if c.source != "profile_default"]
    pool = backed if backed else list(candidates)

    if cross := _pick_cross_family(pool, writer_fam):
        return ResolvedFusionAdvisor(
            model=cross.model,
            family=cross.family,
            cross_family=True,
            source=cross.source,
            auto_selected=True,
        )

    for candidate in pool:
        if candidate.model.lower() != writer_norm:
            return ResolvedFusionAdvisor(
                model=candidate.model,
                family=candidate.family,
                cross_family=candidate.family != writer_fam,
                source=candidate.source,
                auto_selected=True,
            )

    if pool:
        first = pool[0]
        return ResolvedFusionAdvisor(
            model=first.model,
            family=first.family,
            cross_family=first.family != writer_fam,
            source=first.source,
            auto_selected=True,
        )

    return ResolvedFusionAdvisor(
        model=writer_model.strip() if writer_model and writer_model.strip() else None,
        family=writer_fam,
        cross_family=False,
        source="fallback",
        auto_selected=True,
    )


def suggest_fusion_advisor(
    connection: sqlite3.Connection,
    *,
    writer_model: str | None = None,
    harness: str | None = None,
    secret_lookup: Callable[[str], str | None] = config.secret,
) -> ResolvedFusionAdvisor:
    """Compute the suggested smart Fusion critic for `writer_model` on this profile."""
    lm = config.language_model()
    effective_writer = effective_writer_model(connection, writer_model, harness=harness)
    reviewer_cfg = config.reviewer_model()
    candidates = _available_critic_candidates(
        connection,
        secret_lookup=secret_lookup,
        configured_reviewer=reviewer_cfg.model if reviewer_cfg.model != lm.model else None,
        profile_model=lm.model,
    )
    return pick_fusion_candidate(effective_writer, candidates)


def resolve_advisor_target(
    connection: sqlite3.Connection,
    configured_advisor: str | None,
    *,
    writer_model: str | None = None,
    harness: str | None = None,
    secret_lookup: Callable[[str], str | None] = config.secret,
) -> ResolvedFusionAdvisor:
    """Resolve `code_sessions.advisor_model` (`None`, `'auto'`, or explicit model id)."""
    cleaned = (configured_advisor or "").strip()
    effective_writer = effective_writer_model(connection, writer_model, harness=harness)
    writer_fam = model_family(effective_writer)
    if not cleaned:
        return ResolvedFusionAdvisor(
            model=None,
            family="other",
            cross_family=False,
            source="off",
            auto_selected=False,
        )
    if cleaned.lower() == AUTO_ADVISOR_MODEL:
        return suggest_fusion_advisor(
            connection,
            writer_model=effective_writer,
            harness=harness,
            secret_lookup=secret_lookup,
        )
    fam = model_family(cleaned)
    return ResolvedFusionAdvisor(
        model=cleaned,
        family=fam,
        cross_family=bool(effective_writer) and fam != writer_fam,
        source="explicit",
        auto_selected=False,
    )
