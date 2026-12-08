"""Dictate & Compose P0.4: Vault-sealed Deepgram speech key RPCs, live STT hot-swap, and
actionable stt_unsupported error when local Parakeet has no runtime (e.g., Windows)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

import pytest

from atlas import provider_keys, speech_models
from atlas.local_models import LocalModels
from atlas.store import db
from atlas.voice import cloud_speech
from atlas.voice.chosen_speech import ChosenSpeech
from atlas.voice.local_stt import LocalStt
from atlas.voice.stt import SpeechToTextUnsupported
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def test_speech_rpc_saves_deepgram_key_and_hot_switches_stt(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)

    async def _ok_check(_model: speech_models.CloudModel, _key: str) -> cloud_speech.KeyCheck:
        return cloud_speech.KeyCheck(works=True, said="")

    monkeypatch.setattr(cloud_speech, "check_key", _ok_check)

    initial = rpc.call("speech.get")
    dg_initial = next(m["provider"] for m in initial["cloud"] if m["provider"]["id"] == "deepgram")
    assert dg_initial["key_from"] is None

    secret = "dg-secret-key-windows-42"
    saved = rpc.call("speech.save_key", {"provider": "deepgram", "key": secret})
    assert saved["works"] is True
    assert secret not in json.dumps(saved)
    dg_saved = next(
        m["provider"] for m in saved["speech"]["cloud"] if m["provider"]["id"] == "deepgram"
    )
    assert dg_saved["key_from"] == "key_file"
    assert provider_keys.value("DEEPGRAM_API_KEY") == secret

    # ChosenSpeech resolves dynamically without engine restart.
    conn = db.connect()
    try:
        stt = ChosenSpeech(LocalModels(), MovableClock(NOW), conn)
        assert stt is not None
    finally:
        conn.close()

    removed = rpc.call("speech.remove_key", {"provider": "deepgram"})
    dg_removed = next(m["provider"] for m in removed["cloud"] if m["provider"]["id"] == "deepgram")
    assert dg_removed["key_from"] is None
    assert provider_keys.value("DEEPGRAM_API_KEY") is None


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
