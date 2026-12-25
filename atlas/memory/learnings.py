"""What a memory save learned, and the two reads of it: each line a save adds or rewrites becomes
a learning in the day's daily file (`atlas.memory.daily`) and ends with evidence pointing to it
(`atlas.memory.evidence`); `evidence_of` answers "why do you think that?" for one line, and
`search`, `RecallMemory`'s, finds learnings and the lines in Archived memory by their words."""

import math
import sqlite3
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from atlas import paths
from atlas.forgotten_topics import EMPTY_WORDS, stem
from atlas.memory import archive, daily, log
from atlas.memory.daily import Learned, Said
from atlas.memory.evidence import EARLIER_KEPT, Evidence, by_of, day_words, parse, said_words
from atlas.memory.files import file_lock, path_of, read_raw, snapshot_lock
from atlas.memory.layout import RULES, Line, Target
from atlas.memory.matching import (
    TermIndex,
    build_term_index,
    keywords,
    keywords_from_words,
    tokenize_words,
)
from atlas.memory.old_files import lines_of
from atlas.memory.threats import scan_for_threats

type Logged = Sequence[tuple[str, str, str | None]]


def attach(
    target: Target, before: list[Line], after: list[Line], logged: Logged, said: Said | None
) -> tuple[list[Line], list[Learned]]:
    """`after` with each line the `logged` adds and replaces wrote pointing to a new learning
    from `said`, and those learnings; a replaced line's earlier learnings are kept, newest first.
    Without `said`, nothing was said to learn from: `after` as it is."""
    if said is None:
        return after, []
    lines, learned, done = list(after), list[Learned](), set[int]()
    for op, text, was in logged:
        if op not in ("add", "replace"):
            continue
        at = next((i for i, held in enumerate(lines) if held.text == text and i not in done), None)
        if at is None:
            continue
        prior = (
            next((held for held in before if held.text == was), lines[at])
            if op == "replace"
            else lines[at]
        )
        earlier = _learnings_of(prior)
        record = daily.recorded(text, target, lines[at].section, said) or daily.learned(
            text, target, lines[at].section, said
        )
        evidence = Evidence(
            on=said.at.date(),
            where=said.where,
            by=by_of(said.status),
            learning=record.id,
            message=said.message_id,
            earlier=tuple(id_ for id_ in dict.fromkeys(earlier) if id_ != record.id)[:EARLIER_KEPT],
            inferred=said.inferred,
            at=said.at,
            author=said.author,
        )
        lines[at] = replace(lines[at], evidence=evidence.text())
        learned.append(record)
        done.add(at)
    return lines, learned


def evidence_of(line: Line) -> dict[str, Any]:
    """Where and when `line` was learned, newest first: each learning's day, place, the user's
    words and the message's ids, read from the daily files."""
    evidence = parse(line.evidence)
    if evidence is None:
        return {
            "success": True,
            "line": line.text,
            "evidence": [],
            "note": (
                "Atlas has no record of when or where this was learned: it was saved before "
                "Atlas kept one. Say so rather than guessing."
            ),
        }
    ids = [evidence.learning, *evidence.earlier]
    found = daily.find(ids)
    shown = [_shown(found[id_]) for id_ in ids if id_ in found]
    if evidence.learning not in found:
        shown.insert(
            0,
            {
                "on": day_words(evidence.on),
                "where": said_words(
                    evidence.by,
                    evidence.where,
                    evidence.heard_from,
                    inferred=evidence.inferred,
                    author=evidence.author,
                ),
                "words": None,
                "message_id": evidence.message,
            },
        )
    return {"success": True, "line": line.text, "evidence": shown}


@dataclass(frozen=True)
class _Indexed:
    fingerprint: tuple[tuple[str, int, int, int, int, int], ...]
    conn: sqlite3.Connection
    facts: tuple[tuple[str, str, Learned | archive.Archived, date | None], ...]
    doc_freq: dict[str, int]
    fact_index: TermIndex
    context_index: TermIndex
    active_ids: frozenset[str]
    active_words: frozenset[tuple[str, str]]
    archived: frozenset[str]
    archived_words: frozenset[tuple[str, str]]
    gone: frozenset[str]
    by_learning: dict[str, Learned]


