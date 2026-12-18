"""Audio Subagent (`listenAudio`) routing and transport: uses the configured native Audio model
in Settings › Models › Audio when ready, or transcribes audio (with 64 kbps mono MP3 chunking for
1-4 hour recordings) and hands the timestamped transcript to the Language model in isolation."""

import asyncio
import base64
import hashlib
import logging
import time
from collections.abc import AsyncGenerator, Callable
from dataclasses import replace
from typing import Any, cast

import httpx

from atlas import audio_models, config, provider_keys
from atlas.audio_models import AudioModel
from atlas.credential_values import remember
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.model_call_limits import Heard
from atlas.harness.model_errors import AllowanceUsedUp, ModelError, ModelNotSetUp
from atlas.harness.openai_transport import (
    CallTraced,
    ModelReply,
    ModelRequest,
    StreamPart,
    TextDelta,
)
from atlas.harness.own_model import TransportContext
from atlas.harness.request_size import usable_tokens as budget_tokens
from atlas.model_providers import OPENROUTER_NO_TRAINING_PROVIDER
from atlas.pictures import Picture
from atlas.store import traces
from atlas.store.sessions import Message
from atlas.store.usage import Usage
from atlas.text_security import redact
from atlas.tools.registry import (
    AUDIO_TYPES,
    Transcriber,
    compact_if_large,
    transcribe_audio,
)

logger = logging.getLogger(__name__)

_WAIT_SECONDS = 300.0
_INLINE_AUDIO_BYTES = 20_000_000
_DEFAULT_BUDGET = 128_000
_CACHE_LIMIT = 64
_TRANSCRIPT_CACHE: dict[tuple[int, str], str] = {}

_CHAT_ENDPOINTS: dict[str, str] = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "mistral": "https://api.mistral.ai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}
_AUDIO_FORMATS: dict[str, str] = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "mp4",
    "audio/aac": "aac",
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/flac": "flac",
    "audio/webm": "webm",
}
_NO_TRANSCRIBER = (
    "Atlas can't listen to audio here: configure a native Audio model in Settings › Models › "
    "Audio or a Speech model in Settings › Models › Speech."
)


def http_client() -> httpx.AsyncClient:
    """HTTP client for OpenAI-compatible native audio chat completions; tests replace this."""
    return httpx.AsyncClient(timeout=_WAIT_SECONDS)


def _audio_format(media_type: str) -> str:
    return _AUDIO_FORMATS.get(media_type.lower(), "mp3")


def _chat_messages(request: ModelRequest) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": redact(request.instructions)}]
    for message in request.history:
        if message.role == "tool":
            continue
        role = "assistant" if message.role == "assistant" else "user"
        sent = redact(message.content if message.api_content is None else message.api_content)
        if not message.pictures:
            if sent:
                messages.append({"role": role, "content": sent})
            continue
        content: list[dict[str, Any]] = [{"type": "text", "text": sent}] if sent else []
        for pic in message.pictures:
            if pic.media_type.startswith("audio/"):
                content.append(
                    {
                        "type": "input_audio",
                        "input_audio": {"data": pic.data, "format": _audio_format(pic.media_type)},
                    }
                )
            elif pic.media_type.startswith("image/"):
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{pic.media_type};base64,{pic.data}"},
                    }
                )
        messages.append({"role": role, "content": content})
    return messages


def _extract_choice_text(payload: dict[str, Any]) -> str | None:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first = cast(dict[str, Any], choices[0]) if isinstance(choices[0], dict) else {}
    message = first.get("message")
    if not isinstance(message, dict):
        return None
    raw = cast(dict[str, Any], message).get("content")
    if isinstance(raw, str):
        return raw.strip() or None
    if isinstance(raw, list):
        parts = [
            str(cast(dict[str, Any], item).get("text", ""))
            for item in cast(list[Any], raw)
            if isinstance(item, dict)
        ]
        joined = "".join(parts).strip()
        return joined or None
    return None


