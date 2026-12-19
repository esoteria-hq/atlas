"""Hybrid semantic + FTS5 retrieval for `SearchPastChats` and `SearchRolodex`: caches document
vectors in SQLite (`store.search_embeddings`) using Atlas's active embedding model and fuses FTS5
keyword ranks with cosine-similarity ranks via Reciprocal Rank Fusion (RRF), falling back cleanly
to pure FTS5 when embeddings are disabled or unavailable."""

import asyncio
import hashlib
import logging
import os
import re
import sqlite3
from collections import OrderedDict
from collections.abc import Hashable, Sequence
from functools import lru_cache
from typing import Any, Required, TypedDict, Unpack, cast

import numpy as np

from atlas import config_embeddings, local_embeddings, paths
from atlas.embedding_models import CloudEmbeddingModel, EmbeddingModel, LocalEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.store import rolodex_pages as pages
from atlas.store import search_embeddings, session_search
from atlas.store.rolodex_page_index import Found, Hit, PageDocument
from atlas.store.rolodex_top_block import is_handle
from atlas.store.session_search import MessageCandidate, MessageMatch
from atlas.store.sessions import Role, Source

logger = logging.getLogger(__name__)

RRF_K = 60
MAX_CANDIDATES = 500
_MAX_EMBED_CHARS = 2000
_SNIPPET_CHARS = 220
_ROLODEX_SAID_CHARS = 160
_INF_RANK = 10**9
_HEADING_LINE = re.compile(r"^#+\s+.*$")
_UNCERTAINTIES_NONE = re.compile(r"^Uncertainties:\s*none\.?\s*$", re.IGNORECASE)
_SKIP_TOP_KEYS = frozenset({"kind", "name", "other_names", "updated", "handles", "left_out"})
_CACHE_LIMIT = 8
type _RolodexVecMap = dict[str, tuple[str, np.ndarray[Any, Any]]]
type _RolodexDocKey = tuple[tuple[str, str], ...]
_rolodex_db_vectors: OrderedDict[tuple[str, str, int], tuple[int, int, _RolodexVecMap]] = (
    OrderedDict()
)
_rolodex_matrix_cache: OrderedDict[
    tuple[str, str, int, int, int, _RolodexDocKey],
    tuple[list[int], np.ndarray[Any, Any]],
] = OrderedDict()


@lru_cache(maxsize=2048)
def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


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


def _put_lru[K, V](cache: OrderedDict[K, V], key: K, value: V) -> None:
    cache[key] = value
    cache.move_to_end(key)
    if len(cache) > _CACHE_LIMIT:
        cache.popitem(last=False)


async def _embed(
    model: EmbeddingModel,
    texts: list[str],
    *,
    is_query: bool = False,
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


def reciprocal_rank_fusion[T: Hashable](
    primary: Sequence[T],
    secondary: Sequence[T],
    *,
    k: int = RRF_K,
) -> list[T]:
    """Fuse two ranked lists with Reciprocal Rank Fusion (`score = sum(1 / (k + rank))`). Ties
    break in favor of `primary` (exact FTS5) rank first, then `secondary` (semantic) rank."""
    primary_rank: dict[T, int] = {}
    for idx, item in enumerate(primary, start=1):
        primary_rank.setdefault(item, idx)
    secondary_rank: dict[T, int] = {}
    for idx, item in enumerate(secondary, start=1):
        secondary_rank.setdefault(item, idx)

    scores: dict[T, float] = {}
    for item, rank in primary_rank.items():
        scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    for item, rank in secondary_rank.items():
        scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)

    return sorted(
        scores,
        key=lambda item: (
            -scores[item],
            primary_rank.get(item, _INF_RANK),
            secondary_rank.get(item, _INF_RANK),
        ),
    )


def _message_embed_text(candidate: MessageCandidate) -> str:
    body = " ".join(candidate.content.split())
    if candidate.title:
        title = " ".join(candidate.title.split())
        combined = f"{title}: {body}" if title else body
    else:
        combined = body
    return combined[:_MAX_EMBED_CHARS]


def _message_snippet(content: str) -> str:
    collapsed = " ".join(content.split())
    if len(collapsed) <= _SNIPPET_CHARS:
        return collapsed
    return collapsed[: _SNIPPET_CHARS - 1].rstrip() + "…"


def _flatten_fact(value: object) -> str:
    if isinstance(value, dict):
        parts = [
            f"{k}: {text}"
            for k, v in cast("dict[str, object]", value).items()
            if (text := _flatten_fact(v))
        ]
        return "; ".join(parts)
    if isinstance(value, list):
        parts = [text for item in cast("list[object]", value) if (text := _flatten_fact(item))]
        return ", ".join(parts)
    if value is None or isinstance(value, bool):
        return ""
    return " ".join(str(value).split())


