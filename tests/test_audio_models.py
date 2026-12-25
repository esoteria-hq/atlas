"""Native audio understanding model registry: cloud providers and local model server."""

import pytest

from atlas import audio_models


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
