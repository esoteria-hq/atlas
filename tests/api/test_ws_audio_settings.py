"""Settings › Models › Audio (Audio understanding) over /ws: cloud native audio providers and
local audio model server setup."""

import pytest

from atlas import provider_keys
from atlas.audio_models import AudioProvider
from atlas.integrations import audio_providers
from atlas.integrations.audio_providers import KeyCheck
from tests.api.rpc import Json, Rpc, RpcError

GOOD_KEY = "sk-audio-works"


@pytest.fixture
def audio_fakes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    tried: list[str] = []

    async def fake_check_key(provider: AudioProvider, key: str) -> KeyCheck:
        tried.append(key)
        if key == GOOD_KEY:
            return KeyCheck(True, f"Your {provider.name} key works.")
        return KeyCheck(False, f"{provider.name} refused this key. Check you copied all of it.")

    async def fake_check_server(
        address: str, model: str, key: str | None = None
    ) -> tuple[KeyCheck, str]:
        if "unreachable" in address:
            return KeyCheck(False, f"Atlas couldn't reach your model server at {address}."), address
        base = address.rstrip("/")
        if not base.endswith("/v1"):
            base = f"{base}/v1"
        return KeyCheck(True, f"Connected to {model} at {base}."), base

    monkeypatch.setattr(audio_providers, "check_key", fake_check_key)
    monkeypatch.setattr(audio_providers, "check_server", fake_check_server)
    return tried


def _provider(view: Json, provider_id: str) -> Json:
    return next(m["provider"] for m in view["models"] if m["provider"]["id"] == provider_id)


def test_audio_get_lists_cloud_providers_and_local_server(rpc: Rpc, audio_fakes: list[str]) -> None:
    view = rpc.call("audio.get", {})

    assert view["chosen"] is None
    assert [m["provider"]["id"] for m in view["models"]] == [
        "gemini",
        "openai",
        "mistral",
        "openrouter",
    ]
    assert view["server"]["address"] is None


def test_audio_save_key_and_switch_model(rpc: Rpc, audio_fakes: list[str]) -> None:
    bad = rpc.call("audio.save_key", {"provider": "mistral", "key": "mistral-a-typo-in-it"})
    assert bad["works"] is False
    assert provider_keys.where("MISTRAL_API_KEY") is None

    saved = rpc.call(
        "audio.save_key",
        {"provider": "mistral", "key": GOOD_KEY, "model": "voxtral-mini-latest"},
    )
    assert saved["works"] is True
    assert saved["audio"]["chosen"] == "mistral:voxtral-mini-latest"
    assert _provider(saved["audio"], "mistral")["key_from"] == "key_file"
    assert GOOD_KEY not in str(saved)

    with pytest.raises(RpcError):
        rpc.call("audio.choose", {"model": "openai-gpt-audio"})


def test_audio_save_and_remove_local_server(rpc: Rpc, audio_fakes: list[str]) -> None:
    ok = rpc.call(
        "audio.save_server",
        {"address": "http://localhost:11434", "model": "qwen2.5-omni:7b"},
    )
    assert ok["works"] is True
    assert ok["audio"]["chosen"] == "model-server:qwen2.5-omni:7b"
    assert ok["audio"]["server"]["address"] == "http://localhost:11434/v1"

    removed = rpc.call("audio.remove_server", {})
    assert removed["chosen"] is None
    assert removed["server"]["address"] is None
