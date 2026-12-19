"""The APIs a model runs on, each a Responses API, and what each takes differently from OpenAI's
(docs/adr/2026-10-24-models-run-on-any-responses-api.md)."""

from collections.abc import Mapping
from dataclasses import dataclass

from atlas import config
from atlas.config import Effort


@dataclass(frozen=True)
class ModelApi:
    """One API's address, the key-file name of its key, and how its Responses API differs."""

    name: str
    base_url: str
    key_name: str
    encrypted_reasoning: bool
    no_calls_choice: bool = True
    efforts: Mapping[Effort, str] | None = None
    reasoning_with_calls: bool = False
    user_ids: bool = False
    balance_path: str | None = None

    def effort(self, effort: Effort) -> str:
        return effort if self.efforts is None else self.efforts[effort]


OPENAI = ModelApi(
    "OpenAI",
    "https://api.openai.com/v1",
    config.API_KEYS["openai"],
    encrypted_reasoning=True,
    efforts={
        "none": "none",
        "minimal": "minimal",
        "low": "low",
        "medium": "medium",
        "high": "high",
        "xhigh": "xhigh",
        "max": "xhigh",
        "ultra": "xhigh",
    },
)
# Kimi: reasoning comes back as summary text; tool_choice is auto alone
# (platform.kimi.ai/docs/api/responses.md).
KIMI = ModelApi(
    "Kimi",
    "https://api.moonshot.ai/v1",
    config.API_KEYS["kimi"],
    encrypted_reasoning=False,
    no_calls_choice=False,
    efforts={
        "none": "low",
        "minimal": "low",
        "low": "low",
        "medium": "high",
        "high": "high",
        "xhigh": "max",
        "max": "max",
        "ultra": "max",
    },
)
# DeepSeek streams reasoning as reasoning_text, ignores prompt_cache_key (its cache is by prefix),
# and refuses a call sent back without reasoning text before it
# (api-docs.deepseek.com/guides/responses_api.md).
DEEPSEEK = ModelApi(
    "DeepSeek",
    "https://api.deepseek.com",
    config.API_KEYS["deepseek"],
    encrypted_reasoning=False,
    reasoning_with_calls=True,
    user_ids=True,
    balance_path="/user/balance",
    efforts={
        "none": "none",
        "minimal": "low",
        "low": "low",
        "medium": "high",
        "high": "high",
        "xhigh": "max",
        "max": "max",
        "ultra": "max",
    },
)
# Gemini's own generateContent, which only the video Subagents call; it takes no Responses API
# request.
GEMINI = ModelApi(
    "Gemini",
    "https://generativelanguage.googleapis.com/v1beta",
    config.API_KEYS["gemini"],
    encrypted_reasoning=False,
)
# Ollama writes reasoning in both the summary and `encrypted_content`; vLLM as reasoning text.
SERVER = ModelApi(
    "Your model server",
    "",
    "",
    encrypted_reasoning=False,
    efforts={
        "none": "low",
        "minimal": "low",
        "low": "low",
        "medium": "medium",
        "high": "high",
        "xhigh": "high",
        "max": "high",
        "ultra": "high",
    },
)
MODEL_APIS: dict[str, ModelApi] = {
    "openai": OPENAI,
    "kimi": KIMI,
    "deepseek": DEEPSEEK,
    "gemini": GEMINI,
}


OWN_KEY_APIS: dict[str, ModelApi] = {**MODEL_APIS, "server": SERVER}


def api_of(model: str) -> ModelApi:
    """The API models.yaml names for `model`. Raises ValueError for a model it lists under no API,
    or under one this module doesn't know."""
    name = config.model_api(model)
    api = MODEL_APIS.get(name)
    if api is None:
        raise ValueError(f"Model {model!r} names API {name!r}, not one of {sorted(MODEL_APIS)}.")
    return api


def api_or_default(model: str, *, allow_fallback: bool) -> ModelApi:
    """`api_of(model)`, falling back to `OPENAI` for custom override models when allowed."""
    if not allow_fallback:
        return api_of(model)
    try:
        return api_of(model)
    except ValueError:
        return OPENAI
