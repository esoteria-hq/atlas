"""Embedding settings: which embedding model `config.yaml`'s `embeddings: model:` chooses, and
the safe fallback to `None` (static skill list) whenever no chosen model is downloaded or keyed."""

import logging
import os
from typing import Any, Literal, cast

from atlas import embedding_models, key_file, local_embeddings, paths
from atlas.config_file import load
from atlas.config_profile import self_hosted
from atlas.embedding_models import (
    OFF,
    OPENAI_SMALL,
    CloudEmbeddingModel,
    EmbeddingModel,
    LocalEmbeddingModel,
)

logger = logging.getLogger(__name__)


def explicit_embedding_model() -> EmbeddingModel | Literal["off"] | None:
    """The explicit `embeddings: model:` choice in config.yaml, `"off"` when disabled, or None."""
    chosen = _embeddings().get("model")
    if chosen is None:
        return None
    raw = str(chosen).strip()
    if not raw:
        return None
    if raw == OFF:
        return OFF
    model = embedding_models.choice(raw)
    if model is None:
        logger.warning("embeddings.model %r is no model Atlas knows; using static skills", chosen)
        return None
    return model


def has_embedding_key(key_name: str) -> bool:
    """Whether `key_name` is available in the process environment or the profile's key file."""
    return embedding_key_value(key_name) is not None


def embedding_key_value(key_name: str) -> str | None:
    """The secret value for `key_name` from the environment or the profile's key file."""
    env = os.environ.get(key_name)
    if env:
        return env
    saved = key_file.values((key_name,)).get(key_name)
    return saved or None


def active_embedding_model() -> EmbeddingModel | None:
    """The embedding model Atlas actually uses right now, or None to fall back to the static skill
    list. Never returns a local model that isn't on disk or a cloud model without a key."""
    chosen = explicit_embedding_model()
    if chosen == OFF:
        return None
    if isinstance(chosen, LocalEmbeddingModel):
        return chosen if local_embeddings.on_disk(chosen) is not None else None
    if isinstance(chosen, CloudEmbeddingModel):
        return chosen if has_embedding_key(chosen.key) else None
    if not self_hosted():
        return OPENAI_SMALL if has_embedding_key(OPENAI_SMALL.key) else None
    for model in embedding_models.LOCAL:
        if local_embeddings.on_disk(model) is not None:
            return model
    return None


def _embeddings() -> dict[str, Any]:
    section = load(paths.config_file()).get("embeddings")
    return cast(dict[str, Any], section) if isinstance(section, dict) else {}
