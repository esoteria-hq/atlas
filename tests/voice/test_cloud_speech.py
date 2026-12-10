import asyncio
import base64
import email
import email.message
import io
import json
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from atlas import speech_models
from atlas.speech_models import CloudModel
from atlas.voice.cloud_speech import KeyCheck, SpeechKeyRefused, check_key, hear
from atlas.voice.stt import SpeechToTextUnavailable

type Json = dict[str, Any]

KEY = "sk-test-0123456789"
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(28)


def _parts(request: httpx.Request) -> dict[str, list[email.message.Message]]:
    """The multipart form's parts by name, as the provider would read them."""
    head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    form = email.message_from_bytes(head + request.content)
    parts: dict[str, list[email.message.Message]] = {}
    payload: list[email.message.Message] = form.get_payload()  # pyright: ignore[reportAssignmentType] - a multipart message's payload is its parts
    for part in payload:
        name = part.get_param("name", header="content-disposition")
        parts.setdefault(str(name), []).append(part)
    return parts


def _value(part: email.message.Message) -> str:
    value = part.get_payload()
    assert isinstance(value, str)
    return value


def _field(request: httpx.Request, name: str) -> str | None:
    found = _parts(request).get(name)
    return _value(found[0]) if found else None


def _audio(request: httpx.Request, name: str) -> tuple[str, bytes]:
    (part,) = _parts(request)[name]
    payload = part.get_payload(decode=True)
    assert isinstance(payload, bytes)
    return part.get_content_type(), payload


@dataclass(frozen=True)
class Sent:
    """What a provider reads off the request: the model, the language hint, the audio."""

    model: str | None
    language: str | None
    audio: tuple[str, bytes]


def _openai_like(language_field: str) -> Callable[[httpx.Request], Sent]:
    def read(request: httpx.Request) -> Sent:
        languages = _parts(request).get(language_field, [])
        assert len(languages) <= 1
        return Sent(
            _field(request, "model"),
            _value(languages[0]) if languages else None,
            _audio(request, "file"),
        )

    return read


def _elevenlabs(request: httpx.Request) -> Sent:
    return Sent(
        _field(request, "model_id"), _field(request, "language_code"), _audio(request, "file")
    )


def _assemblyai(request: httpx.Request) -> Sent:
    config = _parts(request).get("config")
    languages: list[str] = []
    if config:
        assert config[0].get_content_type() == "application/json"
        languages = json.loads(_value(config[0]))["language_codes"]
    return Sent(
        request.headers.get("x-aai-model"),
        languages[0] if languages else None,
        _audio(request, "audio"),
    )


def _deepgram(request: httpx.Request) -> Sent:
    params = request.url.params
    assert params["mip_opt_out"] == "true"
    assert "keyterm" not in params
    return Sent(
        params.get("model"),
        params.get("language"),
        (request.headers["content-type"], request.content),
    )


def _gemini(request: httpx.Request) -> Sent:
    body = json.loads(request.content)
    (part,) = body["contents"][0]["parts"]
    codes = body.get("generationConfig", {}).get("audioTranscriptionConfig", {})
    codes = codes.get("languageCodes", [])
    model = request.url.path.removeprefix("/v1beta/models/").removesuffix(":generateContent")
    return Sent(
        model,
        codes[0] if codes else None,
        (part["inlineData"]["mimeType"], base64.b64decode(part["inlineData"]["data"])),
    )


@dataclass(frozen=True)
class Provider:
    """One provider as its docs describe it: where the request goes, how the key travels, how
    to read what was sent, its documented success body and its documented answer to a bad
    key."""

    model: CloudModel
    url: str
    auth: tuple[str, str]
    sent: Callable[[httpx.Request], Sent]
    english: str
    said: Json
    heard: str
    refused: tuple[int, Json]


