"""What each provider a user brings a key to answers for its model list and for a call to a model
it won't run, in the shapes its own API reference documents (read 2026-12-05), for the scripted
providers (`fake_model_providers.FakeProviders`). Each list mixes models Atlas can run with ones it
can't, as the real lists do, and the expected choices are named beside it."""

from typing import Any

import httpx2

OPENAI_HOST = "api.openai.com"
ANTHROPIC_HOST = "api.anthropic.com"
OPENROUTER_HOST = "openrouter.ai"
DEEPSEEK_HOST = "api.deepseek.com"
KIMI_HOST = "api.moonshot.ai"
GEMINI_HOST = "generativelanguage.googleapis.com"


def _openai_model(name: str, created: int) -> dict[str, Any]:
    return {
        "id": name,
        "object": "model",
        "created": created,
        "owned_by": "system",
        "shutdown_date": None,
    }


# developers.openai.com/api/reference/resources/models/methods/list: id, date, owner, nothing more.
OPENAI_LIST = {
    "object": "list",
    "data": [
        _openai_model("gpt-5.6-luna", 1_780_000_000),
        _openai_model("text-embedding-3-large", 1_705_953_180),
        _openai_model("gpt-6-luna", 1_790_000_000),
        _openai_model("gpt-image-2.6-sunburst", 1_795_000_000),
        _openai_model("gpt-6.2-astra", 1_796_000_000),
        _openai_model("omni-moderation-latest", 1_731_689_265),
        _openai_model("gpt-realtime-2.1", 1_794_000_000),
        _openai_model("whisper-1", 1_677_532_384),
        _openai_model("gpt-4o-search-preview", 1_741_388_170),
        _openai_model("davinci-002", 1_692_634_301),
        _openai_model("o1-mini", 1_725_649_008),
    ],
}
OPENAI_CHOICES = ["gpt-6.2-astra", "gpt-6-luna", "gpt-5.6-luna"]


def _claude(name: str, shown: str, day: str, lifecycle: str = "active") -> dict[str, Any]:
    return {
        "type": "model",
        "id": name,
        "display_name": shown,
        "created_at": f"{day}T00:00:00Z",
        "lifecycle": lifecycle,
        "max_input_tokens": 1_000_000,
        "max_tokens": 128_000,
        "capabilities": {"image_input": {"supported": True}},
    }


# platform.claude.com/docs/en/api/models-list: newest first, with names, dates and lifecycles.
ANTHROPIC_LIST = {
    "data": [
        _claude("claude-opus-5-5", "Claude Opus 5.5", "2026-09-21"),
        _claude("claude-sonnet-5-5", "Claude Sonnet 5.5", "2026-09-14"),
        _claude("claude-haiku-5-5", "Claude Haiku 5.5", "2026-08-30"),
        _claude("claude-sonnet-4-5", "Claude Sonnet 4.5", "2025-09-29", "deprecated"),
    ],
    "has_more": False,
    "first_id": "claude-opus-5-5",
    "last_id": "claude-sonnet-4-5",
}
ANTHROPIC_CHOICES = [
    ("claude-opus-5-5", "Claude Opus 5.5"),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5"),
    ("claude-haiku-5-5", "Claude Haiku 5.5"),
]


def _routed(
    name: str, shown: str, created: int, parameters: list[str], out: list[str] | None = None
) -> dict[str, Any]:
    return {
        "id": name,
        "canonical_slug": name,
        "name": shown,
        "created": created,
        "context_length": 1_000_000,
        "architecture": {
            "modality": "text->text",
            "input_modalities": ["text"],
            "output_modalities": out or ["text"],
            "tokenizer": "Other",
        },
        "supported_parameters": parameters,
    }


