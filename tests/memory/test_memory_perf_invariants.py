"""Performance and equivalence invariants for Area 4 memory, forgotten topics, and task notes."""

from __future__ import annotations

import json
import math
from collections.abc import Generator
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import pytest

from atlas import paths
from atlas.forgotten_topics import Topic, stem
from atlas.harness import rolodex_index
from atlas.harness.task_note import task_note
from atlas.memory import (
    archive,
    continual_harness,
    daily,
    handover,
    learnings,
    lessons,
    log,
    store,
    upkeep,
)
from atlas.memory.continual_harness import HarnessEdit
from atlas.memory.layout import Line
from atlas.memory.matching import build_term_index, keyword_score, keywords, tokenize_words
from atlas.memory.store import MemoryStore, memory_snapshot
from atlas.memory.upkeep import Learning
from atlas.source_evidence import context_of
from atlas.store import db, rolodex_forgotten, rolodex_pages, sessions
from atlas.tools.memory import recall_memory
from atlas.tools.registry import ToolContext


@pytest.fixture
def isolated_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    with closing(db.connect()):
        pass
    yield tmp_path


def _naive_idf_score(
    total_docs: int,
    doc_freq: dict[str, int],
    terms: set[str],
    text: str,
) -> float:
    total = 0.0
    for term in terms:
        if keyword_score({term}, text) > 0:
            key = stem(term) if len(term) > 2 else term
            total += math.log(1.0 + total_docs / (1.0 + doc_freq.get(key, 0)))
    return total


def test_term_index_and_recall_match_keyword_score_semantics(
    isolated_profile: Path,
) -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    corpus = [
        ("Pricing starts at $40 per seat in US.", "our US pricing tier"),
        ("Customer moved to Berlin last spring.", "moving offices soon"),
        ("Hetzner cluster runs nightly builds.", "hetzner dev machine"),
        ("User prefers short bullet replies.", "the users asked for brevity"),
        ("Enterprise annual contracts include SLA.", "enterprise buyers want 99.9%"),
        ("US", ""),
        ("Northwind uses Postgres 16.", "migrating from mysql"),
    ]
    mem = MemoryStore(said=lambda: daily.Said("chat", "setup", "0", "s-0", now), clock=lambda: now)
    mem.add("memory", "Active unrelated entry.", "Facts")
    daily.append(
        [
            daily.learned(
                fact,
                "memory",
                "facts",
                daily.Said("chat", ctx, str(i + 1), "s-1", now + timedelta(minutes=i)),
            )
            for i, (fact, ctx) in enumerate(corpus)
        ]
    )
    archive.keep(
        [
            archive.Archived(Line("facts", fact), at=i, moved_at=now.timestamp() + i)
            for i, (fact, _) in enumerate(corpus[:4])
        ]
    )

    idx = build_term_index([tokenize_words(f) for f, _ in corpus])
    ctx_idx = build_term_index([tokenize_words(c) for _, c in corpus])
    doc_freq: dict[str, int] = {}
    for fact_text, ctx_text in corpus:
        for term in keywords(f"{fact_text} {ctx_text}"):
            key = stem(term) if len(term) > 2 else term
            doc_freq[key] = doc_freq.get(key, 0) + 1

    for query in (
        "US",
        "prices",
        "moving",
        "hetz",
        "user",
        "enterprise pricing postgres",
        "$40",
        "nightly",
    ):
        terms = keywords(query)
        for term in terms:
            want_fact_docs = {i for i, (f, _) in enumerate(corpus) if keyword_score({term}, f) > 0}
            want_ctx_docs = {i for i, (_, c) in enumerate(corpus) if keyword_score({term}, c) > 0}
            assert set(idx.matching_docs(term)) == want_fact_docs, (query, term)
            assert set(ctx_idx.matching_docs(term)) == want_ctx_docs, (query, term)

        fact_sums: dict[int, float] = {}
        for term in terms:
            key = stem(term) if len(term) > 2 else term
            weight = math.log(1.0 + len(corpus) / (1.0 + doc_freq.get(key, 0)))
            for order in idx.matching_docs(term):
                fact_sums[order] = fact_sums.get(order, 0.0) + weight
        for order, (fact_text, _) in enumerate(corpus):
            want = _naive_idf_score(len(corpus), doc_freq, terms, fact_text)
            assert fact_sums.get(order, 0.0) == pytest.approx(want, abs=1e-12), query

    us_hits = [item["fact"] for item in learnings.search("US", 10, forgotten=lambda _: False)]
    assert "US" in us_hits
    assert "Pricing starts at $40 per seat in US." in us_hits
    assert "User prefers short bullet replies." not in us_hits

    cold_hits = [
        item["fact"] for item in learnings.cold_recall("prices", forgotten=lambda _: False)
    ]
    assert cold_hits == ["Pricing starts at $40 per seat in US."]