PROVIDERS = [
    Provider(
        speech_models.DEEPGRAM_NOVA_3,
        "https://api.deepgram.com/v1/listen",
        ("authorization", f"Token {KEY}"),
        _deepgram,
        "en",
        {
            "metadata": {"duration": 4.94},
            "results": {
                "channels": [
                    {
                        "alternatives": [
                            {
                                "transcript": "Ask not what your country can do for you.",
                                "confidence": 0.99,
                            }
                        ]
                    }
                ]
            },
        },
        "Ask not what your country can do for you.",
        (401, {"err_code": "INVALID_AUTH", "err_msg": "Invalid credentials."}),
    ),
    Provider(
        speech_models.OPENAI_TRANSCRIBE,
        "https://api.openai.com/v1/audio/transcriptions",
        ("authorization", f"Bearer {KEY}"),
        _openai_like("languages[]"),
        "en",
        {"text": "Bonjour, pouvez-vous m'entendre ?", "languages": [{"code": "fr"}]},
        "Bonjour, pouvez-vous m'entendre ?",
        (
            401,
            {
                "error": {
                    "message": "Incorrect API key provided: sk-test-***6789.",
                    "type": "invalid_request_error",
                    "code": "invalid_api_key",
                }
            },
        ),
    ),
    Provider(
        speech_models.GROQ_WHISPER,
        "https://api.groq.com/openai/v1/audio/transcriptions",
        ("authorization", f"Bearer {KEY}"),
        _openai_like("language"),
        "en",
        {"text": " Your transcribed text appears here.", "x_groq": {"id": "req_unique_id"}},
        "Your transcribed text appears here.",
        (401, {"error": {"message": "Invalid API Key", "type": "invalid_request_error"}}),
    ),
    Provider(
        speech_models.ELEVENLABS_SCRIBE,
        "https://api.elevenlabs.io/v1/speech-to-text",
        ("xi-api-key", KEY),
        _elevenlabs,
        "en",
        {
            "language_code": "en",
            "language_probability": 0.98,
            "text": "Hello world!",
            "words": [{"text": "Hello", "start": 0, "end": 0.5, "type": "word"}],
        },
        "Hello world!",
        (
            401,
            {
                "detail": {
                    "type": "authentication_error",
                    "code": "invalid_api_key",
                    "message": "Invalid API key",
                }
            },
        ),
    ),
    Provider(
        speech_models.ASSEMBLYAI_UNIVERSAL,
        "https://sync.assemblyai.com/v1/transcribe",
        ("authorization", KEY),
        _assemblyai,
        "en",
        {
            "text": "Hi, I'm calling about my Best Buy order...",
            "words": [{"text": "Hi", "confidence": 0.91}],
            "confidence": 0.87,
            "audio_duration_ms": 101567,
        },
        "Hi, I'm calling about my Best Buy order...",
        (401, {"status": 401, "title": "Unauthorized", "detail": "Invalid API key."}),
    ),
    Provider(
        speech_models.MISTRAL_VOXTRAL,
        "https://api.mistral.ai/v1/audio/transcriptions",
        ("authorization", f"Bearer {KEY}"),
        _openai_like("language"),
        "en",
        {
            "model": "voxtral-mini-transcribe-3",
            "text": "This week, I traveled to Chicago.",
            "language": "en",
            "segments": [],
            "usage": {"prompt_audio_seconds": 5},
        },
        "This week, I traveled to Chicago.",
        (401, {"detail": "Invalid API Key"}),
    ),
    Provider(
        speech_models.GEMINI_TRANSCRIBE,
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-transcribe:generateContent",
        ("x-goog-api-key", KEY),
        _gemini,
        "en-US",
        {
            "candidates": [
                {
                    "content": {
                        "parts": [{"audioTranscription": {"text": "Hello world"}}],
                        "role": "model",
                    },
                    "finishReason": "STOP",
                }
            ]
        },
        "Hello world",
        (
            400,
            {
                "error": {
                    "code": 400,
                    "message": "API key not valid. Please pass a valid API key.",
                    "status": "INVALID_ARGUMENT",
                    "details": [
                        {
                            "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                            "reason": "API_KEY_INVALID",
                            "domain": "googleapis.com",
                        }
                    ],
                }
            },
        ),
    ),
]


