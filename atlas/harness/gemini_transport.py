"""Gemini's own API for the two video Subagent types, which Grok Bot runs on Gemini
(.scratch/grokbot-subagents/spec.md): Gemini doesn't take Responses API requests, so its one call,
the instructions, the history and any video or picture sent with a message, goes to its
`generateContent`. A video Subagent has no tools, so a call is one reply of text. Each call is
traced as an OpenAI call is (`traces.begin`, `traces.ended`), its video kept only as its media type,
size and fingerprint, and held against the spending cap (`allowances.reserve`)."""

import json
import logging
import sqlite3
import time
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any, cast

import httpx

from atlas.harness.model_call_limits import Heard
from atlas.harness.openai_transport import (
    ModelError,
    ModelNotSetUp,
    ModelReply,
    ModelRequest,
    OpenAITransport,
    StreamPart,
    TextDelta,
    missing_key,
)
from atlas.pictures import YOUTUBE_LINK
from atlas.store import allowances, traces
from atlas.store.sessions import Message
from atlas.store.usage import Usage
from atlas.text_security import redact

logger = logging.getLogger(__name__)

# A call's reply may take a while: the model watches the whole video first.
_WAIT_SECONDS = 300.0
_NOT_SET_UP = (
    "Atlas can't watch videos: it has no video model. Say so when a video matters, and never claim"
    " you watched one."
)


def client() -> httpx.AsyncClient:
    """The HTTP client a call goes out on; tests replace it with one on a fake Gemini."""
    return httpx.AsyncClient(timeout=_WAIT_SECONDS)


class GeminiTransport(OpenAITransport):
    """`OpenAITransport`'s calls, billing, spending cap, Traces and errors, through Gemini's
    `generateContent` with the key file's `key` (None: every call fails, saying it isn't set up)."""

    # One request, silent while the model watches the video: never told of events, so never stuck.
    reports_events = False

    def __init__(
        self,
        key: str | None,
        *,
        model: str,
        profile: str,
        database: sqlite3.Connection | None = None,
    ) -> None:
        self._key = key
        super().__init__(None, model=model, profile=profile, database=database)

    @property
    def atlas_key(self) -> bool:
        return bool(self._key)

    async def _stream(self, request: ModelRequest, heard: Heard) -> AsyncGenerator[StreamPart]:
        if not self._key:
            logger.error("no Gemini key on the server: %s is missing", self._api.key_name)
            raise ModelNotSetUp(_NOT_SET_UP, cause=missing_key(self._api))
        body = _body(request)
        scope = f"{self._profile}:{request.cache_scope}"
        try:
            reservation = allowances.reserve(self.estimated_cost(request), profile=self._database)
        except allowances.AllowanceExceeded as error:
            raise ModelError(str(error)) from error
        # Nothing is charged until the call is sent: a break before it lets go of the hold.
        text, usage, first_token, actual, traced = "", Usage(), None, 0.0, None
        ending: traces.CallStatus = "cut"
        failure: tuple[int | None, str | None, str] | None = None
        try:
            started = time.time()  # noqa: TID251 - measures how long a real call took
            traced = traces.begin(
                self._database, _recorded(body, self.model, scope), model=self.model, now=started
            )
            taken = datetime.now(UTC)  # noqa: TID251 - written before the clock rule
            actual = None
            async with client() as http:
                try:
                    response = await http.post(
                        f"{self._api.base_url}/models/{self.model}:generateContent",
                        headers={"x-goog-api-key": self._key},
                        json=body,
                    )
                except httpx.HTTPError as error:
                    logger.warning("Gemini didn't answer: %s", error)
                    failure = (None, "unreachable", redact(f"Gemini didn't answer: {error}"))
                    raise ModelError("Atlas couldn't reach its video model.") from error
            first_token = time.time()  # noqa: TID251 - measures how long a real call took
            if response.status_code >= 400:
                logger.warning(
                    "Gemini refused a call (%s): %s", response.status_code, response.text[:2000]
                )
                actual = 0.0 if response.status_code < 500 else None
                failure = _refused(response)
                raise ModelError(
                    "Atlas's video model couldn't take this request.", status=response.status_code
                )
            try:
                answer: dict[str, Any] = response.json()
            except ValueError as error:
                failure = (response.status_code, "unreadable", "Gemini's answer wasn't JSON")
                raise ModelError("Atlas's video model gave no answer.") from error
            usage = self._used(answer, taken)
            actual = usage.cost_usd
            said = _text(answer)
            if said is None:
                failure = (None, "no-answer", redact(f"Gemini gave no answer: {_feedback(answer)}"))
                raise ModelError("Atlas's video model gave no answer.")
            text = said
            yield TextDelta(text)
            ending = "answered"
            yield ModelReply(self.model, text, usage=usage)
        finally:
            allowances.settle(reservation, actual)
            traces.ended(
                traced,
                status="failed" if failure else ending,
                output=traces.Output(text),
                usage=usage,
                first_token_at=first_token,
                now=time.time(),  # noqa: TID251 - measures how long a real call took
                error=failure,
            )

    def _used(self, answer: dict[str, Any], taken: datetime) -> Usage:
        """What the call used, as Gemini reported it (`usageMetadata`): its prompt count holds the
        cached tokens, and it counts its thinking (`thoughtsTokenCount`) apart from the answer
        (`candidatesTokenCount`) and bills both as output, so output is their sum, the thinking
        among it as `Usage` counts reasoning."""
        reported: dict[str, Any] = answer.get("usageMetadata") or {}
        cached = int(reported.get("cachedContentTokenCount", 0))
        thoughts = int(reported.get("thoughtsTokenCount", 0))
        return self._price.bill(
            input_tokens=int(reported.get("promptTokenCount", 0)) - cached,
            cached_tokens=cached,
            cache_write_tokens=0,
            output_tokens=int(reported.get("candidatesTokenCount", 0)) + thoughts,
            reasoning_tokens=thoughts,
            at=taken,
        )