# openrouter.ai/docs/api/api-reference/models: each model's parameters and what it answers with.
OPENROUTER_LIST = {
    "data": [
        _routed(
            "anthropic/claude-opus-5.5",
            "Anthropic: Claude Opus 5.5",
            1_790_000_000,
            ["max_tokens", "tools", "tool_choice"],
        ),
        _routed(
            "anthropic/claude-sonnet-5.5",
            "Anthropic: Claude Sonnet 5.5",
            1_789_000_000,
            ["max_tokens", "tools", "tool_choice"],
        ),
        _routed("some-lab/roleplay-13b", "Some Lab: Roleplay 13B", 1_795_000_000, ["temperature"]),
        _routed(
            "google/gemini-3.1-flash-image",
            "Google: Gemini 3.1 Flash Image",
            1_796_000_000,
            ["max_tokens", "tools"],
            ["image", "text"],
        ),
        _routed(
            "qwen/qwen3.5-max",
            "Qwen: Qwen3.5 Max",
            1_792_000_000,
            ["tools", "tool_choice", "reasoning"],
        ),
    ],
}
OPENROUTER_CHOICES = [
    ("qwen/qwen3.5-max", "Qwen: Qwen3.5 Max"),
    ("anthropic/claude-opus-5.5", "Anthropic: Claude Opus 5.5"),
    ("anthropic/claude-sonnet-5.5", "Anthropic: Claude Sonnet 5.5"),
]


# api-docs.deepseek.com/api/list-models: no dates; a name and window for each.
DEEPSEEK_LIST = {
    "object": "list",
    "data": [
        {
            "id": "deepseek-flash",
            "object": "model",
            "owned_by": "deepseek",
            "name": "DeepSeek-V4.1-Flash",
            "context_window": 1_048_576,
        },
        {
            "id": "deepseek-v4-pro",
            "object": "model",
            "owned_by": "deepseek",
            "name": "DeepSeek-V4-Pro",
            "context_window": 1_048_576,
        },
    ],
}
DEEPSEEK_CHOICES = [
    ("deepseek-v4-pro", "DeepSeek-V4-Pro"),
    ("deepseek-flash", "DeepSeek-V4.1-Flash"),
]


def _kimi(name: str, created: int) -> dict[str, Any]:
    return {
        "id": name,
        "object": "model",
        "created": created,
        "owned_by": "moonshot",
        "context_length": 1_048_576,
        "supports_image_in": True,
        "supports_video_in": False,
        "supports_reasoning": True,
    }


# platform.kimi.ai/docs/api/list-models: dates and windows, nothing on tools.
KIMI_LIST = {
    "object": "list",
    "data": [
        _kimi("kimi-k3", 1_780_000_000),
        _kimi("kimi-k3.1-pro", 1_790_000_000),
        _kimi("kimi-k3.1-pro-highspeed", 1_790_000_100),
    ],
}
KIMI_CHOICES = ["kimi-k3.1-pro-highspeed", "kimi-k3.1-pro", "kimi-k3"]


def _gemini(name: str, shown: str, methods: list[str]) -> dict[str, Any]:
    return {
        "name": f"models/{name}",
        "baseModelId": name,
        "version": "001",
        "displayName": shown,
        "inputTokenLimit": 1_048_576,
        "outputTokenLimit": 65_536,
        "supportedGenerationMethods": methods,
        "thinking": True,
    }


_CHATS = ["generateContent", "countTokens", "streamGenerateContent"]
# aistudio.google.com/api-reference/models/list-models: no dates; the calls each model takes.
GEMINI_LIST = {
    "models": [
        _gemini("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", _CHATS),
        _gemini("gemini-3.8-flash-tts", "Gemini 3.8 Flash TTS", _CHATS),
        _gemini("gemini-embedding-2", "Gemini Embedding 2", ["embedContent"]),
        _gemini("gemini-3.8-flash", "Gemini 3.8 Flash", _CHATS),
        _gemini("gemini-3.1-flash-image", "Gemini 3.1 Flash Image", _CHATS),
        _gemini("gemini-4-hydrogen", "Gemini 4 Hydrogen", _CHATS),
        _gemini("gemini-3.8-live", "Gemini 3.8 Live", ["bidiGenerateContent"]),
    ],
}
GEMINI_CHOICES = [
    ("gemini-4-hydrogen", "Gemini 4 Hydrogen"),
    ("gemini-3.8-flash", "Gemini 3.8 Flash"),
    ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite"),
]

