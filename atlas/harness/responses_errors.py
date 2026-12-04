"""What a Responses API call's failure raises (`OpenAITransport.stream`): each error the API
gave, or a stream that ended early, as a ModelError in the user's words, logged for the developer
when a key or an account needs them."""

import logging
import sqlite3
from typing import Any

import openai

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

# OpenAI's error code for a request whose input doesn't fit the model's context window, and the
# words Kimi's error (platform.kimi.ai/docs/api/errors.md), DeepSeek's and Ollama's and llama.cpp's
# ("request (52067 tokens) exceeds the available context size (4096 tokens)", 2026-12-03) say it
# with.
_CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"
_INPUT_TOO_LONG = (
    "input token length too long",
    "maximum context length",
    "exceeds the available context size",
)
# What the user is told when the API's account has no credit left (HTTP 402).
_OUT_OF_CREDIT = "Atlas's AI service is out of credit. That's on our side, not something you did."
# What the user is told of a reply that ended before it was finished.
_CUT_OFF = "Atlas's reply was cut off before it finished."


class SummariesRefused(ModelError):
    """OpenAI refused reasoning summaries, as it does for an organization it hasn't verified."""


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
        # The user's own key (`own_model`), which names no key on the server.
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
    """OpenAI refused the call's reasoning summaries: it asked for them and the error says so."""
    said = f"{getattr(error, 'param', '') or ''} {_detail(error)}".lower()
    return "summary" in body["reasoning"] and "summar" in said


NOT_SET_UP = "Atlas's model isn't set up on its server yet. " + ON_OUR_SIDE
# A call with no key where no gateway names a Plan: the engine is the user's own, so is the fix.
NO_KEY_YET = (
    "Atlas has no AI to run on yet. Add your own AI key, or choose your Claude or ChatGPT"
    " subscription, in Settings › Model."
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
    theirs to fix in Settings › Model; else ModelNotSetUp, Esoteria's."""
    words, cause = not_set_up(database), missing_key(api)
    if database is not None and model_keys.held_on_users_key(database, atlas_key=False):
        return YourKeyNeeded(words, cause=cause)
    return ModelNotSetUp(words, cause=cause)


_TOO_LONG = (
    "This conversation is too long for Atlas to take in at once. Start a new chat, or ask about "
    "a smaller part of it."
)


def _overflows(error: openai.APIError) -> bool:
    """The API refused the call for input larger than the model's context window."""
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