def test_memory_snapshot_caches_reads_and_invalidates_on_write_and_external_edit(
    isolated_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    mem = MemoryStore(said=lambda: daily.Said("chat", "hi", "1", "s-1", now), clock=lambda: now)
    mem.add("memory", "Initial pricing rule.", "Facts")

    read_calls = 0
    orig_read_raw = store.read_raw
    orig_read_bytes = Path.read_bytes

    def counting_read_raw(path: Path) -> str | None:
        nonlocal read_calls
        if path in (paths.user_file(), paths.memory_file()):
            read_calls += 1
        return orig_read_raw(path)

    def counting_read_bytes(self: Path) -> bytes:
        nonlocal read_calls
        if self in (paths.user_file(), paths.memory_file()):
            read_calls += 1
        return orig_read_bytes(self)

    monkeypatch.setattr(store, "read_raw", counting_read_raw)
    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)

    first = memory_snapshot()
    assert "Initial pricing rule." in first.blocks["memory"]
    assert read_calls == 2, f"cold snapshot should read each store once, saw {read_calls}"

    second = memory_snapshot()
    assert second == first
    assert read_calls == 2, f"warm snapshot should do 0 reads, saw {read_calls}"

    mem.add("memory", "Updated renewal cadence.", "Facts")
    third = memory_snapshot()
    assert "Updated renewal cadence." in third.blocks["memory"]
    assert third.revision != first.revision

    memory_path = paths.memory_file()
    text = memory_path.read_text(encoding="utf-8")
    tmp = memory_path.with_name("MEMORY.md.ext")
    tmp.write_text(text + "- External fact written out of band.\n", encoding="utf-8")
    tmp.replace(memory_path)
    fourth = memory_snapshot()
    assert "External fact written out of band." in fourth.blocks["memory"]


def test_archive_and_log_caches_hit_when_unchanged_and_invalidate_on_writes(
    isolated_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    archive.keep([archive.Archived(Line("facts", "Archived alpha."), 0, now.timestamp())])
    log.append("memory", [("add", "Line A", None)], at=now.timestamp(), session_id="s-1")

    archive_reads = 0
    log_reads = 0
    orig_open: Any = Path.open

    def counting_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        nonlocal archive_reads, log_reads
        mode = str(args[0]) if args else str(kwargs.get("mode", "r"))
        if "r" in mode and "a" not in mode and "w" not in mode:
            if self == paths.archived_memory_file():
                archive_reads += 1
            elif self == paths.memory_log_file():
                log_reads += 1
        return orig_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counting_open)

    assert [e.line.text for e in archive.held()] == ["Archived alpha."]
    assert [e.line.text for e in archive.held()] == ["Archived alpha."]
    assert archive_reads == 0

    assert len(log.read() or []) == 1
    assert len(log.read() or []) == 1
    assert log_reads == 0

    archive.keep([archive.Archived(Line("facts", "Archived beta."), 1, now.timestamp() + 1)])
    assert [e.line.text for e in archive.held()] == ["Archived alpha.", "Archived beta."]
    assert archive_reads == 0

    log.append(
        "memory",
        [("remove", "Line A", None)],
        at=now.timestamp() + 2,
        session_id="s-1",
        source="forgotten",
    )
    assert len(log.read() or []) == 2
    assert [c.text for c in log.standing_removes()] == ["Line A"]
    assert log_reads == 0

    ext_log = paths.memory_log_file()
    tmp_log = ext_log.with_name("changes.jsonl.ext")
    tmp_log.write_text(ext_log.read_text(encoding="utf-8"), encoding="utf-8")
    tmp_log.replace(ext_log)
    log_reads = 0
    assert len(log.read() or []) == 2
    assert log_reads == 1

    log.forget()
    assert log.read() == []
    archive.forget_all()
    assert archive.held() == []