class _OpenAIAudioChatTransport:
    """Chat-completions transport for native audio models (OpenAI `gpt-audio`, Mistral Voxtral,
    OpenRouter audio models, and local audio model servers)."""

    reports_events = False

    def __init__(
        self,
        *,
        endpoint: str,
        model: str,
        provider_name: str,
        key: str | None,
        context: TransportContext,
    ) -> None:
        self._endpoint = endpoint
        self.model = model
        self._provider_name = provider_name
        self._key = key
        if key:
            remember(key)
        self._profile = context.profile
        self._database = context.database
        self._clock = context.clock

    @property
    def atlas_key(self) -> bool:
        return bool(self._key)

    def usable_tokens(self, answer_tokens: int, reasoning_tokens: int) -> int:
        return budget_tokens(self.model, answer_tokens, reasoning_tokens, budget=_DEFAULT_BUDGET)

    def estimated_cost(self, request: ModelRequest, tokens: int | None = None) -> float:
        return 0.0

    async def stream(
        self, request: ModelRequest, *, heard: Heard = None
    ) -> AsyncGenerator[StreamPart]:
        if config.model_allowance_used_up():
            raise AllowanceUsedUp()
        body: dict[str, Any] = {
            "model": self.model,
            "messages": _chat_messages(request),
            "max_tokens": request.answer_tokens,
        }
        if self._endpoint == _CHAT_ENDPOINTS["openrouter"]:
            body["provider"] = dict(OPENROUTER_NO_TRAINING_PROVIDER)
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        started = time.time()  # noqa: TID251 - measures how long a real model call took
        traced = traces.begin(
            self._database,
            {"model": self.model, "messages": body["messages"], "scope": self._profile},
            model=self.model,
            now=started,
            runs_own=request.runs_own,
        )
        text, usage, first_token = "", Usage(), None
        ending: traces.CallStatus = "cut"
        failure: tuple[int | None, str | None, str] | None = None
        try:
            if traced is not None:
                yield CallTraced(traced.id)
            async with http_client() as client:
                try:
                    response = await client.post(self._endpoint, headers=headers, json=body)
                except httpx.HTTPError as error:
                    failure = (None, "unreachable", redact(f"{self._provider_name}: {error}"))
                    raise ModelError(
                        f"Atlas couldn't reach {self._provider_name} to listen to this audio."
                    ) from error
            first_token = time.time()  # noqa: TID251 - measures how long a real model call took
            if response.status_code in (401, 403):
                failure = (response.status_code, "auth", f"{self._provider_name} refused the key")
                raise ModelNotSetUp(
                    f"{self._provider_name} refused your Audio key. Check Settings › Audio.",
                    cause=f"{self._provider_name} refused the audio key",
                    status=response.status_code,
                )
            if response.status_code >= 400:
                failure = (response.status_code, "http", redact(response.text[:1000]))
                raise ModelError(
                    f"{self._provider_name} couldn't listen to this audio (HTTP "
                    f"{response.status_code}).",
                    status=response.status_code,
                )
            try:
                payload = cast(dict[str, Any], response.json())
            except ValueError as error:
                failure = (response.status_code, "unreadable", "Audio answer was not JSON")
                raise ModelError(
                    f"{self._provider_name} gave an unreadable audio reply."
                ) from error
            said = _extract_choice_text(payload)
            if not said:
                failure = (None, "no-answer", f"{self._provider_name} returned empty audio reply")
                raise ModelError(f"{self._provider_name} gave no answer for this audio.")
            reported = payload.get("usage")
            if isinstance(reported, dict):
                usage_map = cast(dict[str, Any], reported)
                usage = Usage(
                    input_tokens=int(usage_map.get("prompt_tokens") or 0),
                    output_tokens=int(usage_map.get("completion_tokens") or 0),
                )
            text = said
            yield TextDelta(text)
            ending = "answered"
            raw_choices: object = payload.get("choices")
            finish = (
                cast(dict[str, Any], raw_choices[0]).get("finish_reason")
                if isinstance(raw_choices, list)
                and raw_choices
                and isinstance(raw_choices[0], dict)
                else None
            )
            yield ModelReply(
                self.model,
                text,
                usage=usage,
                call_id=traced.id if traced else None,
                truncated=finish == "length",
            )
        finally:
            traces.ended(
                traced,
                status="failed" if failure else ending,
                output=traces.Output(text),
                usage=usage,
                first_token_at=first_token,
                now=time.time(),  # noqa: TID251 - measures how long a real model call took
                error=failure,
            )


def _cache_put(key: tuple[int, str], value: str) -> None:
    if len(_TRANSCRIPT_CACHE) >= _CACHE_LIMIT:
        oldest = next(iter(_TRANSCRIPT_CACHE))
        _TRANSCRIPT_CACHE.pop(oldest, None)
    _TRANSCRIPT_CACHE[key] = value


