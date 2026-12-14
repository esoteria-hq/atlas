"""TTS model registry and config resolution: local Kokoro-82M ONNX by default on self-hosted
profiles, preserving Deepgram Aura-2 for keyed profiles and supporting a local TTS server."""

import re

import pytest

from atlas import config, config_voice, paths, tts_models
from atlas.tts_models import (
    DEEPGRAM_AURA_2,
    KOKORO_82M,
    SERVER_ID,
    DeepgramTtsChoice,
    LocalTtsChoice,
    ServerTtsChoice,
)


def test_kokoro_pins_and_curated_voices_are_valid() -> None:
    assert KOKORO_82M.total_bytes > 100_000_000
    for pinned in KOKORO_82M.files:
        assert pinned.size > 0
        assert pinned.url.startswith("https://")
        assert re.fullmatch(r"[0-9a-f]{64}", pinned.sha256)
    voice_ids = {voice.id for voice in KOKORO_82M.voices}
    assert tts_models.DEFAULT_LOCAL_VOICE in voice_ids
    assert {"af_heart", "af_bella", "am_michael", "bf_emma", "bm_george"} <= voice_ids


def test_fresh_self_hosted_profile_defaults_to_local_kokoro(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)

    choice = config_voice.tts_choice()

    assert choice == LocalTtsChoice(model=KOKORO_82M, voice="af_heart")
    assert config.speech_voice() == "af_heart"


def test_deepgram_key_without_explicit_tts_model_keeps_deepgram_aura_2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test-key")

    choice = config_voice.tts_choice()

    assert choice == DeepgramTtsChoice(voice="aura-2-thalia-en")
    assert config.speech_voice() == "aura-2-thalia-en"


def test_explicit_local_tts_model_stays_local_even_with_deepgram_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test-key")
    config.save_tts_model(KOKORO_82M.id)
    config.save_voice_preferences(voice="bf_emma")

    choice = config_voice.tts_choice()

    assert choice == LocalTtsChoice(model=KOKORO_82M, voice="bf_emma")
    assert config.speech_voice() == "bf_emma"


def test_explicit_tts_voice_selects_matching_backend_when_model_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    config.save_voice_preferences(voice="aura-2-apollo-en")
    assert config_voice.tts_choice() == DeepgramTtsChoice(voice="aura-2-apollo-en")

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test-key")
    config.save_voice_preferences(voice="af_bella")
    assert config_voice.tts_choice() == LocalTtsChoice(model=KOKORO_82M, voice="af_bella")


def test_local_tts_server_saves_activates_and_removes_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    config.save_tts_server("http://127.0.0.1:8000", model="qwen3-tts", voice="narrator")

    choice = config_voice.tts_choice()
    assert choice == ServerTtsChoice(
        address="http://127.0.0.1:8000",
        model="qwen3-tts",
        voice="narrator",
    )
    assert config.speech_voice() == "narrator"

    config.save_tts_model(DEEPGRAM_AURA_2.id)
    assert config_voice.tts_choice() == DeepgramTtsChoice(voice="aura-2-thalia-en")

    config.save_tts_model(SERVER_ID)
    assert config_voice.tts_choice() == ServerTtsChoice(
        address="http://127.0.0.1:8000",
        model="qwen3-tts",
        voice="narrator",
    )

    config.remove_tts_server()
    assert config_voice.configured_tts_server() is None
    assert config_voice.tts_choice() == LocalTtsChoice(model=KOKORO_82M, voice="af_heart")
    assert "tts_server" not in paths.config_file().read_text()
