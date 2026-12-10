"""Dedicated ambient Decision model providers and config persistence (`decision:` in config.yaml).

Supports:
- `off`: no separate decision filter; app triggers go straight to the Language model.
- `llm`: filter noisy events with the profile's existing Language model.
- `auto`: automatic default (TypeSafe Jev when keyed, otherwise the Language model).
- Dedicated providers (`openai`, `anthropic`, `perplexity`, `openrouter`, `gemini`, `deepseek`,
  `typesafe`, `local`): fast/cheap models chosen in Settings › Models › Decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast
from urllib.parse import urlsplit

from atlas import config, provider_keys

type DedicatedProviderId = Literal[
    "openai",
    "anthropic",
    "perplexity",
    "openrouter",
    "gemini",
    "deepseek",
    "typesafe",
    "local",
]
type _DecisionWire = Literal["openai-chat", "anthropic", "gemini", "typesafe"]


@dataclass(frozen=True)
class DecisionProviderSpec:
    """Metadata for one dedicated Decision model provider."""

    id: DedicatedProviderId
    name: str
    badge: str
    wire: _DecisionWire
    key: str
    base_url: str | None
    models: tuple[str, ...]
    keys_at: str | None = None
    is_local: bool = False
    language_provider_id: str | None = None

    @property
    def default_model(self) -> str:
        return self.models[0]


PROVIDERS: tuple[DecisionProviderSpec, ...] = (
    DecisionProviderSpec(
        id="openai",
        name="OpenAI",
        badge="Fast & cheap",
        wire="openai-chat",
        key="OPENAI_API_KEY",
        base_url="https://api.openai.com/v1",
        models=("gpt-5-mini", "gpt-4o-mini", "gpt-4.1-mini"),
        keys_at="https://platform.openai.com/api-keys",
        language_provider_id="openai",
    ),
    DecisionProviderSpec(
        id="anthropic",
        name="Anthropic",
        badge="Fast & cheap",
        wire="anthropic",
        key="ANTHROPIC_API_KEY",
        base_url="https://api.anthropic.com",
        models=("claude-haiku-4-5", "claude-sonnet-4-5"),
        keys_at="https://console.anthropic.com/settings/keys",
        language_provider_id="anthropic",
    ),
    DecisionProviderSpec(
        id="perplexity",
        name="Perplexity",
        badge="Web-aware",
        wire="openai-chat",
        key="PERPLEXITY_API_KEY",
        base_url="https://api.perplexity.ai",
        models=("sonar", "sonar-pro"),
        keys_at="https://www.perplexity.ai/settings/api",
    ),
    DecisionProviderSpec(
        id="openrouter",
        name="OpenRouter",
        badge="Any model",
        wire="openai-chat",
        key="OPENROUTER_API_KEY",
        base_url="https://openrouter.ai/api/v1",
        models=(
            "openai/gpt-4o-mini",
            "google/gemini-2.5-flash-lite",
            "meta-llama/llama-3.3-70b-instruct",
        ),
        keys_at="https://openrouter.ai/keys",
        language_provider_id="openrouter",
    ),
    DecisionProviderSpec(
        id="gemini",
        name="Google Gemini",
        badge="Ultra-low cost",
        wire="gemini",
        key="GEMINI_API_KEY",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        models=("gemini-2.5-flash-lite", "gemini-2.5-flash"),
        keys_at="https://aistudio.google.com/apikey",
        language_provider_id="gemini",
    ),
    DecisionProviderSpec(
        id="deepseek",
        name="DeepSeek",
        badge="Low cost",
        wire="openai-chat",
        key="DEEPSEEK_API_KEY",
        base_url="https://api.deepseek.com/v1",
        models=("deepseek-chat",),
        keys_at="https://platform.deepseek.com/api_keys",
        language_provider_id="deepseek",
    ),
    DecisionProviderSpec(
        id="typesafe",
        name="TypeSafe Jev",
        badge="Specialized classifier",
        wire="typesafe",
        key="TYPESAFE_API_KEY",
        base_url="https://api.typesafe.ai/v1/systemone",
        models=("jev-latest",),
        keys_at="https://docs.typesafe.ai",
    ),
    DecisionProviderSpec(
        id="local",
        name="Local server (Ollama / LM Studio)",
        badge="Free · private",
        wire="openai-chat",
        key="",
        base_url=None,
        models=("qwen3:4b", "llama3.2:3b", "ministral-3:3b"),
        is_local=True,
        language_provider_id="model-server",
    ),
)

_BY_ID: dict[str, DecisionProviderSpec] = {spec.id: spec for spec in PROVIDERS}


def spec_of(provider_id: str) -> DecisionProviderSpec | None:
    """Return the `DecisionProviderSpec` for a dedicated provider id, or None."""
    return _BY_ID.get(provider_id)


def valid_local_url(raw: str | None) -> str | None:
    """Normalize an OpenAI-compatible local server base URL (`http://` or `https://`)."""
    if not raw:
        return None
    trimmed = raw.strip().rstrip("/")
    parsed = urlsplit(trimmed)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        return None
    return trimmed


def key_for(spec: DecisionProviderSpec) -> str | None:
    """API key for `spec` from the profile key file or environment; None when local or unset."""
    if not spec.key:
        return None
    return provider_keys.value(spec.key)


def save_choice(
    provider: config.DecisionProvider,
    *,
    model: str | None = None,
    base_url: str | None = None,
) -> config.DecisionModel:
    """Persist `decision:` in profile `config.yaml`, preserving thresholds and timeouts."""
    normalized = str(provider).strip().lower()
    if normalized not in config.DECISION_PROVIDERS:
        raise ValueError(f"Unknown decision.provider {provider!r}.")
    raw = config.setting("decision")
    existing: dict[str, object] = (
        dict(cast(dict[str, object], raw)) if isinstance(raw, dict) else {}
    )
    existing["provider"] = normalized
    spec = spec_of(normalized)
    if spec is None:
        existing.pop("base_url", None)
        if model is not None and model.strip():
            existing["model"] = model.strip()
        elif normalized in {"off", "llm", "auto"}:
            existing.pop("model", None)
    else:
        chosen_model = (model or "").strip() or spec.default_model
        if len(chosen_model) > 200 or any(ch.isspace() for ch in chosen_model):
            raise ValueError("Model id must be a single non-empty identifier.")
        existing["model"] = chosen_model
        if spec.is_local:
            clean_url = valid_local_url(base_url)
            if clean_url is None:
                raise ValueError(
                    "Enter a valid http:// or https:// base URL for your local server "
                    "(for example http://127.0.0.1:11434/v1)."
                )
            existing["base_url"] = clean_url
        else:
            existing.pop("base_url", None)
    config.save_value("decision", existing)
    return config.decision_model()
