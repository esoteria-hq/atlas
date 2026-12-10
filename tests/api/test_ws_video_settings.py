"""Settings › Models › Video over /ws: cloud providers (native + composite), shared provider keys,
custom model IDs, and local vision model server setup."""

import pytest

from atlas import provider_keys, video_models
from atlas.integrations import video_providers
from atlas.integrations.video_providers import KeyCheck
from atlas.video_models import VideoProvider
from tests.api.rpc import Json, Rpc, RpcError

GOOD_KEY = "sk-video-works"


@pytest.fixture
def video_fakes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    tried: list[str] = []

    async def fake_check_key(provider: VideoProvider, key: str) -> KeyCheck:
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

    monkeypatch.setattr(video_providers, "check_key", fake_check_key)
    monkeypatch.setattr(video_providers, "check_server", fake_check_server)
    return tried


def _provider(view: Json, provider_id: str) -> Json:
    return next(m["provider"] for m in view["models"] if m["provider"]["id"] == provider_id)


def test_video_get_lists_cloud_providers_and_local_server(rpc: Rpc, video_fakes: list[str]) -> None:
    view = rpc.call("video.get", {})

    assert view["chosen"] is None
    assert [(m["provider"]["id"], m["mode"]) for m in view["models"]] == [
        ("gemini", "native"),
        ("openai", "composite"),
        ("anthropic", "composite"),
        ("openrouter", "composite"),
        ("deepseek", "composite"),
        ("kimi", "composite"),
    ]
    assert view["server"]["address"] is None
    assert view["server"]["model"] is None


def test_video_save_key_rejects_bad_key_and_saves_custom_model(
    rpc: Rpc, video_fakes: list[str]
) -> None:
    bad = rpc.call("video.save_key", {"provider": "anthropic", "key": "sk-ant-a-typo-in-it"})
    assert bad["works"] is False
    assert provider_keys.where("ANTHROPIC_API_KEY") is None

    saved = rpc.call(
        "video.save_key",
        {"provider": "anthropic", "key": GOOD_KEY, "model": "claude-opus-5-5"},
    )
    assert saved["works"] is True
    assert saved["video"]["chosen"] == "anthropic:claude-opus-5-5"
    assert _provider(saved["video"], "anthropic")["key_from"] == "key_file"
    assert GOOD_KEY not in str(saved)
    assert video_models.watches_videos() is True


def test_video_choose_requires_key_and_switches_active_provider(
    rpc: Rpc, video_fakes: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(RpcError) as missing:
        rpc.call("video.choose", {"model": "openai-gpt-6-luna"})
    assert "OpenAI key" in missing.value.message

    monkeypatch.setenv("OPENAI_API_KEY", "sk-env-openai")
    chosen = rpc.call("video.choose", {"model": "openai-gpt-6-luna"})
    assert chosen["chosen"] == "openai-gpt-6-luna"
    assert _provider(chosen, "openai")["key_from"] == "environment"


def test_video_save_and_remove_local_server(rpc: Rpc, video_fakes: list[str]) -> None:
    bad = rpc.call(
        "video.save_server",
        {"address": "http://unreachable:11434", "model": "qwen2.5vl:7b"},
    )
    assert bad["works"] is False
    assert bad["video"]["chosen"] is None

    ok = rpc.call(
        "video.save_server",
        {"address": "http://localhost:11434", "model": "qwen2.5vl:7b"},
    )
    assert ok["works"] is True
    assert ok["video"]["chosen"] == "model-server:qwen2.5vl:7b"
    assert ok["video"]["server"]["address"] == "http://localhost:11434/v1"
    assert ok["video"]["server"]["model"] == "qwen2.5vl:7b"
    assert video_models.watches_videos() is True

    removed = rpc.call("video.remove_server", {})
    assert removed["chosen"] is None
    assert removed["server"]["address"] is None
    assert video_models.watches_videos() is False
