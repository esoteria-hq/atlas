"""Windows speech-to-text fallback: automatic Deepgram and OpenAI transcription when the local
runtime is unavailable, sealed Deepgram key storage, and dynamic dispatch without restart."""

import asyncio
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from atlas import local_models, paths, speech_models
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.voice import openai_stt, speech_keys


def _no_local_runtime(*_args: object) -> bool:
    return False


def test_runtime_supported_returns_false_on_windows() -> None:
    assert local_models.runtime_supported("darwin", "arm64") is True
    assert local_models.runtime_supported("linux", "x86_64") is True
    assert local_models.runtime_supported("windows", "amd64") is False
    assert local_models.runtime_supported("windows", "arm64") is False


def test_windows_falls_back_to_deepgram_then_openai_automatically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(speech_models, "runtime_supported", _no_local_runtime)
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assert speech_keys.active_speech_model() == speech_models.NEMOTRON_MULTILINGUAL

    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-test")
    assert speech_keys.active_speech_model() == speech_models.OPENAI_TRANSCRIBE
    assert speech_keys.active_meeting_speech_model() == speech_models.OPENAI_TRANSCRIBE

    speech_keys.save_deepgram_key("dg-saved-secret")
    assert speech_keys.deepgram_key() == "dg-saved-secret"
    assert speech_keys.active_speech_model() == speech_models.DEEPGRAM_NOVA_3
    assert speech_keys.active_meeting_speech_model() == speech_models.DEEPGRAM_NOVA_3

    raw = (paths.credentials_dir() / "speech-keys.json").read_text(encoding="utf-8")
    assert "dg-saved-secret" not in raw, "saved Deepgram key must be sealed with write_private"

    speech_keys.remove_deepgram_key()
    assert speech_keys.deepgram_key() is None
    assert speech_keys.active_speech_model() == speech_models.OPENAI_TRANSCRIBE


def test_windows_uses_vault_saved_openai_model_key_for_speech(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(speech_models, "runtime_supported", _no_local_runtime)
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    db = connect()
    try:
        model_keys.save(
            db,
            "openai",
            "gpt-5.4",
            SecretStr("sk-vault-openai"),
            now=1_700_000_000.0,
        )
        assert speech_keys.openai_key(db) == "sk-vault-openai"
        assert speech_keys.active_speech_model(db) == speech_models.OPENAI_TRANSCRIBE
    finally:
        db.close()


def test_openai_stt_encodes_pcm16_as_mp3_and_transcribes(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, str, bytes]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers.get("authorization", ""), request.content))
        return httpx.Response(200, json={"text": "Hello from Windows."})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    stt = openai_stt.OpenAIStt(api_key_provider=lambda: "sk-test-123", http=client)
    pcm = b"\x00\x01" * 16_000

    async def exercise() -> str:
        stream = await stt.open()
        await stream.send(pcm)
        text = await stream.finish()
        await client.aclose()
        return text

    result = asyncio.run(exercise())
    assert result == "Hello from Windows."
    assert len(seen) == 1
    url, auth, body = seen[0]
    assert url.endswith("/v1/audio/transcriptions")
    assert auth == "Bearer sk-test-123"
    assert b'filename="speech.mp3"' in body
    assert b"audio/mpeg" in body
    assert len(body) < len(pcm) * 0.35


def test_openai_meetings_transcribes_file(tmp_path: Path) -> None:
    audio = tmp_path / "meeting.m4a"
    audio.write_bytes(b"fake-m4a-bytes")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "We agreed to ship Friday."})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    meetings = openai_stt.OpenAIMeetings(api_key_provider=lambda: "sk-test-123", http=client)

    async def exercise() -> list[dict[str, object]]:
        transcript = await meetings.transcribe(audio, [], [])
        await client.aclose()
        return transcript.turns

    turns = asyncio.run(exercise())
    assert turns == [{"at_sec": 0.0, "speaker": "Speaker 1", "text": "We agreed to ship Friday."}]