def test_upkeep_apply_reads_historical_daily_files_once_and_handover_batches_writes(
    isolated_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base_day = date(2026, 11, 1)
    for offset in range(25):
        at = datetime.combine(base_day + timedelta(days=offset), datetime.min.time(), tzinfo=UTC)
        path = paths.daily_file(at.date())
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "id": f"lrn_hist_{offset:02d}",
            "learning": f"Historical fact day {offset}.",
            "target": "memory",
            "section": "facts",
            "words": f"said day {offset}",
            "where": "chat",
            "message_id": str(offset),
            "session_id": "s-hist",
            "at": at.isoformat(),
            "status": "you_said",
            "heard_from": None,
            "inferred": False,
        }
        path.write_text(json.dumps(record) + "\n", encoding="utf-8")

    daily_reads: dict[str, int] = {}
    orig_open: Any = Path.open

    def counting_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        mode = str(args[0]) if args else str(kwargs.get("mode", "r"))
        if self.parent == paths.daily_dir() and "r" in mode and "a" not in mode and "w" not in mode:
            daily_reads[self.name] = daily_reads.get(self.name, 0) + 1
        return orig_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counting_open)

    today = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    new_learnings = [
        Learning(
            "fact",
            "always",
            "add",
            f"Customer {i} uses annual billing.",
            "facts",
            None,
            daily.Said("chat", f"customer {i} is annual", f"m-{i}", "s-new", today),
        )
        for i in range(12)
    ]
    outcomes = upkeep.apply(new_learnings, kept_out=lambda _: None, clock=lambda: today)
    assert outcomes == ["added"] * 12
    assert len(daily_reads) == 25
    assert all(count == 1 for count in daily_reads.values()), daily_reads

    handed = [
        handover.hand_over(
            f"Handed fact {i}.",
            "facts",
            daily.Said("email", f"handed words {i}", f"h-{i}", "s-h", today),
        )
        for i in range(6)
    ]
    kept_handed = [each for each in handed if each is not None]
    assert len(kept_handed) == 6

    replace_calls = 0
    orig_replace = daily.os.replace

    def counting_replace(src: Any, dst: Any) -> None:
        nonlocal replace_calls
        if Path(dst).parent == paths.daily_dir():
            replace_calls += 1
        orig_replace(src, dst)

    monkeypatch.setattr(daily.os, "replace", counting_replace)
    handover.taken(kept_handed)
    assert replace_calls == 1
    assert handover.waiting(10) == []


