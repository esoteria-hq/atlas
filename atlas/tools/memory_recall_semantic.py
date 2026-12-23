"""Semantic ranker for Archived memory recall and `RecallMemory`: embeds non-forgotten archived
and historical facts with Atlas's active local or cloud embedding model into a bounded in-memory
LRU cache and returns similarity-ranked indices above the model's calibrated floor."""

from __future__ import annotations

import hashlib
import logging
import math
import threading
from collections import OrderedDict
from collections.abc import Sequence
from typing import Any

import numpy as np

from atlas import config_embeddings, local_embeddings
from atlas.embedding_models import CloudEmbeddingModel, EmbeddingModel, LocalEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.memory import learnings

logger = logging.getLogger(__name__)

_CACHE_LIMIT = 2_048
_EMBED_BATCH_SIZE = 128
_LOCK = threading.RLock()
_VECTOR_CACHE: OrderedDict[tuple[str, str], np.ndarray[Any, Any]] = OrderedDict()


def clear_cache() -> None:
    """Drop all cached memory-fact vectors (used on Forget Everything and in tests)."""
    with _LOCK:
        _VECTOR_CACHE.clear()


def _text_digest(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:24]


def _normalize(vec: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    arr = vec.astype(np.float32, copy=False).reshape(-1)
    norm_sq = float(np.dot(arr, arr))
    if abs(norm_sq - 1.0) <= 1e-5:
        return arr
    if norm_sq > 1e-24:
        arr = (arr / math.sqrt(norm_sq)).astype(np.float32, copy=False)
    return arr


def _embed_sync(
    model: EmbeddingModel, texts: list[str], *, is_query: bool
) -> np.ndarray[Any, Any] | None:
    if isinstance(model, LocalEmbeddingModel):
        if local_embeddings.on_disk(model) is None:
            return None
        return local_embeddings.embed_local(model, texts, is_query=is_query)
    assert isinstance(model, CloudEmbeddingModel)
    key = config_embeddings.embedding_key_value(model.key)
    if key is None:
        return None
    return cloud_embeddings.embed_cloud_sync(model, key, texts)


def _embed_batched_sync(
    model: EmbeddingModel, texts: Sequence[str], *, is_query: bool
) -> np.ndarray[Any, Any] | None:
    if len(texts) <= _EMBED_BATCH_SIZE:
        return _embed_sync(model, list(texts), is_query=is_query)
    batches: list[np.ndarray[Any, Any]] = []
    for start in range(0, len(texts), _EMBED_BATCH_SIZE):
        part = _embed_sync(model, list(texts[start : start + _EMBED_BATCH_SIZE]), is_query=is_query)
        if part is None:
            return None
        batches.append(part)
    return np.vstack(batches)


def _fact_vectors(model: EmbeddingModel, texts: Sequence[str]) -> list[np.ndarray[Any, Any]] | None:
    digests = [_text_digest(text) for text in texts]
    missing: list[tuple[int, str, str]] = []
    vectors: list[np.ndarray[Any, Any] | None] = [None] * len(texts)
    with _LOCK:
        for idx, (text, digest) in enumerate(zip(texts, digests, strict=True)):
            key = (model.id, digest)
            cached = _VECTOR_CACHE.get(key)
            if cached is not None and cached.size == model.dimensions:
                _VECTOR_CACHE.move_to_end(key)
                vectors[idx] = cached
            else:
                missing.append((idx, digest, text))

    if missing:
        embedded = _embed_batched_sync(model, [text for _, _, text in missing], is_query=False)
        if embedded is None:
            return None
        with _LOCK:
            for row_idx, (idx, digest, _) in enumerate(missing):
                vec = _normalize(embedded[row_idx])
                vectors[idx] = vec
                key = (model.id, digest)
                _VECTOR_CACHE[key] = vec
                _VECTOR_CACHE.move_to_end(key)
                while len(_VECTOR_CACHE) > _CACHE_LIMIT:
                    _VECTOR_CACHE.popitem(last=False)

    return (
        [vec for vec in vectors if vec is not None] if all(v is not None for v in vectors) else None
    )


def _score_with_model(
    model: EmbeddingModel, cleaned: str, texts: Sequence[str]
) -> list[tuple[int, float]]:
    query_mat = _embed_sync(model, [cleaned], is_query=True)
    if query_mat is None:
        return []
    query_vec = _normalize(query_mat[0])
    fact_vecs = _fact_vectors(model, texts)
    if not fact_vecs:
        return []
    mat = np.vstack(fact_vecs)
    if mat.shape[1] != query_vec.shape[0]:
        return []
    scores = mat @ query_vec
    hits = np.flatnonzero(scores >= model.floor)
    scored = [(int(idx), float(scores[int(idx)])) for idx in hits]
    scored.sort(key=lambda pair: (-pair[1], pair[0]))
    return scored


def rank_facts(query: str, texts: Sequence[str]) -> list[tuple[int, float]]:
    """Return `(index, cosine_similarity)` pairs above the active model's floor, best first."""
    cleaned = query.strip()
    model = config_embeddings.active_embedding_model() if cleaned and texts else None
    if model is None:
        return []
    try:
        return _score_with_model(model, cleaned, texts)
    except Exception as error:  # noqa: BLE001 - Archived memory recall falls back cleanly to lexical
        logger.debug("Archived memory semantic recall fell back to lexical: %s", error)
        return []


def register() -> None:
    """Attach `rank_facts` as the semantic ranker for `atlas.memory.learnings`."""
    learnings.register_semantic_ranker(rank_facts)
