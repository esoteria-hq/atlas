"""Speech heard by a cloud provider with the user's own key: one short WAV sent once, its text
back (`hear`), and the check Settings › Speech runs on a pasted key (`check_key`). Each provider
is one entry of `_PROVIDERS`, its request and where its answer keeps the text, as its docs
describe them. The key never appears in a message or a log line."""

import asyncio
import base64
import importlib.resources
import io
import json
import logging
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any

import httpx
import numpy as np

from atlas.speech_models import CloudModel, ProviderId
from atlas.voice.stt import SpeechKeyRefused, SpeechToTextUnavailable

logger = logging.getLogger(__name__)

_WITHIN_S = 60.0
_TIMEOUT = httpx.Timeout(_WITHIN_S, connect=10.0)
_WAV = "audio/wav"
MP3 = "audio/mpeg"
_OGG = "audio/ogg"


def encode_pcm16_mp3(pcm: bytes, *, rate: int = 16_000, bit_rate: int = 64_000) -> bytes:
    """Encode mono 16-bit signed PCM at `rate` Hz to compact MP3 (`audio/mpeg`) via PyAV."""
    usable = (len(pcm) // 2) * 2
    if usable == 0:
        return b""
    # Only once audio is encoded: loading av's FFmpeg libraries slows the engine's start.
    import av

    samples = np.frombuffer(pcm[:usable], dtype=np.int16).reshape(1, -1)
    output = io.BytesIO()
    with av.open(output, mode="w", format="mp3") as container:
        muxer: Any = container
        stream: Any = muxer.add_stream("libmp3lame", rate=rate)
        stream.layout = "mono"
        stream.bit_rate = bit_rate
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = rate
        for packet in stream.encode(frame):
            muxer.mux(packet)
        for packet in stream.encode(None):
            muxer.mux(packet)
    return output.getvalue()


def _sniff_media_type(audio: bytes) -> str:
    if audio.startswith(b"OggS"):
        return _OGG
    if audio.startswith(b"ID3") or (
        len(audio) >= 2 and audio[0] == 0xFF and (audio[1] & 0xE0) == 0xE0
    ):
        return MP3
    return _WAV


def _audio_meta(audio: bytes, media_type: str | None = None) -> tuple[str, str]:
    kind = media_type or _sniff_media_type(audio)
    if kind == MP3:
        return ("speech.mp3", MP3)
    if kind == _OGG:
        return ("speech.ogg", _OGG)
    return ("speech.wav", kind)


def _post(
    url: str,
    *,
    headers: dict[str, str],
    params: dict[str, str] | None = None,
    data: dict[str, str | list[str]] | None = None,
    files: list[tuple[str, tuple[str | None, bytes, str]]] | None = None,
    body: Any = None,
    content: bytes | None = None,
) -> httpx.Request:
    return httpx.Request(
        "POST",
        url,
        headers=headers,
        params=params,
        data=data,
        files=files,
        json=body,
        content=content,
        extensions={"timeout": _TIMEOUT.as_dict()},
    )


def _audio_file(audio: bytes, media_type: str | None = None) -> tuple[str | None, bytes, str]:
    filename, kind = _audio_meta(audio, media_type)
    return (filename, audio, kind)


def _openai(
    model: CloudModel, key: str, audio: bytes, language: str | None, media_type: str | None
) -> httpx.Request:
    # gpt-transcribe takes a list of languages in place of the older models' one `language`.
    data: dict[str, str | list[str]] = {"model": model.model}
    if language:
        data["languages[]"] = [language]
    return _post(
        "https://api.openai.com/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {key}"},
        data=data,
        files=[("file", _audio_file(audio, media_type))],
    )


def _one_language(
    url: str,
) -> Callable[[CloudModel, str, bytes, str | None, str | None], httpx.Request]:
    def request(
        model: CloudModel, key: str, audio: bytes, language: str | None, media_type: str | None
    ) -> httpx.Request:
        data: dict[str, str | list[str]] = {"model": model.model}
        if language:
            data["language"] = language
        return _post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            data=data,
            files=[("file", _audio_file(audio, media_type))],
        )

    return request


def _elevenlabs(
    model: CloudModel, key: str, audio: bytes, language: str | None, media_type: str | None
) -> httpx.Request:
    # Not `enable_logging=false`: ElevenLabs keeps zero retention for enterprise accounts.
    data: dict[str, str | list[str]] = {"model_id": model.model}
    if language:
        data["language_code"] = language
    return _post(
        "https://api.elevenlabs.io/v1/speech-to-text",
        headers={"xi-api-key": key},
        data=data,
        files=[("file", _audio_file(audio, media_type))],
    )


# The languages AssemblyAI's sync API steers toward; it refuses any other code with a 400.
_ASSEMBLYAI_LANGUAGES = {
    "en", "es", "de", "fr", "it", "pt", "tr", "nl", "sv", "no", "da", "fi", "hi", "vi", "ar", "he",
    "ja", "ur", "zh", "ko", "ca", "gl", "ru", "ro", "et", "fa", "af", "mr", "zu", "xh", "nn",
}  # fmt: skip


