"""Hybrid semantic + FTS5 retrieval for `SearchPastChats` and `SearchRolodex`: caches document
vectors in SQLite (`store.search_embeddings`) using Atlas's active embedding model and fuses FTS5
keyword ranks with cosine-similarity ranks via Reciprocal Rank Fusion (RRF), falling back cleanly
to pure FTS5 when embeddings are disabled or unavailable."""

import asyncio
import hashlib
import logging
import re
import sqlite3
from collections.abc import Hashable, Sequence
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


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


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


async def _rolodex_vectors(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    docs: Sequence[PageDocument],
    all_paths: Sequence[str],
) -> dict[str, np.ndarray[Any, Any]]:
    search_embeddings.prune_rolodex_vectors(connection, model.id, all_paths)
    cached = search_embeddings.load_rolodex_vectors(connection, model.id)
    vectors: dict[str, np.ndarray[Any, Any]] = {}
    missing: list[tuple[str, str, str]] = []
    for doc in docs:
        path = doc.page.path
        text = _rolodex_embed_text(doc)
        digest = _content_hash(text)
        hit = cached.get(path)
        if hit is not None and hit[0] == digest:
            vec = np.frombuffer(hit[1], dtype=np.float32)
            if vec.size == model.dimensions:
                vectors[path] = vec
                continue
        missing.append((path, digest, text))

    if missing:
        embedded = await _embed(model, [text for _, _, text in missing], is_query=False)
        to_save: list[tuple[str, str, bytes]] = []
        for idx, (path, digest, _) in enumerate(missing):
            vec = embedded[idx].astype(np.float32, copy=False)
            vectors[path] = vec
            to_save.append((path, digest, vec.tobytes()))
        search_embeddings.save_rolodex_vectors(connection, model.id, to_save)
    return vectors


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
        vectors = await _message_vectors(connection, model, candidates)
        query_vec = (await _embed(model, [cleaned], is_query=True))[0]
    except Exception as error:  # noqa: BLE001 - fall back to FTS5 on any embedding error
        logger.warning("Past-chat semantic search fell back to FTS5: %s", error)
        return fts_matches

    scored: list[tuple[float, MessageCandidate]] = []
    for candidate in candidates:
        vec = vectors.get(candidate.message_id)
        if vec is None or vec.shape != query_vec.shape:
            continue
        score = float(np.dot(query_vec, vec))
        if score >= model.floor:
            scored.append((score, candidate))
    if not scored:
        return fts_matches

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
        search_embeddings.prune_rolodex_vectors(connection, model_id, ())
    except Exception as error:  # noqa: BLE001 - never fail search on cache prune
        logger.warning("Rolodex embedding cache prune failed: %s", error)


def _score_rolodex_docs(
    docs: Sequence[PageDocument],
    vectors: dict[str, np.ndarray[Any, Any]],
    query_vec: np.ndarray[Any, Any],
    *,
    floor: float,
) -> list[tuple[float, PageDocument]]:
    scored: list[tuple[float, PageDocument]] = []
    for doc in docs:
        vec = vectors.get(doc.page.path)
        if vec is None or vec.shape != query_vec.shape:
            continue
        score = float(np.dot(query_vec, vec))
        if score >= floor:
            scored.append((score, doc))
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
    fts_found = pages.search(words, limit)
    if is_handle(words):
        return Found([], every_word=True) if not fts_found.every_word else fts_found

    cleaned = words.strip()
    model = config_embeddings.active_embedding_model()
    if not cleaned or model is None or paths.ROLODEX_HELD.get() is not None:
        return fts_found

    with pages.one_read():
        all_paths = [page.path for page in pages.listed()]
        docs = pages.documents(limit=candidate_limit)
    if not docs:
        if not all_paths:
            _prune_empty_rolodex_cache(connection, model.id)
        return fts_found

    try:
        vectors = await _rolodex_vectors(connection, model, docs, all_paths)
        query_vec = (await _embed(model, [cleaned], is_query=True))[0]
    except Exception as error:  # noqa: BLE001 - fall back to FTS5 on any embedding error
        logger.warning("Rolodex semantic search fell back to FTS5: %s", error)
        return fts_found

    scored = _score_rolodex_docs(docs, vectors, query_vec, floor=model.floor)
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