@lru_cache(maxsize=2048)
def _clean_rolodex_body(body: str) -> str:
    lines: list[str] = []
    for raw in body.splitlines():
        stripped = raw.strip()
        if not stripped or _HEADING_LINE.match(stripped) or _UNCERTAINTIES_NONE.match(stripped):
            continue
        lines.append(stripped)
    return " ".join(" ".join(lines).split())


def _rolodex_embed_text(doc: PageDocument) -> str:
    page = doc.page
    parts: list[str] = [f"{page.name} ({page.kind})"]
    other_names = page.top.get("other_names")
    if isinstance(other_names, list) and other_names:
        aliases = ", ".join(
            str(n).strip() for n in cast("list[object]", other_names) if str(n).strip()
        )
        if aliases:
            parts.append(f"Also known as: {aliases}")
    for key, value in page.top.items():
        if key in _SKIP_TOP_KEYS:
            continue
        fact = _flatten_fact(value)
        if fact:
            parts.append(f"{key}: {fact}")
    cleaned_body = _clean_rolodex_body(doc.body)
    if cleaned_body:
        parts.append(cleaned_body)
    return " | ".join(parts)[:_MAX_EMBED_CHARS]


def _rolodex_snippet(doc: PageDocument) -> str:
    cleaned = _clean_rolodex_body(doc.body)
    if not cleaned:
        return ""
    if len(cleaned) <= _ROLODEX_SAID_CHARS:
        return cleaned
    return cleaned[: _ROLODEX_SAID_CHARS - 1].rstrip() + "…"


async def _message_vectors(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    candidates: Sequence[MessageCandidate],
) -> dict[int, np.ndarray[Any, Any]]:
    cached = search_embeddings.load_message_vectors(
        connection, model.id, [c.message_id for c in candidates]
    )
    vectors: dict[int, np.ndarray[Any, Any]] = {}
    missing: list[tuple[int, str, str]] = []
    for candidate in candidates:
        text = _message_embed_text(candidate)
        digest = _content_hash(text)
        hit = cached.get(candidate.message_id)
        if hit is not None and hit[0] == digest:
            vec = np.frombuffer(hit[1], dtype=np.float32)
            if vec.size == model.dimensions:
                vectors[candidate.message_id] = vec
                continue
        missing.append((candidate.message_id, digest, text))

    if missing:
        embedded = await _embed(model, [text for _, _, text in missing], is_query=False)
        to_save: list[tuple[int, str, bytes]] = []
        for idx, (message_id, digest, _) in enumerate(missing):
            vec = embedded[idx].astype(np.float32, copy=False)
            vectors[message_id] = vec
            to_save.append((message_id, digest, vec.tobytes()))
        search_embeddings.save_message_vectors(connection, model.id, to_save)
    return vectors


def _decode_rolodex_vectors(
    connection: sqlite3.Connection, model: EmbeddingModel
) -> _RolodexVecMap:
    loaded: _RolodexVecMap = {}
    for path, (digest, blob) in search_embeddings.load_rolodex_vectors(
        connection, model.id
    ).items():
        vec = np.frombuffer(blob, dtype=np.float32)
        if vec.size == model.dimensions:
            loaded[path] = (digest, vec)
    return loaded


def _load_cached_rolodex_map(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    items: Sequence[tuple[str, str, str]],
    all_paths: Sequence[str],
) -> tuple[str, int, int, _RolodexVecMap]:
    db_key, data_version, total_changes = _db_state(connection)
    vec_key = (db_key, model.id, model.dimensions)
    cached_entry = _rolodex_db_vectors.get(vec_key)
    cached_map = (
        cached_entry[2]
        if cached_entry is not None
        and cached_entry[0] == data_version
        and cached_entry[1] == total_changes
        else None
    )
    if cached_map is None or any(
        (hit := cached_map.get(path)) is None or hit[0] != digest for path, _, digest in items
    ):
        cached_map = _decode_rolodex_vectors(connection, model)
        _put_lru(_rolodex_db_vectors, vec_key, (data_version, total_changes, cached_map))

    keep_set = set(all_paths)
    stale_paths = [path for path in cached_map if path not in keep_set]
    if stale_paths:
        search_embeddings.prune_rolodex_vectors(connection, model.id, all_paths)
        for path in stale_paths:
            cached_map.pop(path, None)
        _, data_version, total_changes = _db_state(connection)
        _put_lru(_rolodex_db_vectors, vec_key, (data_version, total_changes, cached_map))
    return db_key, data_version, total_changes, cached_map


