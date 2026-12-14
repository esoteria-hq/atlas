"""What a Responses API call's failure raises (`OpenAITransport.stream`): each error the API
gave, or a stream that ended early, as a ModelError in the user's words, logged for the developer
when a key or an account needs them."""

import logging
import sqlite3
from typing import Any, Literal

import openai

from atlas.config import Effort
from atlas.harness import subscription_choice
from atlas.harness.model_apis import ModelApi
from atlas.harness.model_call_limits import asked_wait
from atlas.harness.model_errors import (
    ON_OUR_SIDE,
    ContextOverflow,
    ModelError,
    ModelNotSetUp,
    OutputLimitReached,
    YourKeyNeeded,
    plainly,
)
from atlas.store import model_keys
from atlas.text_security import redact

logger = logging.getLogger(__name__)

# OpenAI's code, and the words Kimi's, DeepSeek's, Ollama's and llama.cpp's errors say it with.
_CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"
_INPUT_TOO_LONG = (
    "input token length too long",
    "maximum context length",
    "exceeds the available context size",
)
_OUT_OF_CREDIT = "Atlas's AI service is out of credit. That's on our side, not something you did."
_CUT_OFF = "Atlas's reply was cut off before it finished."


class SummariesRefused(ModelError):
    """OpenAI refused reasoning summaries, as it does for an organization it hasn't verified."""


class EffortRefused(ModelError):
    """The provider refused the reasoning effort or thinking setting for this model."""


type EffortMode = Literal["full", "cap-high", "off"]


def effective_effort(effort: Effort, mode: EffortMode) -> Effort | None:
    """The effort to send under `mode`; None means omit reasoning effort entirely."""
    if mode == "off":
        return None
    if mode == "cap-high" and effort in ("max", "xhigh", "ultra"):
        return "high"
    return effort


def next_effort_mode(mode: EffortMode, effort: Effort) -> EffortMode | None:
    """The next fallback mode after a provider refuses effort; None once effort is already off."""
    if mode == "full" and effort in ("max", "xhigh", "ultra"):
        return "cap-high"
    if mode != "off":
        return "off"
    return None


def refuses_effort(text: str) -> bool:
    """Whether a 400 error message refuses the reasoning effort or thinking level parameter."""
    lowered = text.lower()
    if "not supported with the responses api" in lowered:
        return False
    if "reasoning.effort" in lowered or "thinking_level" in lowered or "thinkinglevel" in lowered:
        return True
    if any(
        word in lowered for word in ("not supported", "does not support", "unsupported", "invalid")
    ):
        return any(
            param in lowered
            for param in (
                "reasoning",
                "effort",
                "output_config",
                "thinking level",
                "thinkingconfig",
            )
        )
    return False


def cut_off(failure: tuple[int | None, str | None, str] | None) -> ModelError:
    """What a stream that ended without its reply raises: a retry only when the API didn't say
    why (it stopped answering), never for an answer it ended itself."""
    match failure:
        case (_, "incomplete:max_output_tokens", _):
            return OutputLimitReached(_CUT_OFF)
        case (_, str() as code, _) if code.startswith("incomplete:"):
            return ModelError(_CUT_OFF, retryable=False)
        case _:
            return ModelError(_CUT_OFF, retryable=True)


