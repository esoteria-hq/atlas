"""Tests for embedding model registry, local ONNX downloads/tokenization, and config fallback."""

import hashlib
from pathlib import Path

import httpx
import pytest

from atlas import config_embeddings, config_profile, embedding_models, local_embeddings
from atlas.embedding_models import (
    BGE_BASE,
    BGE_SMALL,
    OFF,
    OPENAI_SMALL,
    LocalEmbeddingModel,
    PinnedFile,
)


def _pinned(name: str, data: bytes) -> PinnedFile:
    return PinnedFile(
        name=name,
        url=f"https://example.test/{name}",
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )


def _fake_local_model(onnx_bytes: bytes, vocab_bytes: bytes) -> LocalEmbeddingModel:
    return LocalEmbeddingModel(
        id="test-local",
        name="Test Local",
        summary="Small test model",
        weights=_pinned("model.onnx", onnx_bytes),
        vocab=_pinned("vocab.txt", vocab_bytes),
        dimensions=4,
        pooling="cls",
        query_prefix="query: ",
        floor=0.45,
        ram_mb=50,
    )


def test_embedding_model_registry_and_lookup() -> None:
    assert embedding_models.DEFAULT_LOCAL == BGE_BASE
    assert embedding_models.choice(BGE_BASE.id) == BGE_BASE
    assert embedding_models.choice(BGE_SMALL.id) == BGE_SMALL
    assert embedding_models.choice(OPENAI_SMALL.id) == OPENAI_SMALL
    assert embedding_models.choice("unknown-model") is None

    custom = embedding_models.for_provider("openai", "text-embedding-3-large")
    assert custom.id == "openai:text-embedding-3-large"
    assert custom.model == "text-embedding-3-large"
    assert embedding_models.choice("openai:text-embedding-3-large") == custom


def test_wordpiece_tokenizer_handles_subwords_punctuation_and_accents(tmp_path: Path) -> None:
    vocab = tmp_path / "vocab.txt"
    vocab.write_text(
        "\n".join(
            ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "hello", "world", "!", "play", "##ing", "cafe"]
        )
        + "\n",
        encoding="utf-8",
    )
    tok = local_embeddings.WordPieceTokenizer(vocab, max_len=16)
    ids, mask, type_ids = tok.encode_batch(["Hello, café playing!"])
    assert ids.shape == mask.shape == type_ids.shape
    tokens = [int(x) for x in ids[0]]
    assert tokens[0] == 2  # [CLS]
    assert tokens[-1] == 3  # [SEP]
    assert 4 in tokens  # hello
    assert 9 in tokens  # cafe (accent stripped)
    assert 7 in tokens and 8 in tokens  # play + ##ing
    assert 6 in tokens  # !
    assert all(int(x) == 1 for x in mask[0])


@pytest.mark.anyio
async def test_local_embedding_install_verifies_checksum_and_supports_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    onnx_bytes = b"fake-onnx-model-bytes"
    vocab_bytes = b"[PAD]\n[UNK]\n[CLS]\n[SEP]\n"
    model = _fake_local_model(onnx_bytes, vocab_bytes)

    assert local_embeddings.on_disk(model) is None

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("model.onnx"):
            return httpx.Response(200, content=onnx_bytes)
        if request.url.path.endswith("vocab.txt"):
            return httpx.Response(200, content=vocab_bytes)
        return httpx.Response(404)

    seen_progress: list[tuple[int, int]] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        installed = await local_embeddings.install(
            model, http=client, progress=lambda rec, tot: seen_progress.append((rec, tot))
        )

    assert installed.weights.read_bytes() == onnx_bytes
    assert installed.vocab.read_bytes() == vocab_bytes
    assert local_embeddings.on_disk(model) == installed
    assert seen_progress and seen_progress[-1][0] == len(onnx_bytes) + len(vocab_bytes)

    downloads = local_embeddings.LocalEmbeddingDownloads()
    assert downloads.state(model) == "installed"
    await downloads.delete(model)
    assert local_embeddings.on_disk(model) is None
    assert downloads.state(model) == "missing"


@pytest.mark.anyio
async def test_local_embedding_install_refuses_corrupt_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    model = _fake_local_model(b"expected-bytes", b"[PAD]\n")

    def bad_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"tampered-bytes")

    async with httpx.AsyncClient(transport=httpx.MockTransport(bad_handler)) as client:
        with pytest.raises(local_embeddings.BadCopy):
            await local_embeddings.install(model, http=client)

    assert local_embeddings.on_disk(model) is None


