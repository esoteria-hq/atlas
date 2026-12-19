"""Per-turn semantic skill retrieval: embeds available skill descriptions once per model into
SQLite (`store.skill_embeddings`), embeds the user's message, and formats the Top-K matching skills
above the model's similarity floor as `<relevant_skills>`."""

import asyncio
import hashlib
import logging
import os
import sqlite3
from collections import OrderedDict
from collections.abc import Collection
from functools import lru_cache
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
_CACHE_LIMIT = 8
type _VectorMap = dict[str, tuple[str, np.ndarray[Any, Any]]]
type _PoolKey = tuple[tuple[str, str], ...]
_db_vectors: OrderedDict[tuple[str, str, int], tuple[int, int, _VectorMap]] = OrderedDict()
_matrix_cache: OrderedDict[
    tuple[str, str, int, int, int, _PoolKey], tuple[list[int], np.ndarray[Any, Any]]
] = OrderedDict()


@lru_cache(maxsize=4096)
def _skill_digest(name: str, description: str) -> tuple[str, str]:
    desc = " ".join(description.split())
    text = f"{name}: {desc}" if desc else name
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _db_state(connection: sqlite3.Connection) -> tuple[str, int, int]:
    row = connection.execute("PRAGMA database_list").fetchone()
    db_path = str(row[2]) if row and row[2] else ""
    if db_path:
        try:
            inode = os.stat(db_path).st_ino
        except OSError:
            inode = 0
        db_key = f"{db_path}:{inode}"
    else:
        db_key = f":memory:{id(connection)}"
    dv_row = connection.execute("PRAGMA data_version").fetchone()
    return db_key, int(dv_row[0]) if dv_row else 0, connection.total_changes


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


def _decode_db_vectors(connection: sqlite3.Connection, model: EmbeddingModel) -> _VectorMap:
    loaded: _VectorMap = {}
    for name, (digest, blob) in skill_embeddings.load_vectors(connection, model.id).items():
        vec = np.frombuffer(blob, dtype=np.float32)
        if vec.size == model.dimensions:
            loaded[name] = (digest, vec)
    return loaded


def _put_lru[K, V](cache: OrderedDict[K, V], key: K, value: V) -> None:
    cache[key] = value
    cache.move_to_end(key)
    if len(cache) > _CACHE_LIMIT:
        cache.popitem(last=False)


async def _skill_matrix(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    pool: list[dict[str, Any]],
) -> tuple[list[int], np.ndarray[Any, Any]]:
    db_key, data_version, total_changes = _db_state(connection)
    items = [
        (name, *_skill_digest(name, str(skill.get("description", ""))))
        for skill in pool
        for name in (str(skill.get("name", "")),)
    ]
    pool_key: _PoolKey = tuple((name, digest) for name, _, digest in items)
    mat_key = (db_key, model.id, model.dimensions, data_version, total_changes, pool_key)
    if mat_key in _matrix_cache:
        _matrix_cache.move_to_end(mat_key)
        return _matrix_cache[mat_key]

    vec_key = (db_key, model.id, model.dimensions)
    cached_entry = _db_vectors.get(vec_key)
    cached_map = (
        cached_entry[2]
        if cached_entry is not None
        and cached_entry[0] == data_version
        and cached_entry[1] == total_changes
        else None
    )
    if cached_map is None or any(
        (hit := cached_map.get(name)) is None or hit[0] != digest for name, _, digest in items
    ):
        cached_map = _decode_db_vectors(connection, model)
        _put_lru(_db_vectors, vec_key, (data_version, total_changes, cached_map))

    missing: list[tuple[str, str, str]] = []
    for name, text, digest in items:
        hit = cached_map.get(name)
        if hit is None or hit[0] != digest:
            missing.append((name, digest, text))

    if missing:
        embedded = await _embed(model, [text for _, _, text in missing], is_query=False)
        to_save: list[tuple[str, str, bytes]] = []
        for idx, (name, digest, _) in enumerate(missing):
            vec = embedded[idx].astype(np.float32, copy=False)
            if vec.size == model.dimensions:
                cached_map[name] = (digest, vec)
            to_save.append((name, digest, vec.tobytes()))
        skill_embeddings.save_vectors(connection, model.id, to_save)
        _, data_version, total_changes = _db_state(connection)
        _put_lru(_db_vectors, vec_key, (data_version, total_changes, cached_map))
        mat_key = (db_key, model.id, model.dimensions, data_version, total_changes, pool_key)

    indices: list[int] = []
    rows: list[np.ndarray[Any, Any]] = []
    for idx, (name, _, digest) in enumerate(items):
        hit = cached_map.get(name)
        if hit is not None and hit[0] == digest:
            indices.append(idx)
            rows.append(hit[1])
    mat = (
        np.vstack(rows).astype(np.float32, copy=False)
        if rows
        else np.empty((0, model.dimensions), dtype=np.float32)
    )
    _put_lru(_matrix_cache, mat_key, (indices, mat))
    return indices, mat


def _top_indices(
    mat: np.ndarray[Any, Any],
    query_vec: np.ndarray[Any, Any],
    *,
    floor: float,
    top_k: int,
) -> list[int]:
    if mat.shape[0] == 0 or query_vec.ndim != 1 or query_vec.shape[0] != mat.shape[1]:
        return []
    scores = mat @ query_vec
    hits = np.flatnonzero(scores >= floor)
    if hits.size == 0:
        return []
    scored = [(float(scores[int(i)]), int(i)) for i in hits]
    scored.sort(key=lambda item: item[0], reverse=True)
    return [row_idx for _, row_idx in scored[:top_k]]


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
    model = config_embeddings.active_embedding_model() if cleaned else None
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
        (indices, mat), query_batch = await asyncio.gather(
            _skill_matrix(connection, model, pool),
            _embed(model, [cleaned], is_query=True),
        )
        query_vec = query_batch[0]
    except Exception as error:  # noqa: BLE001 - never break a chat turn on embedding failure
        logger.warning("Skill embedding retrieval fell back to empty: %s", error)
        return ""

    top_rows = _top_indices(mat, query_vec, floor=model.floor, top_k=top_k)
    if not top_rows:
        return ""
    chosen = [pool[indices[row_idx]] for row_idx in top_rows]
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
        skills = skill_catalog.metadata_entries(available)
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
    skills = skill_catalog.metadata_entries(available)
    excluded = CHAT_LOAD_FIRST | core_skills()
    pool = [
        skill
        for skill in skills
        if not skill.get("subagent_only") and str(skill.get("name", "")) not in excluded
    ]
    if not pool:
        return 0
    try:
        await _skill_matrix(connection, model, pool)
    except Exception as error:  # noqa: BLE001 - best-effort startup warm-up
        logger.warning("Skill embedding warm-up skipped: %s", error)
        return 0
    return len(pool)


def register() -> None:
    """Wire per-turn semantic skill retrieval into the instruction facade for the harness."""
    register_relevant_skills_retriever(relevant_skills_note)


register()
