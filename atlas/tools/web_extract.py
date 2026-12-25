"""Query-aware verbatim span extraction for fetched web pages.

Returned text is assembled strictly from unmodified blocks of the original page (by 1-based block
index), guaranteeing 100% verbatim fidelity and preventing side-call hallucination or prompt
injection echo. Falls back deterministically to lexical ranking when no side model is available or
the side call fails.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, cast

from atlas.tools.tool_context import WebExcerpt as WebExcerpt
from atlas.tools.tool_context import WebExtractFailed as WebExtractFailed

logger = logging.getLogger(__name__)

type ExtractBudget = Literal["low", "medium", "high"]

BUDGET_CHARS: dict[ExtractBudget, int] = {
    "low": 1_500,
    "medium": 4_000,
    "high": 10_000,
}

_MAX_BLOCK_CHARS = 1_200
_MIN_BLOCK_CHARS = 12
_WORD = re.compile(r"[a-z0-9][a-z0-9._-]{1,}", re.IGNORECASE)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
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
        "do",
        "does",
        "for",
        "from",
        "get",
        "has",
        "have",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "our",
        "page",
        "read",
        "find",
        "show",
        "that",
        "the",
        "their",
        "them",
        "there",
        "these",
        "this",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "you",
        "your",
    }
)
_BOILERPLATE_HINTS = (
    "accept all cookies",
    "cookie policy",
    "manage preferences",
    "privacy policy",
    "terms of service",
    "all rights reserved",
    "sign in",
    "start free trial",
    "subscribe to our newsletter",
)


@dataclass(frozen=True)
class VerbatimExtract:
    """Verbatim excerpts drawn from a fetched web page."""

    text: str
    mode: Literal["model", "lexical", "full"]
    raw_chars: int
    kept_chars: int
    blocks_total: int
    blocks_kept: int


def split_blocks(page_text: str) -> tuple[str, ...]:
    """Split `page_text` into fine-grained verbatim blocks without mutating text inside a block."""
    blocks: list[str] = []
    for raw_para in re.split(r"\n{2,}", page_text.replace("\r\n", "\n")):
        para = raw_para.strip()
        if not para:
            continue
        if len(para) <= _MAX_BLOCK_CHARS:
            blocks.append(para)
            continue
        blocks.extend(_split_large_paragraph(para))
    return tuple(blocks)


def _split_large_paragraph(para: str) -> list[str]:
    lines = [line.strip() for line in para.split("\n") if line.strip()]
    units = lines if len(lines) > 1 else _SENTENCE_SPLIT.split(para)
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    joiner = "\n" if len(lines) > 1 else " "
    for unit in units:
        if len(unit) > _MAX_BLOCK_CHARS:
            if current:
                chunks.append(joiner.join(current))
                current, current_len = [], 0
            for start in range(0, len(unit), _MAX_BLOCK_CHARS):
                part = unit[start : start + _MAX_BLOCK_CHARS].strip()
                if part:
                    chunks.append(part)
            continue
        added = len(unit) + (len(joiner) if current else 0)
        if current and current_len + added > _MAX_BLOCK_CHARS:
            chunks.append(joiner.join(current))
            current, current_len = [unit], len(unit)
        else:
            current.append(unit)
            current_len += added
    if current:
        chunks.append(joiner.join(current))
    return chunks


def format_numbered_blocks(blocks: Sequence[str], *, max_input_chars: int = 48_000) -> str:
    """Format blocks as `[1] ...` entries bounded to `max_input_chars` for side-model selection."""
    parts: list[str] = []
    used = 0
    for idx, block in enumerate(blocks, 1):
        entry = f"[{idx}] {block}"
        if parts and used + len(entry) + 2 > max_input_chars:
            break
        parts.append(entry)
        used += len(entry) + 2
    return "\n\n".join(parts)


def parse_selected_blocks(raw_reply: str, total_blocks: int) -> tuple[int, ...]:
    """Parse strict JSON `{"blocks": [1, 4, ...]}` (or a raw JSON integer list) from a side model
    reply into deduplicated 1-based indices in original document order."""
    candidate = raw_reply.strip()
    if fenced := _FENCE.search(candidate):
        candidate = fenced.group(1).strip()
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start != -1 and end > start:
        candidate = candidate[start : end + 1]
    try:
        parsed: object = json.loads(candidate)
    except ValueError:
        return ()
    raw_items: object = (
        cast(dict[str, object], parsed).get("blocks") if isinstance(parsed, dict) else parsed
    )
    if not isinstance(raw_items, list):
        return ()
    valid: set[int] = set()
    for item in cast(list[object], raw_items):
        if isinstance(item, int) and not isinstance(item, bool) and 1 <= item <= total_blocks:
            valid.add(item)
    return tuple(sorted(valid))


def assemble_verbatim(
    blocks: Sequence[str], indices: Sequence[int], max_chars: int
) -> tuple[str, int]:
    """Join the chosen verbatim blocks in document order within `max_chars`."""
    chosen: list[str] = []
    used = 0
    for idx in indices:
        if not 1 <= idx <= len(blocks):
            continue
        block = blocks[idx - 1]
        sep = 2 if chosen else 0
        if chosen and used + sep + len(block) > max_chars:
            continue
        if not chosen and len(block) > max_chars:
            cut = block[:max_chars]
            space = cut.rfind(" ", max_chars // 2)
            chosen.append(cut[:space] if space > 0 else cut)
            return chosen[0], 1
        chosen.append(block)
        used += sep + len(block)
    return "\n\n".join(chosen), len(chosen)


@dataclass(frozen=True)
class _LexicalIndex:
    query_terms: frozenset[str]
    df: Counter[str]
    doc_count: int
    avg_len: float
    lowered_purpose: str


def select_lexical_blocks(blocks: Sequence[str], purpose: str, max_chars: int) -> tuple[int, ...]:
    """Rank blocks by term coverage and boilerplate penalty when no side model runs."""
    if not blocks:
        return ()
    tokenized = [_terms(block) for block in blocks]
    df: Counter[str] = Counter()
    for tokens in tokenized:
        df.update(set(tokens))
    index = _LexicalIndex(
        query_terms=frozenset(_terms(purpose)),
        df=df,
        doc_count=len(blocks),
        avg_len=max(1.0, sum(len(tokens) for tokens in tokenized) / len(blocks)),
        lowered_purpose=purpose.lower().strip(),
    )
    scored = [
        (_score_block(block, tokens, index), idx)
        for idx, (block, tokens) in enumerate(zip(blocks, tokenized, strict=True), 1)
        if len(block) >= _MIN_BLOCK_CHARS
    ]
    return _pick_top_indices(blocks, scored, max_chars)


def _score_block(block: str, tokens: list[str], index: _LexicalIndex) -> float:
    counts = Counter(tokens)
    doc_len = max(1, len(tokens))
    score = 0.0
    matched = 0
    for term in index.query_terms:
        tf = counts.get(term, 0)
        if tf == 0:
            continue
        matched += 1
        idf = (
            math.log((index.doc_count - index.df[term] + 0.5) / (index.df[term] + 0.5) + 1.0) + 0.5
        )
        score += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * (doc_len / index.avg_len)))
    if matched > 1:
        score *= 1.0 + 0.25 * (matched - 1)
    if index.lowered_purpose and index.lowered_purpose in block.lower():
        score += 4.0
    return score - _boilerplate_penalty(block)


def _pick_top_indices(
    blocks: Sequence[str], scored: list[tuple[float, int]], max_chars: int
) -> tuple[int, ...]:
    scored.sort(key=lambda item: (-item[0], item[1]))
    picked: list[int] = []
    used = 0
    for score, idx in scored:
        if score <= 0 and picked:
            break
        block_len = len(blocks[idx - 1])
        sep = 2 if picked else 0
        if picked and used + sep + block_len > max_chars:
            continue
        picked.append(idx)
        used += sep + block_len
        if used >= max_chars:
            break
    return tuple(sorted(picked or [1]))


async def extract_verbatim(
    page_text: str,
    purpose: str,
    *,
    budget: ExtractBudget = "medium",
    max_chars: int | None = None,
    model_select: WebExcerpt | None = None,
) -> VerbatimExtract:
    """Extract only verbatim blocks relevant to `purpose` within the target character budget."""
    target_chars = BUDGET_CHARS[budget]
    if max_chars is not None:
        target_chars = min(target_chars, max_chars)
    blocks = split_blocks(page_text)
    raw_chars = len(page_text)
    if raw_chars <= target_chars or not blocks:
        return VerbatimExtract(
            text=page_text,
            mode="full",
            raw_chars=raw_chars,
            kept_chars=raw_chars,
            blocks_total=len(blocks),
            blocks_kept=len(blocks),
        )

    if model_select is not None:
        try:
            indices = await model_select(purpose, blocks, target_chars)
        except WebExtractFailed as error:
            logger.info("WebFetch side-model extraction fell back to lexical: %s", error)
        else:
            if indices:
                excerpt, kept_count = assemble_verbatim(blocks, indices, target_chars)
                if excerpt:
                    return VerbatimExtract(
                        text=excerpt,
                        mode="model",
                        raw_chars=raw_chars,
                        kept_chars=len(excerpt),
                        blocks_total=len(blocks),
                        blocks_kept=kept_count,
                    )

    fallback_indices = select_lexical_blocks(blocks, purpose, target_chars)
    excerpt, kept_count = assemble_verbatim(blocks, fallback_indices, target_chars)
    return VerbatimExtract(
        text=excerpt,
        mode="lexical",
        raw_chars=raw_chars,
        kept_chars=len(excerpt),
        blocks_total=len(blocks),
        blocks_kept=kept_count,
    )


def _terms(value: str) -> list[str]:
    return [word.lower() for word in _WORD.findall(value) if word.lower() not in _STOPWORDS]


def _boilerplate_penalty(block: str) -> float:
    penalty = 0.0
    lowered = block.lower()
    if any(hint in lowered for hint in _BOILERPLATE_HINTS):
        penalty += 3.0
    if block.count("|") >= 3:
        penalty += 2.5
    return penalty
