"""Per-turn hybrid (dense vector + BM25F lexical RRF) skill retrieval: embeds available skill
descriptions once per model into SQLite (`store.skill_embeddings`), fuses dense cosine similarity
with cached BM25F name/description matching via Reciprocal Rank Fusion, and formats the Top-K
matching skills as `<relevant_skills>`."""

import asyncio
import hashlib
import logging
import math
import os
import re
import sqlite3
import unicodedata
from collections import OrderedDict, defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Any

import numpy as np

from atlas import config_embeddings, local_embeddings
from atlas.embedding_models import CloudEmbeddingModel, EmbeddingModel, LocalEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.skills import catalog as skill_catalog
from atlas.store import skill_embeddings
from atlas.tools import word_ranking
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
_RRF_K = 30
_DENSE_COSINE_WEIGHT = 0.04
_LEXICAL_WEIGHT = 0.40
_EXACT_PHRASE_BOOST = 0.015
_LEXICAL_RANK_DEPTH = 30
_BM25_K1 = 1.2
_BM25_B = 0.75
_NAME_FIELD_WEIGHT = 3.5
_DESC_FIELD_WEIGHT = 1.0
_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "to",
        "of",
        "and",
        "or",
        "in",
        "on",
        "for",
        "with",
        "at",
        "by",
        "from",
        "as",
        "it",
        "its",
        "this",
        "that",
        "these",
        "those",
        "my",
        "your",
        "our",
        "his",
        "her",
        "their",
        "me",
        "you",
        "us",
        "them",
        "we",
        "he",
        "she",
        "they",
        "can",
        "could",
        "would",
        "should",
        "will",
        "do",
        "does",
        "did",
        "have",
        "has",
        "had",
        "what",
        "who",
        "when",
        "where",
        "how",
        "why",
        "which",
        "all",
        "any",
        "some",
        "just",
        "about",
        "into",
        "out",
        "up",
        "over",
        "after",
        "before",
        "get",
        "got",
        "make",
        "put",
        "give",
        "tell",
        "know",
        "want",
        "need",
        "please",
        "thanks",
        "thank",
        "use",
        "using",
        "help",
        "like",
        "there",
        "here",
        "one",
        "two",
        "more",
        "last",
        "next",
        "new",
        "still",
        "also",
        "very",
        "much",
        "only",
        "then",
        "than",
        "not",
        "but",
        "if",
        "so",
    }
)
_TRIVIAL_MESSAGES = frozenset(
    {
        "ok",
        "okay",
        "k",
        "kk",
        "thanks",
        "thank you",
        "thx",
        "ty",
        "got it",
        "sounds good",
        "great",
        "awesome",
        "perfect",
        "cool",
        "nice",
        "yes",
        "yeah",
        "yep",
        "no",
        "nope",
        "sure",
        "lol",
        "haha",
        "hi",
        "hello",
        "hey",
        "hey there",
        "yes please",
        "no thanks",
        "that looks great",
        "looks good",
        "appreciate it",
        "got it appreciate it",
        "okay sounds good",
        "cool thanks",
        "thanks for checking",
        "cool thanks for checking",
        "haha nice",
    }
)
_ASCII_WORD_RE = re.compile(r"[a-z0-9]+")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_TRIVIAL_EDGE_RE = re.compile(r"[^a-z0-9\s]+")
_SLUG_NORM_RE = re.compile(r"[^a-z0-9\-]+")
_SPACE_NORM_RE = re.compile(r"[^a-z0-9]+")
_CJK_CLASS = (
    r"\u1100-\u11ff\u3040-\u309f\u30a0-\u30ff"
    r"\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"
)
_CJK_RE = re.compile(f"[{_CJK_CLASS}]+")
_NON_CJK_WORD_RE = re.compile(rf"[^\W_{_CJK_CLASS}]+")

type _VectorMap = dict[str, tuple[str, np.ndarray[Any, Any]]]
type _PoolKey = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class _Bm25Index:
    size: int
    avgdl: float
    max_idf: float
    doc_lens: np.ndarray[Any, Any]
    postings: dict[str, tuple[tuple[int, float], ...]]
    idf: dict[str, float]
    exact_phrases: tuple[tuple[str, ...], ...]


_db_vectors: OrderedDict[tuple[str, str, int], tuple[int, int, _VectorMap]] = OrderedDict()
_matrix_cache: OrderedDict[
    tuple[str, str, int, int, int, _PoolKey], tuple[list[int], np.ndarray[Any, Any]]
] = OrderedDict()
_bm25_cache: OrderedDict[_PoolKey, _Bm25Index] = OrderedDict()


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


def _is_trivial_message(query: str) -> bool:
    if not query.isascii():
        return not query.strip()
    normalized = " ".join(_TRIVIAL_EDGE_RE.sub(" ", query.lower()).split())
    return not normalized or normalized in _TRIVIAL_MESSAGES


