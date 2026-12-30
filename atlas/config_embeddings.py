"""Embedding settings: which embedding model `config.yaml`'s `embeddings: model:` chooses, and
the safe fallback to `None` (static skill list) whenever no chosen model is downloaded or keyed."""

import json
import logging
import os
import tempfile
from typing import Any, Literal, cast

import yaml

from atlas import embedding_models, key_file, local_embeddings, paths
from atlas.config_file import load
from atlas.config_profile import capabilities
from atlas.config_text import replace_setting
from atlas.embedding_models import (
    OFF,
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


def _has_embedding_key(key_name: str) -> bool:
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
    list. Never returns a local model that isn't on disk or a cloud model without a key. On
    hosted profiles (`local_embeddings` off), defaults to OpenAI's small embedding model when
    `OPENAI_API_KEY` is present unless explicitly set to `"off"`."""
    chosen = explicit_embedding_model()
    if chosen == OFF:
        return None
    if isinstance(chosen, LocalEmbeddingModel):
        return chosen if local_embeddings.on_disk(chosen) is not None else None
    if isinstance(chosen, CloudEmbeddingModel):
        return chosen if _has_embedding_key(chosen.key) else None
    if not capabilities().local_embeddings:
        default_cloud = embedding_models.OPENAI_SMALL
        return default_cloud if _has_embedding_key(default_cloud.key) else None
    for model in embedding_models.LOCAL:
        if local_embeddings.on_disk(model) is not None:
            return model
    return None


def may_embed_ahead(model: EmbeddingModel) -> bool:
    """Whether `model` may be given the user's text before a search needs it: it runs on this
    computer, or the user chose it. The hosted default is a provider nobody chose."""
    return isinstance(model, LocalEmbeddingModel) or explicit_embedding_model() == model


def save_embedding_model(model_id: str) -> None:
    """Use the embedding model `model_id` names from now on (`"off"` keeps the static skill list),
    in `embeddings:` beside any other embedding settings."""
    path = paths.config_file()
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    value = json.dumps({**_embeddings(), "model": model_id})
    try:
        updated = replace_setting(text, "embeddings", value)
    except yaml.YAMLError as error:
        raise ValueError("config.yaml's embeddings wasn't saved: it can't be read back.") from error
    if updated == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".config.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(updated)
        os.replace(temp_name, path)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise


def _embeddings() -> dict[str, Any]:
    section = load(paths.config_file()).get("embeddings")
    return cast(dict[str, Any], section) if isinstance(section, dict) else {}