def _assemblyai(
    model: CloudModel, key: str, audio: bytes, language: str | None, media_type: str | None
) -> httpx.Request:
    files = [("audio", _audio_file(audio, media_type))]
    if language in _ASSEMBLYAI_LANGUAGES:
        config = json.dumps({"language_codes": [language]}, separators=(",", ":")).encode()
        files.append(("config", (None, config, "application/json")))
    return _post(
        "https://sync.assemblyai.com/v1/transcribe",
        headers={"Authorization": key, "X-AAI-Model": model.model},
        files=files,
    )


def _deepgram(
    model: CloudModel, key: str, audio: bytes, language: str | None, media_type: str | None
) -> httpx.Request:
    _, kind = _audio_meta(audio, media_type)
    params = {"model": model.model, "smart_format": "true", "mip_opt_out": "true"}
    if language:
        params["language"] = language
    else:
        params["detect_language"] = "true"
    return _post(
        "https://api.deepgram.com/v1/listen",
        headers={"Authorization": f"Token {key}", "Content-Type": kind},
        params=params,
        content=audio,
    )


# Gemini takes BCP-47 locales from its own list, so an ISO 639-1 code names one of them; a code
# it lacks is left out and Gemini finds the language itself.
_GEMINI_LOCALES = {
    "af": "af-ZA", "am": "am-ET", "ar": "ar-EG", "as": "as-IN", "az": "az-AZ", "be": "be-BY",
    "bg": "bg-BG", "bn": "bn-IN", "bs": "bs-BA", "ca": "ca-ES", "cs": "cs-CZ", "da": "da-DK",
    "de": "de-DE", "el": "el-GR", "en": "en-US", "es": "es-419", "et": "et-EE", "fa": "fa-IR",
    "fi": "fi-FI", "fr": "fr-FR", "gl": "gl-ES", "gu": "gu-IN", "ha": "ha-NG", "he": "he-IL",
    "hi": "hi-IN", "hr": "hr-HR", "hu": "hu-HU", "hy": "hy-AM", "id": "id-ID", "is": "is-IS",
    "it": "it-IT", "ja": "ja-JP", "jv": "jv-ID", "ka": "ka-GE", "kk": "kk-KZ", "km": "km-KH",
    "kn": "kn-IN", "ko": "ko-KR", "ky": "ky-KG", "ln": "ln-CD", "lt": "lt-LT", "lv": "lv-LV",
    "mk": "mk-MK", "ml": "ml-IN", "mn": "mn-MN", "mr": "mr-IN", "ms": "ms-MY", "mt": "mt-MT",
    "my": "my-MM", "nb": "nb-NO", "ne": "ne-NP", "nl": "nl-NL", "no": "nb-NO", "or": "or-IN",
    "pa": "pa-IN", "pl": "pl-PL", "pt": "pt-BR", "ro": "ro-RO", "ru": "ru-RU", "sd": "sd-Arab-IN",
    "sk": "sk-SK", "sl": "sl-SI", "sr": "sr-RS", "sv": "sv-SE", "sw": "sw-KE", "te": "te-IN",
    "tg": "tg-TJ", "th": "th-TH", "tl": "fil-PH", "tr": "tr-TR", "uk": "uk-UA", "uz": "uz-UZ",
    "vi": "vi-VN", "zh": "cmn-Hans-CN",
}  # fmt: skip


def _gemini(
    model: CloudModel, key: str, audio: bytes, language: str | None, media_type: str | None
) -> httpx.Request:
    _, kind = _audio_meta(audio, media_type)
    config: dict[str, Any] = {"mode": "VERBATIM"}
    if language in _GEMINI_LOCALES:
        config["languageCodes"] = [_GEMINI_LOCALES[language]]
    part = {"inlineData": {"mimeType": kind, "data": base64.b64encode(audio).decode()}}
    return _post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model.model}:generateContent",
        headers={"x-goog-api-key": key},
        body={
            "contents": [{"parts": [part]}],
            "generationConfig": {"audioTranscriptionConfig": config},
        },
    )


def _text(said: Any) -> Any:
    return said["text"]


def _deepgram_text(said: Any) -> Any:
    return said["results"]["channels"][0]["alternatives"][0]["transcript"]


def _gemini_text(said: Any) -> Any:
    candidate: Any = said["candidates"][0]
    # A candidate with no content heard nothing.
    parts: list[Any] = candidate["content"]["parts"] if "content" in candidate else []
    return "".join(_gemini_part_text(part) for part in parts)


def _gemini_part_text(part: Any) -> Any:
    # The docs put the text in the part's `audioTranscription`, or in its `text` when Gemini
    # answers with word times or speakers.
    transcription: Any = part.get("audioTranscription")
    return (transcription.get("text") if transcription else part.get("text")) or ""