def test_hoisted_rolodex_forgotten_query_counts_in_task_note_and_recall(
    isolated_profile: Path,
) -> None:
    now = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
    archive.keep(
        [
            archive.Archived(
                Line("facts", f"Hetzner server node-{i} hosts worker pools."),
                at=i,
                moved_at=now.timestamp() + i,
            )
            for i in range(25)
        ]
    )
    with closing(db.connect()) as database:
        rolodex_forgotten.mark(
            database,
            [rolodex_forgotten.of_words("secret-project-x")],
            now=now.timestamp(),
        )
        continual_harness.commit_refinement(
            database,
            trigger="test",
            rationale="keep concise",
            expected_outcome="shorter replies",
            edits=[
                HarnessEdit(
                    "create",
                    "harness_note",
                    "hetzner-note",
                    "Hetzner ops",
                    "Check Hetzner node health before deploy.",
                    "global",
                    "ops",
                )
            ],
            now=now.timestamp(),
        )
        forgotten_sql: list[str] = []

        def trace(sql: str) -> None:
            if "rolodex_forgotten" in sql:
                forgotten_sql.append(sql)

        database.set_trace_callback(trace)

        note = task_note(
            database,
            None,
            frozen_prompt="<memory_context></memory_context>",
            tools=(),
            history=[sessions.Message(role="user", content="Check Hetzner server node pools")],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=now,
        )
        ref = context_of(note.evidence_text())
        assert "Hetzner server node-" in ref
        assert len(forgotten_sql) <= 2, f"expected <=2 forgotten queries, saw {len(forgotten_sql)}"

        forgotten_sql.clear()
        ctx = ToolContext("s-1", MemoryStore(), database)
        raw = recall_memory({"query": "Hetzner server node", "limit": 20}, ctx)
        assert len(json.loads(raw)["facts"]) == 20
        assert len(forgotten_sql) == 1, f"recall_memory ran {len(forgotten_sql)} forgotten queries"

        forgotten_sql.clear()
        named = rolodex_forgotten.naming(database, ())
        assert not any(named(f"candidate text {i}") for i in range(30))
        assert named("mentions secret-project-x here")
        assert len(forgotten_sql) == 1
        database.set_trace_callback(None)

    topic = Topic("Enterprise Pricing Rules")
    assert topic.stems == Topic("Enterprise Pricing Rules").stems
    assert topic.line_pattern() is Topic("Enterprise Pricing Rules").line_pattern()
    assert topic.holds("enterprise prices rule")


def test_removes_standing_and_removed_by_user_match_naive_reference(
    isolated_profile: Path,
) -> None:
    targets: tuple[Literal["memory", "user"], ...] = ("memory", "user")
    changes: list[log.MemoryChange] = []
    for i in range(400):
        target = targets[i % 2]
        text = f"Fact {i % 35}"
        op: log.Operation
        source: log.Source | None
        if i % 5 == 0:
            op, source = "remove", "forgotten"
        elif i % 5 == 1:
            op, source = "add", None
        elif i % 5 == 2:
            op, source = "replace", "corrected"
        elif i % 5 == 3:
            op, source = "remove", None
        else:
            op, source = "archive", None
        changes.append(log.MemoryChange(f"id_{i}", float(i), target, op, text, None, "s-1", source))

    naive_standing = [
        change
        for at, change in enumerate(changes)
        if change.op == "remove"
        and change.source == "forgotten"
        and not any(
            later.op in ("add", "replace")
            and (later.target, later.text) == (change.target, change.text)
            for later in changes[at + 1 :]
        )
    ]
    assert log.removes_standing(changes) == naive_standing

    day = date(2026, 12, 1)
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    ev = lessons.Evidence(day, day, 5, 0, 2)
    lessons.edit(
        [
            lessons.Add("bring_less", f"The user ignores alert type {i}.", ev, "seen often")
            for i in range(6)
        ],
        by="review",
        now=now,
        forgotten=lambda _: False,
    )
    lessons.edit(
        [lessons.Remove("The user ignores alert type 1.", "no longer true")],
        by="page",
        now=now + timedelta(minutes=1),
        forgotten=lambda _: False,
    )
    lessons.edit(
        [lessons.Remove("The user ignores alert type 2.", "no longer true")],
        by="page",
        now=now + timedelta(minutes=2),
        forgotten=lambda _: False,
    )
    history = lessons.history()
    remove_id = next(c.id for c in history if c.was and "type 2" in c.was.words)
    lessons.undo(remove_id, by="page", now=now + timedelta(minutes=3), forgotten=lambda _: False)
    lessons.edit(
        [lessons.Correct("The user ignores alert type 3.", "The user mutes alert type 3.", "edit")],
        by="chat",
        now=now + timedelta(minutes=4),
        forgotten=lambda _: False,
    )
    lessons.edit(
        [lessons.Add("bring_less", "The user ignores alert type 3.", ev, "re-added")],
        by="review",
        now=now + timedelta(minutes=5),
        forgotten=lambda _: False,
    )

    def _norm(words: str) -> str:
        return " ".join(words.casefold().split()).rstrip(". ")

    raw_log = lessons.history()
    undone = {c.undoes for c in raw_log if c.undoes}
    naive_removed = [
        c
        for i, c in enumerate(raw_log)
        if c.by != "review"
        and c.id not in undone
        and c.was is not None
        and not (c.line is not None and _norm(c.line.words) == _norm(c.was.words))
        and not any(
            later.line is not None and _norm(later.line.words) == _norm(c.was.words)
            for later in raw_log[i + 1 :]
        )
    ]
    assert lessons.removed_by_user() == naive_removed