_cache: _Indexed | None = None
_CACHE_LOCK = threading.RLock()


def _stat_key(path: Path) -> tuple[str, int, int, int, int, int]:
    try:
        st = path.stat()
    except OSError:
        return (str(path), -1, -1, -1, -1, -1)
    return (str(path), st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)


def _fingerprint() -> tuple[tuple[str, int, int, int, int, int], ...]:
    daily_dir = paths.daily_dir()
    daily_files = sorted(daily_dir.glob("*.jsonl")) if daily_dir.is_dir() else []
    tracked = [
        path_of("user"),
        path_of("memory"),
        paths.archived_memory_file(),
        paths.memory_log_file(),
        *daily_files,
    ]
    return tuple(_stat_key(each) for each in tracked)


def _index_locked() -> _Indexed:
    """Build or reuse the in-memory FTS5 index. Caller must hold `_CACHE_LOCK`."""
    global _cache
    fp = _fingerprint()
    if _cache is not None and _cache.fingerprint == fp:
        return _cache
    with file_lock(snapshot_lock()):
        fp = _fingerprint()
        if _cache is not None and _cache.fingerprint == fp:
            return _cache
        moved = list(reversed(archive.held()))
        archived = frozenset(
            evidence.learning for each in moved if (evidence := parse(each.line.evidence))
        )
        archived_words = frozenset((each.target, each.line.text) for each in moved)
        held_now = _held()
        active_ids = frozenset(
            evidence.learning for _, line in held_now if (evidence := parse(line.evidence))
        )
        active_words = frozenset((target, line.text) for target, line in held_now)
        changes = log.read() or []
        removed = _removed_by_the_user(held_now, changes)
        all_daily = list(daily.newest_first())
        by_learning = {each.id: each for each in all_daily}
        learned = [
            each
            for each in all_daily
            if each.said.status not in _NEVER_SEARCHED
            and (each.target, each.learning) not in removed
        ]
        gone = frozenset(_no_longer_held(held_now, changes))
    kept_text = {each.id: (each.target, each.learning) for each in learned}
    facts: list[tuple[str, str, Learned | archive.Archived, date | None]] = [
        *((each.learning, each.said.words, each, each.said.at.date()) for each in learned),
        *(
            (
                each.line.text,
                "",
                each,
                evidence.on if (evidence := parse(each.line.evidence)) is not None else None,
            )
            for each in moved
            if (evidence := parse(each.line.evidence)) is None
            or kept_text.get(evidence.learning) != (each.line.target, each.line.text)
        ),
    ]
    doc_freq: dict[str, int] = {}
    fact_doc_words: list[set[str]] = []
    ctx_doc_words: list[set[str]] = []
    for fact_text, context_text, _, _ in facts:
        f_list = tokenize_words(fact_text)
        c_list = tokenize_words(context_text) if context_text else []
        f_set = set(f_list)
        c_set = set(c_list)
        fact_doc_words.append(f_set)
        ctx_doc_words.append(c_set)
        for term in keywords_from_words((f_list, c_list), f_set | c_set):
            key = stem(term) if len(term) > 2 else term
            doc_freq[key] = doc_freq.get(key, 0) + 1
    fact_index = build_term_index(fact_doc_words)
    context_index = build_term_index(ctx_doc_words)
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute(
        "CREATE VIRTUAL TABLE learnings_fts USING fts5("
        "fact, context, tokenize='porter unicode61 remove_diacritics 2')"
    )
    conn.executemany(
        "INSERT INTO learnings_fts(rowid, fact, context) VALUES (?, ?, ?)",
        [
            (order, fact_text, context_text)
            for order, (fact_text, context_text, _, _) in enumerate(facts)
        ],
    )
    if _cache is not None:
        _cache.conn.close()
    _cache = _Indexed(
        fingerprint=fp,
        conn=conn,
        facts=tuple(facts),
        doc_freq=doc_freq,
        fact_index=fact_index,
        context_index=context_index,
        active_ids=active_ids,
        active_words=active_words,
        archived=archived,
        archived_words=archived_words,
        gone=gone,
        by_learning=by_learning,
    )
    return _cache