def test_every_cloud_model_has_a_documented_case() -> None:
    assert {case.model for case in PROVIDERS} == set(speech_models.CLOUD)


def _answering(
    answer: Callable[[httpx.Request], httpx.Response],
) -> tuple[httpx.AsyncClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle)), seen


@pytest.mark.parametrize("language", [None, "en"])
@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda case: case.model.provider.id)
def test_hear_sends_the_documented_request_and_reads_the_text(
    provider: Provider, language: str | None
) -> None:
    http, seen = _answering(lambda _: httpx.Response(200, json=provider.said))

    heard = asyncio.run(hear(provider.model, KEY, WAV, language=language, http=http))

    assert heard == provider.heard
    (request,) = seen
    assert request.method == "POST"
    assert str(request.url.copy_with(query=None)) == provider.url
    name, value = provider.auth
    assert request.headers[name] == value
    sent = provider.sent(request)
    assert sent.model == provider.model.model
    assert sent.language == (provider.english if language else None)
    assert sent.audio == ("audio/wav", WAV)


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda case: case.model.provider.id)
def test_a_refused_key_says_which_provider_refused_it(provider: Provider) -> None:
    status, said = provider.refused
    http, _ = _answering(lambda _: httpx.Response(status, json=said))

    with pytest.raises(SpeechKeyRefused) as refused:
        asyncio.run(hear(provider.model, KEY, WAV, http=http))

    assert str(refused.value) == f"{provider.model.provider.name} refused the key."


def _gemini_error(status: int, reason: str) -> httpx.Response:
    return httpx.Response(
        status,
        json={"error": {"code": status, "details": [{"reason": reason}]}},
    )


@pytest.mark.parametrize(
    ("model", "answer", "reason"),
    [
        (
            speech_models.OPENAI_TRANSCRIBE,
            httpx.Response(500, json={"error": {"message": "server_error"}}),
            "a problem on OpenAI's side (HTTP 500)",
        ),
        (
            speech_models.DEEPGRAM_NOVA_3,
            httpx.Response(402, json={"err_code": "ASR_PAYMENT_REQUIRED"}),
            "the account is out of credit (HTTP 402)",
        ),
        (
            speech_models.GROQ_WHISPER,
            httpx.Response(429, json={"error": {"message": "Rate limit reached"}}),
            "too many requests for now (HTTP 429)",
        ),
        (
            speech_models.GEMINI_TRANSCRIBE,
            _gemini_error(400, "FAILED_PRECONDITION"),
            "the request was turned down (HTTP 400)",
        ),
        (
            speech_models.MISTRAL_VOXTRAL,
            httpx.Response(200, text="<html>gateway</html>"),
            "an answer Atlas couldn't read",
        ),
        (
            speech_models.ELEVENLABS_SCRIBE,
            httpx.Response(200, json={"detail": "no text here"}),
            "an answer Atlas couldn't read",
        ),
    ],
    ids=["5xx", "402", "429", "gemini-400", "not-json", "no-text"],
)
def test_any_other_failure_is_unavailable_with_a_short_reason(
    model: CloudModel, answer: httpx.Response, reason: str
) -> None:
    http, _ = _answering(lambda _: answer)

    with pytest.raises(SpeechToTextUnavailable) as failed:
        asyncio.run(hear(model, KEY, WAV, http=http))

    assert not isinstance(failed.value, SpeechKeyRefused)
    assert str(failed.value) == reason