def _refuses_401_403(response: httpx.Response) -> bool:
    return response.status_code in (401, 403)


def _gemini_refuses(response: httpx.Response) -> bool:
    # Gemini answers a wrong key with 400 INVALID_ARGUMENT, told apart by its reason, and a
    # blocked or leaked one with 403.
    if response.status_code == 403:
        return True
    if response.status_code != 400:
        return False
    try:
        details: Any = response.json()["error"]["details"]
        return any(detail.get("reason") == "API_KEY_INVALID" for detail in details)
    except (ValueError, LookupError, TypeError, AttributeError):
        return False


@dataclass(frozen=True)
class _Provider:
    """How one provider is asked to hear a WAV, where its answer keeps the text, and how it
    says it refused the key."""

    request: Callable[[CloudModel, str, bytes, str | None, str | None], httpx.Request]
    text: Callable[[Any], Any]
    refuses: Callable[[httpx.Response], bool] = _refuses_401_403


_PROVIDERS: dict[ProviderId, _Provider] = {
    "deepgram": _Provider(_deepgram, _deepgram_text),
    "openai": _Provider(_openai, _text),
    "groq": _Provider(_one_language("https://api.groq.com/openai/v1/audio/transcriptions"), _text),
    "elevenlabs": _Provider(_elevenlabs, _text),
    "assemblyai": _Provider(_assemblyai, _text),
    "mistral": _Provider(_one_language("https://api.mistral.ai/v1/audio/transcriptions"), _text),
    "gemini": _Provider(_gemini, _gemini_text, _gemini_refuses),
}

_UNREADABLE = "an answer Atlas couldn't read"


def _failure(status: int, name: str) -> str:
    match status:
        case 402:
            return "the account is out of credit (HTTP 402)"
        case 429:
            return "too many requests for now (HTTP 429)"
        case _ if status >= 500:
            return f"a problem on {name}'s side (HTTP {status})"
        case _:
            return f"the request was turned down (HTTP {status})"


async def hear(
    model: CloudModel,
    key: str,
    wav: bytes,
    *,
    language: str | None = None,
    media_type: str | None = None,
    http: httpx.AsyncClient | None = None,
) -> str:
    """What `model`'s provider heard in `wav` (WAV, MP3, or Ogg audio bytes), stripped;
    "" when it heard no words. `language` is an ISO 639-1 code to steer it, or None to let it
    find the language. Raises SpeechKeyRefused when the provider refuses `key`, and
    SpeechToTextUnavailable, its message a short reason ("the connection failed"), when it
    can't be reached or answers with anything but text."""
    provider = _PROVIDERS[model.provider.id]
    name = model.provider.name
    request = provider.request(model, key, wav, language, media_type)
    client_cm = nullcontext(http) if http is not None else httpx.AsyncClient()
    try:
        async with client_cm as client, asyncio.timeout(_WITHIN_S):
            response = await client.send(request)
    except (TimeoutError, httpx.TimeoutException) as error:
        raise SpeechToTextUnavailable("no answer in time") from error
    except httpx.HTTPError as error:
        raise SpeechToTextUnavailable("the connection failed") from error
    if provider.refuses(response):
        logger.info("%s refused the speech key: HTTP %d", name, response.status_code)
        raise SpeechKeyRefused(f"{name} refused the key.")
    if response.is_error:
        # Never the body: a refusal can quote part of the key.
        logger.warning("%s couldn't hear speech: HTTP %d", name, response.status_code)
        raise SpeechToTextUnavailable(_failure(response.status_code, name))
    try:
        heard = provider.text(response.json())
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise SpeechToTextUnavailable(_UNREADABLE) from error
    if not isinstance(heard, str):
        raise SpeechToTextUnavailable(_UNREADABLE)
    return heard.strip()


@dataclass(frozen=True)
class KeyCheck:
    """Whether a key worked, and what to tell the user about it in a sentence or two."""

    works: bool
    said: str


async def check_key(
    model: CloudModel, key: str, *, http: httpx.AsyncClient | None = None
) -> KeyCheck:
    """Whether `model`'s provider takes `key`, found by having it hear a few seconds of
    Kennedy's "ask not what your country can do for you", said plainly for Settings."""
    name = model.provider.name
    sample = importlib.resources.files("atlas.voice").joinpath("ask-not.wav").read_bytes()
    try:
        heard = await hear(model, key, sample, language="en", http=http)
    except SpeechKeyRefused:
        return KeyCheck(False, f"{name} refused this key. Check you copied all of it.")
    except SpeechToTextUnavailable as failed:
        return KeyCheck(False, f"Atlas couldn't reach {name}: {failed}. Try again.")
    if not heard:
        return KeyCheck(True, f"Your {name} key works, though it heard no words in the sample.")
    return KeyCheck(True, f"Your {name} key works. It heard: “{heard.rstrip('.')}”.")
