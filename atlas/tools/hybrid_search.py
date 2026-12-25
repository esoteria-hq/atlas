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
from collections.abc import Collection, Hashable, Sequence
from dataclasses import replace
from functools import lru_cache
from typing import Any, Required, TypedDict, Unpack, cast

import numpy as np

from atlas import config_embeddings, local_embeddings, paths
from atlas.embedding_models import CloudEmbeddingModel, EmbeddingModel, LocalEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.store import rolodex_pages as pages
from atlas.store import search_embeddings, session_search
from atlas.store.rolodex_lock import one_change_at_a_time
from atlas.store.rolodex_page_index import Found, Hit, PageDocument
from atlas.store.rolodex_top_block import is_handle
from atlas.store.session_search import MessageCandidate, MessageMatch
from atlas.store.sessions import Role, Source

logger = logging.getLogger(__name__)

RRF_K = 60
MAX_CANDIDATES = 5_000
_MAX_EMBED_CHARS = 2_000
_CHUNK_OVERLAP = 250
_MAX_CHUNKS_PER_DOC = 8
EMBED_BATCH_SIZE = 128
# The most new texts a Rolodex search embeds itself, about a second's work for a local model; more
# wait for the engine's fill (`api.page_vectors`).
INLINE_TEXTS = 16
_SNIPPET_CHARS = 220
_ROLODEX_SAID_CHARS = 160
_INF_RANK = 10**9
_HEADING_LINE = re.compile(r"^#+\s+.*$")
_UNCERTAINTIES_NONE = re.compile(r"^Uncertainties:\s*none\.?\s*$", re.IGNORECASE)
_SKIP_TOP_KEYS = frozenset({"kind", "name", "other_names", "updated", "handles", "left_out"})
_CACHE_LIMIT = 8
type _RolodexVecMap = dict[str, tuple[str, np.ndarray[Any, Any]]]
type _RolodexDocKey = tuple[tuple[str, str], ...]
# The digests of the pages the latest search needed vectors for and left to the fill, by model id.
_left_to_fill: dict[str, frozenset[str]] = {}
_rolodex_db_vectors: OrderedDict[tuple[str, str, int], tuple[int, int, _RolodexVecMap]] = (
    OrderedDict()
)
_rolodex_matrix_cache: OrderedDict[
    tuple[str, str, int, int, int, _RolodexDocKey],
    tuple[list[int], list[int], np.ndarray[Any, Any]],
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
    unscored: Collection[T] = (),
) -> list[T]:
    """Fuse two ranked lists with Reciprocal Rank Fusion (`score = sum(1 / (k + rank))`). Ties
    break in favor of `primary` (exact FTS5) rank first, then `secondary` (semantic) rank. An item
    `secondary` never scored (`unscored`) counts there at its `primary` rank, so one it did score
    gains nothing by that alone."""
    primary_rank: dict[T, int] = {}
    for idx, item in enumerate(primary, start=1):
        primary_rank.setdefault(item, idx)
    secondary_rank: dict[T, int] = {}
    for idx, item in enumerate(secondary, start=1):
        secondary_rank.setdefault(item, idx)

    scores: dict[T, float] = {}
    for item, rank in primary_rank.items():
        scores[item] = (2.0 if item in unscored else 1.0) / (k + rank)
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


async def embed_batched(
    model: EmbeddingModel,
    texts: Sequence[str],
    *,
    is_query: bool = False,
) -> np.ndarray[Any, Any]:
    if len(texts) <= EMBED_BATCH_SIZE:
        return await _embed(model, list(texts), is_query=is_query)
    batches: list[np.ndarray[Any, Any]] = []
    for start in range(0, len(texts), EMBED_BATCH_SIZE):
        chunk = list(texts[start : start + EMBED_BATCH_SIZE])
        batches.append(await _embed(model, chunk, is_query=is_query))
    return np.vstack(batches)


