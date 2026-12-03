"""The model providers a user can bring their own key to, one row each: how Atlas reaches the
provider's API with that key, the call that checks a key, and the models Settings › Model offers
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md). OpenAI, DeepSeek and Kimi
are reached through their Responses APIs, as Atlas's own models are, each with its API's own
differences; Anthropic and OpenRouter through the Messages API, which OpenRouter also serves for
every model it routes to."""

from dataclasses import dataclass
from typing import Literal

type ProviderName = Literal["openai", "anthropic", "openrouter", "deepseek", "kimi"]
# The API a provider's calls go through: the Responses API's transport, or the Messages API's.
type ModelWire = Literal["responses", "messages"]
# The Model API whose differences from OpenAI's a provider's Responses calls take
# (`harness.model_apis.MODEL_APIS`). A Messages API provider's calls are written as OpenAI's
# first, then said again as a Messages request.
type ResponsesApi = Literal["openai", "kimi", "deepseek"]
# How the key rides a request: `Authorization: Bearer`, or Anthropic's `x-api-key`.
type KeyHeader = Literal["bearer", "x-api-key"]


@dataclass(frozen=True)
class Provider:
    name: ProviderName
    # How the user and the logs name it: "Your Anthropic key was refused".
    shown: str
    wire: ModelWire
    api: ResponsesApi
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
        "openai",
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
        "openai",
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
        "openai",
        "https://openrouter.ai/api",
        "bearer",
        "/v1/key",
        ("anthropic/claude-sonnet-5.5", "anthropic/claude-opus-5.5"),
        120_000,
        "https://openrouter.ai/settings/keys",
    ),
    # api-docs.deepseek.com, read 2026-12-03: GET /models lists the models a key may call and
    # answers 401 for a key it doesn't take; both models take its Responses API, windows of 1M.
    "deepseek": Provider(
        "deepseek",
        "DeepSeek",
        "responses",
        "deepseek",
        "https://api.deepseek.com",
        "bearer",
        "/models",
        ("deepseek-flash", "deepseek-v4-pro"),
        900_000,
        "https://platform.deepseek.com/api_keys",
    ),
    # platform.kimi.ai/docs, read 2026-12-03: GET /v1/models, keyed with a Bearer token from
    # platform.kimi.ai (not platform.kimi.com, whose keys it refuses); K3.1's window is 1,048,576
    # tokens, input and output together.
    "kimi": Provider(
        "kimi",
        "Kimi",
        "responses",
        "kimi",
        "https://api.moonshot.ai/v1",
        "bearer",
        "/models",
        ("kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3"),
        900_000,
        "https://platform.kimi.ai/console/api-keys",
    ),
}


def provider(name: str) -> Provider | None:
    """The provider `name` names; None for one Atlas doesn't take a key to."""
    return next((each for each in PROVIDERS.values() if each.name == name), None)
