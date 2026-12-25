"""Hybrid semantic and lexical search plus near-duplicate detection for Open items, backed by
cached float32 vectors in `open_item_embeddings` with graceful lexical fallback."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import sqlite3
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Required, TypedDict, Unpack

import numpy as np

from atlas import config_embeddings, local_embeddings
from atlas.embedding_models import CloudEmbeddingModel, LocalEmbeddingModel, choice
from atlas.store import open_items
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

type Embedder = Callable[[list[str], bool], np.ndarray[Any, Any]]
type CloudEmbedderResolver = Callable[[CloudEmbeddingModel], Embedder | None]
type MatchKind = Literal["hybrid", "semantic", "lexical"]

_cloud_embedder: list[CloudEmbedderResolver | None] = [None]


def register_cloud_embedder(resolver: CloudEmbedderResolver | None) -> None:
    """Register the sync cloud-embedding resolver used when a `CloudEmbeddingModel` is active."""
    _cloud_embedder[0] = resolver


_RRF_K = 60
_MAX_EMBED_CHARS = 2000
_CUSTOM_FLOOR = 0.30
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_ID_RE = re.compile(r"(?:#\d+|\b[a-z]+-(?:\d+|one|two|three|four|five)\b|\b\d+\b)")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "get",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "our",
        "out",
        "still",
        "that",
        "the",
        "their",
        "them",
        "this",
        "to",
        "up",
        "was",
        "we",
        "with",
    }
)
_SYNONYMS: dict[str, str] = {
    "agreement": "contract",
    "msa": "contract",
    "redline": "contract",
    "redlines": "contract",
    "bill": "invoice",
    "billing": "invoice",
    "unpaid": "overdue",
    "late": "overdue",
    "payment": "pay",
    "paid": "pay",
    "wire": "pay",
    "chase": "followup",
    "chasing": "followup",
    "follow": "followup",
    "followup": "followup",
    "follow-up": "followup",
    "ping": "followup",
    "remind": "followup",
    "reminder": "followup",
    "signed": "sign",
    "signature": "sign",
    "countersign": "sign",
    "countersigned": "sign",
    "countersignature": "sign",
    "quote": "pricing",
    "proposal": "pricing",
    "meeting": "call",
    "sync": "call",
    "intro": "call",
    "pr": "pullrequest",
    "pull": "pullrequest",
    "merge": "merged",
    "retreat": "offsite",
    "hotel": "venue",
    "location": "venue",
    "space": "venue",
    "catering": "venue",
    "infosec": "security",
    "soc2": "security",
    "compliance": "security",
    "audit": "security",
    "questionnaire": "security",
}


@dataclass(frozen=True)
class SearchHit:
    item: open_items.Item
    score: float
    matched_by: MatchKind


@dataclass(frozen=True)
class NearDuplicate:
    item: open_items.Item
    similarity: float
    reason: Literal["semantic", "lexical", "source"]


def _item_embed_text(item: open_items.Item) -> str:
    people: list[str] = json.loads(item.people_json or "[]")
    parts = [
        item.text.strip(),
        item.done_when.strip(),
        item.next.strip(),
        ", ".join(people),
        item.notes.strip(),
    ]
    return " | ".join(part for part in parts if part)[:_MAX_EMBED_CHARS]


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _resolve_embedder(
    embedder: Embedder | None, model_name: str | None
) -> tuple[str, float, Embedder] | None:
    if embedder is not None:
        known = choice(model_name) if model_name else None
        floor = known.floor if known is not None else _CUSTOM_FLOOR
        return (model_name or "custom", floor, embedder)
    active = config_embeddings.active_embedding_model()
    if isinstance(active, LocalEmbeddingModel):
        return (
            active.id,
            active.floor,
            lambda texts, is_query: local_embeddings.embed_local(active, texts, is_query=is_query),
        )
    if (
        isinstance(active, CloudEmbeddingModel)
        and (resolver := _cloud_embedder[0]) is not None
        and (fn := resolver(active)) is not None
    ):
        return (active.id, active.floor, fn)
    return None


def _embed_texts(fn: Embedder, texts: list[str], *, is_query: bool) -> np.ndarray[Any, Any]:
    return fn(texts, is_query)


def _normalize_vector(vec: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    arr = vec.astype(np.float32, copy=False).reshape(-1)
    norm_sq = float(np.dot(arr, arr))
    if abs(norm_sq - 1.0) <= 1e-5:
        return arr
    if norm_sq > 1e-24:
        arr = (arr / math.sqrt(norm_sq)).astype(np.float32, copy=False)
    return arr


def sync_embedding(
    database: sqlite3.Connection,
    item: open_items.Item,
    *,
    now: float,
    embedder: Embedder | None = None,
    model_name: str | None = None,
) -> bool:
    """Keep `open_item_embeddings` current for `item`; returns False when embeddings are off."""
    resolved = _resolve_embedder(embedder, model_name)
    if resolved is None:
        return False
    model_id, _, fn = resolved
    text = _item_embed_text(item)
    digest = _text_hash(text)
    existing = database.execute(
        "SELECT text_hash,model FROM open_item_embeddings WHERE item_id=?",
        (item.id,),
    ).fetchone()
    if existing is not None and str(existing[0]) == digest and str(existing[1]) == model_id:
        return True
    try:
        matrix = _embed_texts(fn, [text], is_query=False)
        vec = _normalize_vector(matrix[0])
    except Exception as error:  # noqa: BLE001 - graceful fallback when embeddings fail
        logger.warning("Open item embedding failed for %s: %s", item.id, error)
        return False
    with transaction(database):
        database.execute(
            "INSERT INTO open_item_embeddings"
            "(item_id,text_hash,model,dimensions,vector,updated_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(item_id) DO UPDATE SET "
            "text_hash=excluded.text_hash,model=excluded.model,dimensions=excluded.dimensions,"
            "vector=excluded.vector,updated_at=excluded.updated_at",
            (item.id, digest, model_id, int(vec.size), vec.tobytes(), now),
        )
    return True


@dataclass(frozen=True)
class _CandidatePool:
    items: Sequence[open_items.Item]
    embed_texts: Mapping[str, str]


def _load_vectors(
    database: sqlite3.Connection,
    pool: _CandidatePool,
    *,
    resolved: tuple[str, float, Embedder],
    now: float | None,
) -> dict[str, np.ndarray[Any, Any]]:
    if not pool.items:
        return {}
    model_id, _, fn = resolved
    rows = database.execute(
        "SELECT item_id,text_hash,dimensions,vector FROM open_item_embeddings"
        " WHERE model=? AND item_id IN (SELECT value FROM json_each(?))",
        (model_id, json.dumps([item.id for item in pool.items])),
    ).fetchall()
    cached: dict[str, tuple[str, int, bytes]] = {
        str(r[0]): (str(r[1]), int(r[2]), bytes(r[3])) for r in rows
    }
    vectors: dict[str, np.ndarray[Any, Any]] = {}
    missing: list[tuple[open_items.Item, str, str]] = []
    for item in pool.items:
        text = pool.embed_texts[item.id]
        digest = _text_hash(text)
        hit = cached.get(item.id)
        if hit is not None and hit[0] == digest:
            vec = np.frombuffer(hit[2], dtype=np.float32)
            if vec.size == hit[1]:
                vectors[item.id] = _normalize_vector(vec)
                continue
        missing.append((item, digest, text))
    if missing:
        embedded = _embed_texts(fn, [text for _, _, text in missing], is_query=False)
        to_save: list[tuple[str, str, str, int, bytes, float]] = []
        for idx, (item, digest, _) in enumerate(missing):
            vec = _normalize_vector(embedded[idx])
            vectors[item.id] = vec
            stamp = now if now is not None else item.updated_at
            to_save.append((item.id, digest, model_id, int(vec.size), vec.tobytes(), stamp))
        with transaction(database):
            database.executemany(
                "INSERT INTO open_item_embeddings"
                "(item_id,text_hash,model,dimensions,vector,updated_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(item_id) DO UPDATE SET "
                "text_hash=excluded.text_hash,model=excluded.model,dimensions=excluded.dimensions,"
                "vector=excluded.vector,updated_at=excluded.updated_at",
                to_save,
            )
    return vectors


def _stem(token: str) -> str:
    mapped = _SYNONYMS.get(token)
    if mapped is not None:
        return mapped
    for suffix in ("ing", "ed", "es", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            base = token[: -len(suffix)]
            return _SYNONYMS.get(base, base)
    return token


def _canonical_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for raw in _TOKEN_RE.findall(text.lower()):
        if raw in _STOPWORDS:
            continue
        tokens.add(_stem(raw))
        if "-" in raw:
            for part in raw.split("-"):
                if part and part not in _STOPWORDS:
                    tokens.add(_stem(part))
    return tokens


def _char_ngrams(text: str, n: int = 3) -> Counter[str]:
    cleaned = " ".join(text.lower().split())
    if len(cleaned) < n:
        return Counter([cleaned]) if cleaned else Counter()
    return Counter(cleaned[i : i + n] for i in range(len(cleaned) - n + 1))


def _ngram_cosine_with(a: Counter[str], norm_a: float, right: str) -> float:
    if not a or norm_a <= 0.0:
        return 0.0
    b = _char_ngrams(right)
    if not b:
        return 0.0
    dot = sum(a[k] * b[k] for k in a if k in b)
    if not dot:
        return 0.0
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    return dot / (norm_a * norm_b) if norm_b > 0.0 else 0.0


def _conflicting_ids(left: str, right: str) -> bool:
    left_ids = set(_ID_RE.findall(left.lower()))
    right_ids = set(_ID_RE.findall(right.lower()))
    if not left_ids or not right_ids:
        return False
    return left_ids.isdisjoint(right_ids)


def _source_keys(refs: Sequence[Mapping[str, Any]]) -> frozenset[tuple[str, str, str]]:
    return frozenset(
        (
            str(ref.get("source", "")),
            str(ref.get("connection_id", "")),
            str(ref.get("resource", "")),
        )
        for ref in refs
        if ref.get("source") and ref.get("resource")
    )


def _lexical_rank(
    query: str,
    candidates: Sequence[open_items.Item],
    *,
    embed_texts: Mapping[str, str] | None = None,
) -> list[tuple[open_items.Item, float]]:
    q_tokens = _canonical_tokens(query)
    q_low = query.lower().strip()
    if not q_low:
        return []
    doc_data = [
        (item, text, _canonical_tokens(text))
        for item in candidates
        for text in (embed_texts[item.id] if embed_texts is not None else _item_embed_text(item),)
    ]
    doc_freq: Counter[str] = Counter()
    for _, _, toks in doc_data:
        doc_freq.update(toks)
    total_docs = max(len(candidates), 1)
    idf_by_token = {t: math.log(1.0 + total_docs / (1.0 + doc_freq.get(t, 0))) for t in q_tokens}
    idf_all = sum(idf_by_token.values())
    q_ngrams = _char_ngrams(q_low)
    q_norm = math.sqrt(sum(v * v for v in q_ngrams.values())) if q_ngrams else 0.0
    scored: list[tuple[open_items.Item, float]] = []
    for item, embed_text, toks in doc_data:
        overlap = q_tokens & toks
        idf_hit = sum(idf_by_token[t] for t in overlap)
        token_score = (idf_hit / idf_all) if idf_all > 0 else 0.0
        exact_bonus = 0.35 if q_low in embed_text.lower() else 0.0
        ngram = _ngram_cosine_with(q_ngrams, q_norm, item.text) * 0.25
        score = token_score + exact_bonus + ngram
        if overlap or exact_bonus > 0 or ngram >= 0.12:
            scored.append((item, score))
    scored.sort(key=lambda pair: (-pair[1], pair[0].created_at, pair[0].id))
    return scored


class _SearchOptions(TypedDict, total=False):
    limit: int
    include_closed: bool
    now: float | None
    embedder: Embedder | None
    model_name: str | None


def _semantic_rank(
    database: sqlite3.Connection,
    cleaned: str,
    pool: _CandidatePool,
    resolved: tuple[str, float, Embedder],
    now: float | None,
) -> list[tuple[open_items.Item, float]]:
    _, floor, fn = resolved
    try:
        vectors = _load_vectors(database, pool, resolved=resolved, now=now)
        q_vec = _normalize_vector(_embed_texts(fn, [cleaned], is_query=True)[0])
    except Exception as error:  # noqa: BLE001 - fall back cleanly to lexical search
        logger.warning("Open item semantic search fell back to lexical: %s", error)
        return []
    semantic: list[tuple[open_items.Item, float]] = []
    for item in pool.items:
        vec = vectors.get(item.id)
        if vec is None or vec.shape != q_vec.shape:
            continue
        sim = float(np.dot(q_vec, vec))
        if sim >= floor:
            semantic.append((item, sim))
    semantic.sort(key=lambda pair: (-pair[1], pair[0].created_at, pair[0].id))
    return semantic


def _fuse_rrf(
    candidates: Sequence[open_items.Item],
    lexical: Sequence[tuple[open_items.Item, float]],
    semantic: Sequence[tuple[open_items.Item, float]],
    *,
    limit: int,
) -> list[SearchHit]:
    by_id = {item.id: item for item in candidates}
    lex_rank = {item.id: idx for idx, (item, _) in enumerate(lexical, start=1)}
    sem_rank = {item.id: idx for idx, (item, _) in enumerate(semantic, start=1)}
    scores: dict[str, float] = {}
    for item_id, rank in lex_rank.items():
        scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (_RRF_K + rank)
    for item_id, rank in sem_rank.items():
        scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (_RRF_K + rank)
    ordered = sorted(
        scores,
        key=lambda iid: (-scores[iid], sem_rank.get(iid, 10**9), lex_rank.get(iid, 10**9)),
    )
    hits: list[SearchHit] = []
    for item_id in ordered[:limit]:
        kind: MatchKind = (
            "hybrid"
            if item_id in lex_rank and item_id in sem_rank
            else "semantic"
            if item_id in sem_rank
            else "lexical"
        )
        hits.append(SearchHit(item=by_id[item_id], score=scores[item_id], matched_by=kind))
    return hits


def search(
    database: sqlite3.Connection,
    query: str,
    **options: Unpack[_SearchOptions],
) -> list[SearchHit]:
    """Hybrid semantic + lexical RRF search over Open items with automatic lexical fallback."""
    limit = options.get("limit", 5)
    include_closed = options.get("include_closed", False)
    now = options.get("now")
    embedder = options.get("embedder")
    model_name = options.get("model_name")
    cleaned = query.strip()
    if not cleaned or limit <= 0:
        return []
    candidates = _candidate_items(database, include_closed=include_closed)
    if not candidates:
        return []
    embed_texts = {item.id: _item_embed_text(item) for item in candidates}
    pool = _CandidatePool(candidates, embed_texts)
    lexical = _lexical_rank(cleaned, candidates, embed_texts=embed_texts)
    resolved = _resolve_embedder(embedder, model_name)
    semantic = (
        _semantic_rank(database, cleaned, pool, resolved, now) if resolved is not None else []
    )
    if not semantic:
        return [
            SearchHit(item=item, score=score, matched_by="lexical")
            for item, score in lexical[:limit]
        ]
    return _fuse_rrf(candidates, lexical, semantic, limit=limit)


def _candidate_items(
    database: sqlite3.Connection, *, include_closed: bool
) -> list[open_items.Item]:
    if not include_closed:
        return open_items.open_now(database)
    cols = ",".join(open_items.Item.__dataclass_fields__)
    rows = database.execute(f"SELECT {cols} FROM open_items ORDER BY created_at,id").fetchall()
    return [open_items.Item(*row) for row in rows]


class _NearDuplicateOptions(TypedDict, total=False):
    text: Required[str]
    goal_key: str
    done_when: str
    people: Sequence[str]
    notes: str
    source_refs: Sequence[Mapping[str, Any]]
    separate_from: frozenset[str]
    limit: int
    semantic_threshold: float
    lexical_threshold: float
    embedder: Embedder | None
    model_name: str | None


@dataclass(frozen=True)
class _DuplicateContext:
    text: str
    goal_key_tokens: frozenset[str]
    new_sources: frozenset[tuple[str, str, str]]
    new_title_tokens: set[str]
    new_done_tokens: set[str]
    new_full_tokens: set[str]
    embed_texts: dict[str, str]
    vectors: dict[str, np.ndarray[Any, Any]]
    q_vec: np.ndarray[Any, Any] | None
    semantic_threshold: float
    lexical_threshold: float


def _duplicate_vectors(
    database: sqlite3.Connection,
    pool: _CandidatePool,
    new_full: str,
    resolved: tuple[str, float, Embedder] | None,
) -> tuple[dict[str, np.ndarray[Any, Any]], np.ndarray[Any, Any] | None]:
    if resolved is None:
        return {}, None
    _, _, fn = resolved
    try:
        vectors = _load_vectors(database, pool, resolved=resolved, now=None)
        q_vec = _normalize_vector(
            _embed_texts(fn, [new_full[:_MAX_EMBED_CHARS]], is_query=False)[0]
        )
    except Exception as error:  # noqa: BLE001 - fall back to lexical duplicate detection
        logger.warning("Duplicate guard fell back to lexical matching: %s", error)
        return {}, None
    return vectors, q_vec


def _conflicting_subjects(
    item: open_items.Item,
    ctx: _DuplicateContext,
    *,
    old_title: set[str],
    old_full: set[str],
) -> bool:
    """Two items whose distinguishing title tokens also anchor their own `done_when` (e.g.
    different accounts `acme` vs `globex` in the same PO template) are distinct tracked items."""
    if ctx.goal_key_tokens and item.goal_key:
        old_key = frozenset(_canonical_tokens(item.goal_key))
        if (
            old_key
            and old_key.isdisjoint(ctx.goal_key_tokens)
            and old_key <= old_title
            and old_key.isdisjoint(ctx.new_full_tokens)
            and ctx.goal_key_tokens <= ctx.new_title_tokens
            and ctx.goal_key_tokens.isdisjoint(old_full)
        ):
            return True
    old_done = _canonical_tokens(item.done_when)
    old_subject = (old_title - ctx.new_full_tokens) & old_done
    new_subject = (ctx.new_title_tokens - old_full) & ctx.new_done_tokens
    return bool(old_subject and new_subject)


def _score_duplicate(
    item: open_items.Item,
    ctx: _DuplicateContext,
    *,
    existing_sources: frozenset[tuple[str, str, str]] | None = None,
) -> NearDuplicate | None:
    if _conflicting_ids(ctx.text, item.text):
        return None
    old_title = _canonical_tokens(item.text)
    old_full = _canonical_tokens(ctx.embed_texts.get(item.id) or _item_embed_text(item))
    if _conflicting_subjects(item, ctx, old_title=old_title, old_full=old_full):
        return None
    sources = (
        existing_sources
        if existing_sources is not None
        else _source_keys(json.loads(item.sources_json or "[]"))
    )
    disjoint = bool(ctx.new_sources and sources and ctx.new_sources.isdisjoint(sources))
    sem_threshold = max(ctx.semantic_threshold, 0.85) if disjoint else ctx.semantic_threshold
    lex_threshold = max(ctx.lexical_threshold, 0.72) if disjoint else ctx.lexical_threshold
    best_sim = 0.0
    reason: Literal["semantic", "lexical"] | None = None
    if (
        ctx.q_vec is not None
        and (vec := ctx.vectors.get(item.id)) is not None
        and vec.shape == ctx.q_vec.shape
    ):
        cos = float(np.dot(ctx.q_vec, vec))
        if cos >= sem_threshold:
            best_sim = cos
            reason = "semantic"
    lex = _lexical_duplicate_score(
        ctx.new_title_tokens, ctx.new_full_tokens, old_title=old_title, old_full=old_full
    )
    if lex >= lex_threshold and lex > best_sim:
        best_sim = lex
        reason = "lexical"
    return (
        NearDuplicate(item=item, similarity=best_sim, reason=reason) if reason is not None else None
    )


def _duplicate_context(
    database: sqlite3.Connection,
    candidates: Sequence[open_items.Item],
    options: _NearDuplicateOptions,
    *,
    new_sources: frozenset[tuple[str, str, str]] | None = None,
) -> _DuplicateContext:
    text = options["text"]
    done_when = options.get("done_when", "")
    people = options.get("people", ())
    notes = options.get("notes", "")
    new_full = " | ".join(
        part for part in (text.strip(), done_when.strip(), ", ".join(people), notes.strip()) if part
    )
    embed_texts = {item.id: _item_embed_text(item) for item in candidates}
    vectors, q_vec = _duplicate_vectors(
        database,
        _CandidatePool(candidates, embed_texts),
        new_full,
        _resolve_embedder(options.get("embedder"), options.get("model_name")),
    )
    return _DuplicateContext(
        text=text,
        goal_key_tokens=frozenset(_canonical_tokens(options.get("goal_key", ""))),
        new_sources=(
            new_sources if new_sources is not None else _source_keys(options.get("source_refs", ()))
        ),
        new_title_tokens=_canonical_tokens(text),
        new_done_tokens=_canonical_tokens(done_when),
        new_full_tokens=_canonical_tokens(new_full),
        embed_texts=embed_texts,
        vectors=vectors,
        q_vec=q_vec,
        semantic_threshold=options.get("semantic_threshold", 0.80),
        lexical_threshold=options.get("lexical_threshold", 0.65),
    )


def find_near_duplicates(
    database: sqlite3.Connection,
    **options: Unpack[_NearDuplicateOptions],
) -> list[NearDuplicate]:
    """Detect existing open items that are semantic or lexical near-duplicates of a new item."""
    separate_from = options.get("separate_from", frozenset())
    limit = options.get("limit", 3)
    candidates = [item for item in open_items.open_now(database) if item.id not in separate_from]
    if not candidates or not options["text"].strip():
        return []
    ctx = _duplicate_context(database, candidates, options)
    found = [dup for item in candidates if (dup := _score_duplicate(item, ctx)) is not None]
    found.sort(key=lambda dup: (-dup.similarity, dup.item.created_at, dup.item.id))
    return found[:limit]


_RECENT_CLOSED_SECONDS = 7 * 86_400.0


def find_recently_closed(
    database: sqlite3.Connection,
    *,
    now: float,
    window_seconds: float = _RECENT_CLOSED_SECONDS,
    **options: Unpack[_NearDuplicateOptions],
) -> list[NearDuplicate]:
    """Detect items closed within `window_seconds` that share a source with and closely match a
    new item, so late news on an already-closed outcome does not silently recreate it while
    allowing unrelated new work on the same thread or recurring outcomes on new sources."""
    limit = options.get("limit", 3)
    if limit <= 0 or not options["text"].strip():
        return []
    new_sources = _source_keys(options.get("source_refs", ()))
    if not new_sources:
        return []
    separate_from = options.get("separate_from", frozenset())
    cols = ",".join(open_items.Item.__dataclass_fields__)
    rows = database.execute(
        f"SELECT {cols} FROM open_items WHERE status!='open' AND updated_at>=? "
        "ORDER BY updated_at DESC,id",
        (now - window_seconds,),
    ).fetchall()
    candidates: list[open_items.Item] = []
    sources_by_id: dict[str, frozenset[tuple[str, str, str]]] = {}
    for row in rows:
        item = open_items.Item(*row)
        if item.id in separate_from:
            continue
        existing_sources = _source_keys(json.loads(item.sources_json or "[]"))
        if existing_sources and (new_sources & existing_sources):
            candidates.append(item)
            sources_by_id[item.id] = existing_sources
    if not candidates:
        return []
    tuned: _NearDuplicateOptions = {
        **options,
        "semantic_threshold": options.get("semantic_threshold", 0.80),
        "lexical_threshold": options.get("lexical_threshold", 0.35),
    }
    ctx = _duplicate_context(database, candidates, tuned, new_sources=new_sources)
    found = [
        dup
        for item in candidates
        if (dup := _score_duplicate(item, ctx, existing_sources=sources_by_id[item.id])) is not None
    ]
    found.sort(key=lambda dup: (-dup.similarity, -dup.item.updated_at, dup.item.id))
    return found[:limit]


def _lexical_duplicate_score(
    new_title: set[str],
    new_full: set[str],
    *,
    old_title: set[str],
    old_full: set[str],
) -> float:
    shared_title = new_title & old_title
    if len(shared_title) < 2:
        return 0.0
    title_jaccard = len(shared_title) / max(len(new_title | old_title), 1)
    shared_full = new_full & old_full
    full_jaccard = len(shared_full) / max(len(new_full | old_full), 1)
    return max(title_jaccard, (title_jaccard + full_jaccard) / 2.0)
