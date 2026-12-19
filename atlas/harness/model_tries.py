"""The small call that tries the model the user chose before Settings › Language keeps it: a chat's
call with one tool and one short question, written by the code that writes a chat's call on that
provider (`own_model.sent`), with the chat's reasoning effort, thinking and answer length, so a
model that passes Save takes a chat's calls too. A model the provider doesn't have, one that can't
take a tool, or one that refuses a chat's settings is refused in the user's words, so a typo or a
model Atlas can't run fails at Save rather than at the first chat
(docs/adr/2026-12-05-the-model-choice-lists-what-the-users-key-can-run.md). The user's own model
server is tried by its own check (`model_server.check`)."""

import logging
from collections.abc import Callable
from urllib.parse import quote

import httpx2
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from atlas import config
from atlas.config import Effort
from atlas.harness import own_model
from atlas.harness.generate_content_transport import free_tier_excludes
from atlas.harness.loop import RUN_ANSWER_TOKENS
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.responses_errors import refuses_effort
from atlas.model_providers import ModelWire, Provider
from atlas.store.sessions import JsonObject, Message

logger = logging.getLogger(__name__)

# The tool the try offers; a scripted provider knows the try by it.
TRY_TOOL = "Ready"
# As a chat's tools are offered (`tools.registry.definitions`).
_TOOL: JsonObject = {
    "type": "function",
    "name": TRY_TOOL,
    "description": "Say Atlas can work with this model.",
    "parameters": {
        "type": "object",
        "properties": {"word": {"type": "string"}},
        "required": ["word"],
    },
    "strict": False,
}
_INSTRUCTIONS = "Atlas is checking it can work with this model. Answer by calling the tool."
_ASKED = f"Call the {TRY_TOOL} tool with the word ready."
# The try's prompt cache, apart from every chat's.
_SCOPE = "model-try"
# A model thinking at a chat's effort may take a while to call the tool.
_CALL_SECONDS = 120.0
# The most of a provider's own words the user reads when it won't run the model for another reason.
_MOST_SAID = 300
# A provider too slow, or too busy, to try the model now: try again, as after its own failure.
_BUSY = (408, 429)


class ModelUnfit(ValueError):
    """The provider answered, and won't run the model for Atlas; the message says why and what to
    do, in the user's words."""


class ModelCantRun(ModelUnfit):
    """The provider said the model itself can't run a chat's call: it takes no tools, or a setting
    every chat's call sends, or the API Atlas calls on that provider doesn't serve it. Unlike any
    other refusal, this holds for every key, so Settings › Language's list leaves the model out
    after (`store.tried_models`)."""


class ModelUnreached(ValueError):
    """The provider couldn't be asked, was too busy or failed on its side; the message says to
    try again."""