def _chunk_text(text: str) -> list[str]:
    """Split long normalized text into overlapping whitespace-aligned chunks up to
    `_MAX_CHUNKS_PER_DOC`, returning a single-item list for short text."""
    if len(text) <= _MAX_EMBED_CHARS:
        return [text]
    chunks: list[str] = []
    step = max(1, _MAX_EMBED_CHARS - _CHUNK_OVERLAP)
    start = 0
    total = len(text)
    while start < total and len(chunks) < _MAX_CHUNKS_PER_DOC:
        end = min(start + _MAX_EMBED_CHARS, total)
        if end < total:
            split_at = text.rfind(" ", start + max(0, _MAX_EMBED_CHARS - 150), end)
            if split_at > start:
                end = split_at
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= total:
            break
        next_start = max(start + 1, end - _CHUNK_OVERLAP) if end > start else start + step
        if next_start < end:
            word_edge = text.find(" ", next_start, end)
            if word_edge != -1:
                next_start = word_edge + 1
        start = next_start
    return chunks or [text[:_MAX_EMBED_CHARS]]


def _decode_chunk_vectors(blob: bytes, dimensions: int) -> np.ndarray[Any, Any] | None:
    vec = np.frombuffer(blob, dtype=np.float32)
    if vec.size == 0 or vec.size % dimensions != 0:
        return None
    return vec.reshape(-1, dimensions)


def _best_chunk_scores(
    doc_indices: Sequence[int],
    chunk_indices: Sequence[int],
    mat: np.ndarray[Any, Any],
    query_vec: np.ndarray[Any, Any],
    *,
    floor: float,
) -> dict[int, tuple[float, int]]:
    if mat.shape[0] == 0 or query_vec.ndim != 1 or query_vec.shape[0] != mat.shape[1]:
        return {}
    scores = mat @ query_vec
    hits = np.flatnonzero(scores >= floor)
    best: dict[int, tuple[float, int]] = {}
    for flat_idx in hits:
        idx = int(flat_idx)
        score = float(scores[idx])
        doc_idx = doc_indices[idx]
        chunk_idx = chunk_indices[idx]
        prev = best.get(doc_idx)
        if prev is None or score > prev[0]:
            best[doc_idx] = (score, chunk_idx)
    return best


def _message_full_text(candidate: MessageCandidate) -> str:
    body = " ".join(candidate.content.split())
    if candidate.title:
        title = " ".join(candidate.title.split())
        return f"{title}: {body}" if title else body
    return body


def _message_embed_chunks(candidate: MessageCandidate) -> tuple[str, list[str]]:
    chunks = _chunk_text(_message_full_text(candidate))
    return _content_hash("\x1f".join(chunks)), chunks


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


def _rolodex_full_text(doc: PageDocument) -> str:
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
    return " | ".join(parts)


def page_chunks(doc: PageDocument) -> tuple[str, list[str]]:
    chunks = _chunk_text(_rolodex_full_text(doc))
    return _content_hash("\x1f".join(chunks)), chunks


def _rolodex_snippet(doc: PageDocument, *, chunk_text: str | None = None) -> str:
    cleaned = " ".join(chunk_text.split()) if chunk_text else _clean_rolodex_body(doc.body)
    if not cleaned:
        return ""
    if len(cleaned) <= _ROLODEX_SAID_CHARS:
        return cleaned
    return cleaned[: _ROLODEX_SAID_CHARS - 1].rstrip() + "…"


async def _message_vectors(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    candidates: Sequence[MessageCandidate],
) -> tuple[dict[int, np.ndarray[Any, Any]], dict[int, list[str]]]:
    cached = search_embeddings.load_message_vectors(
        connection, model.id, [c.message_id for c in candidates]
    )
    vectors: dict[int, np.ndarray[Any, Any]] = {}
    chunks_by_id: dict[int, list[str]] = {}
    missing: list[tuple[int, str, list[str]]] = []
    for candidate in candidates:
        digest, chunks = _message_embed_chunks(candidate)
        chunks_by_id[candidate.message_id] = chunks
        hit = cached.get(candidate.message_id)
        if hit is not None and hit[0] == digest:
            mat = _decode_chunk_vectors(hit[1], model.dimensions)
            if mat is not None and mat.shape[0] == len(chunks):
                vectors[candidate.message_id] = mat
                continue
        missing.append((candidate.message_id, digest, chunks))

    if missing:
        flat_texts = [piece for _, _, pieces in missing for piece in pieces]
        embedded = await embed_batched(model, flat_texts, is_query=False)
        to_save: list[tuple[int, str, bytes]] = []
        offset = 0
        for message_id, digest, pieces in missing:
            count = len(pieces)
            mat = embedded[offset : offset + count].astype(np.float32, copy=False)
            offset += count
            vectors[message_id] = mat
            to_save.append((message_id, digest, mat.tobytes()))
        search_embeddings.save_message_vectors(connection, model.id, to_save)
    return vectors, chunks_by_id


