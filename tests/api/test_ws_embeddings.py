"""Settings › Models › Embeddings over /ws: local ONNX models, cloud providers, safe fallback to
static skill list when nothing is downloaded/configured, key validation, and delete protection."""

from pathlib import Path
from typing import Any

import pytest

from atlas import config_embeddings, local_embeddings
from atlas.embedding_models import (
    BGE_BASE,
    BGE_SMALL,
    OFF,
    OPENAI_SMALL,
    CloudEmbeddingModel,
    LocalEmbeddingModel,
)
from atlas.integrations import cloud_embeddings
from atlas.integrations.cloud_embeddings import KeyCheck
from tests.api.rpc import Rpc, RpcError

GOOD_KEY = "sk-user-valid-openai-key"


@pytest.fixture
def openai_check(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    tried: list[str] = []

    async def check(model: CloudEmbeddingModel, key: str, **_: Any) -> KeyCheck:
        tried.append(key)
        if key == GOOD_KEY:
            return KeyCheck(True, f"Your {model.provider.name} key works.")
        return KeyCheck(False, f"{model.provider.name} refused that key.")

    monkeypatch.setattr(cloud_embeddings, "check_key", check)
    return tried


def _local(view: dict[str, Any], model_id: str) -> dict[str, Any]:
    return next(model for model in view["local"] if model["id"] == model_id)


def test_embeddings_get_lists_local_and_cloud_and_defaults_to_static(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    view = rpc.call("embeddings.get", {})

    assert view["chosen"] is None
    assert view["active_mode"] == "static"
    assert [m["id"] for m in view["local"]] == [BGE_BASE.id, BGE_SMALL.id]
    assert _local(view, BGE_BASE.id)["state"] == "missing"
    assert _local(view, BGE_BASE.id)["ram_mb"] == BGE_BASE.ram_mb
    assert [m["provider"]["id"] for m in view["cloud"]] == ["openai"]
    assert view["cloud"][0]["provider"]["key_from"] is None


def test_embeddings_choose_refuses_missing_local_and_unkeyed_cloud(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RpcError):
        rpc.call("embeddings.choose", {"model": BGE_BASE.id})
    with pytest.raises(RpcError):
        rpc.call("embeddings.choose", {"model": OPENAI_SMALL.id})
    with pytest.raises(RpcError):
        rpc.call("embeddings.choose", {"model": "not-a-model"})


def test_embeddings_save_test_choose_and_remove_cloud_key(
    rpc: Rpc, openai_check: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # Bad key is refused and never saved
    bad = rpc.call("embeddings.save_key", {"provider": "openai", "key": "sk-bad-key"})
    assert bad["works"] is False
    assert bad["embeddings"]["cloud"][0]["provider"]["key_from"] is None

    # Good key is verified, saved, and never echoed back
    saved = rpc.call(
        "embeddings.save_key",
        {"provider": "openai", "key": GOOD_KEY, "model": "text-embedding-3-small"},
    )
    assert saved["works"] is True
    assert GOOD_KEY not in str(saved)
    assert saved["embeddings"]["chosen"] == OPENAI_SMALL.id
    assert saved["embeddings"]["active_mode"] == "cloud"
    assert saved["embeddings"]["cloud"][0]["provider"]["key_from"] == "key_file"

    # Test key uses saved key
    tested = rpc.call("embeddings.test_key", {"provider": "openai"})
    assert tested["works"] is True
    assert openai_check[-1] == GOOD_KEY

    # Switch explicitly to off (built-in static list)
    off_view = rpc.call("embeddings.choose", {"model": OFF})
    assert off_view["chosen"] == OFF
    assert off_view["active_mode"] == "static"
    assert config_embeddings.active_embedding_model() is None

    # Switch back to cloud, then remove key -> falls back to static
    on_view = rpc.call("embeddings.choose", {"model": OPENAI_SMALL.id})
    assert on_view["active_mode"] == "cloud"
    after_remove = rpc.call("embeddings.remove_key", {"provider": "openai"})
    assert after_remove["cloud"][0]["provider"]["key_from"] is None
    assert after_remove["active_mode"] == "static"


def test_embeddings_local_choose_and_delete_protection(
    rpc: Rpc, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    installed = local_embeddings.InstalledEmbedding(
        folder=tmp_path, weights=tmp_path / "model.onnx", vocab=tmp_path / "vocab.txt"
    )
    present = {BGE_BASE.id: installed}

    def _fake_on_disk(m: LocalEmbeddingModel) -> local_embeddings.InstalledEmbedding | None:
        return present.get(m.id)

    monkeypatch.setattr(local_embeddings, "on_disk", _fake_on_disk)

    view = rpc.call("embeddings.choose", {"model": BGE_BASE.id})
    assert view["chosen"] == BGE_BASE.id
    assert view["active_mode"] == "local"

    # Cannot delete the active local model while it is in use
    with pytest.raises(RpcError):
        rpc.call("embeddings.delete", {"model": BGE_BASE.id})

    # Switching to off allows deleting it cleanly
    rpc.call("embeddings.choose", {"model": OFF})

    async def fake_delete(self: Any, model: Any) -> None:
        present.pop(model.id, None)

    monkeypatch.setattr(local_embeddings.LocalEmbeddingDownloads, "delete", fake_delete)
    after = rpc.call("embeddings.delete", {"model": BGE_BASE.id})
    assert _local(after, BGE_BASE.id)["state"] == "missing"
