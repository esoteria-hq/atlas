"""Interactive audio generation tool (`GenerateAudio`) and its TTS provider routing."""

import asyncio
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest

from atlas import config_voice, local_tts, tts_models
from atlas.integrations import audio_gen_providers
from atlas.memory.store import MemoryStore
from atlas.store import published_files, sessions, tasks
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, dispatch
from atlas.tools.tool_context import RunContext

AT = datetime(2026, 12, 16, 15, 0, 0, tzinfo=UTC)
FAKE_MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" * 16
FAKE_WAV = (
    b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    b"\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"
)
FAKE_PCM = b"\x00\x01\xfe\xff" * 64


def _isolate_audio_env(monkeypatch: pytest.MonkeyPatch, **keys: str) -> None:
    def _no_installed(_model: tts_models.LocalTtsModel) -> local_tts.InstalledTts | None:
        return None

    def _lookup(name: str) -> str | None:
        return keys.get(name)

    monkeypatch.setattr(config_voice, "configured_tts_server", lambda: None)
    monkeypatch.setattr(config_voice, "configured_tts_model", lambda: None)
    monkeypatch.setattr(config_voice, "configured_tts_voice", lambda: None)
    monkeypatch.setattr(local_tts, "on_disk", _no_installed)
    monkeypatch.setattr(audio_gen_providers.provider_keys, "value", _lookup)


def _mock_client(
    handler: Callable[[httpx2.Request], httpx2.Response],
) -> Callable[[float], httpx2.AsyncClient]:
    def _factory(timeout: float = 120.0) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(handler), timeout=timeout)

    return _factory


def _make_context(database: sqlite3.Connection) -> tuple[ToolContext, str]:
    session_id = "audio-test-session"
    sessions.create_session(
        database, session_id, source="chat", model="test-model", now=AT.timestamp()
    )
    message_id = sessions.add_message(
        database,
        session_id,
        sessions.Message(role="user", content="Generate audio narration."),
        now=AT.timestamp(),
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Generate audio narration.",
        trigger="chat",
        toolset="chat",
        owner="worker-test",
        now=AT.timestamp(),
    )
    context = ToolContext(
        session_id,
        MemoryStore(),
        database,
        clock=lambda: AT,
        run_state=RunContext(trigger="chat", task=task),
    )
    return context, session_id


