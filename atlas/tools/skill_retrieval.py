"""Per-turn semantic skill retrieval: embeds available skill descriptions once per model into
SQLite (`store.skill_embeddings`), embeds the user's message, and formats the Top-K matching skills
above the model's similarity floor as `<relevant_skills>`."""

import asyncio
import hashlib
import json
import logging
import math
import re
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
from atlas.tools.skill_guides import connected_connectors, listed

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


_LEXICAL_FLOOR = 4.0
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "about",
        "all",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "can",
        "could",
        "do",
        "does",
        "for",
        "from",
        "get",
        "give",
        "go",
        "good",
        "got",
        "has",
        "have",
        "hello",
        "help",
        "hey",
        "hi",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "know",
        "let",
        "like",
        "make",
        "me",
        "more",
        "my",
        "need",
        "new",
        "no",
        "not",
        "now",
        "of",
        "ok",
        "okay",
        "on",
        "one",
        "or",
        "our",
        "out",
        "please",
        "see",
        "should",
        "show",
        "so",
        "some",
        "sure",
        "tell",
        "thank",
        "thanks",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "up",
        "us",
        "use",
        "using",
        "want",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "yes",
        "you",
        "your",
    }
)


def _tokens(text: str) -> list[str]:
    return [
        tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) >= 2 and tok not in _STOPWORDS
    ]


def _lexical_chosen(query: str, pool: list[dict[str, Any]], *, top_k: int) -> list[dict[str, Any]]:
    query_terms = set(_tokens(query))
    if not query_terms:
        return []
    docs: list[tuple[set[str], set[str], dict[str, Any]]] = []
    doc_freq: dict[str, int] = {}
    for skill in pool:
        name_terms = set(_tokens(str(skill.get("name", ""))))
        desc_terms = set(_tokens(str(skill.get("description", ""))))
        combined = name_terms | desc_terms
        for term in combined:
            doc_freq[term] = doc_freq.get(term, 0) + 1
        docs.append((name_terms, desc_terms, skill))
    total_docs = len(docs)
    scored: list[tuple[float, dict[str, Any]]] = []
    for name_terms, desc_terms, skill in docs:
        score = 0.0
        name_hits = 0
        desc_hits = 0
        for term in query_terms:
            df = doc_freq.get(term, 0)
            if df == 0:
                continue
            idf = math.log((total_docs + 1.0) / (df + 0.5)) + 1.0
            if term in name_terms:
                score += 3.0 * idf
                name_hits += 1
            elif term in desc_terms:
                score += idf
                desc_hits += 1
        if (name_hits >= 1 or desc_hits >= 2) and score >= _LEXICAL_FLOOR:
            scored.append((score, skill))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [skill for _, skill in scored[:top_k]]


async def _embedded_chosen(
    connection: sqlite3.Connection,
    model: EmbeddingModel,
    query: str,
    pool: list[dict[str, Any]],
    *,
    top_k: int,
) -> list[dict[str, Any]]:
    try:
        vectors = await _skill_vectors(connection, model, pool)
        query_vec = (await _embed(model, [query], is_query=True))[0]
    except Exception as error:  # noqa: BLE001 - never break a chat turn on embedding failure
        logger.warning("Skill embedding retrieval fell back to empty: %s", error)
        return []
    scored: list[tuple[float, dict[str, Any]]] = []
    for skill in pool:
        vec = vectors.get(str(skill.get("name", "")))
        if vec is None or vec.shape != query_vec.shape:
            continue
        score = float(np.dot(query_vec, vec))
        if score >= model.floor:
            scored.append((score, skill))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [skill for _, skill in scored[:top_k]]


async def relevant_skills_for_skills(
    connection: sqlite3.Connection,
    query: str,
    skills: list[dict[str, Any]],
    *,
    top_k: int = TOP_K,
) -> str:
    """Rank `skills` (excluding `CHAT_LOAD_FIRST`) against `query` using the active embedding
    model (or a zero-config lexical fallback when no embedding model is active) and return
    `<relevant_skills>...</relevant_skills>` or `""`."""
    cleaned = query.strip()
    if not cleaned:
        return ""
    pool = [
        skill
        for skill in skills
        if not skill.get("subagent_only") and str(skill.get("name", "")) not in CHAT_LOAD_FIRST
    ]
    if not pool:
        return ""
    model = config_embeddings.active_embedding_model()
    chosen = (
        _lexical_chosen(cleaned, pool, top_k=top_k)
        if model is None
        else await _embedded_chosen(connection, model, cleaned, pool, top_k=top_k)
    )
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
            skill_catalog.catalog(offered, extra_roots=context.catalog.skill_roots), connected
        )
        skills = json.loads(skill_catalog.metadata(available))
    assert skills is not None
    return await relevant_skills_for_skills(context.database, query, skills)


def register() -> None:
    """Wire per-turn semantic skill retrieval into the instruction facade for the harness."""
    register_relevant_skills_retriever(relevant_skills_note)


register()