class _Error(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: str = ""


class _Errored(BaseModel):
    """`{"error": {"message": ...}}`, as OpenAI, Anthropic, OpenRouter, Google, DeepSeek and Kimi
    each answer a refused call."""

    model_config = ConfigDict(extra="ignore")

    error: _Error


async def try_model(
    chosen: Provider, model: str, key: SecretStr, *, effort: Effort | None = None
) -> None:
    """One call to `model` on `key` as a chat's would go, offering it a tool. Steps down or omits
    reasoning effort automatically when the model rejects that parameter, matching the live
    transports. Raises ModelUnfit when the provider has no such model for the key, the model can't
    take a tool or a chat's settings, or the provider refuses the call, and ModelUnreached when it
    can't be asked or can't answer now."""
    assert chosen.base_url is not None, "a model server is tried by `model_server.check`"
    url = _URLS[chosen.wire](chosen.base_url, model)
    headers = own_model.key_headers(chosen, key.get_secret_value())
    starting = effort or config.language_model().effort.run
    attempts: list[tuple[Effort, bool]] = [(starting, True)]
    if starting in ("max", "xhigh", "ultra"):
        attempts.append(("high", True))
    attempts.append((starting, False))

    answer: httpx2.Response | None = None
    said = ""
    async with httpx2.AsyncClient(transport=own_model.http(), timeout=_CALL_SECONDS) as client:
        for index, (try_effort, include_effort) in enumerate(attempts):
            body = own_model.sent(
                chosen, model, _request(try_effort), _SCOPE, include_effort=include_effort
            )
            try:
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
            has_more = index + 1 < len(attempts)
            if answer.status_code == 400 and include_effort and has_more and refuses_effort(said):
                continue
            break

    assert answer is not None
    # The words refusing a key can carry part of it, as OpenAI's 401 does.
    logged = "" if answer.status_code in own_model.REFUSED else said[:_MOST_SAID]
    logger.warning("%s wouldn't run %s: %s %s", chosen.shown, model, answer.status_code, logged)
    if free_tier_excludes(answer.status_code, answer.content):
        raise ModelUnfit(
            f"{chosen.shown}'s free tier doesn't include {model}. Choose another {chosen.shown}"
            " model, or turn on billing for your key in Google AI Studio."
        )
    raise _refusal(chosen, model, answer.status_code, said)


def _request(effort: Effort) -> ModelRequest:
    """The try as a chat's call goes: its effort, its reasoning summaries, its answer length."""
    chat = config.language_model()
    return ModelRequest(
        _INSTRUCTIONS,
        [Message("user", _ASKED)],
        effort,
        RUN_ANSWER_TOKENS,
        [_TOOL],
        cache_scope=_SCOPE,
        runs_own=False,
        reasoning_summary=chat.reasoning_summary,
    )


def _refusal(chosen: Provider, model: str, status: int, said: str) -> ModelUnfit | ModelUnreached:
    lowered = said.lower()
    if status >= 500 or status in _BUSY:
        return ModelUnreached(
            f"{chosen.shown} had a problem trying {model}. Try again in a moment."
        )
    if status in own_model.REFUSED and "model" not in lowered:
        return ModelUnfit(
            f"{chosen.shown} refused that key. Check you copied all of it, or make a new one at"
            f" {chosen.keys_page}."
        )
    if status in (400, 404) and any(each in lowered for each in _NO_TOOLS):
        return ModelCantRun(
            f"{model} can't call tools, and Atlas needs them to work for you. Choose another model."
        )
    if status == 404 or (status == 400 and any(each in lowered for each in _NO_SUCH)):
        return ModelUnfit(
            f"{chosen.shown} has no model named {model} for your key. Choose one from the list,"
            " or check the name."
        )
    words = f" It said: {said[:_MOST_SAID]}" if said else ""
    if status == 400 and any(each in lowered for each in _MODEL_SAID_NO):
        return ModelCantRun(f"{chosen.shown} won't run {model} for Atlas.{words}")
    return ModelUnfit(f"{chosen.shown} won't run {model} for Atlas.{words}")


# How a 400 says the model doesn't exist: DeepSeek's "Model Not Exist", OpenRouter's "is not a
# valid model ID". OpenAI's 400 for a model it has that the Responses API doesn't serve ("is not
# supported with the Responses API") names the model too, so it isn't one.
_NO_SUCH = ("not exist", "not a valid model", "not found")
# How each provider says the model takes no tools. A refusal of the tool Atlas offers ("Invalid
# schema for function 'Ready'…", from OpenAI and DeepSeek) is Atlas's, not the model's.
_NO_TOOLS = (
    # OpenRouter's 404 for a model none of its providers runs with tools: "No endpoints found that
    # support tool use" (github.com/continuedev/continue/issues/3849).
    "support tool use",
    # Gemini's 400: "Function calling is not enabled for models/gemma-3-27b-it"
    # (discuss.ai.google.dev/t/gemma-3-missing-features-despite-announcement/71692).
    "function calling is not enabled",
    # OpenAI's 400, as it refuses any parameter a model doesn't take: "Unsupported parameter:
    # 'tools' is not supported with this model." DeepSeek and Kimi answer in OpenAI's shapes;
    # DeepSeek's models all call tools (api-docs.deepseek.com/quick_start/pricing) and Kimi's
    # docs name no refusal of them. Every Claude model on Anthropic's API takes tools.
    "'tools' is not supported",
)
# How a 400 says the model itself won't take the call. Every chat's call sends what the try does,
# so the model can't run any chat. A refusal of the key, the account ("organization must be
# verified"), the free tier or the moment says nothing of the model and isn't kept.
_MODEL_SAID_NO = (
    # OpenAI, for a model it lists that its Responses API doesn't serve (its audio, search,
    # transcription and realtime families).
    "not supported with the responses api",
    # OpenAI, for a setting the model never takes: "Unsupported parameter: 'reasoning.effort' is
    # not supported with this model." (gpt-4.1 and gpt-4o).
    "is not supported with this model",
    # Anthropic: "This model does not support the effort parameter." (claudeissues.com/issue/30010).
    "this model does not support",
    # Gemini: "Thinking level MEDIUM is not supported for this model."
    # (discuss.ai.google.dev/t/112648).
    "is not supported for this model",
)


def _said(answer: httpx2.Response) -> str:
    try:
        return _Errored.model_validate_json(answer.content).error.message.strip()
    except ValidationError:
        return ""


# Where a chat's call on each API goes, but not streamed: the SDKs add `/responses` and
# `/v1/messages` to the address; Gemini's model is in its path.
_URLS: dict[ModelWire, Callable[[str, str], str]] = {
    "responses": lambda base_url, _: f"{base_url}/responses",
    "messages": lambda base_url, _: f"{base_url}/v1/messages",
    "generate-content": lambda base_url, model: (
        f"{base_url}/models/{quote(model, safe='')}:generateContent"
    ),
}
