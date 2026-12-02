"""The model providers a user can bring their own key to, one row each: how Atlas reaches the
provider's API with that key, the call that checks a key, and the models Settings › Model offers
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md). OpenAI is reached through
its Responses API, as Atlas's own models are; Anthropic and OpenRouter through the Messages API,
which OpenRouter also serves for every model it routes to."""

from dataclasses import dataclass
from typing import Literal

type ProviderName = Literal["openai", "anthropic", "openrouter"]
# The API a provider's calls go through: the Responses API's transport, or the Messages API's.
type ModelWire = Literal["responses", "messages"]
# How the key rides a request: `Authorization: Bearer`, or Anthropic's `x-api-key`.
type KeyHeader = Literal["bearer", "x-api-key"]


@dataclass(frozen=True)
class Provider:
    name: ProviderName
    # How the user and the logs name it: "Your Anthropic key was refused".
    shown: str
    wire: ModelWire
    base_url: str
    key_header: KeyHeader
    # A free read that answers 401 for a key the provider doesn't take, under `base_url`.
    check_path: str
    # The models Settings › Model offers, the first its default; the user may type another.
    models: tuple[str, ...]
    # The input tokens a call may carry before its answer, for a model Atlas has no budget of:
    # conservative, below the smallest window of the models offered.
    request_budget: int
    # Where the user makes a key, shown beside the key box.
    keys_page: str

    @property
    def default_model(self) -> str:
        return self.models[0]


PROVIDERS: dict[ProviderName, Provider] = {
    "openai": Provider(
        "openai",
        "OpenAI",
        "responses",
        "https://api.openai.com/v1",
        "bearer",
        "/models",
        ("gpt-6-luna", "gpt-5.6-luna"),
        350_000,
        "https://platform.openai.com/api-keys",
    ),
    "anthropic": Provider(
        "anthropic",
        "Anthropic",
        "messages",
        "https://api.anthropic.com",
        "x-api-key",
        "/v1/models",
        ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"),
        900_000,
        "https://platform.claude.com/settings/keys",
    ),
    # openrouter.ai/docs: its Anthropic-compatible Messages surface at /api/v1/messages, keyed
    # with a Bearer token, reaches any model it routes to; /api/v1/key reads the key itself.
    "openrouter": Provider(
        "openrouter",
        "OpenRouter",
        "messages",
        "https://openrouter.ai/api",
        "bearer",
        "/v1/key",
        ("anthropic/claude-sonnet-5.5", "anthropic/claude-opus-5.5"),
        120_000,
        "https://openrouter.ai/settings/keys",
    ),
}


def provider(name: str) -> Provider | None:
    """The provider `name` names; None for one Atlas doesn't take a key to."""
    return next((each for each in PROVIDERS.values() if each.name == name), None)