def test_gemini_refuses_a_blocked_key_with_403() -> None:
    http, _ = _answering(lambda _: _gemini_error(403, "PERMISSION_DENIED"))

    with pytest.raises(SpeechKeyRefused):
        asyncio.run(hear(speech_models.GEMINI_TRANSCRIBE, KEY, WAV, http=http))


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (httpx.ConnectError("no route"), "the connection failed"),
        (httpx.ReadTimeout("slow"), "no answer in time"),
    ],
    ids=["connect", "timeout"],
)
def test_a_provider_that_doesnt_answer_is_unavailable(error: httpx.HTTPError, reason: str) -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise error

    http, _ = _answering(fail)

    with pytest.raises(SpeechToTextUnavailable) as failed:
        asyncio.run(hear(speech_models.OPENAI_TRANSCRIBE, KEY, WAV, http=http))

    assert str(failed.value) == reason


@pytest.mark.parametrize(
    ("answer", "check"),
    [
        (
            httpx.Response(200, json={"text": "Ask not what your country can do for you."}),
            KeyCheck(
                True,
                "Your OpenAI key works. It heard: “Ask not what your country can do for you”.",
            ),
        ),
        (
            httpx.Response(200, json={"text": "", "languages": []}),
            KeyCheck(True, "Your OpenAI key works, though it heard no words in the sample."),
        ),
        (
            httpx.Response(401, json={"error": {"code": "invalid_api_key"}}),
            KeyCheck(False, "OpenAI refused this key. Check you copied all of it."),
        ),
        (
            httpx.Response(503, json={"error": {"message": "overloaded"}}),
            KeyCheck(
                False,
                "Atlas couldn't reach OpenAI: a problem on OpenAI's side (HTTP 503). Try again.",
            ),
        ),
    ],
    ids=["works", "heard-nothing", "refused", "unreachable"],
)
def test_check_key_hears_the_sample_and_says_how_it_went(
    answer: httpx.Response, check: KeyCheck
) -> None:
    http, seen = _answering(lambda _: answer)

    checked = asyncio.run(check_key(speech_models.OPENAI_TRANSCRIBE, KEY, http=http))

    assert checked == check
    assert KEY not in checked.said
    (request,) = seen
    _, sample = _audio(request, "file")
    with wave.open(io.BytesIO(sample)) as clip:
        assert (clip.getframerate(), clip.getnchannels(), clip.getsampwidth()) == (16_000, 1, 2)
        assert 4 < clip.getnframes() / 16_000 < 6


@pytest.mark.parametrize(
    ("audio", "expected_mime", "expected_ext"),
    [
        (b"ID3\x04\x00\x00\x00\x00\x00\x00mp3", "audio/mpeg", ".mp3"),
        (b"OggS\x00\x02opus", "audio/ogg", ".ogg"),
    ],
    ids=["mp3", "ogg"],
)
@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda case: case.model.provider.id)
def test_hear_sends_compressed_media_type_and_extension(
    provider: Provider, audio: bytes, expected_mime: str, expected_ext: str
) -> None:
    http, seen = _answering(lambda _: httpx.Response(200, json=provider.said))

    heard = asyncio.run(hear(provider.model, KEY, audio, language="en", http=http))

    assert heard == provider.heard
    (request,) = seen
    sent = provider.sent(request)
    assert sent.audio == (expected_mime, audio)
    if provider.model.provider.id not in ("deepgram", "gemini"):
        assert f'filename="speech{expected_ext}"'.encode() in request.content


def test_hear_does_not_allocate_extra_client_when_http_is_supplied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    http, _ = _answering(lambda _: httpx.Response(200, json={"text": "ok"}))

    def forbid(*_args: object, **_kwargs: object) -> httpx.AsyncClient:
        raise AssertionError("httpx.AsyncClient should not be created when http is supplied")

    monkeypatch.setattr(httpx, "AsyncClient", forbid)

    assert asyncio.run(hear(speech_models.OPENAI_TRANSCRIBE, KEY, WAV, http=http)) == "ok"
