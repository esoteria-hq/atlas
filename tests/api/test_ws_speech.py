"""Settings › Voice and keys speech-to-text RPCs over /ws."""

import pytest
from fastapi.testclient import TestClient

from atlas import speech_models
from tests.api.rpc import Rpc


def _no_local_runtime(*_args: object) -> bool:
    return False


def test_speech_rpcs_save_and_remove_deepgram_key_without_restart(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(speech_models, "runtime_supported", _no_local_runtime)
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with client.websocket_connect("/ws") as ws:
        rpc = Rpc(ws)
        initial = rpc.call("speech.get")
        assert initial == {
            "active_id": "parakeet-tdt-0.6b-v3",
            "active_name": "Parakeet v3",
            "local_supported": False,
            "deepgram_source": None,
            "openai_available": False,
        }

        saved = rpc.call("speech.save_deepgram_key", {"key": "dg-live-secret"})
        assert saved["active_id"] == "deepgram-nova-3"
        assert saved["deepgram_source"] == "saved"

        removed = rpc.call("speech.remove_deepgram_key")
        assert removed["active_id"] == "parakeet-tdt-0.6b-v3"
        assert removed["deepgram_source"] is None
