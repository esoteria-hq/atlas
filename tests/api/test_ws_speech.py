"""Settings › Speech through the engine: every model listed with its download or its provider's
key, a key kept only once the provider heard Atlas's clip with it and never sent back, a choice
that needs its model on disk or its key, a local model downloaded with its progress, and the one
in use kept from deletion."""

import asyncio
import hashlib
import io
import tarfile
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas import local_models, paths, speech_models
from atlas.config_voice import speech_model
from atlas.speech_models import (
    GROQ_WHISPER,
    NEMOTRON_MULTILINGUAL,
    PARAKEET_V2,
    CloudModel,
    Pinned,
)
from atlas.voice import cloud_speech
from atlas.voice.cloud_speech import KeyCheck
from tests.api.rpc import Rpc, RpcError
from tests.waits import HANG_GUARD, until

KEY = "gsk_the-users-own-groq-key"


@pytest.fixture
def groq(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Groq as check_key answers: the user's key works, any other is refused."""
    tried: list[str] = []

    async def check(model: CloudModel, key: str, **_: Any) -> KeyCheck:
        tried.append(key)
        if key == KEY:
            return KeyCheck(True, f"Your {model.provider.name} key works.")
        return KeyCheck(False, f"{model.provider.name} refused this key.")

    monkeypatch.setattr(cloud_speech, "check_key", check)
    return tried


def _local(view: dict[str, Any], model_id: str) -> dict[str, Any]:
    return next(model for model in view["local"] if model["id"] == model_id)


def _provider(view: dict[str, Any], provider_id: str) -> dict[str, Any]:
    return next(m["provider"] for m in view["cloud"] if m["provider"]["id"] == provider_id)


def test_settings_lists_the_local_models_and_the_cloud_services_with_the_default_chosen(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    view = rpc.call("speech.get", {})

    assert view["chosen"] == "nemotron-3.5-asr-streaming-0.6b"
    assert [model["name"] for model in view["local"]] == [
        "Nemotron multilingual",
        "Parakeet v3",
        "Parakeet v2",
        "Nemotron English",
    ]
    assert _local(view, "parakeet-tdt-0.6b-v2") | {"state": "missing"} == {
        "id": "parakeet-tdt-0.6b-v2",
        "name": "Parakeet v2",
        "languages": "english",
        "languages_said": "English",
        "bytes": 700133856,
        "state": "missing",
        "received": None,
        "total": None,
    }
    assert [model["provider"]["name"] for model in view["cloud"]] == [
        "Deepgram",
        "OpenAI",
        "Groq",
        "ElevenLabs",
        "AssemblyAI",
        "Mistral",
        "Google Gemini",
    ]
    assert _provider(view, "groq") == {
        "id": "groq",
        "name": "Groq",
        "keys_at": "https://console.groq.com/keys",
        "key_from": None,
    }


def test_a_key_is_kept_only_once_it_works_and_never_comes_back(rpc: Rpc, groq: list[str]) -> None:
    refused = rpc.call("speech.save_key", {"provider": "groq", "key": "gsk_a-mistyped-key"})
    assert (refused["works"], refused["said"]) == (False, "Groq refused this key.")
    assert _provider(refused["speech"], "groq")["key_from"] is None
    assert not paths.key_file().exists()

    with pytest.raises(RpcError, match="no spaces"):
        rpc.call("speech.save_key", {"provider": "groq", "key": "two words-in-a-key"})

    kept = rpc.call("speech.save_key", {"provider": "groq", "key": f"  {KEY}  "})
    assert (kept["works"], kept["said"]) == (True, "Your Groq key works.")
    assert _provider(kept["speech"], "groq")["key_from"] == "key_file"
    assert KEY not in str(kept)
    assert f"GROQ_API_KEY={KEY}" in paths.key_file().read_text()

    tested = rpc.call("speech.test_key", {"provider": "groq"})
    assert tested["works"] and groq[-1] == KEY


def test_saving_a_deepgram_key_keeps_the_local_default_chosen_even_after_restart(
    rpc: Rpc, groq: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    kept = rpc.call("speech.save_key", {"provider": "deepgram", "key": KEY})
    assert kept["works"] and kept["speech"]["chosen"] == NEMOTRON_MULTILINGUAL.id

    monkeypatch.setenv("DEEPGRAM_API_KEY", KEY)
    assert speech_model() == NEMOTRON_MULTILINGUAL


def test_a_cloud_choice_needs_its_key_and_removing_the_key_goes_back_to_the_default(
    rpc: Rpc, groq: list[str]
) -> None:
    with pytest.raises(RpcError, match="Add your Groq key"):
        rpc.call("speech.choose", {"model": GROQ_WHISPER.id})
    with pytest.raises(RpcError, match="Download Parakeet v2"):
        rpc.call("speech.choose", {"model": PARAKEET_V2.id})

    rpc.call("speech.save_key", {"provider": "groq", "key": KEY})
    assert rpc.call("speech.choose", {"model": GROQ_WHISPER.id})["chosen"] == GROQ_WHISPER.id
    assert "speech_model" in paths.config_file().read_text()

    after = rpc.call("speech.remove_key", {"provider": "groq"})
    assert after["chosen"] == "nemotron-3.5-asr-streaming-0.6b"
    assert _provider(after, "groq")["key_from"] is None
    assert "GROQ_API_KEY" not in paths.key_file().read_text()


def _archive() -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as tar:
        content = b"#!/bin/sh\nexit 0\n"
        info = tarfile.TarInfo("runtime/bin/nemo-speech")
        info.size, info.mode = len(content), 0o755
        tar.addfile(info, io.BytesIO(content))
    return output.getvalue()


@pytest.fixture
def downloads(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """The runtime and Parakeet v2's weights (a few bytes here) served by a stand-in for GitHub
    and Hugging Face, the weights only once the returned event is set."""
    runtime, weights = _archive(), b"v2-weights" * 4
    monkeypatch.setattr(
        local_models,
        "_runtime",
        lambda: Pinned(
            "runtime.tar.gz",
            "https://github.example/runtime.tar.gz",
            len(runtime),
            hashlib.sha256(runtime).hexdigest(),
        ),
    )
    small = replace(
        PARAKEET_V2,
        weights=replace(
            PARAKEET_V2.weights, size=len(weights), sha256=hashlib.sha256(weights).hexdigest()
        ),
    )
    local = tuple(small if model == PARAKEET_V2 else model for model in speech_models.LOCAL)
    monkeypatch.setattr(speech_models, "LOCAL", local)
    monkeypatch.setattr(speech_models, "CHOICES", (*local, *speech_models.CLOUD))
    release = threading.Event()

    async def serve(request: httpx.Request) -> httpx.Response:
        if Path(request.url.path).name == "runtime.tar.gz":
            return httpx.Response(200, content=runtime)
        await asyncio.to_thread(release.wait, HANG_GUARD)
        return httpx.Response(200, content=weights)

    monkeypatch.setattr(
        local_models, "_network", lambda: httpx.AsyncClient(transport=httpx.MockTransport(serve))
    )
    return release


def test_a_local_model_downloads_with_its_progress_and_the_one_in_use_cant_be_deleted(
    rpc: Rpc, downloads: threading.Event
) -> None:
    started = rpc.call("speech.download", {"model": PARAKEET_V2.id})
    assert _local(started, PARAKEET_V2.id)["state"] == "downloading"

    until(lambda: _local(rpc.call("speech.get", {}), PARAKEET_V2.id)["received"] is not None)
    going = _local(rpc.call("speech.get", {}), PARAKEET_V2.id)
    assert 0 < going["received"] < going["total"]

    downloads.set()
    until(lambda: _local(rpc.call("speech.get", {}), PARAKEET_V2.id)["state"] == "installed")

    assert rpc.call("speech.choose", {"model": PARAKEET_V2.id})["chosen"] == PARAKEET_V2.id
    with pytest.raises(RpcError, match="Choose another model before deleting it"):
        rpc.call("speech.delete", {"model": PARAKEET_V2.id})


def test_cloud_speech_saves_and_switches_custom_model_without_repasting_key(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, str]] = []

    async def ok(model: speech_models.CloudModel, key: str) -> cloud_speech.KeyCheck:
        seen.append((model.model, key))
        return cloud_speech.KeyCheck(True, f"Your {model.provider.name} key works.")

    monkeypatch.setattr(cloud_speech, "check_key", ok)

    saved = rpc.call(
        "speech.save_key",
        {"provider": "deepgram", "key": "dg-test-key-1234567890", "model": "nova-2"},
    )
    assert saved["works"] is True
    assert saved["speech"]["chosen"] == "deepgram:nova-2"
    deepgram_view = next(c for c in saved["speech"]["cloud"] if c["provider"]["id"] == "deepgram")
    assert deepgram_view["model"] == "nova-2"
    assert "nova-3" in deepgram_view["models"]

    switched = rpc.call("speech.save_key", {"provider": "deepgram", "model": "flux"})
    assert switched["works"] is True
    assert switched["speech"]["chosen"] == "deepgram:flux"
    assert seen == [("nova-2", "dg-test-key-1234567890"), ("flux", "dg-test-key-1234567890")]


def test_speech_preferences_save_language_and_voice_and_reset_to_multilingual_auto(
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas import config
    from atlas.config_voice import speech_to_text, voice_language

    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    initial = rpc.call("speech.get", {})
    assert initial["language"] == "auto"
    assert initial["voice"] == "af_heart"
    assert initial["tts"]["chosen"] == "kokoro-82m-onnx"
    assert initial["tts"]["voice"] == "af_heart"
    assert any(item["code"] == "auto" for item in initial["languages"])
    assert any(item["id"] == "bf_emma" for item in initial["voices"])
    assert voice_language() is None
    assert speech_to_text().language == "multi"

    updated = rpc.call(
        "speech.set_preferences",
        {"language": "es", "voice": "bf_emma"},
    )
    assert updated["language"] == "es"
    assert updated["voice"] == "bf_emma"
    assert updated["tts"]["chosen"] == "kokoro-82m-onnx"
    assert voice_language() == "es"
    assert speech_to_text().language == "es"
    assert config.speech_voice() == "bf_emma"

    cloud_voice = rpc.call("speech.set_preferences", {"voice": "aura-2-apollo-en"})
    assert cloud_voice["voice"] == "aura-2-apollo-en"
    assert cloud_voice["tts"]["chosen"] == "deepgram-aura-2"
    assert config.speech_voice() == "aura-2-apollo-en"

    auto_again = rpc.call("speech.set_preferences", {"language": "auto"})
    assert auto_again["language"] == "auto"
    assert auto_again["voice"] == "aura-2-apollo-en"
    assert voice_language() is None
    assert speech_to_text().language == "multi"

    with pytest.raises(RpcError, match="doesn't know that speech language"):
        rpc.call("speech.set_preferences", {"language": "klingon"})
    with pytest.raises(RpcError, match="doesn't know that voice"):
        rpc.call("speech.set_preferences", {"voice": "not-a-voice"})


def test_tts_server_and_backend_switching_over_ws(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.integrations import tts_server

    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    with pytest.raises(RpcError, match="Add your Deepgram key"):
        rpc.call("speech.tts_choose", {"model": "deepgram-aura-2"})
    with pytest.raises(RpcError, match="Connect your local TTS server"):
        rpc.call("speech.tts_choose", {"model": "tts-server"})

    def ok(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"ID3-probe", headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(
        tts_server,
        "http_client",
        lambda timeout=20.0: httpx.AsyncClient(transport=httpx.MockTransport(ok)),
    )
    saved = rpc.call(
        "speech.tts_save_server",
        {
            "address": "http://127.0.0.1:8000",
            "model": "qwen3-tts",
            "voice": "narrator",
            "key": "tts-secret-key-1234",
        },
    )
    assert saved["works"] is True
    assert "tts-secret-key-1234" not in str(saved)
    assert saved["speech"]["tts"]["chosen"] == "tts-server"
    assert saved["speech"]["tts"]["server"]["address"] == "http://127.0.0.1:8000"
    assert saved["speech"]["tts"]["server"]["model"] == "qwen3-tts"
    assert saved["speech"]["tts"]["server"]["voice"] == "narrator"
    assert saved["speech"]["tts"]["server"]["key_from"] == "key_file"

    back_local = rpc.call("speech.tts_choose", {"model": "kokoro-82m-onnx"})
    assert back_local["tts"]["chosen"] == "kokoro-82m-onnx"

    removed = rpc.call("speech.tts_remove_server", {})
    assert removed["tts"]["server"]["address"] is None
    assert removed["tts"]["server"]["key_from"] is None
    assert removed["tts"]["chosen"] == "kokoro-82m-onnx"