def _tokenize(text: str, *, drop_generic_prefix: bool = False) -> list[str]:
    if text.isascii():
        raw = _ASCII_WORD_RE.findall(_CAMEL_RE.sub(" ", text).lower())
        tokens: list[str] = []
        for idx, word in enumerate(raw):
            if drop_generic_prefix and idx == 0 and word in ("using", "site"):
                continue
            if len(word) <= 1 or word in _STOPWORDS:
                continue
            tokens.append(word_ranking.stem_word(word))
        return tokens
    normalized = unicodedata.normalize("NFKC", _CAMEL_RE.sub(" ", text)).casefold()
    tokens = []
    for idx, word in enumerate(_NON_CJK_WORD_RE.findall(normalized)):
        if drop_generic_prefix and idx == 0 and word in ("using", "site"):
            continue
        if len(word) <= 1 or word in _STOPWORDS:
            continue
        tokens.append(word_ranking.stem_word(word) if word.isascii() else word)
    for run in _CJK_RE.findall(normalized):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def _exact_phrases_for_name(name: str) -> tuple[str, ...]:
    lower = name.strip().lower()
    if not lower:
        return ()
    phrases = [lower]
    for prefix in ("using-", "site-"):
        if lower.startswith(prefix):
            alias = lower.removeprefix(prefix).replace("-", " ").strip()
            if len(alias) >= 3 and alias not in _STOPWORDS:
                phrases.append(alias)
    return tuple(dict.fromkeys(phrases))


def _bm25_index(aligned_skills: list[dict[str, Any]]) -> _Bm25Index:
    key: _PoolKey = tuple(
        (name, _skill_digest(name, str(skill.get("description", "")))[1])
        for skill in aligned_skills
        for name in (str(skill.get("name", "")),)
    )
    if key in _bm25_cache:
        _bm25_cache.move_to_end(key)
        return _bm25_cache[key]

    size = len(aligned_skills)
    postings_lists: dict[str, list[tuple[int, float]]] = defaultdict(list)
    doc_lens = np.zeros(size, dtype=np.float32)
    exact_phrases: list[tuple[str, ...]] = []

    for row_idx, skill in enumerate(aligned_skills):
        name = str(skill.get("name", ""))
        desc = str(skill.get("description", ""))
        name_toks = _tokenize(name, drop_generic_prefix=True)
        desc_toks = _tokenize(desc)
        exact_phrases.append(_exact_phrases_for_name(name))
        weighted_tf: dict[str, float] = defaultdict(float)
        for token in name_toks:
            weighted_tf[token] += _NAME_FIELD_WEIGHT
        for token in desc_toks:
            weighted_tf[token] += _DESC_FIELD_WEIGHT
        doc_lens[row_idx] = _NAME_FIELD_WEIGHT * len(name_toks) + _DESC_FIELD_WEIGHT * len(
            desc_toks
        )
        for token, tf in weighted_tf.items():
            postings_lists[token].append((row_idx, tf))

    avgdl = float(doc_lens.mean()) if size else 1.0
    if avgdl <= 0.0:
        avgdl = 1.0
    idf = {
        token: math.log(1.0 + (size - len(entries) + 0.5) / (len(entries) + 0.5))
        for token, entries in postings_lists.items()
    }
    max_idf = math.log(1.0 + max(size - 0.5, 0.5) / 1.5) if size else 1.0
    index = _Bm25Index(
        size=size,
        avgdl=avgdl,
        max_idf=max_idf,
        doc_lens=doc_lens,
        postings={token: tuple(entries) for token, entries in postings_lists.items()},
        idf=idf,
        exact_phrases=tuple(exact_phrases),
    )
    _put_lru(_bm25_cache, key, index)
    return index


def _lexical_scores(
    index: _Bm25Index, query: str
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any], set[int]]:
    bm25 = np.zeros(index.size, dtype=np.float32)
    matched = np.zeros(index.size, dtype=np.int32)
    query_tokens = list(dict.fromkeys(_tokenize(query)))
    for token in query_tokens:
        entries = index.postings.get(token)
        if not entries:
            continue
        term_idf = index.idf[token]
        for row_idx, tf in entries:
            denom = tf + _BM25_K1 * (
                1.0 - _BM25_B + _BM25_B * (index.doc_lens[row_idx] / index.avgdl)
            )
            bm25[row_idx] += term_idf * (tf * (_BM25_K1 + 1.0) / denom)
            matched[row_idx] += 1

    lower = query.lower()
    slug_norm = " " + _SLUG_NORM_RE.sub(" ", lower).strip() + " "
    space_norm = " " + _SPACE_NORM_RE.sub(" ", lower).strip() + " "
    exact_hits: set[int] = set()
    for row_idx, phrases in enumerate(index.exact_phrases):
        for phrase in phrases:
            padded = f" {phrase} "
            if padded in slug_norm or padded in space_norm:
                exact_hits.add(row_idx)
                break
    return bm25, matched, exact_hits


