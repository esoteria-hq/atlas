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
# A turn embeds at most this many skills itself, one batch of the local model. With more to embed,
# as after an install, it ranks them by their words and leaves them to `warm_skill_cache`.
_EMBEDS_PER_TURN = 16
# How many skills `warm_skill_cache` embeds between saves. A cloud model takes one request each.
_LOCAL_BATCH = 16
_CLOUD_BATCH = 256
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
# A skill's name, content hash and the text to embed.
type _SkillText = tuple[str, str, str]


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
# What turns left to `warm_skill_cache`, by embedding model id.
_left_to_warm: dict[str, set[_SkillText]] = defaultdict(set)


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


def _skill_texts(pool: list[dict[str, Any]]) -> list[_SkillText]:
    texts: list[_SkillText] = []
    for skill in pool:
        name = str(skill.get("name", ""))
        text, digest = _skill_digest(name, str(skill.get("description", "")))
        texts.append((name, digest, text))
    return texts


def _saved_vectors(
    connection: sqlite3.Connection, model: EmbeddingModel, texts: Collection[_SkillText]
) -> tuple[_VectorMap, list[_SkillText]]:
    """The vectors saved for `model`, and which of `texts` have none that is current."""
    db_key, data_version, total_changes = _db_state(connection)
    vec_key = (db_key, model.id, model.dimensions)

    def missing(vectors: _VectorMap) -> list[_SkillText]:
        return [
            each for each in texts if (hit := vectors.get(each[0])) is None or hit[0] != each[1]
        ]

    cached = _db_vectors.get(vec_key)
    if cached is not None and cached[:2] == (data_version, total_changes):
        vectors = cached[2]
        if not missing(vectors):
            return vectors, []
    vectors = _decode_db_vectors(connection, model)
    _put_lru(_db_vectors, vec_key, (data_version, total_changes, vectors))
    return vectors, missing(vectors)


async def _embed_skills(
    connection: sqlite3.Connection, model: EmbeddingModel, texts: list[_SkillText]
) -> None:
    """Embed `texts` and save each batch as it lands, so stopping part way keeps what is done."""
    size = _LOCAL_BATCH if isinstance(model, LocalEmbeddingModel) else _CLOUD_BATCH
    for start in range(0, len(texts), size):
        batch = texts[start : start + size]
        embedded = await _embed(model, [text for _, _, text in batch], is_query=False)
        rows = [
            (name, digest, vector.astype(np.float32, copy=False).tobytes())
            for (name, digest, _), vector in zip(batch, embedded, strict=True)
        ]
        skill_embeddings.save_vectors(connection, model.id, rows)


def _skill_matrix(
    connection: sqlite3.Connection, model: EmbeddingModel, texts: list[_SkillText]
) -> tuple[list[int], np.ndarray[Any, Any]]:
    """The rows of `texts` that have a vector, and those vectors stacked in the same order."""
    db_key, data_version, total_changes = _db_state(connection)
    pool_key: _PoolKey = tuple((name, digest) for name, digest, _ in texts)
    mat_key = (db_key, model.id, model.dimensions, data_version, total_changes, pool_key)
    if mat_key in _matrix_cache:
        _matrix_cache.move_to_end(mat_key)
        return _matrix_cache[mat_key]
    vectors, _ = _saved_vectors(connection, model, texts)
    indices: list[int] = []
    rows: list[np.ndarray[Any, Any]] = []
    for idx, (name, digest, _) in enumerate(texts):
        hit = vectors.get(name)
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


async def _dense_scores(
    connection: sqlite3.Connection, model: EmbeddingModel, texts: list[_SkillText], query: str
) -> np.ndarray[Any, Any]:
    """How close `query` is to each of `texts`, NaN for one that has no vector yet."""
    _, missing = _saved_vectors(connection, model, texts)
    scores = np.full(len(texts), np.nan, dtype=np.float32)
    if len(missing) > _EMBEDS_PER_TURN:
        _left_to_warm[model.id].update(missing)
        if len(missing) == len(texts):
            return scores
        missing = []
    _, query_batch = await asyncio.gather(
        _embed_skills(connection, model, missing),
        _embed(model, [query], is_query=True),
    )
    indices, mat = _skill_matrix(connection, model, texts)
    query_vec = query_batch[0]
    if indices and query_vec.shape == (mat.shape[1],):
        scores[indices] = mat @ query_vec
    return scores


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
    dense_scores: np.ndarray[Any, Any]
    index: _Bm25Index
    query: str