def _decode_rolodex_vectors(
    connection: sqlite3.Connection, model: EmbeddingModel
) -> _RolodexVecMap:
    loaded: _RolodexVecMap = {}
    for path, (digest, blob) in search_embeddings.load_rolodex_vectors(
        connection, model.id
    ).items():
        mat = _decode_chunk_vectors(blob, model.dimensions)
        if mat is not None:
            loaded[path] = (digest, mat)
    return loaded


def _load_cached_rolodex_map(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    items: Sequence[tuple[str, list[str], str]],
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


def left_to_fill(model: EmbeddingModel) -> frozenset[str]:
    """The digests of the pages the latest search asked `model` for, and left to the fill."""
    return _left_to_fill.get(model.id, frozenset())


def save_page_vectors(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    made: Sequence[tuple[str, str, list[str]]],
    embedded: np.ndarray[Any, Any],
) -> _RolodexVecMap:
    """Save the vectors `embedded` holds for the pages in `made` (path, digest, chunks) that still
    say what was embedded, and return them. No page changes meanwhile, so one edited, renamed or
    forgotten since it was read is never saved again. Raises `ChangeGoing`, saving nothing, while
    another change is going on: it runs on the engine's loop, which must not wait for one."""
    vectors: _RolodexVecMap = {}
    offset = 0
    for path, digest, pieces in made:
        mat = embedded[offset : offset + len(pieces)].astype(np.float32, copy=False)
        offset += len(pieces)
        if mat.shape == (len(pieces), model.dimensions):
            vectors[path] = (digest, mat)
    with one_change_at_a_time(wait=False):
        now = {doc.page.path: page_chunks(doc)[0] for doc in pages.documents_at(vectors)}
        vectors = {path: hit for path, hit in vectors.items() if now.get(path) == hit[0]}
        search_embeddings.save_rolodex_vectors(
            connection,
            model.id,
            [(path, digest, mat.tobytes()) for path, (digest, mat) in vectors.items()],
        )
    return vectors


async def _embed_missing_rolodex(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    missing: Sequence[tuple[str, str, list[str]]],
    cached_map: _RolodexVecMap,
    vec_key: tuple[str, str, int],
) -> tuple[int, int]:
    flat_texts = [piece for _, _, pieces in missing for piece in pieces]
    embedded = await embed_batched(model, flat_texts, is_query=False)
    cached_map.update(save_page_vectors(connection, model, missing, embedded))
    _, data_version, total_changes = _db_state(connection)
    _put_lru(_rolodex_db_vectors, vec_key, (data_version, total_changes, cached_map))
    return data_version, total_changes


def _stack_rolodex_matrix(
    items: Sequence[tuple[str, list[str], str]],
    cached_map: _RolodexVecMap,
    dimensions: int,
) -> tuple[list[int], list[int], np.ndarray[Any, Any]]:
    doc_indices: list[int] = []
    chunk_indices: list[int] = []
    rows: list[np.ndarray[Any, Any]] = []
    for idx, (path, pieces, digest) in enumerate(items):
        hit = cached_map.get(path)
        if hit is not None and hit[0] == digest and hit[1].shape[0] == len(pieces):
            for chunk_idx in range(hit[1].shape[0]):
                doc_indices.append(idx)
                chunk_indices.append(chunk_idx)
            rows.append(hit[1])
    mat = (
        np.vstack(rows).astype(np.float32, copy=False)
        if rows
        else np.empty((0, dimensions), dtype=np.float32)
    )
    return doc_indices, chunk_indices, mat


async def _rolodex_matrix(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    docs: Sequence[PageDocument],
    all_paths: Sequence[str],
) -> tuple[list[int], list[int], np.ndarray[Any, Any], list[list[str]]]:
    items: list[tuple[str, list[str], str]] = []
    doc_chunks: list[list[str]] = []
    for doc in docs:
        digest, pieces = page_chunks(doc)
        items.append((doc.page.path, pieces, digest))
        doc_chunks.append(pieces)
    db_key, data_version, total_changes, cached_map = _load_cached_rolodex_map(
        connection, model, items, all_paths
    )
    doc_key: _RolodexDocKey = tuple((path, digest) for path, _, digest in items)
    mat_key = (db_key, model.id, model.dimensions, data_version, total_changes, doc_key)
    if mat_key in _rolodex_matrix_cache:
        _rolodex_matrix_cache.move_to_end(mat_key)
        d_idx, c_idx, mat = _rolodex_matrix_cache[mat_key]
        return d_idx, c_idx, mat, doc_chunks

    missing = [
        (path, digest, pieces)
        for path, pieces, digest in items
        if (hit := cached_map.get(path)) is None
        or hit[0] != digest
        or hit[1].shape[0] != len(pieces)
    ]
    if sum(len(pieces) for _, _, pieces in missing) > INLINE_TEXTS:
        _left_to_fill[model.id] = frozenset(digest for _, digest, _ in missing)
        return *_stack_rolodex_matrix(items, cached_map, model.dimensions), doc_chunks
    if missing:
        try:
            data_version, total_changes = await _embed_missing_rolodex(
                connection, model, missing, cached_map, (db_key, model.id, model.dimensions)
            )
        except Exception as error:  # noqa: BLE001 - the pages with a vector still answer
            logger.warning("Rolodex search left pages without a vector: %s", error)
            _left_to_fill[model.id] = frozenset(digest for _, digest, _ in missing)
            return *_stack_rolodex_matrix(items, cached_map, model.dimensions), doc_chunks
        mat_key = (db_key, model.id, model.dimensions, data_version, total_changes, doc_key)

    result = _stack_rolodex_matrix(items, cached_map, model.dimensions)
    _put_lru(_rolodex_matrix_cache, mat_key, result)
    return result[0], result[1], result[2], doc_chunks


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
        (vectors, chunks_by_id), query_batch = await asyncio.gather(
            _message_vectors(connection, model, candidates),
            _embed(model, [cleaned], is_query=True),
        )
        query_vec = query_batch[0]
    except Exception as error:  # noqa: BLE001 - fall back to FTS5 on any embedding error
        logger.warning("Past-chat semantic search fell back to FTS5: %s", error)
        return fts_matches

    scored = _score_message_candidates(candidates, vectors, query_vec, floor=model.floor)
    if not scored:
        return fts_matches

    semantic_by_session: dict[str, MessageMatch] = {}
    for _, candidate, chunk_idx in scored:
        if candidate.session_id in semantic_by_session:
            continue
        pieces = chunks_by_id.get(candidate.message_id, ())
        snippet_source = (
            pieces[chunk_idx] if chunk_idx > 0 and chunk_idx < len(pieces) else candidate.content
        )
        semantic_by_session[candidate.session_id] = MessageMatch(
            message_id=candidate.message_id,
            role=candidate.role,
            snippet=_message_snippet(snippet_source),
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


def _score_message_candidates(
    candidates: Sequence[MessageCandidate],
    vectors: dict[int, np.ndarray[Any, Any]],
    query_vec: np.ndarray[Any, Any],
    *,
    floor: float,
) -> list[tuple[float, MessageCandidate, int]]:
    doc_indices: list[int] = []
    chunk_indices: list[int] = []
    rows: list[np.ndarray[Any, Any]] = []
    for doc_idx, candidate in enumerate(candidates):
        mat = vectors.get(candidate.message_id)
        if mat is not None and mat.ndim == 2 and mat.shape[1] == query_vec.shape[0]:
            for chunk_idx in range(mat.shape[0]):
                doc_indices.append(doc_idx)
                chunk_indices.append(chunk_idx)
            rows.append(mat)
    if not rows:
        return []
    best = _best_chunk_scores(doc_indices, chunk_indices, np.vstack(rows), query_vec, floor=floor)
    scored = [
        (score, candidates[doc_idx], chunk_idx) for doc_idx, (score, chunk_idx) in best.items()
    ]
    scored.sort(key=lambda item: (item[0], item[1].message_id), reverse=True)
    return scored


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
    chunk_matrix: tuple[Sequence[int], Sequence[int], np.ndarray[Any, Any]],
    query_vec: np.ndarray[Any, Any],
    *,
    floor: float,
) -> list[tuple[float, PageDocument, int]]:
    doc_indices, chunk_indices, mat = chunk_matrix
    best = _best_chunk_scores(doc_indices, chunk_indices, mat, query_vec, floor=floor)
    scored = [(score, docs[doc_idx], chunk_idx) for doc_idx, (score, chunk_idx) in best.items()]
    scored.sort(key=lambda item: (-item[0], item[1].page.path))
    return scored


def _read_rolodex(
    words: str, limit: int, candidate_limit: int | None
) -> tuple[Found, list[PageDocument], list[str]]:
    """The pages `words` finds, with a `candidate_limit` also the pages to compare by meaning and
    every page's path. It waits for a change to the Rolodex, so it runs off the engine's loop."""
    with pages.one_read():
        found = pages.search(words, limit)
        if candidate_limit is None:
            return found, [], []
        docs = pages.documents(limit=candidate_limit)
        if candidate_limit > 0 and len(docs) < candidate_limit:
            return found, docs, [doc.page.path for doc in docs]
        return found, docs, [page.path for page in pages.listed()]


async def hybrid_search_rolodex(
    connection: sqlite3.Connection,
    words: str,
    *,
    limit: int,
    candidate_limit: int = MAX_CANDIDATES,
) -> Found:
    """Hybrid FTS5 + semantic RRF search over Rolodex pages, keeping exact handle semantics and
    falling back to pure FTS5 when embeddings are off or unavailable. While many pages have no
    vector yet, those are found by their words alone."""
    cleaned = words.strip()
    model = None if is_handle(words) else config_embeddings.active_embedding_model()
    semantic_enabled = bool(cleaned and model is not None and paths.ROLODEX_HELD.get() is None)

    fts_found, docs, all_paths = await asyncio.to_thread(
        _read_rolodex, words, limit, candidate_limit if semantic_enabled else None
    )
    if is_handle(words):
        return Found([], every_word=True) if not fts_found.every_word else fts_found
    if not semantic_enabled:
        return fts_found

    assert model is not None
    if not docs:
        if not all_paths:
            _prune_empty_rolodex_cache(connection, model.id)
        return fts_found

    try:
        (doc_indices, chunk_indices, mat, doc_chunks), query_batch = await asyncio.gather(
            _rolodex_matrix(connection, model, docs, all_paths),
            _embed(model, [cleaned], is_query=True),
        )
        query_vec = query_batch[0]
    except Exception as error:  # noqa: BLE001 - fall back to FTS5 on any embedding error
        logger.warning("Rolodex semantic search fell back to FTS5: %s", error)
        return fts_found

    scored = _score_rolodex_docs(
        docs, (doc_indices, chunk_indices, mat), query_vec, floor=model.floor
    )
    unscored = {docs[idx].page.path for idx in set(range(len(docs))) - set(doc_indices)}
    if not scored:
        return replace(fts_found, by_words_only=len(unscored))

    doc_pos_by_path = {doc.page.path: idx for idx, doc in enumerate(docs)}
    semantic_by_path: dict[str, Hit] = {}
    for _, doc, chunk_idx in scored:
        pieces = doc_chunks[doc_pos_by_path[doc.page.path]]
        chunk_text = pieces[chunk_idx] if chunk_idx > 0 and chunk_idx < len(pieces) else None
        semantic_by_path[doc.page.path] = Hit(
            doc.page, _rolodex_snippet(doc, chunk_text=chunk_text)
        )
    fts_by_path = {hit.page.path: hit for hit in fts_found.hits}
    fused_paths = reciprocal_rank_fusion(
        [hit.page.path for hit in fts_found.hits],
        list(semantic_by_path.keys()),
        unscored=unscored,
    )
    fused_hits = [
        fts_by_path[path] if path in fts_by_path else semantic_by_path[path]
        for path in fused_paths[:limit]
    ]
    every_word = fts_found.every_word if fts_found.hits else True
    return Found(fused_hits, every_word=every_word, by_words_only=len(unscored))