@dataclass(frozen=True)
class _HybridRankInput:
    mat: np.ndarray[Any, Any]
    query_vec: np.ndarray[Any, Any]
    index: _Bm25Index
    query: str


def _rrf_candidates(
    dense_scores: np.ndarray[Any, Any],
    lexical: tuple[np.ndarray[Any, Any], np.ndarray[Any, Any], set[int]],
    *,
    max_idf: float,
    floor: float,
    top_k: int,
) -> tuple[set[int], dict[int, int], dict[int, int], int]:
    bm25, matched, exact_hits = lexical
    dense_hits = np.flatnonzero(dense_scores >= floor)
    dense_depth = max(top_k * 6, 90)
    dense_order = dense_hits[np.argsort(-dense_scores[dense_hits])]
    dense_rank = {int(row_idx): rank + 1 for rank, row_idx in enumerate(dense_order[:dense_depth])}

    # Scale BM25 cutoffs by unique-term IDF so behavior stays stable from N=2 to N=5000.
    lex_hits = np.flatnonzero(bm25 >= 0.58 * max_idf)
    lex_order = lex_hits[np.argsort(-bm25[lex_hits])]
    lex_rank = {
        int(row_idx): rank + 1 for rank, row_idx in enumerate(lex_order[:_LEXICAL_RANK_DEPTH])
    }

    rescue_floor = max(0.15, floor * 0.60)
    lex_rescue_min = 1.15 * max_idf
    candidates = set(dense_rank)
    for row_idx in lex_rank:
        if float(dense_scores[row_idx]) >= rescue_floor and (
            row_idx in exact_hits
            or float(bm25[row_idx]) >= lex_rescue_min
            or int(matched[row_idx]) >= 2
        ):
            candidates.add(row_idx)
    candidates.update(
        row_idx for row_idx in exact_hits if float(dense_scores[row_idx]) >= rescue_floor
    )
    return candidates, dense_rank, lex_rank, dense_depth


def _hybrid_top_indices(
    rank_input: _HybridRankInput,
    *,
    floor: float,
    top_k: int,
) -> list[int]:
    mat = rank_input.mat
    query_vec = rank_input.query_vec
    if mat.shape[0] == 0 or query_vec.ndim != 1 or query_vec.shape[0] != mat.shape[1]:
        return []
    dense_scores = mat @ query_vec
    lexical = _lexical_scores(rank_input.index, rank_input.query)
    exact_hits = lexical[2]
    candidates, dense_rank, lex_rank, dense_depth = _rrf_candidates(
        dense_scores,
        lexical,
        max_idf=rank_input.index.max_idf,
        floor=floor,
        top_k=top_k,
    )
    if not candidates:
        return []

    fallback_dense = 0.25 / (_RRF_K + dense_depth + 1)
    fused: list[tuple[float, float, int]] = []
    for row_idx in candidates:
        dense_val = float(dense_scores[row_idx])
        score = max(0.0, dense_val) * _DENSE_COSINE_WEIGHT
        score += 1.0 / (_RRF_K + dense_rank[row_idx]) if row_idx in dense_rank else fallback_dense
        if row_idx in lex_rank:
            score += _LEXICAL_WEIGHT / (_RRF_K + lex_rank[row_idx])
        if row_idx in exact_hits:
            score += _EXACT_PHRASE_BOOST
        fused.append((score, dense_val, row_idx))
    fused.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [row_idx for _, _, row_idx in fused[:top_k]]


async def relevant_skills_for_skills(
    connection: sqlite3.Connection,
    query: str,
    skills: list[dict[str, Any]],
    *,
    top_k: int = TOP_K,
    exclude: Collection[str] = CHAT_LOAD_FIRST,
) -> str:
    """Rank `skills` (excluding `exclude`) against `query` using hybrid dense + BM25F RRF and
    return `<relevant_skills>...</relevant_skills>` or `""`."""
    cleaned = query.strip()
    if not cleaned or _is_trivial_message(cleaned):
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
        (indices, mat), query_batch = await asyncio.gather(
            _skill_matrix(connection, model, pool),
            _embed(model, [cleaned], is_query=True),
        )
        query_vec = query_batch[0]
    except Exception as error:  # noqa: BLE001 - never break a chat turn on embedding failure
        logger.warning("Skill embedding retrieval fell back to empty: %s", error)
        return ""

    aligned = [pool[idx] for idx in indices]
    index = _bm25_index(aligned)
    top_rows = _hybrid_top_indices(
        _HybridRankInput(mat=mat, query_vec=query_vec, index=index, query=cleaned),
        floor=model.floor,
        top_k=top_k,
    )
    if not top_rows:
        return ""
    chosen = [aligned[row_idx] for row_idx in top_rows]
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