def _fts_bm25(indexed: _Indexed, terms: set[str]) -> dict[int, float]:
    """FTS5 BM25 scores keyed by `order` (negative floats, lower = better). Fact column is
    weighted 10x over raw source quote context."""
    fts_terms = [
        term
        for term in sorted(terms)
        if len(term) >= 3 and term not in EMPTY_WORDS and stem(term) not in EMPTY_WORDS
    ]
    quoted = [f'"{term.replace(chr(34), "")}"' for term in fts_terms if term]
    if not quoted:
        return {}
    or_expr = " OR ".join(quoted)
    try:
        rows = indexed.conn.execute(
            "SELECT rowid, bm25(learnings_fts, 10.0, 1.0) "
            "FROM learnings_fts WHERE learnings_fts MATCH ?",
            (or_expr,),
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    return {int(rowid): float(rank) for rowid, rank in rows}


def _field_idf_scores(
    indexed: _Indexed, field_index: TermIndex, terms: set[str]
) -> dict[int, float]:
    """Sum of IDF weights per doc for query terms matched in `field_index`, accumulating in
    `terms` iteration order so float sums match per-document keyword scoring."""
    total_docs = max(len(indexed.facts), 1)
    scores: dict[int, float] = {}
    for term in terms:
        docs = field_index.matching_docs(term)
        if not docs:
            continue
        key = stem(term) if len(term) > 2 else term
        weight = math.log(1.0 + total_docs / (1.0 + indexed.doc_freq.get(key, 0)))
        for order in docs:
            scores[order] = scores.get(order, 0.0) + weight
    return scores


def _is_active(indexed: _Indexed, fact: Learned | archive.Archived) -> bool:
    if isinstance(fact, archive.Archived):
        return False
    return fact.id in indexed.active_ids or (fact.target, fact.learning) in indexed.active_words


def _score_candidates(
    indexed: _Indexed, query: str, terms: set[str]
) -> list[tuple[float, float, int, int]]:
    scored: list[tuple[float, float, int, int]] = []
    if terms:
        bm25_hits = _fts_bm25(indexed, terms)
        fact_idfs = _field_idf_scores(indexed, indexed.fact_index, terms)
        ctx_idfs = _field_idf_scores(indexed, indexed.context_index, terms)
        candidates: set[int] = set(bm25_hits) | fact_idfs.keys() | ctx_idfs.keys()
        for order in candidates:
            _, _, fact_obj, _ = indexed.facts[order]
            fact_idf = fact_idfs.get(order, 0.0)
            ctx_idf = ctx_idfs.get(order, 0.0)
            bm25 = bm25_hits.get(order, 0.0)
            active_bonus = 0.15 if _is_active(indexed, fact_obj) else 0.0
            # Primary relevance weights concise-fact IDF heavily (4x) over noisy raw source
            # context (0.15x), combined with column-weighted FTS5 BM25 (-bm25 >= 0).
            relevance = (fact_idf * 4.0) + (ctx_idf * 0.15) + (-bm25 * 0.15) + active_bonus
            scored.append((-relevance, bm25, 0 if active_bonus else 1, order))
    if scored:
        return scored
    needle = query.strip().casefold()
    if not needle:
        return scored
    for order, (fact_text, context_text, fact_obj, _) in enumerate(indexed.facts):
        in_fact = needle in fact_text.casefold()
        in_ctx = not in_fact and needle in context_text.casefold()
        if in_fact or in_ctx:
            active_rank = 0 if _is_active(indexed, fact_obj) else 1
            scored.append((0.0 if in_fact else 1.0, 0.0, active_rank, order))
    return scored


type SemanticRanker = Callable[[str, Sequence[str]], Sequence[tuple[int, float]]]

_semantic_ranker: list[SemanticRanker | None] = [None]
_RRF_K = 60


def register_semantic_ranker(ranker: SemanticRanker | None) -> None:
    """Register the optional semantic ranker fused with lexical search in `search` and
    `cold_recall`."""
    _semantic_ranker[0] = ranker


def _rrf_merge(primary: Sequence[int], secondary: Sequence[int]) -> list[int]:
    if not secondary:
        return list(primary)
    if not primary:
        return list(secondary)
    p_rank = {item: idx for idx, item in enumerate(primary, start=1)}
    s_rank = {item: idx for idx, item in enumerate(secondary, start=1)}
    scores: dict[int, float] = {}
    for item, rank in p_rank.items():
        scores[item] = scores.get(item, 0.0) + 1.0 / (_RRF_K + rank)
    for item, rank in s_rank.items():
        scores[item] = scores.get(item, 0.0) + 1.0 / (_RRF_K + rank)
    return sorted(
        scores,
        key=lambda item: (-scores[item], p_rank.get(item, 10**9), s_rank.get(item, 10**9)),
    )


def _semantic_orders(
    ranker: SemanticRanker | None,
    query: str,
    candidates: Sequence[tuple[int, str]],
) -> list[int]:
    if ranker is None or not candidates or not query.strip():
        return []
    try:
        ranked = ranker(query, [text for _, text in candidates])
    except Exception:  # noqa: BLE001 - fall back cleanly to lexical recall on embedder failure
        return []
    out: list[int] = []
    seen: set[int] = set()
    for idx, _score in ranked:
        if 0 <= idx < len(candidates):
            order = candidates[idx][0]
            if order not in seen:
                seen.add(order)
                out.append(order)
    return out


def search(
    query: str,
    limit: int,
    *,
    forgotten: Callable[[str], bool],
    since: date | None = None,
    until: date | None = None,
) -> list[dict[str, Any]]:
    """At most `limit` facts holding the query's distinctive words or semantic meaning, ranked by
    fact-weighted FTS5 BM25, IDF keyword match, and optional semantic RRF (active facts boosted
    over superseded ones, deduplicated by target, section, normalized fact, and normalized
    context), then newest first. Never returns a heard learning the user hasn't kept, nor anything
    `forgotten`."""
    terms = keywords(query)
    ranker = _semantic_ranker[0]
    with _CACHE_LOCK:
        indexed = _index_locked()
        lexical_orders = [
            order for _, _, _, order in sorted(_score_candidates(indexed, query, terms))
        ]
        semantic_candidates = (
            [
                (order, fact_text)
                for order, (fact_text, _, fact, when) in enumerate(indexed.facts)
                if (since is None or (when is not None and when >= since))
                and (until is None or (when is not None and when <= until))
                and not _forgotten(fact, forgotten)
            ]
            if ranker is not None
            else []
        )
        merged_orders = _rrf_merge(
            lexical_orders, _semantic_orders(ranker, query, semantic_candidates)
        )
        ranked: list[Learned | archive.Archived] = []
        seen_facts: set[tuple[str, str, str, str]] = set()
        for order in merged_orders:
            fact_text, context_text, fact, when = indexed.facts[order]
            if since is not None and (when is None or when < since):
                continue
            if until is not None and (when is None or when > until):
                continue
            if _forgotten(fact, forgotten):
                continue
            target = fact.target if isinstance(fact, Learned) else fact.line.target
            section = fact.section if isinstance(fact, Learned) else fact.line.section
            dedupe_key = (
                target,
                section,
                " ".join(fact_text.casefold().split()),
                " ".join(context_text.casefold().split()),
            )
            if dedupe_key in seen_facts:
                continue
            seen_facts.add(dedupe_key)
            ranked.append(fact)
            if len(ranked) >= limit:
                break
        return [
            _learned_fact(
                fact,
                archived=(in_archive := _stands(fact, indexed.archived, indexed.archived_words)),
                removed=fact.id in indexed.gone and not in_archive,
            )
            if isinstance(fact, Learned)
            else _archived_fact(fact, indexed.by_learning)
            for fact in ranked
        ]


def _cold_candidates(indexed: _Indexed, terms: set[str]) -> list[tuple[float, float, int]]:
    fact_idfs = _field_idf_scores(indexed, indexed.fact_index, terms)
    if not fact_idfs:
        return []
    cold_orders = [order for order in fact_idfs if not _is_active(indexed, indexed.facts[order][2])]
    if not cold_orders:
        return []
    bm25_hits = _fts_bm25(indexed, terms)
    scored: list[tuple[float, float, int]] = []
    for order in cold_orders:
        fact_idf = fact_idfs[order]
        bm25 = bm25_hits.get(order, 0.0)
        scored.append((-((fact_idf * 4.0) + (-bm25 * 0.15)), bm25, order))
    return sorted(scored)


def _cold_item(
    indexed: _Indexed,
    fact: Learned | archive.Archived,
    fact_text: str,
    *,
    forgotten: Callable[[str], bool],
    exclude_words: Callable[[str], bool],
) -> tuple[tuple[str, str, str], dict[str, Any]] | None:
    if isinstance(fact, Learned):
        in_archive = _stands(fact, indexed.archived, indexed.archived_words)
        if not in_archive:
            return None
        target, section = fact.target, fact.section
        item = _learned_fact(fact, archived=True, removed=False)
    else:
        target, section = fact.line.target, fact.line.section
        item = _archived_fact(fact, indexed.by_learning)
    if (
        _forgotten(fact, forgotten)
        or exclude_words(fact_text)
        or scan_for_threats(fact_text, scope="memory")
    ):
        return None
    return (target, section, " ".join(fact_text.casefold().split())), item


@dataclass(frozen=True)
class _ColdFilter:
    limit: int
    max_chars: int
    forgotten: Callable[[str], bool]
    exclude_words: Callable[[str], bool]


def _collect_cold_semantic(
    indexed: _Indexed,
    flt: _ColdFilter,
) -> tuple[dict[int, tuple[tuple[str, str, str], dict[str, Any]]], list[tuple[int, str]]]:
    built_by_order: dict[int, tuple[tuple[str, str, str], dict[str, Any]]] = {}
    candidates: list[tuple[int, str]] = []
    for order, (fact_text, _, fact, _) in enumerate(indexed.facts):
        if _is_active(indexed, fact):
            continue
        built = _cold_item(
            indexed, fact, fact_text, forgotten=flt.forgotten, exclude_words=flt.exclude_words
        )
        if built is not None:
            built_by_order[order] = built
            candidates.append((order, fact_text))
    return built_by_order, candidates


def cold_recall(
    query: str,
    *,
    limit: int = 5,
    max_chars: int = 900,
    forgotten: Callable[[str], bool],
    exclude_words: Callable[[str], bool] = lambda _: False,
) -> list[dict[str, Any]]:
    """Fast pre-turn hybrid recall of non-active archived or historical facts matching `query` by
    lexical keywords or semantic meaning, strictly filtered by `forgotten`, `exclude_words`, and
    threat scans."""
    cleaned = query.strip()
    ranker = _semantic_ranker[0]
    terms = keywords(cleaned)
    if not cleaned or (not terms and ranker is None) or limit <= 0 or max_chars <= 0:
        return []
    flt = _ColdFilter(limit, max_chars, forgotten, exclude_words)
    with _CACHE_LOCK:
        try:
            indexed = _index_locked()
        except OSError:
            return []
        lexical_orders = (
            [order for _, _, order in _cold_candidates(indexed, terms)] if terms else []
        )
        built_by_order, semantic_candidates = (
            _collect_cold_semantic(indexed, flt) if ranker is not None else ({}, [])
        )
        merged_orders = _rrf_merge(
            lexical_orders, _semantic_orders(ranker, cleaned, semantic_candidates)
        )
        return _pack_cold_results(indexed, merged_orders, built_by_order, flt)


def _pack_cold_results(
    indexed: _Indexed,
    orders: Sequence[int],
    built_by_order: dict[int, tuple[tuple[str, str, str], dict[str, Any]]],
    flt: _ColdFilter,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    used_chars = 0
    for order in orders:
        fact_text, _, fact, _ = indexed.facts[order]
        built = built_by_order.get(order) or _cold_item(
            indexed, fact, fact_text, forgotten=flt.forgotten, exclude_words=flt.exclude_words
        )
        if built is None or built[0] in seen:
            continue
        if used_chars + len(fact_text) > flt.max_chars and results:
            break
        seen.add(built[0])
        used_chars += len(fact_text)
        results.append(built[1])
        if len(results) >= flt.limit:
            break
    return results


def _stands(fact: Learned, ids: frozenset[str], words: frozenset[tuple[str, str]]) -> bool:
    return fact.id in ids or (fact.target, fact.learning) in words


def _forgotten(fact: Learned | archive.Archived, forgotten: Callable[[str], bool]) -> bool:
    if isinstance(fact, archive.Archived):
        return forgotten(fact.line.text)
    said = fact.said
    return any(forgotten(words) for words in (fact.learning, said.words, said.heard_from or ""))


_NEVER_SEARCHED = frozenset({"heard", "dismissed"})


def _no_longer_held(
    held: list[tuple[Target, Line]] | None = None,
    changes: Sequence[log.MemoryChange] | None = None,
) -> set[str]:
    held = _held() if held is None else held
    changes = (log.read() or []) if changes is None else changes
    current = {evidence.learning for _, line in held if (evidence := parse(line.evidence))}
    words = {(target, line.text) for target, line in held}
    return {
        each.learning
        for each in changes
        if each.learning is not None
        and each.learning not in current
        and (each.target, each.text) not in words
    }


def _learned_fact(learned: Learned, *, archived: bool, removed: bool = False) -> dict[str, Any]:
    said = learned.said
    return {
        "fact": learned.learning,
        "date": day_words(said.at.date()),
        "at": f"{said.at:%H:%M}",
        "file": path_of(learned.target).name,
        "section": RULES[learned.section].title,
        "learned": said_words(
            by_of(said.status),
            said.where,
            said.heard_from,
            inferred=said.inferred,
            author=said.author,
        ),
        "words": said.words,
        "message_id": said.message_id,
        "session_id": said.session_id,
        **({"archived": True} if archived else {}),
        **({"removed": True} if removed else {}),
    }


def _archived_fact(
    moved: archive.Archived, by_learning: dict[str, Learned] | None = None
) -> dict[str, Any]:
    evidence = parse(moved.line.evidence)
    source = by_learning.get(evidence.learning) if (evidence and by_learning) else None
    message_id = (
        source.said.message_id
        if source is not None and source.said.message_id is not None
        else (evidence.message if evidence is not None else None)
    )
    session_id = source.said.session_id if source is not None else None
    return {
        "fact": moved.line.text,
        "date": None if evidence is None else day_words(evidence.on),
        "file": path_of(moved.target).name,
        "section": RULES[moved.line.section].title,
        "learned": None
        if evidence is None
        else said_words(
            evidence.by,
            evidence.where,
            evidence.heard_from,
            inferred=evidence.inferred,
            author=evidence.author,
        ),
        **({"message_id": message_id} if message_id is not None else {}),
        **({"session_id": session_id} if session_id is not None else {}),
        "archived": True,
    }


def _learnings_of(line: Line | None) -> list[str]:
    evidence = None if line is None else parse(line.evidence)
    return [] if evidence is None else [evidence.learning, *evidence.earlier]


def committed(
    *,
    held: Sequence[tuple[Target, Line]] | None = None,
    changes: Sequence[log.MemoryChange] | None = None,
) -> set[str]:
    """Learning ids a memory file or the change log proves were written.
    A daily record alone may precede an interrupted write. A logged id remains complete after
    a later removal or replacement. The caller holds the memory writer's lock."""
    held_lines = _held() if held is None else held
    logged = (log.read() or []) if changes is None else changes
    return {id_ for _, line in held_lines for id_ in _learnings_of(line)} | {
        each.learning for each in logged if each.learning is not None
    }


def _held() -> list[tuple[Target, Line]]:
    targets: tuple[Target, ...] = ("user", "memory")
    return [
        (target, line)
        for target in targets
        for line in lines_of(target, read_raw(path_of(target)) or "")
    ]


def _removed_by_the_user(
    held: list[tuple[Target, Line]] | None = None,
    changes: Sequence[log.MemoryChange] | None = None,
) -> set[tuple[Target, str]]:
    held = _held() if held is None else held
    logged = (log.read() or []) if changes is None else changes
    removed: set[tuple[Target, str]] = {
        (each.target, each.text)
        for each in logged
        if each.op == "remove" and each.source == "forgotten"
    }
    return removed - {(target, line.text) for target, line in held}


def _shown(learned: Learned) -> dict[str, Any]:
    said = learned.said
    return {
        "on": day_words(said.at.date()),
        "at": f"{said.at:%H:%M}",
        "where": said_words(
            by_of(said.status),
            said.where,
            said.heard_from,
            inferred=said.inferred,
            author=said.author,
        ),
        "words": said.words,
        "message_id": said.message_id,
        "session_id": said.session_id,
        "learning_id": learned.id,
    }