def _run_generate_audio(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    outcome = asyncio.run(
        dispatch("GenerateAudio", json.dumps(args), context, offered={"GenerateAudio"})
    )
    return json.loads(outcome.output)


def test_openai_tts_generates_and_publishes_mp3(monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_audio_env(monkeypatch, OPENAI_API_KEY="sk-audio-test-12345")
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1/audio/speech"
        assert request.headers.get("authorization") == "Bearer sk-audio-test-12345"
        captured.update(json.loads(request.content))
        return httpx2.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(audio_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, session_id = _make_context(database)
        result = _run_generate_audio(
            context,
            {
                "script": "Welcome to your Monday briefing.",
                "voice": "nova",
                "speed": 1.15,
                "format": "mp3",
                "filename": "../audio/briefing",
            },
        )
        stored = published_files.find(database, result["file_id"])
        assert stored is not None
        assert stored.name == "briefing.mp3"
        assert stored.session_id == session_id
        assert published_files.whole(database, stored) == FAKE_MP3

    assert captured == {
        "model": "gpt-4o-mini-tts",
        "input": "Welcome to your Monday briefing.",
        "voice": "nova",
        "response_format": "mp3",
        "speed": 1.15,
    }
    assert result["name"] == "briefing.mp3"
    assert result["size"] == len(FAKE_MP3)
    assert result["provider"] == "OpenAI"
    assert result["format"] == "mp3"
    assert result["voice"] == "nova"


def test_deepgram_aura_2_generates_wav_and_mp3(monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_audio_env(monkeypatch, DEEPGRAM_API_KEY="dg-audio-secret-9999")
    seen_params: list[dict[str, str]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == "api.deepgram.com"
        assert request.url.path == "/v1/speak"
        assert request.headers.get("authorization") == "Token dg-audio-secret-9999"
        params = dict(request.url.params)
        seen_params.append(params)
        if params.get("encoding") == "linear16":
            return httpx2.Response(200, content=FAKE_WAV, headers={"content-type": "audio/wav"})
        return httpx2.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(audio_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        wav_result = _run_generate_audio(
            context,
            {
                "script": "Checking the launch checklist.",
                "voice": "aura-2-apollo-en",
                "format": "wav",
                "filename": "checklist.mp3",
            },
        )
        stored = published_files.find(database, wav_result["file_id"])
        assert stored is not None
        assert stored.name == "checklist.wav"
        assert published_files.whole(database, stored) == FAKE_WAV

    assert wav_result["provider"] == "Deepgram"
    assert wav_result["format"] == "wav"
    assert wav_result["voice"] == "aura-2-apollo-en"
    assert seen_params == [
        {
            "model": "aura-2-apollo-en",
            "encoding": "linear16",
            "container": "wav",
            "mip_opt_out": "true",
        }
    ]


def test_elevenlabs_generates_mp3_and_wraps_pcm_as_wav(monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_audio_env(monkeypatch, ELEVENLABS_API_KEY="el-secret-key-5555")
    seen_paths: list[tuple[str, str]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == "api.elevenlabs.io"
        assert request.headers.get("xi-api-key") == "el-secret-key-5555"
        output_format = request.url.params.get("output_format", "")
        seen_paths.append((request.url.path, output_format))
        if output_format == "pcm_24000":
            return httpx2.Response(200, content=FAKE_PCM)
        return httpx2.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(audio_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        mp3_result = _run_generate_audio(
            context,
            {"script": "Hello from ElevenLabs.", "voice": "rachel", "format": "mp3"},
        )
        wav_result = _run_generate_audio(
            context,
            {"script": "Uncompressed audio test.", "format": "wav"},
        )
        wav_stored = published_files.find(database, wav_result["file_id"])
        assert wav_stored is not None
        wav_bytes = published_files.whole(database, wav_stored)

    assert mp3_result["provider"] == "ElevenLabs"
    assert mp3_result["format"] == "mp3"
    assert wav_result["provider"] == "ElevenLabs"
    assert wav_result["format"] == "wav"
    assert wav_bytes.startswith(b"RIFF") and wav_bytes[8:12] == b"WAVE"
    assert seen_paths[0] == ("/v1/text-to-speech/21m00Tcm4TlvDq8ikWAM", "mp3_44100_128")
    assert seen_paths[1] == ("/v1/text-to-speech/21m00Tcm4TlvDq8ikWAM", "pcm_24000")


@pytest.mark.parametrize(
    "bad_voice",
    [
        "../user",
        "foo/bar",
        "abc?output_format=x",
        "abc#frag",
        r"abc\def",
        "abc def",
    ],
)
def test_elevenlabs_rejects_malicious_voice_id_before_http(
    monkeypatch: pytest.MonkeyPatch, bad_voice: str
) -> None:
    _isolate_audio_env(monkeypatch, ELEVENLABS_API_KEY="el-secret-key-5555")
    requests_made: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests_made.append(str(request.url))
        return httpx2.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(audio_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        result = _run_generate_audio(
            context,
            {"script": "Hello.", "voice": bad_voice, "format": "mp3"},
        )

    assert "error" in result
    assert requests_made == []


def test_elevenlabs_accepts_valid_custom_voice_id(monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_audio_env(monkeypatch, ELEVENLABS_API_KEY="el-secret-key-5555")
    seen_paths: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_paths.append(request.url.path)
        return httpx2.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(audio_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        result = _run_generate_audio(
            context,
            {"script": "Custom voice.", "voice": "21m00Tcm4TlvDq8ikWAM", "format": "mp3"},
        )

    assert "error" not in result
    assert result["provider"] == "ElevenLabs"
    assert seen_paths == ["/v1/text-to-speech/21m00Tcm4TlvDq8ikWAM"]


def test_local_kokoro_is_preferred_when_installed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_audio_env(monkeypatch, OPENAI_API_KEY="sk-should-not-be-called")
    installed = local_tts.InstalledTts(
        model_id=tts_models.DEFAULT_LOCAL.id,
        folder=tmp_path,
        weights=tmp_path / "kokoro.onnx",
        voices_file=tmp_path / "voices.bin",
    )

    def _on_disk(_model: tts_models.LocalTtsModel) -> local_tts.InstalledTts:
        return installed

    def _synthesize(_text: str, _voice: str, _inst: local_tts.InstalledTts) -> bytes:
        return FAKE_MP3

    monkeypatch.setattr(local_tts, "on_disk", _on_disk)
    monkeypatch.setattr(local_tts, "synthesize_mp3", _synthesize)

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        result = _run_generate_audio(
            context,
            {"script": "Speaking locally with Kokoro.", "voice": "af_nova"},
        )

    assert result["provider"] == "Local"
    assert result["voice"] == "af_nova"
    assert result["format"] == "mp3"
    assert result["size"] == len(FAKE_MP3)


def test_missing_audio_providers_returns_actionable_setup_guidance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _isolate_audio_env(monkeypatch)

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        result = _run_generate_audio(context, {"script": "Read this aloud."})
        assert published_files.list_files(database) == []

    assert "OPENAI_API_KEY" in result["error"]
    assert "DEEPGRAM_API_KEY" in result["error"]
    assert "ELEVENLABS_API_KEY" in result["error"]
    assert "local voice" in result["error"].lower()


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ({"script": "   "}, "script"),
        ({"script": "Hello", "format": "ogg"}, "format"),
        ({"script": "Hello", "speed": 0.4}, "speed"),
        ({"script": "Hello", "speed": 2.5}, "speed"),
        ({"script": "Hello", "speed": True}, "speed"),
    ],
)
def test_invalid_audio_params_fail_cleanly_before_calling_provider(
    monkeypatch: pytest.MonkeyPatch, args: dict[str, Any], expected: str
) -> None:
    _isolate_audio_env(monkeypatch, OPENAI_API_KEY="sk-audio-test-12345")
    called = False

    def fail_handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal called
        called = True
        return httpx2.Response(500)

    monkeypatch.setattr(audio_gen_providers, "http_client", _mock_client(fail_handler))

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        result = _run_generate_audio(context, args)

    assert expected in result["error"]
    assert not called


def test_audio_provider_refusal_never_leaks_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "sk-audio-secret-never-leak"
    _isolate_audio_env(monkeypatch, OPENAI_API_KEY=secret)

    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401, json={"error": {"message": f"Bad key {secret}"}})

    monkeypatch.setattr(audio_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        result = _run_generate_audio(context, {"script": "Speak softly."})

    assert "refused" in result["error"].lower()
    assert secret not in result["error"]


def test_local_tts_server_routes_to_configured_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_audio_env(monkeypatch, OPENAI_API_KEY="sk-unused-when-server-set")
    monkeypatch.setattr(
        config_voice,
        "configured_tts_server",
        lambda: tts_models.TtsServerConfig(
            address="http://localhost:8000", model="qwen3-tts", voice="alloy"
        ),
    )
    seen_url = ""
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal seen_url
        seen_url = str(request.url)
        captured.update(json.loads(request.content))
        return httpx2.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(audio_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, _session_id = _make_context(database)
        result = _run_generate_audio(
            context,
            {"script": "Local TTS server check.", "speed": 1.25},
        )

    assert seen_url == "http://localhost:8000/v1/audio/speech"
    assert captured["model"] == "qwen3-tts"
    assert captured["speed"] == 1.25
    assert result["provider"] == "Local server"
    assert result["voice"] == "alloy"