def _rrf_candidates(
    dense_scores: np.ndarray[Any, Any],
    lexical: tuple[np.ndarray[Any, Any], np.ndarray[Any, Any], set[int]],
    *,
    max_idf: float,
    floor: float,
    top_k: int,
) -> tuple[set[int], dict[int, float], dict[int, int], int]:
    bm25, matched, exact_hits = lexical
    has_vector = ~np.isnan(dense_scores)
    dense_hits = np.flatnonzero(dense_scores >= floor)
    dense_depth = max(top_k * 6, 90)
    dense_order = dense_hits[np.argsort(-dense_scores[dense_hits])]
    # With vectors for only some skills, the best of those ranks where it would likely stand among
    # them all, or the skills embedded first would crowd out the rest.
    spread = len(dense_scores) / max(int(has_vector.sum()), 1)
    dense_rank = {
        int(row_idx): (rank + 1) * spread for rank, row_idx in enumerate(dense_order[:dense_depth])
    }

    # Scale BM25 cutoffs by unique-term IDF so behavior stays stable from N=2 to N=5000.
    lex_hits = np.flatnonzero(bm25 >= 0.58 * max_idf)
    lex_order = lex_hits[np.argsort(-bm25[lex_hits])]
    lex_rank = {
        int(row_idx): rank + 1 for rank, row_idx in enumerate(lex_order[:_LEXICAL_RANK_DEPTH])
    }

    rescue_floor = max(0.15, floor * 0.60)
    lex_rescue_min = 1.15 * max_idf
    candidates = set(dense_rank)
    for row_idx, rank in lex_rank.items():
        if not has_vector[row_idx]:
            candidates.add(row_idx)
            dense_rank[row_idx] = rank
        elif float(dense_scores[row_idx]) >= rescue_floor and (
            row_idx in exact_hits
            or float(bm25[row_idx]) >= lex_rescue_min
            or int(matched[row_idx]) >= 2
        ):
            candidates.add(row_idx)
    candidates.update(
        row_idx
        for row_idx in exact_hits
        if not has_vector[row_idx] or float(dense_scores[row_idx]) >= rescue_floor
    )
    return candidates, dense_rank, lex_rank, dense_depth


def _hybrid_top_indices(
    rank_input: _HybridRankInput,
    *,
    floor: float,
    top_k: int,
) -> list[int]:
    dense_scores = rank_input.dense_scores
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
        dense_val = float(np.nan_to_num(dense_scores[row_idx]))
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
        dense_scores = await _dense_scores(connection, model, _skill_texts(pool), cleaned)
    except Exception as error:  # noqa: BLE001 - never break a chat turn on embedding failure
        logger.warning("Skill embedding retrieval fell back to empty: %s", error)
        return ""

    top_rows = _hybrid_top_indices(
        _HybridRankInput(dense_scores=dense_scores, index=_bm25_index(pool), query=cleaned),
        floor=model.floor,
        top_k=top_k,
    )
    if not top_rows:
        return ""
    chosen = [pool[row_idx] for row_idx in top_rows]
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
    """Embed every available non-core skill, and those turns left to it, that has no current vector
    for the active model, so a turn finds them ready. Returns how many skills it looked at."""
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
    texts = list(dict.fromkeys([*_skill_texts(pool), *_left_to_warm.pop(model.id, ())]))
    try:
        await _embed_skills(connection, model, _saved_vectors(connection, model, texts)[1])
    except Exception as error:  # noqa: BLE001 - best-effort startup warm-up
        logger.warning("Skill embedding warm-up skipped: %s", error)
        return 0
    return len(texts)


def left_to_warm(model: EmbeddingModel) -> bool:
    """Whether a turn found more skills to embed than it embeds itself."""
    return bool(_left_to_warm.get(model.id))


def register() -> None:
    """Wire per-turn semantic skill retrieval into the instruction facade for the harness."""
    register_relevant_skills_retriever(relevant_skills_note)


register()