def test_config_embeddings_fallback_and_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # Self-hosted, nothing downloaded, no explicit choice -> static fallback (None)
    monkeypatch.setattr(config_profile, "self_hosted", lambda: True)
    assert config_embeddings.active_embedding_model() is None

    # Even with OPENAI_API_KEY on self-hosted, unset stays static until user opts in or downloads
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    assert config_embeddings.active_embedding_model() is None

    # Hosted (not self-hosted) without explicit config auto-activates OpenAI small when keyed
    monkeypatch.setattr(config_profile, "self_hosted", lambda: False)
    assert config_embeddings.active_embedding_model() == OPENAI_SMALL
    # ... but nobody chose it, so it gets no text ahead of a search until the user picks it
    assert not config_embeddings.may_embed_ahead(OPENAI_SMALL)
    assert config_embeddings.may_embed_ahead(BGE_BASE)
    config_embeddings.save_embedding_model(OPENAI_SMALL.id)
    assert config_embeddings.may_embed_ahead(OPENAI_SMALL)
    config_embeddings.save_embedding_model("")

    # Hosted without OPENAI_API_KEY falls back to static (None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert config_embeddings.active_embedding_model() is None

    # Explicit "off" keeps embeddings off on both hosted and self-hosted even when keyed
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    config_embeddings.save_embedding_model(OFF)
    assert config_embeddings.explicit_embedding_model() == OFF
    assert config_embeddings.active_embedding_model() is None

    # Explicit cloud model works on self-hosted when keyed, falls back to None when unkeyed
    monkeypatch.setattr(config_profile, "self_hosted", lambda: True)
    config_embeddings.save_embedding_model(OPENAI_SMALL.id)
    assert config_embeddings.active_embedding_model() == OPENAI_SMALL
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert config_embeddings.active_embedding_model() is None


@pytest.mark.anyio
async def test_keep_ready_auto_starts_default_local_model_and_warms_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.api import embedding_handlers
    from atlas.store import db
    from atlas.tools import skill_retrieval

    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(config_profile, "self_hosted", lambda: True)

    started: list[str] = []
    warmed_calls: list[int] = []

    class _FakeDownloads(local_embeddings.LocalEmbeddingDownloads):
        def start(
            self, model: LocalEmbeddingModel, *, http: httpx.AsyncClient | None = None
        ) -> None:
            started.append(model.id)

    async def _fake_warm(_conn: object) -> int:
        warmed_calls.append(1)
        return 10

    monkeypatch.setattr(skill_retrieval, "warm_skill_cache", _fake_warm)
    monkeypatch.setattr(skill_retrieval, "_left_to_warm", {})

    conn = db.connect()
    try:
        downloads = _FakeDownloads()
        warmed: set[str] = set()

        # Self-hosted, unset, nothing on disk -> auto-starts DEFAULT_LOCAL download
        await embedding_handlers.keep_ready(conn, downloads, warmed)
        assert started == [BGE_BASE.id]
        assert warmed_calls == []

        # Explicit "off" -> never auto-downloads or warms
        started.clear()
        config_embeddings.save_embedding_model(OFF)
        await embedding_handlers.keep_ready(conn, downloads, warmed)
        assert started == []
        assert warmed_calls == []

        # Once active (e.g. hosted with OPENAI_API_KEY), warms skill cache once
        monkeypatch.setattr(config_profile, "self_hosted", lambda: False)
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
        config_embeddings.save_embedding_model("")
        await embedding_handlers.keep_ready(conn, downloads, warmed)
        await embedding_handlers.keep_ready(conn, downloads, warmed)
        assert started == []
        assert warmed_calls == [1]
        assert OPENAI_SMALL.id in warmed
    finally:
        conn.close()

    # Explicit local model falls back to None if missing on disk, activates once present
    config_embeddings.save_embedding_model(BGE_BASE.id)
    assert config_embeddings.active_embedding_model() is None

    def _fake_on_disk(m: LocalEmbeddingModel) -> local_embeddings.InstalledEmbedding | None:
        if m == BGE_BASE:
            return local_embeddings.InstalledEmbedding(tmp_path, tmp_path / "m", tmp_path / "v")
        return None

    monkeypatch.setattr(local_embeddings, "on_disk", _fake_on_disk)
    assert config_embeddings.active_embedding_model() == BGE_BASE