class AudioSubagentTransport:
    """Transport wrapper for `listenAudio`:
    - When `native=True`: sends audio directly to the user's configured native Audio model
      (compacting oversized raw audio to 64 kbps mono MP3 for non-Gemini inline endpoints; Gemini
      handles >20 MB audio via resumable Files API).
    - When `native=False`: transcribes attached audio via the configured Speech transcriber (with
      time-chunking for 1-4 hour recordings) and passes the timestamped transcript to the Language
      model in `listenAudio`'s isolated context."""

    reports_events = False

    def __init__(
        self,
        inner: Any,
        *,
        native: bool,
        gemini: bool = False,
        transcriber: Transcriber | None = None,
    ) -> None:
        self._inner = inner
        self.model: str = str(getattr(inner, "model", ""))
        self._native = native
        self._gemini = gemini
        self._transcriber = transcriber

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def _transcribe_cached(self, raw: bytes, media_type: str) -> str:
        if self._transcriber is None:
            raise ModelError(_NO_TRANSCRIBER, retryable=False)
        digest = hashlib.sha256(raw).hexdigest()
        cache_key = (id(self._transcriber), digest)
        if (cached := _TRANSCRIPT_CACHE.get(cache_key)) is not None:
            return cached
        try:
            text, seconds, speakers = await transcribe_audio(
                self._transcriber, raw, media_type, about="listenAudio"
            )
        except Exception as error:
            logger.warning("listenAudio transcription failed: %s", error)
            raise ModelError("Atlas couldn't transcribe this audio.", retryable=False) from error
        minutes, secs = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        length = f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"
        header = f"Audio transcript ({length}, {speakers} speaker{'s' if speakers != 1 else ''}):"
        formatted = f"{header}\n{text}"
        _cache_put(cache_key, formatted)
        return formatted

    async def _prepare_native(self, message: Message) -> Message:
        if self._gemini or not any(pic.media_type.startswith("audio/") for pic in message.pictures):
            return message
        updated: list[Picture] = []
        for pic in message.pictures:
            if not pic.media_type.startswith("audio/"):
                updated.append(pic)
                continue
            raw = base64.b64decode(pic.data)
            if len(raw) <= _INLINE_AUDIO_BYTES:
                updated.append(pic)
                continue
            try:
                compact_type, compact_bytes = await asyncio.to_thread(
                    compact_if_large, raw, pic.media_type, max_bytes=_INLINE_AUDIO_BYTES
                )
            except ValueError as error:
                logger.warning("listenAudio audio compaction failed: %s", error)
                raise ModelError(
                    "This audio file is too large for the active audio model.", retryable=False
                ) from error
            updated.append(Picture(compact_type, base64.b64encode(compact_bytes).decode()))
        return replace(message, pictures=tuple(updated))

    async def _prepare_transcript(self, message: Message) -> Message:
        if not any(pic.media_type.startswith("audio/") for pic in message.pictures):
            return message
        kept_pictures: list[Picture] = []
        transcripts: list[str] = []
        for pic in message.pictures:
            if not pic.media_type.startswith("audio/"):
                kept_pictures.append(pic)
                continue
            raw = base64.b64decode(pic.data)
            transcripts.append(await self._transcribe_cached(raw, pic.media_type))
        base_text = message.content if message.api_content is None else message.api_content
        joined = "\n\n".join([*([] if not base_text else [base_text]), *transcripts])
        return replace(message, api_content=joined, pictures=tuple(kept_pictures))

    async def stream(
        self, request: ModelRequest, *, heard: Heard = None
    ) -> AsyncGenerator[StreamPart]:
        rewritten: list[Message] = []
        for message in request.history:
            if self._native:
                rewritten.append(await self._prepare_native(message))
            else:
                rewritten.append(await self._prepare_transcript(message))
        adapted = replace(request, history=tuple(rewritten))
        async for part in self._inner.stream(adapted, heard=heard):
            yield part


def audio_model_for(subagent_type: str | None) -> str | None:
    """The configured native Audio model id when `subagent_type` is `listenAudio` and one is
    ready; None otherwise (falling back to the Language model)."""
    if subagent_type in AUDIO_TYPES and (chosen := audio_models.in_use()) is not None:
        return chosen.model
    return None


def _native_transport(
    chosen: AudioModel,
    *,
    context: TransportContext,
) -> AudioSubagentTransport | None:
    if chosen.provider.id == "gemini":
        key = provider_keys.value("GEMINI_API_KEY")
        return AudioSubagentTransport(
            GeminiTransport(
                key,
                model=chosen.model,
                profile=context.profile,
                database=context.database,
                clock=context.clock,
            ),
            native=True,
            gemini=True,
        )
    if chosen.provider.id == "model-server":
        local = audio_models.server()
        if local is None:
            return None
        key = provider_keys.value(audio_models.SERVER_KEY_NAME)
        endpoint = f"{local.address.rstrip('/')}/chat/completions"
        return AudioSubagentTransport(
            _OpenAIAudioChatTransport(
                endpoint=endpoint,
                model=chosen.model,
                provider_name=chosen.provider.name,
                key=key,
                context=context,
            ),
            native=True,
        )
    endpoint = _CHAT_ENDPOINTS.get(chosen.provider.id)
    if endpoint is None:
        return None
    key = provider_keys.value(chosen.key) if chosen.key else None
    return AudioSubagentTransport(
        _OpenAIAudioChatTransport(
            endpoint=endpoint,
            model=chosen.model,
            provider_name=chosen.provider.name,
            key=key,
            context=context,
        ),
        native=True,
    )


def audio_transport_for(
    subagent_type: str | None,
    fallback_transport: Callable[[], Any] | Any,
    *,
    transcriber: Transcriber | None,
    context: TransportContext,
) -> Any | None:
    """Return the active transport for `listenAudio`, or None for any other Subagent type."""
    if subagent_type not in AUDIO_TYPES:
        return None
    if (chosen := audio_models.in_use()) is not None:
        native = _native_transport(chosen, context=context)
        if native is not None:
            return native
    inner = fallback_transport() if callable(fallback_transport) else fallback_transport
    return AudioSubagentTransport(inner, native=False, transcriber=transcriber)