def _recorded(body: dict[str, Any], model: str, scope: str) -> dict[str, Any]:
    """What the call's Trace keeps of `body`, in the shape every Trace has (`traces.begin`): its
    system instruction as `instructions` and its contents, each as sent, as `input`. `scope` is
    whose call it was, `<profile>:<cache_scope>`: an OpenAI call sends it as its prompt cache key,
    which Gemini doesn't take, so it isn't sent (`run_marks` reads it)."""
    return {
        "model": model,
        "instructions": body["systemInstruction"]["parts"][0]["text"],
        "input": body["contents"],
        "generationConfig": body["generationConfig"],
        "scope": scope,
    }


def _refused(response: httpx.Response) -> tuple[int | None, str | None, str]:
    """A refused call's status, Gemini's code for why (`INVALID_ARGUMENT`) and its message."""
    try:
        answered: Any = response.json()
    except ValueError:
        answered = None
    error = cast(dict[str, Any], answered).get("error") if isinstance(answered, dict) else None
    said = cast(dict[str, Any], error) if isinstance(error, dict) else {}
    message = str(said.get("message") or response.text[:2000])
    code = said.get("status")
    status = response.status_code
    return status, str(code) if code else None, redact(f"Gemini error {status}: {message}")


def _body(request: ModelRequest) -> dict[str, Any]:
    return {
        "systemInstruction": {"parts": [{"text": request.instructions}]},
        "contents": [_content(message) for message in request.history if message.role != "tool"],
        "generationConfig": {"maxOutputTokens": request.answer_tokens},
    }


def _content(message: Message) -> dict[str, Any]:
    sent = redact(message.content if message.api_content is None else message.api_content)
    parts: list[dict[str, Any]] = [{"text": sent}] if sent else []
    parts += [
        # A YouTube link Gemini fetches itself (.scratch/files-and-documents/issues/10).
        {"file_data": {"file_uri": picture.data}}
        if picture.media_type == YOUTUBE_LINK
        else {"inline_data": {"mime_type": picture.media_type, "data": picture.data}}
        for picture in message.pictures
    ]
    return {"role": "model" if message.role == "assistant" else "user", "parts": parts}


def _text(answer: dict[str, Any]) -> str | None:
    """The reply's words, every part of its first candidate; None for a reply with none."""
    candidates = cast(list[dict[str, Any]], answer.get("candidates") or [])
    if not candidates:
        logger.warning("Gemini gave no answer: %s", _feedback(answer))
        return None
    content = cast(dict[str, Any], candidates[0].get("content") or {})
    parts = cast(list[dict[str, Any]], content.get("parts") or [])
    return "".join(str(part.get("text", "")) for part in parts if not part.get("thought"))


def _feedback(answer: dict[str, Any]) -> str:
    """Why Gemini gave no answer, as it said (`promptFeedback`: a block reason)."""
    return json.dumps(answer.get("promptFeedback") or {})