async def _embed_missing_rolodex(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    missing: Sequence[tuple[str, str, str]],
    cached_map: _RolodexVecMap,
    vec_key: tuple[str, str, int],
) -> tuple[int, int]:
    embedded = await _embed(model, [text for _, _, text in missing], is_query=False)
    to_save: list[tuple[str, str, bytes]] = []
    for idx, (path, digest, _) in enumerate(missing):
        vec = embedded[idx].astype(np.float32, copy=False)
        if vec.size == model.dimensions:
            cached_map[path] = (digest, vec)
        to_save.append((path, digest, vec.tobytes()))
    search_embeddings.save_rolodex_vectors(connection, model.id, to_save)
    _, data_version, total_changes = _db_state(connection)
    _put_lru(_rolodex_db_vectors, vec_key, (data_version, total_changes, cached_map))
    return data_version, total_changes


def _stack_rolodex_matrix(
    items: Sequence[tuple[str, str, str]],
    cached_map: _RolodexVecMap,
    dimensions: int,
) -> tuple[list[int], np.ndarray[Any, Any]]:
    indices: list[int] = []
    rows: list[np.ndarray[Any, Any]] = []
    for idx, (path, _, digest) in enumerate(items):
        hit = cached_map.get(path)
        if hit is not None and hit[0] == digest:
            indices.append(idx)
            rows.append(hit[1])
    mat = (
        np.vstack(rows).astype(np.float32, copy=False)
        if rows
        else np.empty((0, dimensions), dtype=np.float32)
    )
    return indices, mat


async def _rolodex_matrix(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    docs: Sequence[PageDocument],
    all_paths: Sequence[str],
) -> tuple[list[int], np.ndarray[Any, Any]]:
    items = [
        (doc.page.path, text, _content_hash(text))
        for doc in docs
        for text in (_rolodex_embed_text(doc),)
    ]
    db_key, data_version, total_changes, cached_map = _load_cached_rolodex_map(
        connection, model, items, all_paths
    )
    doc_key: _RolodexDocKey = tuple((path, digest) for path, _, digest in items)
    mat_key = (db_key, model.id, model.dimensions, data_version, total_changes, doc_key)
    if mat_key in _rolodex_matrix_cache:
        _rolodex_matrix_cache.move_to_end(mat_key)
        return _rolodex_matrix_cache[mat_key]

    missing = [
        (path, digest, text)
        for path, text, digest in items
        if (hit := cached_map.get(path)) is None or hit[0] != digest
    ]
    if missing:
        data_version, total_changes = await _embed_missing_rolodex(
            connection, model, missing, cached_map, (db_key, model.id, model.dimensions)
        )
        mat_key = (db_key, model.id, model.dimensions, data_version, total_changes, doc_key)

    result = _stack_rolodex_matrix(items, cached_map, model.dimensions)
    _put_lru(_rolodex_matrix_cache, mat_key, result)
    return result


class _PastChatSearchOptions(TypedDict, total=False):
    roles: Required[Sequence[Role]]
    leave_out: Required[str]
    limit: Required[int]
    since: float | None
    until: float | None
    source: Source | None
    candidate_limit: int


async def hybrid_search_past_chats(
    connection: sqlite3.Connection,
    query: str,
    **options: Unpack[_PastChatSearchOptions],
) -> list[MessageMatch]:
    """Hybrid FTS5 + semantic RRF search over past chats, preserving every `matching_messages`
    filter and deduplicating to one best message per session."""
    roles = options["roles"]
    leave_out = options["leave_out"]
    limit = options["limit"]
    since = options.get("since")
    until = options.get("until")
    source = options.get("source")
    candidate_limit = options.get("candidate_limit", MAX_CANDIDATES)
    fts_matches = session_search.matching_messages(
        connection,
        query,
        roles=roles,
        leave_out=leave_out,
        limit=limit,
        since=since,
        until=until,
        source=source,
    )
    cleaned = query.strip()
    model = config_embeddings.active_embedding_model()
    if not cleaned or model is None:
        return fts_matches

    candidates = session_search.candidate_messages(
        connection,
        roles=roles,
        leave_out=leave_out,
        limit=candidate_limit,
        since=since,
        until=until,
        source=source,
    )
    if not candidates:
        return fts_matches

    try:
        vectors, query_batch = await asyncio.gather(
            _message_vectors(connection, model, candidates),
            _embed(model, [cleaned], is_query=True),
        )
        query_vec = query_batch[0]
    except Exception as error:  # noqa: BLE001 - fall back to FTS5 on any embedding error
        logger.warning("Past-chat semantic search fell back to FTS5: %s", error)
        return fts_matches

    aligned: list[MessageCandidate] = []
    rows: list[np.ndarray[Any, Any]] = []
    for candidate in candidates:
        vec = vectors.get(candidate.message_id)
        if vec is not None and vec.shape == query_vec.shape:
            aligned.append(candidate)
            rows.append(vec)
    if not rows:
        return fts_matches
    scores = np.vstack(rows) @ query_vec
    hits = np.flatnonzero(scores >= model.floor)
    if hits.size == 0:
        return fts_matches
    scored = [(float(scores[int(i)]), aligned[int(i)]) for i in hits]

    scored.sort(key=lambda item: (item[0], item[1].message_id), reverse=True)
    semantic_by_session: dict[str, MessageMatch] = {}
    for _, candidate in scored:
        if candidate.session_id in semantic_by_session:
            continue
        semantic_by_session[candidate.session_id] = MessageMatch(
            message_id=candidate.message_id,
            role=candidate.role,
            snippet=_message_snippet(candidate.content),
            session_id=candidate.session_id,
            source=candidate.source,
            title=candidate.title,
            started_at=candidate.started_at,
        )

    fts_by_session = {match.session_id: match for match in fts_matches}
    fused_ids = reciprocal_rank_fusion(
        [match.session_id for match in fts_matches],
        list(semantic_by_session.keys()),
    )
    return [
        fts_by_session[sid] if sid in fts_by_session else semantic_by_session[sid]
        for sid in fused_ids[:limit]
    ]


