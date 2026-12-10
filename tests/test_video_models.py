"""Video understanding model registry: cloud native, cloud composite, and local model server."""

import pytest

from atlas import provider_keys, video_models


def test_in_use_defaults_to_gemini_only_when_gemini_key_is_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assert video_models.in_use() is None
    assert video_models.watches_videos() is False

    monkeypatch.setenv("GEMINI_API_KEY", "gem-key")
    active = video_models.in_use()
    assert active is not None
    assert active.id == "gemini-3.1-pro"
    assert active.mode == "native"
    assert video_models.watches_videos() is True


def test_choosing_cloud_composite_provider_enables_video_without_gemini(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    provider_keys.save("ANTHROPIC_API_KEY", "sk-ant-test")

    chosen = video_models.for_provider("anthropic", "claude-opus-5-5")
    video_models.choose(chosen)

    active = video_models.in_use()
    assert active is not None
    assert active.id == "anthropic:claude-opus-5-5"
    assert active.provider.id == "anthropic"
    assert active.mode == "composite"
    assert video_models.watches_videos() is True


def test_local_server_enables_video_offline_without_any_cloud_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    video_models.save_server("http://localhost:11434/v1", "qwen2.5vl:7b")

    active = video_models.in_use()
    assert active is not None
    assert active.provider.id == "model-server"
    assert active.model == "qwen2.5vl:7b"
    assert active.mode == "composite"
    assert video_models.server() == video_models.LocalVideoServer(
        address="http://localhost:11434/v1",
        model="qwen2.5vl:7b",
    )
    assert video_models.watches_videos() is True

    video_models.remove_server()
    assert video_models.server() is None
    assert video_models.in_use() is None
    assert video_models.watches_videos() is False
