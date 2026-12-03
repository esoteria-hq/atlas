"""The model providers a user can bring their own key to, one row each: how Atlas reaches the
provider's API with that key, the call that checks a key, and the models Settings › Model offers
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md). OpenAI, DeepSeek and Kimi
are reached through their Responses APIs, as Atlas's own models are, each with its API's own
differences; Anthropic and OpenRouter through the Messages API, which OpenRouter also serves for
every model it routes to; Gemini through its own generateContent."""

from dataclasses import dataclass
from typing import Literal

type ProviderName = Literal["openai", "anthropic", "openrouter", "deepseek", "kimi", "gemini"]
# The API a provider's calls go through: the Responses API's transport, the Messages API's, or
# Gemini's generateContent.
type ModelWire = Literal["responses", "messages", "generate-content"]
# The Model API whose differences from OpenAI's a provider's Responses calls take
# (`harness.model_apis.MODEL_APIS`). A Messages API provider's calls are written as OpenAI's
# first, then said again as a Messages request.
type ResponsesApi = Literal["openai", "kimi", "deepseek"]
# How the key rides a request: `Authorization: Bearer`, Anthropic's `x-api-key`, or Google's
# `x-goog-api-key` (never the `key=` query, which a log of the address would keep).
type KeyHeader = Literal["bearer", "x-api-key", "x-goog-api-key"]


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
    # What the provider's free tier gives and asks, said beside the key box, when every model
    # offered is free on it; None: it has none.
    free_tier: str | None = None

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
    # aistudio.google.com/docs, read 2026-12-03: Google gives anyone a key with a free daily
    # allowance, and its pricing page lists these models "Free of charge" on the free tier (and
    # the free tier's prompts used to improve Google's products); generateContent takes Atlas's
    # whole agent turn (docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md).
    # GET /models with the key in `x-goog-api-key` answers a key it doesn't take with a 400
    # `API_KEY_INVALID` (probed 2026-12-03). The budget is below the models' 1,048,576 windows
    # by far: the free tier counts tokens a minute per project, and a smaller budget compresses
    # a long chat sooner, so one call stays well under that.
    "gemini": Provider(
        "gemini",
        "Gemini",
        "generate-content",
        "openai",
        "https://generativelanguage.googleapis.com/v1beta",
        "x-goog-api-key",
        "/models",
        ("gemini-3.8-flash", "gemini-4-hydrogen", "gemini-3.5-flash-lite"),
        200_000,
        "https://aistudio.google.com/apikey",
        "Free up to Google's limits on calls a minute and a day. On the free tier, Google may use"
        " what Atlas sends to improve its products.",
    ),
}


def provider(name: str) -> Provider | None:
    """The provider `name` names; None for one Atlas doesn't take a key to."""
    return next((each for each in PROVIDERS.values() if each.name == name), None)