# Each provider's model list, by its host and path.
LISTS: dict[str, dict[str, Any]] = {
    f"{OPENAI_HOST}/v1/models": OPENAI_LIST,
    f"{ANTHROPIC_HOST}/v1/models": ANTHROPIC_LIST,
    f"{OPENROUTER_HOST}/api/v1/models": OPENROUTER_LIST,
    f"{OPENROUTER_HOST}/api/v1/models/user": OPENROUTER_LIST,
    f"{DEEPSEEK_HOST}/models": DEEPSEEK_LIST,
    f"{KIMI_HOST}/v1/models": KIMI_LIST,
    f"{GEMINI_HOST}/v1beta/models": GEMINI_LIST,
}


def no_such_model(host: str, model: str) -> httpx2.Response:
    """The provider's answer to a call naming a model it doesn't have for the key."""
    match host:
        case "api.openai.com":
            return _openai_error(
                404,
                f"The model `{model}` does not exist or you do not have access to it.",
                "model_not_found",
            )
        case "api.anthropic.com":
            return httpx2.Response(
                404,
                json={
                    "type": "error",
                    "error": {"type": "not_found_error", "message": f"model: {model}"},
                },
            )
        case "openrouter.ai":
            return httpx2.Response(
                400, json={"error": {"message": f"{model} is not a valid model ID", "code": 400}}
            )
        case "api.deepseek.com":
            return _openai_error(400, "Model Not Exist", "invalid_request_error")
        case "api.moonshot.ai":
            return httpx2.Response(
                404,
                json={
                    "error": {
                        "message": f"Not found the model {model} or Permission denied",
                        "type": "resource_not_found_error",
                    }
                },
            )
        case _:
            return _google(
                404,
                "NOT_FOUND",
                f"models/{model} is not found for API version v1beta, or is not supported for"
                " generateContent. Call ListModels to see the list of available models and their"
                " supported methods.",
            )


def takes_no_tools(host: str, model: str) -> httpx2.Response:
    """The provider's answer to a call that offers a tool to a model that takes none."""
    match host:
        case "openrouter.ai":
            return httpx2.Response(
                404,
                json={
                    "error": {
                        "message": "No endpoints found that support tool use. To learn more about"
                        " provider routing, visit: https://openrouter.ai/docs/provider-routing",
                        "code": 404,
                    }
                },
            )
        case "generativelanguage.googleapis.com":
            return _google(
                400, "INVALID_ARGUMENT", f"Function calling is not enabled for models/{model}"
            )
        case _:
            return _openai_error(
                400, "'tools' is not supported with this model.", "unsupported_parameter"
            )


def refuses_thinking(host: str) -> httpx2.Response:
    """The provider's answer to a call that asks a model for the reasoning effort or thinking a
    chat asks for, from a model that takes none."""
    match host:
        case "api.anthropic.com" | "openrouter.ai":
            return httpx2.Response(
                400,
                json={
                    "type": "error",
                    "error": {
                        "type": "invalid_request_error",
                        "message": "This model does not support the effort parameter.",
                    },
                },
            )
        case "generativelanguage.googleapis.com":
            return _google(
                400, "INVALID_ARGUMENT", "Thinking level is not supported for this model."
            )
        case _:
            return _openai_error(
                400,
                "Unsupported parameter: 'reasoning.effort' is not supported with this model.",
                "unsupported_parameter",
            )


def _openai_error(status: int, message: str, code: str) -> httpx2.Response:
    return httpx2.Response(
        status,
        json={
            "error": {
                "message": message,
                "type": "invalid_request_error",
                "param": "model",
                "code": code,
            }
        },
    )


def _google(status: int, code: str, message: str) -> httpx2.Response:
    return httpx2.Response(
        status, json={"error": {"code": status, "message": message, "status": code}}
    )
