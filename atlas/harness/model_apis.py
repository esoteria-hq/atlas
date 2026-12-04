"""The APIs a model runs on, each a Responses API, and what each takes differently from OpenAI's.

models.yaml's `llm.apis` names each model's API
(docs/adr/2026-10-24-models-run-on-any-responses-api.md).
"""

from collections.abc import Mapping
from dataclasses import dataclass

from atlas import config
from atlas.config import Effort


@dataclass(frozen=True)
class ModelApi:
    """One API's address, the key-file name of its key, and how its Responses API differs."""

    # How the user and the logs name it: "OpenAI error 500: ...", "Kimi is not set up ...".
    name: str
    base_url: str
    key_name: str
    # Whether it returns reasoning encrypted, to be resent as it came (`include`), and writes
    # summaries of it when asked. An API that does neither returns its reasoning as plain text.
    encrypted_reasoning: bool
    # Whether it takes `tool_choice: "none"`; without it, a call that may call no tool is sent
    # with no tools, which its history's earlier calls don't need.
    no_calls_choice: bool = True
    # The efforts it takes, by Atlas's; None: it takes Atlas's own.
    efforts: Mapping[Effort, str] | None = None
    # Whether it refuses a function call sent back without its own reasoning text before it, as
    # DeepSeek's thinking mode does: calls another model made go with a placeholder thought.
    reasoning_with_calls: bool = False
    # Whether it takes a `user` id, keeping each one's prompt cache and scheduling apart: each
    # profile is sent a stable one that doesn't name it.
    user_ids: bool = False
    # Where its account's balance is read, under `base_url`; None: it has none to read.
    balance_path: str | None = None

    def effort(self, effort: Effort) -> str:
        return effort if self.efforts is None else self.efforts[effort]


OPENAI = ModelApi(
    "OpenAI", "https://api.openai.com/v1", config.API_KEYS["openai"], encrypted_reasoning=True
)
# platform.kimi.ai/docs/api/responses.md, read 2026-10-24: reasoning comes back as summary text,
# its encrypted content always null; reasoning.effort is low, high or max; tool_choice is auto
# alone ("unsupported tool_choice value" for none, scripts/probe_model.py).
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
    },
)
# api-docs.deepseek.com/guides/responses_api.md, read 2026-10-24: reasoning streams as
# reasoning_text parts, never encrypted or summarized; reasoning.effort is none (no thinking),
# low, high or max; prompt_cache_key is ignored (its cache is automatic, by prefix). A call sent
# back without a non-empty reasoning text before it is refused with a 400 (scripts/probe_model.py).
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
    },
)
# ai.google.dev/gemini-api/docs: Gemini's own generateContent, which only the video Subagents call
# (`gemini_transport`); it takes no Responses API request.
GEMINI = ModelApi(
    "Gemini",
    "https://generativelanguage.googleapis.com/v1beta",
    config.API_KEYS["gemini"],
    encrypted_reasoning=False,
)
# The user's own model server (`model_providers`): Ollama, LM Studio, llama.cpp's llama-server or
# vLLM. Its reasoning comes back as words (Ollama writes them in both the summary and
# `encrypted_content`; vLLM as reasoning text), resent as they came, and it takes OpenAI's three
# efforts (Ollama passes them to models that think; probed 2026-12-03).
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
    },
)
MODEL_APIS: dict[str, ModelApi] = {
    "openai": OPENAI,
    "kimi": KIMI,
    "deepseek": DEEPSEEK,
    "gemini": GEMINI,
}


# The APIs a user's own key or server goes through: the server's is no API models.yaml can name.
OWN_KEY_APIS: dict[str, ModelApi] = {**MODEL_APIS, "server": SERVER}


def api_of(model: str) -> ModelApi:
    """The API models.yaml names for `model`. Raises ValueError for a model it lists under no
    API, or under one this module doesn't know."""
    name = config.model_api(model)
    api = MODEL_APIS.get(name)
    if api is None:
        raise ValueError(f"Model {model!r} names API {name!r}, not one of {sorted(MODEL_APIS)}.")
    return api
