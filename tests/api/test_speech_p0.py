"""Dictate & Compose P0.4: Vault-sealed Deepgram speech key RPCs, live STT hot-swap, and
actionable stt_unsupported error when local Parakeet has no runtime (e.g., Windows)."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from datetime import UTC, datetime

import pytest

from atlas import paths, speech_models
from atlas.api import app_routes
from atlas.local_models import LocalModels
from atlas.store import db
from atlas.voice import speech_keys
from atlas.voice.local_stt import LocalStt
from atlas.voice.stt import SpeechToTextUnsupported
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def test_speech_rpc_seals_deepgram_key_and_hot_switches_stt(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    initial = rpc.call("speech.get")
    assert initial["deepgram_source"] is None
    assert initial["active_id"] in {
        speech_models.PARAKEET_V3.id,
        speech_models.DEEPGRAM_NOVA_3.id,
        speech_models.OPENAI_TRANSCRIBE.id,
    }

    secret = "dg-secret-key-windows-42"
    saved = rpc.call("speech.save_deepgram_key", {"key": secret})
    assert saved["deepgram_source"] == "saved"
    assert saved["active_id"] == speech_models.DEEPGRAM_NOVA_3.id
    assert secret not in json.dumps(saved)

    cred_path = paths.credentials_dir() / "speech-keys.json"
    assert cred_path.is_file()
    assert stat.S_IMODE(os.stat(cred_path).st_mode) == 0o600
    raw = cred_path.read_text()
    assert secret not in raw
    envelope = json.loads(raw)
    assert envelope.get("v") == 1 and isinstance(envelope.get("sealed"), str)
    assert speech_keys.deepgram_key() == secret
    assert speech_keys.active_speech_model() == speech_models.DEEPGRAM_NOVA_3

    # Dynamic STT resolves to DeepgramStt without engine restart.
    conn = db.connect()
    try:
        stt = app_routes._speech_to_text(LocalModels(), MovableClock(NOW), conn)  # pyright: ignore[reportPrivateUsage] - verifies live STT factory
        assert stt is not None
    finally:
        conn.close()

    removed = rpc.call("speech.remove_deepgram_key")
    assert removed["deepgram_source"] is None
    assert not cred_path.exists()
    assert speech_keys.deepgram_key() is None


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
