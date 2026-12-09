"""Native audio understanding model registry: cloud providers and local model server."""

import pytest

from atlas import audio_models, provider_keys


def test_in_use_defaults_to_gemini_only_when_gemini_key_is_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    assert audio_models.in_use() is None

    monkeypatch.setenv("GEMINI_API_KEY", "gem-key")
    active = audio_models.in_use()
    assert active is not None
    assert active.id == "gemini-2.5-flash"
    assert active.provider.id == "gemini"


def test_choosing_cloud_audio_provider_and_custom_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    provider_keys.save("OPENAI_API_KEY", "sk-openai-test")

    chosen = audio_models.for_provider("openai", "gpt-4o-audio-preview")
    audio_models.choose(chosen)

    active = audio_models.in_use()
    assert active is not None
    assert active.id == "openai:gpt-4o-audio-preview"
    assert active.provider.id == "openai"

    default_openai = audio_models.for_provider("openai", "gpt-audio")
    assert default_openai.id == "openai-gpt-audio"


def test_local_audio_server_enables_audio_understanding_without_cloud_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    audio_models.save_server("http://localhost:11434/v1", "qwen2.5-omni:7b")

    active = audio_models.in_use()
    assert active is not None
    assert active.provider.id == "model-server"
    assert active.model == "qwen2.5-omni:7b"
    assert audio_models.server() == audio_models.LocalAudioServer(
        address="http://localhost:11434/v1",
        model="qwen2.5-omni:7b",
    )

    audio_models.remove_server()
    assert audio_models.server() is None
    assert audio_models.in_use() is None
