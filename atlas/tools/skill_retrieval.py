"""Per-turn semantic skill retrieval: embeds available skill descriptions once per model into
SQLite (`store.skill_embeddings`), embeds the user's message, and formats the Top-K matching skills
above the model's similarity floor as `<relevant_skills>`."""

import asyncio
import hashlib
import json
import logging
import sqlite3
from collections.abc import Collection
from typing import TYPE_CHECKING, Any

import numpy as np

from atlas import config_embeddings, local_embeddings
from atlas.embedding_models import CloudEmbeddingModel, EmbeddingModel, LocalEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.skills import catalog as skill_catalog
from atlas.store import skill_embeddings
from atlas.tools.instruction_parts import (
    CHAT_LOAD_FIRST,
    register_relevant_skills_retriever,
    skill_line,
)
from atlas.tools.skill_guides import connected_connectors, core_skills, listed

if TYPE_CHECKING:
    from atlas.tools.registry import ToolContext

logger = logging.getLogger(__name__)

TOP_K = 15
RELEVANT_SKILLS_OPEN = "<relevant_skills>"
RELEVANT_SKILLS_CLOSE = "</relevant_skills>"
_RELEVANT_HEADER = (
    "Skills retrieved as potentially relevant to this message (load one with Skill(name=...) "
    "ONLY if the request genuinely needs that workflow; skip them for simple replies or unrelated "
    "asks):"
)


def _skill_text(skill: dict[str, Any]) -> str:
    name = str(skill.get("name", ""))
    desc = " ".join(str(skill.get("description", "")).split())
    return f"{name}: {desc}" if desc else name


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


async def _embed(
    model: EmbeddingModel, texts: list[str], *, is_query: bool = False
) -> np.ndarray[Any, Any]:
    if isinstance(model, LocalEmbeddingModel):
        return await asyncio.to_thread(
            local_embeddings.embed_local, model, texts, is_query=is_query
        )
    assert isinstance(model, CloudEmbeddingModel)
    key = config_embeddings.embedding_key_value(model.key)
    if key is None:
        raise cloud_embeddings.CloudEmbeddingError(f"Missing {model.key}")
    return await cloud_embeddings.embed_cloud(model, key, texts)


async def _skill_vectors(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    pool: list[dict[str, Any]],
) -> dict[str, np.ndarray[Any, Any]]:
    cached = skill_embeddings.load_vectors(connection, model.id)
    vectors: dict[str, np.ndarray[Any, Any]] = {}
    missing: list[tuple[str, str, str]] = []
    for skill in pool:
        name = str(skill.get("name", ""))
        text = _skill_text(skill)
        digest = _content_hash(text)
        hit = cached.get(name)
        if hit is not None and hit[0] == digest:
            vec = np.frombuffer(hit[1], dtype=np.float32)
            if vec.size == model.dimensions:
                vectors[name] = vec
                continue
        missing.append((name, digest, text))

    if missing:
        embedded = await _embed(model, [text for _, _, text in missing], is_query=False)
        to_save: list[tuple[str, str, bytes]] = []
        for idx, (name, digest, _) in enumerate(missing):
            vec = embedded[idx].astype(np.float32, copy=False)
            vectors[name] = vec
            to_save.append((name, digest, vec.tobytes()))
        skill_embeddings.save_vectors(connection, model.id, to_save)
    return vectors


async def relevant_skills_for_skills(
    connection: sqlite3.Connection,
    query: str,
    skills: list[dict[str, Any]],
    *,
    top_k: int = TOP_K,
    exclude: Collection[str] = CHAT_LOAD_FIRST,
) -> str:
    """Rank `skills` (excluding `exclude`) against `query` using the active embedding model and
    return `<relevant_skills>...</relevant_skills>` or `""`."""
    cleaned = query.strip()
    if not cleaned:
        return ""
    model = config_embeddings.active_embedding_model()
    if model is None:
        return ""
    excluded = frozenset(exclude)
    pool = [
        skill
        for skill in skills
        if not skill.get("subagent_only") and str(skill.get("name", "")) not in excluded
    ]
    if not pool:
        return ""
    try:
        vectors = await _skill_vectors(connection, model, pool)
        query_vec = (await _embed(model, [cleaned], is_query=True))[0]
    except Exception as error:  # noqa: BLE001 - never break a chat turn on embedding failure
        logger.warning("Skill embedding retrieval fell back to empty: %s", error)
        return ""

    scored: list[tuple[float, dict[str, Any]]] = []
    for skill in pool:
        vec = vectors.get(str(skill.get("name", "")))
        if vec is None or vec.shape != query_vec.shape:
            continue
        score = float(np.dot(query_vec, vec))
        if score >= model.floor:
            scored.append((score, skill))
    scored.sort(key=lambda item: item[0], reverse=True)
    chosen = [skill for _, skill in scored[:top_k]]
    if not chosen:
        return ""
    return "\n".join(
        [
            RELEVANT_SKILLS_OPEN,
            _RELEVANT_HEADER,
            *(skill_line(skill) for skill in chosen),
            RELEVANT_SKILLS_CLOSE,
        ]
    )


async def relevant_skills_note(
    context: "ToolContext",
    query: str,
    tool_names: Collection[str] | None = None,
    *,
    skills: list[dict[str, Any]] | None = None,
) -> str:
    """Per-turn `<relevant_skills>` note for `query` from the run's live skill catalog."""
    offered = frozenset(tool_names if tool_names is not None else context.catalog.offered)
    if "Skill" not in offered:
        return ""
    if skills is None:
        connected = connected_connectors(context.database)
        available = listed(
            skill_catalog.catalog(offered, extra_roots=context.catalog.skill_roots),
            connected,
            include_templates=True,
        )
        skills = json.loads(skill_catalog.metadata(available))
    assert skills is not None
    exclude = (
        CHAT_LOAD_FIRST if context.run.toolset == "compose" else CHAT_LOAD_FIRST | core_skills()
    )
    return await relevant_skills_for_skills(context.database, query, skills, exclude=exclude)


async def warm_skill_cache(connection: sqlite3.Connection) -> int:
    """Pre-embed non-core available skills into `skill_embeddings` for the active model so the
    first user message hits warm vectors (~5 ms instead of ~2 s). Returns skills embedded."""
    model = config_embeddings.active_embedding_model()
    if model is None:
        return 0
    connected = connected_connectors(connection)
    available = listed(skill_catalog.catalog(), connected, include_templates=True)
    skills = json.loads(skill_catalog.metadata(available))
    excluded = CHAT_LOAD_FIRST | core_skills()
    pool = [
        skill
        for skill in skills
        if not skill.get("subagent_only") and str(skill.get("name", "")) not in excluded
    ]
    if not pool:
        return 0
    try:
        await _skill_vectors(connection, model, pool)
    except Exception as error:  # noqa: BLE001 - best-effort startup warm-up
        logger.warning("Skill embedding warm-up skipped: %s", error)
        return 0
    return len(pool)


def register() -> None:
    """Wire per-turn semantic skill retrieval into the instruction facade for the harness."""
    register_relevant_skills_retriever(relevant_skills_note)


register()
