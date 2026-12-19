"""OpenAI-compatible local TTS server client (Voicebox, Qwen3-TTS, Kokoro-FastAPI)."""

import asyncio
import json

import httpx
import pytest

from atlas.integrations import tts_server


def test_check_server_validates_address_and_probes_speech_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[httpx.Request] = []

    def ok(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"ID3-fake-mp3", headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(
        tts_server,
        "http_client",
        lambda timeout=20.0: httpx.AsyncClient(transport=httpx.MockTransport(ok)),
    )

    check, normalized = asyncio.run(
        tts_server.check_server(
            "http://127.0.0.1:8000/",
            model="qwen3-tts",
            voice="narrator",
            key="local-secret",
        )
    )

    assert check.works is True
    assert normalized == "http://127.0.0.1:8000"
    [req] = seen
    assert str(req.url) == "http://127.0.0.1:8000/v1/audio/speech"
    assert req.headers["authorization"] == "Bearer local-secret"
    assert json.loads(req.content) == {
        "model": "qwen3-tts",
        "input": "Hi.",
        "voice": "narrator",
        "response_format": "mp3",
    }


def test_check_server_rejects_bad_url_auth_failure_and_non_audio_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad, _ = asyncio.run(tts_server.check_server("ftp://localhost:8000", model="tts-1", voice="a"))
    assert bad.works is False
    assert "http" in bad.said.lower()

    monkeypatch.setattr(
        tts_server,
        "http_client",
        lambda timeout=20.0: httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(401, text="nope"))
        ),
    )
    unauth, _ = asyncio.run(
        tts_server.check_server("http://127.0.0.1:8000", model="tts-1", voice="alloy")
    )
    assert unauth.works is False
    assert "key" in unauth.said.lower()

    monkeypatch.setattr(
        tts_server,
        "http_client",
        lambda timeout=20.0: httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200, content=b'{"error": "wrong"}', headers={"content-type": "application/json"}
                )
            )
        ),
    )
    not_audio, _ = asyncio.run(
        tts_server.check_server("http://127.0.0.1:8000", model="tts-1", voice="alloy")
    )
    assert not_audio.works is False
    assert "audio" in not_audio.said.lower()


def test_speak_returns_audio_bytes_and_media_type_including_wav_detection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        tts_server,
        "http_client",
        lambda timeout=60.0: httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200,
                    content=b"RIFF\x24\x00\x00\x00WAVEfmt ",
                    headers={"content-type": "application/octet-stream"},
                )
            )
        ),
    )

    data, media_type = asyncio.run(
        tts_server.speak(
            "Good morning.",
            address="http://127.0.0.1:8000/v1",
            model="qwen3-tts",
            voice="narrator",
        )
    )

    assert data.startswith(b"RIFF")
    assert media_type == "audio/wav"
