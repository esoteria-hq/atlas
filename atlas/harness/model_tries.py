"""The small call that tries the model the user chose before Settings › Model keeps it: one short
request that offers the model a tool, through the API Atlas's calls on that provider go through
(`Provider.wire`). A model the provider doesn't have, or one that can't take a tool, is refused in
the user's words, so a typo or a model Atlas can't run fails at Save rather than at the first chat
(docs/adr/2026-12-05-the-model-choice-lists-what-the-users-key-can-run.md). The user's own model
server is tried by its own check (`model_server.check`)."""

import logging
from typing import Any
from urllib.parse import quote

import httpx2
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from atlas.harness import own_model
from atlas.model_providers import Provider

logger = logging.getLogger(__name__)

# The tool the try offers; a scripted provider knows the try by it.
TRY_TOOL = "Ready"
_DESCRIPTION = "Say Atlas can work with this model."
_ASKED = f"Call the {TRY_TOOL} tool with the word ready."
# Gemini refuses an object with no properties, and one naming `additionalProperties`.
_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {"word": {"type": "string"}},
    "required": ["word"],
}
# Enough for a reply to begin; a model that thinks first may stop early, and still answered.
_MOST_TOKENS = 64
_CALL_SECONDS = 60.0
# The most of a provider's own words the user reads when it won't run the model for another reason.
_MOST_SAID = 300


class ModelUnfit(ValueError):
    """The provider answered, and won't run the model for Atlas; the message says why and what to
    do, in the user's words."""


class ModelUnreached(ValueError):
    """The provider couldn't be asked, or failed on its side; the message says to try again."""


class _Error(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: str = ""


class _Errored(BaseModel):
    """`{"error": {"message": ...}}`, as OpenAI, Anthropic, OpenRouter, Google, DeepSeek and Kimi
    each answer a refused call."""

    model_config = ConfigDict(extra="ignore")

    error: _Error


async def try_model(chosen: Provider, model: str, key: SecretStr) -> None:
    """One small call to `model` on `key` that offers it a tool. Raises ModelUnfit when the
    provider has no such model for the key, the model can't take a tool or the provider refuses
    the call, and ModelUnreached when it can't be asked."""
    assert chosen.base_url is not None, "a model server is tried by `model_server.check`"
    url, body = _CALLS[chosen.wire](chosen.base_url, model)
    headers = own_model.key_headers(chosen, key.get_secret_value())
    try:
        async with httpx2.AsyncClient(transport=own_model.http(), timeout=_CALL_SECONDS) as client:
            answer = await client.post(url, json=body, headers=headers)
    except httpx2.HTTPError as error:
        logger.warning(
            "%s couldn't be asked to try %s: %s", chosen.shown, model, type(error).__name__
        )
        raise ModelUnreached(
            f"Atlas couldn't reach {chosen.shown} to try {model}. Try again in a moment."
        ) from None
    if answer.status_code < 400:
        return
    said = _said(answer)
    logger.warning(
        "%s wouldn't run %s: %s %s", chosen.shown, model, answer.status_code, said[:_MOST_SAID]
    )
    raise _refusal(chosen, model, answer.status_code, said)


def _refusal(chosen: Provider, model: str, status: int, said: str) -> ModelUnfit | ModelUnreached:
    lowered = said.lower()
    if status >= 500:
        return ModelUnreached(
            f"{chosen.shown} had a problem trying {model}. Try again in a moment."
        )
    if status in (401, 403) and "model" not in lowered:
        return ModelUnfit(
            f"{chosen.shown} refused that key. Check you copied all of it, or make a new one at"
            f" {chosen.keys_page}."
        )
    # OpenRouter answers a model with no provider that takes tools with a 404 "No endpoints found
    # that support tool use"; OpenAI and Google a 400 naming tools or function calling.
    if status in (400, 404) and ("tool" in lowered or "function" in lowered):
        return ModelUnfit(
            f"{model} can't call tools, and Atlas needs them to work for you. Choose another model."
        )
    if status == 404 or (status == 400 and any(each in lowered for each in _NO_SUCH)):
        return ModelUnfit(
            f"{chosen.shown} has no model named {model} for your key. Choose one from the list,"
            " or check the name."
        )
    words = f" It said: {said[:_MOST_SAID]}" if said else ""
    return ModelUnfit(f"{chosen.shown} won't run {model} for Atlas.{words}")


# How a 400 says the model doesn't exist: DeepSeek's "Model Not Exist", OpenRouter's "is not a
# valid model ID". OpenAI's 400 for a model it has that the Responses API doesn't serve ("is not
# supported with the Responses API", live 2026-12-05) names the model too, so it isn't one.
_NO_SUCH = ("not exist", "not a valid model", "not found")


def _said(answer: httpx2.Response) -> str:
    try:
        return _Errored.model_validate_json(answer.content).error.message.strip()
    except ValidationError:
        return ""


def _responses(base_url: str, model: str) -> tuple[str, dict[str, Any]]:
    return f"{base_url}/responses", {
        "model": model,
        "store": False,
        "input": [{"role": "user", "content": _ASKED}],
        "tools": [
            {
                "type": "function",
                "name": TRY_TOOL,
                "description": _DESCRIPTION,
                "parameters": _PARAMETERS,
            }
        ],
        "max_output_tokens": _MOST_TOKENS,
    }


def _messages(base_url: str, model: str) -> tuple[str, dict[str, Any]]:
    return f"{base_url}/v1/messages", {
        "model": model,
        "max_tokens": _MOST_TOKENS,
        "messages": [{"role": "user", "content": _ASKED}],
        "tools": [{"name": TRY_TOOL, "description": _DESCRIPTION, "input_schema": _PARAMETERS}],
    }


def _generate_content(base_url: str, model: str) -> tuple[str, dict[str, Any]]:
    return f"{base_url}/models/{quote(model, safe='')}:generateContent", {
        "contents": [{"role": "user", "parts": [{"text": _ASKED}]}],
        "tools": [
            {
                "functionDeclarations": [
                    {"name": TRY_TOOL, "description": _DESCRIPTION, "parameters": _PARAMETERS}
                ]
            }
        ],
        "generationConfig": {"maxOutputTokens": _MOST_TOKENS},
    }


_CALLS = {
    "responses": _responses,
    "messages": _messages,
    "generate-content": _generate_content,
}
