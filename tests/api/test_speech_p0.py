"""Dictate & Compose P0.4: Vault-sealed Deepgram speech key RPCs, live STT hot-swap, and
actionable stt_unsupported error when local Parakeet has no runtime (e.g., Windows)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from atlas import speech_models
from atlas.local_models import LocalModels
from atlas.voice.local_stt import LocalStt
from atlas.voice.stt import SpeechToTextUnsupported
from tests.fakes.clock import MovableClock

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def test_unsupported_local_speech_raises_stt_unsupported(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    models = LocalModels()

    def _unsupported(_model: speech_models.LocalModel) -> str:
        return "unsupported"

    monkeypatch.setattr(models, "state", _unsupported)
    stt = LocalStt(speech_models.PARAKEET_V3, models, MovableClock(NOW))
    with pytest.raises(SpeechToTextUnsupported):
        asyncio.run(stt.open())