def _prune_empty_rolodex_cache(connection: sqlite3.Connection, model_id: str) -> None:
    try:
        has_rows = connection.execute(
            "SELECT 1 FROM rolodex_embeddings WHERE model_id = ? LIMIT 1",
            (model_id,),
        ).fetchone()
        if has_rows is not None:
            search_embeddings.prune_rolodex_vectors(connection, model_id, ())
    except Exception as error:  # noqa: BLE001 - never fail search on cache prune
        logger.warning("Rolodex embedding cache prune failed: %s", error)


def _score_rolodex_docs(
    docs: Sequence[PageDocument],
    indices: Sequence[int],
    mat: np.ndarray[Any, Any],
    query_vec: np.ndarray[Any, Any],
    *,
    floor: float,
) -> list[tuple[float, PageDocument]]:
    if mat.shape[0] == 0 or query_vec.ndim != 1 or query_vec.shape[0] != mat.shape[1]:
        return []
    scores = mat @ query_vec
    hits = np.flatnonzero(scores >= floor)
    if hits.size == 0:
        return []
    scored = [(float(scores[int(i)]), docs[indices[int(i)]]) for i in hits]
    scored.sort(key=lambda item: (-item[0], item[1].page.path))
    return scored


async def hybrid_search_rolodex(
    connection: sqlite3.Connection,
    words: str,
    *,
    limit: int,
    candidate_limit: int = MAX_CANDIDATES,
) -> Found:
    """Hybrid FTS5 + semantic RRF search over Rolodex pages, keeping exact handle semantics and
    falling back to pure FTS5 when embeddings are off or unavailable."""
    cleaned = words.strip()
    model = None if is_handle(words) else config_embeddings.active_embedding_model()
    semantic_enabled = bool(cleaned and model is not None and paths.ROLODEX_HELD.get() is None)

    docs: list[PageDocument] = []
    all_paths: list[str] = []
    with pages.one_read():
        fts_found = pages.search(words, limit)
        if is_handle(words):
            return Found([], every_word=True) if not fts_found.every_word else fts_found
        if not semantic_enabled:
            return fts_found
        docs = pages.documents(limit=candidate_limit)
        all_paths = (
            [doc.page.path for doc in docs]
            if candidate_limit > 0 and len(docs) < candidate_limit
            else [page.path for page in pages.listed()]
        )

    assert model is not None
    if not docs:
        if not all_paths:
            _prune_empty_rolodex_cache(connection, model.id)
        return fts_found

    try:
        (indices, mat), query_batch = await asyncio.gather(
            _rolodex_matrix(connection, model, docs, all_paths),
            _embed(model, [cleaned], is_query=True),
        )
        query_vec = query_batch[0]
    except Exception as error:  # noqa: BLE001 - fall back to FTS5 on any embedding error
        logger.warning("Rolodex semantic search fell back to FTS5: %s", error)
        return fts_found

    scored = _score_rolodex_docs(docs, indices, mat, query_vec, floor=model.floor)
    if not scored:
        return fts_found

    semantic_by_path: dict[str, Hit] = {
        doc.page.path: Hit(doc.page, _rolodex_snippet(doc)) for _, doc in scored
    }
    fts_by_path = {hit.page.path: hit for hit in fts_found.hits}
    fused_paths = reciprocal_rank_fusion(
        [hit.page.path for hit in fts_found.hits],
        list(semantic_by_path.keys()),
    )
    fused_hits = [
        fts_by_path[path] if path in fts_by_path else semantic_by_path[path]
        for path in fused_paths[:limit]
    ]
    every_word = fts_found.every_word if fts_found.hits else True
    return Found(fused_hits, every_word=every_word)