def model_error(
    error: openai.APIError, status: int | None, body: dict[str, Any], api: ModelApi
) -> ModelError:
    """What a call the API refused or that failed raises, by why."""
    words = readable(error, api)
    if status == 400 and _refuses_summaries(body, error):
        return SummariesRefused(words, status=status)
    if status == 400 and _refuses_effort_body(body, error):
        return EffortRefused(words, status=status)
    if _overflows(error):
        return ContextOverflow(_TOO_LONG, status=status)
    if status == 402 and not api.key_name:
        logger.warning("%s refused a call on the user's key for lack of credit", api.name)
        return ModelNotSetUp(
            _OUT_OF_CREDIT, cause=f"the user's {api.name} account is out of credit", status=402
        )
    if status == 402:
        logger.error(
            "%s refused a call for lack of credit: top up the account whose key is %s",
            api.name,
            api.key_name,
        )
        return ModelNotSetUp(
            _OUT_OF_CREDIT,
            cause=f"{api.name}'s account (key {api.key_name}) is out of credit",
            status=status,
        )
    if status == 401 and api.key_name:
        logger.error("%s refused the server's key: set a working %s", api.name, api.key_name)
        return ModelNotSetUp(
            plainly(status),
            cause=f"{api.name} refused the server's key {api.key_name}",
            status=status,
        )
    if status in (401, 403) and not api.key_name:
        logger.warning("%s refused the user's key with %d", api.name, status)
        return ModelNotSetUp(
            plainly(status), cause=f"{api.name} refused the user's key", status=status
        )
    return ModelError(
        plainly(status),
        status=status,
        retryable=status is None or status in (408, 409, 429) or status >= 500,
        retry_after=asked_wait(error),
    )


def missing_key(api: ModelApi) -> str:
    """`ModelNotSetUp.cause` when the server has no key for `api`."""
    return f"{api.name}'s key {api.key_name} is missing on the server"


def _refuses_summaries(body: dict[str, Any], error: openai.APIError) -> bool:
    reasoning = body.get("reasoning")
    if not isinstance(reasoning, dict) or "summary" not in reasoning:
        return False
    said = f"{getattr(error, 'param', '') or ''} {_detail(error)}".lower()
    return "summar" in said


def _refuses_effort_body(body: dict[str, Any], error: openai.APIError) -> bool:
    reasoning = body.get("reasoning")
    if not isinstance(reasoning, dict):
        return False
    said = f"{getattr(error, 'param', '') or ''} {_detail(error)}"
    return refuses_effort(said)


NOT_SET_UP = "Atlas's model isn't set up on its server yet. " + ON_OUR_SIDE
NO_KEY_YET = (
    "Atlas has no AI to run on yet. Add your own AI key, or choose your Claude or ChatGPT"
    " subscription, in Settings › Language."
)


def not_set_up(database: sqlite3.Connection | None) -> str:
    """A call with no key, in the user's words: on a subscription of theirs, it needs one; with
    no gateway naming a Plan, the user adds one or chooses a subscription; else it is ours."""
    if words := subscription_choice.needs_a_key(database):
        return words
    if database is not None and model_keys.plan(database) is None:
        return NO_KEY_YET
    return NOT_SET_UP


def no_key(database: sqlite3.Connection | None, api: ModelApi) -> ModelNotSetUp:
    """What a call raises when the key file has no key for `api`: YourKeyNeeded where Atlas's key
    can't stand in (`model_keys.atlas_stands_in`), so the user's chat and health line say it is
    theirs to fix in Settings › Language; else ModelNotSetUp, Esoteria's."""
    words, cause = not_set_up(database), missing_key(api)
    if database is not None and model_keys.held_on_users_key(database, atlas_key=False):
        return YourKeyNeeded(words, cause=cause)
    return ModelNotSetUp(words, cause=cause)


_TOO_LONG = (
    "This conversation is too long for Atlas to take in at once. Start a new chat, or ask about "
    "a smaller part of it."
)


def _overflows(error: openai.APIError) -> bool:
    detail = _detail(error).lower()
    return error.code == _CONTEXT_LENGTH_EXCEEDED or any(
        words in detail for words in _INPUT_TOO_LONG
    )


def readable(error: openai.APIError, api: ModelApi) -> str:
    status = f" {error.status_code}" if isinstance(error, openai.APIStatusError) else ""
    return redact(f"{api.name} error{status}: {_detail(error)}")


def _detail(error: openai.APIError) -> str:
    match error.body:
        case {"message": str() as detail}:
            return detail
        case _:
            return error.message
