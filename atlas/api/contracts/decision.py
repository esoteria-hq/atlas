"""Wire contracts for Settings › Models › Decision over `/ws`."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed
from atlas.provider_keys import KeyFrom

type DedicatedDecisionProviderId = Literal[
    "openai",
    "anthropic",
    "perplexity",
    "openrouter",
    "gemini",
    "deepseek",
    "typesafe",
    "local",
]
type DecisionMode = Literal["none", "same_as_language", "provider"]
type DecisionProviderChoice = Literal[
    "auto",
    "off",
    "llm",
    "typesafe",
    "openai",
    "anthropic",
    "perplexity",
    "openrouter",
    "gemini",
    "deepseek",
    "local",
]


class DecisionProviderView(BaseModel):
    """One dedicated Decision model provider, its selectable models, and credential status."""

    model_config = ConfigDict(extra="forbid")
    id: DedicatedDecisionProviderId
    name: str
    badge: str
    models: list[str]
    selected_model: str
    key_from: KeyFrom | None = None
    reuses_language_key: bool = False
    base_url: str | None = None
    is_local: bool = False
    keys_at: str | None = None
    connected: bool = False


class DecisionView(BaseModel):
    """Current ambient Decision model configuration and every supported dedicated provider."""

    model_config = ConfigDict(extra="forbid")
    mode: DecisionMode
    raw_provider: DecisionProviderChoice
    active_provider: DedicatedDecisionProviderId | None = None
    active_model: str | None = None
    active_label: str
    base_url: str | None = None
    providers: list[DecisionProviderView]


class DecisionGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DecisionChooseParams(Keyed):
    """Set the Decision model to None (`off`), Language (`llm`), or any dedicated provider."""

    model_config = ConfigDict(extra="forbid")
    provider: DecisionProviderChoice
    model: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=400)
    key: SecretStr | None = None


class DecisionRemoveKeyParams(Keyed):
    """Remove a saved Decision provider API key from the profile key file."""

    model_config = ConfigDict(extra="forbid")
    provider: DedicatedDecisionProviderId