def test_continual_harness_render_digest_cache_and_invalidation(
    isolated_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    with closing(db.connect()) as database:
        continual_harness.commit_refinement(
            database,
            trigger="test",
            rationale="concise",
            expected_outcome="faster replies",
            edits=[
                HarnessEdit(
                    "create",
                    "harness_note",
                    "note-1",
                    "Short replies",
                    "Keep summaries under 3 bullets.",
                    "global",
                    "chat",
                )
            ],
            now=now.timestamp(),
        )
        load_calls = 0
        orig_load = continual_harness.load_state

        def counting_load() -> continual_harness.HarnessState:
            nonlocal load_calls
            load_calls += 1
            return orig_load()

        monkeypatch.setattr(continual_harness, "load_state", counting_load)
        first_digest, first_fp = continual_harness.render_digest(query="summaries")
        second_digest, second_fp = continual_harness.render_digest(query="summaries")
        assert (first_digest, first_fp) == (second_digest, second_fp)
        assert load_calls == 1

        continual_harness.commit_refinement(
            database,
            trigger="test",
            rationale="update",
            expected_outcome="updated",
            edits=[
                HarnessEdit(
                    "update",
                    "harness_note",
                    "note-1",
                    "Short replies",
                    "Keep summaries under 2 bullets.",
                    "global",
                    "chat",
                )
            ],
            now=now.timestamp() + 1,
        )
        third_digest, third_fp = continual_harness.render_digest(query="summaries")
        assert third_fp != first_fp
        assert "under 2 bullets" in third_digest


def test_rolodex_index_threat_scan_cache_and_invalidation(
    isolated_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rolodex_pages.ensure_folder()
    index_now = rolodex_pages.read(rolodex_pages.INDEX)
    assert index_now is not None
    person_text = (
        "---\nkind: person\nname: Priya Shah\nhandles: [priya@acme.io]\n"
        "company: companies/acme\nlast_touch: 2026-12-09\nupdated: 2026-12-09\n---\n\n"
        "# Priya Shah\n\nUncertainties: none.\n"
    )
    company_text = (
        "---\nkind: company\nname: Acme\nupdated: 2026-12-01\n---\n\n"
        "# Acme\n\nUncertainties: none.\n"
    )
    idx_text = (
        "# Rolodex\n\n## People\n\n"
        "- [[people/priya-shah]] Priya Shah at Acme · updated 2026-12-09\n\n"
        "## Companies\n\n"
        "- [[companies/acme]] Acme Corp · updated 2026-12-01\n"
    )
    rolodex_pages.write(
        [
            rolodex_pages.Change("people/priya-shah.md", person_text),
            rolodex_pages.Change("companies/acme.md", company_text),
            rolodex_pages.Change(rolodex_pages.INDEX, idx_text, index_now.version),
        ],
        by="atlas",
        why="setup",
        from_code=True,
    )

    scan_calls = 0
    orig_scan = rolodex_index.scan_for_threats

    def counting_scan(
        text: str, scope: Literal["all", "context", "strict", "memory"] = "context"
    ) -> list[str]:
        nonlocal scan_calls
        scan_calls += 1
        return orig_scan(text, scope=scope)

    monkeypatch.setattr(rolodex_index, "scan_for_threats", counting_scan)
    block1 = rolodex_index.index_block({"SearchRolodex"})
    assert scan_calls == 2
    block2 = rolodex_index.index_block({"SearchRolodex"})
    assert block2 == block1
    assert scan_calls == 2
    assert rolodex_index.pages_added(block1, ()) == ""
    assert scan_calls == 2
    assert "Priya Shah" in block1
    assert "Acme Corp" in block1
