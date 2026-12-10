"""Tests for hybrid semantic + FTS5 search (`atlas.tools.hybrid_search`), its wiring into
`SearchPastChats` and `SearchRolodex`, graceful fallback, and the Before-vs-After recall proof."""

import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.memory.store import MemoryStore
from atlas.store import db, rolodex_pages, search_embeddings, sessions
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.rolodex_pages import Change
from atlas.tools import hybrid_search, rolodex_page_reads, session_search
from atlas.tools.registry import ToolContext

_CONCEPT_GROUPS: tuple[tuple[str, ...], ...] = (
    ("pricing", "contract", "tiers", "annual", "seat", "cost", "subscription", "quote", "discount"),
    ("security", "soc2", "compliance", "audit", "infosec", "questionnaire", "encryption", "iso"),
    ("onboarding", "rollout", "implementation", "kickoff", "enablement", "training", "launch"),
    ("outage", "incident", "downtime", "latency", "degradation", "postmortem", "alert", "crash"),
    ("hiring", "recruiting", "candidate", "interview", "headcount", "engineer", "resume", "offer"),
    ("fundraise", "investors", "series", "valuation", "pitch", "runway", "term sheet", "venture"),
    ("churn", "cancellation", "attrition", "downgrade", "retention", "renewal risk", "leaving"),
    ("procurement", "legal", "redlines", "msa", "dpa", "counsel", "indemnity", "signature"),
    ("roadmap", "milestones", "q3", "deliverables", "feature", "backlog", "sprint", "shipping"),
    ("marketing", "webinar", "demand", "campaign", "leads", "conference", "booth", "sponsorship"),
    ("payroll", "invoices", "billing", "reimbursement", "accounting", "ledger", "tax", "budget"),
    ("hardware", "laptop", "equipment", "shipping address", "monitor", "workstation", "it setup"),
)

_CHAT_BENCHMARK_CORPUS: tuple[tuple[str, str, str], ...] = (
    ("c01-tiers", "Northwind Deal", "We locked in annual contract tiers with 10% seat volume."),
    ("c02-soc2", "Trust Center", "Completed the SOC2 audit and shared our encryption report."),
    ("c03-rollout", "Customer Start", "Scheduled onboarding kickoff and team enablement."),
    ("c04-outage", "API Status", "Investigated the latency incident and wrote the postmortem."),
    ("c05-hiring", "Staffing Plan", "Reviewed engineer candidate resumes for open headcount."),
    ("c06-series", "Board Prep", "Updated investors on series valuation and runway."),
    ("c07-churn", "Account Health", "Flagged cancellation risk and retention plan for Q4."),
    ("c08-legal", "Contract Review", "Counsel returned MSA redlines and indemnity edits."),
    ("c09-roadmap", "Product Sync", "Prioritized Q3 milestones in the sprint backlog."),
    ("c10-events", "Field Plan", "Booked the conference booth and webinar sponsorship."),
    ("c11-finance", "Month End", "Closed payroll ledger and approved vendor invoices."),
    ("c12-it", "New Hire Gear", "Ordered laptop workstation and monitor equipment."),
)

_CHAT_BENCHMARK_QUERIES: tuple[tuple[str, str, bool], ...] = (
    ("pricing quote discount", "c01-tiers", False),
    ("infosec compliance questionnaire", "c02-soc2", False),
    ("implementation training rollout", "c03-rollout", False),
    ("downtime degradation crash", "c04-outage", False),
    ("recruiting interview offer", "c05-hiring", False),
    ("fundraise venture pitch", "c06-series", False),
    ("attrition downgrade leaving", "c07-churn", False),
    ("procurement dpa signature", "c08-legal", False),
    ("Q3 milestones", "c09-roadmap", True),
    ("conference booth", "c10-events", True),
    ("vendor invoices", "c11-finance", True),
    ("laptop workstation", "c12-it", True),
)

_ROLODEX_BENCHMARK_SPEC: tuple[tuple[str, str, str, str], ...] = (
    ("person", "alex-chen", "Alex Chen", "Owns annual contract tiers and seat volume."),
    ("person", "maya-patel", "Maya Patel", "Leads SOC2 audit and encryption reviews."),
    ("person", "sam-rivera", "Sam Rivera", "Runs onboarding kickoff and team enablement."),
    ("person", "jordan-kim", "Jordan Kim", "Led the latency incident postmortem."),
    (
        "company",
        "kestrel",
        "Kestrel Systems",
        "Reviewing engineer candidate resumes for headcount.",
    ),
    ("company", "redwood-vc", "Redwood Capital", "Series investors tracking valuation and runway."),
    ("company", "veridian", "Veridian Health", "Monitoring cancellation risk and Q4 retention."),
    (
        "company",
        "harbor-law",
        "Harbor Legal",
        "Outside counsel handling MSA redlines and indemnity.",
    ),
    ("topic", "q3-roadmap", "Q3 Planning", "Tracks Q3 milestones and sprint backlog deliverables."),
    ("topic", "autumn-field", "Autumn Events", "Conference booth and webinar sponsorship plan."),
    ("topic", "month-close", "Monthly Close", "Payroll ledger reconciliation and vendor invoices."),
    ("topic", "office-gear", "Office Hardware", "Laptop workstation and monitor equipment orders."),
)

_ROLODEX_BENCHMARK_QUERIES: tuple[tuple[str, str, bool], ...] = (
    ("pricing quote discount", "people/alex-chen.md", False),
    ("infosec compliance questionnaire", "people/maya-patel.md", False),
    ("implementation training rollout", "people/sam-rivera.md", False),
    ("downtime degradation crash", "people/jordan-kim.md", False),
    ("recruiting interview offer", "companies/kestrel.md", False),
    ("fundraise venture pitch", "companies/redwood-vc.md", False),
    ("attrition downgrade leaving", "companies/veridian.md", False),
    ("procurement dpa signature", "companies/harbor-law.md", False),
    ("Q3 milestones", "topics/q3-roadmap.md", True),
    ("conference booth", "topics/autumn-field.md", True),
    ("vendor invoices", "topics/month-close.md", True),
    ("laptop workstation", "topics/office-gear.md", True),
)

_FOLDER_BY_KIND = {"person": "people", "company": "companies", "topic": "topics"}


def _semantic_embed(texts: list[str], *, dim: int = len(_CONCEPT_GROUPS)) -> np.ndarray[Any, Any]:
    """Deterministic unit-normalized concept embedder mapping synonymous domain terms onto shared
    axes even when query and document share zero lexical words."""
    rows: list[np.ndarray[Any, Any]] = []
    for text in texts:
        lower = text.lower()
        vec = np.zeros(dim, dtype=np.float32)
        for axis, terms in enumerate(_CONCEPT_GROUPS[:dim]):
            hits = sum(1.0 for term in terms if term in lower)
            if hits:
                vec[axis] = hits
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        rows.append(vec)
    return np.vstack(rows) if rows else np.zeros((0, dim), dtype=np.float32)


def _test_model(
    model_id: str = "openai:test-12d", dim: int = len(_CONCEPT_GROUPS)
) -> CloudEmbeddingModel:
    return CloudEmbeddingModel(
        id=model_id,
        name=f"Test {dim}D",
        provider=OPENAI_PROVIDER,
        model=model_id,
        dimensions=dim,
        floor=0.35,
    )


def _context(database: sqlite3.Connection, session_id: str, now: datetime) -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(session_id=session_id, clock=lambda: now),
        database=database,
        clock=lambda: now,
    )


def _page_change(kind: str, slug: str, name: str, body: str, extra: str = "") -> Change:
    folder = _FOLDER_BY_KIND[kind]
    return Change(
        f"{folder}/{slug}.md",
        f"---\nkind: {kind}\nname: {name}\n{extra}updated: 2026-10-15\n---\n\n# {name}\n\n{body}"
        "\n\nUncertainties: none.\n",
    )


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _seed_past_chat_fixture(conn: sqlite3.Connection) -> tuple[float, float, int]:
    t1 = datetime(2026, 4, 1, 10, 0, tzinfo=UTC).timestamp()
    t2 = datetime(2026, 5, 1, 10, 0, tzinfo=UTC).timestamp()
    t3 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC).timestamp()

    sessions.create_session(conn, "s-tiers", source="chat", model="gpt-5", now=t1)
    sessions.add_message(
        conn,
        "s-tiers",
        sessions.Message("user", "We finalized the annual contract tiers for Northwind."),
        now=t1,
    )
    sessions.add_message(
        conn,
        "s-tiers",
        sessions.Message("assistant", "Confirmed annual contract tiers with 15% discount."),
        now=t1 + 10,
    )

    sessions.create_session(conn, "s-job", source="job", model="gpt-5", now=t2)
    sessions.add_message(
        conn, "s-job", sessions.Message("user", "Reviewing pricing numbers for Q2."), now=t2
    )

    sessions.create_session(conn, "s-excluded", source="chat", model="gpt-5", now=t2)
    sessions.add_message(
        conn,
        "s-excluded",
        sessions.Message(
            "user",
            "Hidden annual contract tiers note",
            display_metadata=DisplayMetadata(hidden=True),
        ),
        now=t2,
    )
    inactive_id = sessions.add_message(
        conn,
        "s-excluded",
        sessions.Message("user", "Replaced annual contract tiers message"),
        now=t2 + 1,
    )
    conn.execute("UPDATE messages SET active = 0 WHERE id = ?", (inactive_id,))
    sessions.add_message(
        conn,
        "s-excluded",
        sessions.Message("user", "Summary of annual contract tiers", summary=True),
        now=t2 + 2,
    )
    sessions.add_message(
        conn,
        "s-excluded",
        sessions.Message("tool", "Tool output with annual contract tiers", tool_name="Read"),
        now=t2 + 3,
    )

    sessions.create_session(conn, "s-current", source="chat", model="gpt-5", now=t3)
    compacted_id = sessions.add_message(
        conn,
        "s-current",
        sessions.Message("user", "Earlier SOC2 compliance audit checklist"),
        now=t3,
    )
    conn.execute("UPDATE messages SET active = 0, compacted = 1 WHERE id = ?", (compacted_id,))
    sessions.add_message(
        conn,
        "s-current",
        sessions.Message("user", "Active current turn about annual contract tiers"),
        now=t3 + 10,
    )
    conn.commit()
    return t1, t2, compacted_id


def test_reciprocal_rank_fusion_preserves_exact_primary_top_and_fuses_both() -> None:
    assert hybrid_search.reciprocal_rank_fusion(["a", "b"], []) == ["a", "b"]
    assert hybrid_search.reciprocal_rank_fusion([], ["x", "y"]) == ["x", "y"]
    assert hybrid_search.reciprocal_rank_fusion(["exact-1"], ["sem-1"]) == ["exact-1", "sem-1"]
    assert hybrid_search.reciprocal_rank_fusion(["a", "b"], ["c", "b"]) == ["b", "a", "c"]


@pytest.mark.anyio
async def test_past_chats_paraphrase_exact_ranking_cache_and_model_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = _test_model()
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: model)
    embed_calls: list[tuple[bool, list[str]]] = []

    async def fake_embed(
        m: Any, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        embed_calls.append((is_query, list(texts)))
        return _semantic_embed(texts, dim=m.dimensions)

    monkeypatch.setattr(hybrid_search, "_embed", fake_embed)

    with closing(db.connect()) as conn:
        _seed_past_chat_fixture(conn)

        hits = await hybrid_search.hybrid_search_past_chats(
            conn, "pricing", roles=("user", "assistant"), leave_out="s-current", limit=10
        )
        assert [h.session_id for h in hits] == ["s-job", "s-tiers"]
        assert ">>>pricing<<<" in hits[0].snippet
        assert "contract tiers" in hits[1].snippet
        assert len(embed_calls) == 2

        embed_calls.clear()
        hits_cached = await hybrid_search.hybrid_search_past_chats(
            conn, "pricing", roles=("user", "assistant"), leave_out="s-current", limit=10
        )
        assert [h.session_id for h in hits_cached] == ["s-job", "s-tiers"]
        assert len(embed_calls) == 1 and embed_calls[0][0] is True

        ctx = _context(conn, "s-current", datetime(2026, 6, 1, 12, 0, tzinfo=UTC))
        payload = json.loads(
            await session_search.session_search(
                {"query": "subscription quote", "source": "chat"}, ctx
            )
        )
        assert payload["success"] is True
        assert [r["session_id"] for r in payload["results"]] == ["s-tiers"]

        model_8d = _test_model("openai:test-8d", dim=8)
        monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: model_8d)
        embed_calls.clear()
        hits_8d = await hybrid_search.hybrid_search_past_chats(
            conn,
            "subscription quote",
            roles=("user", "assistant"),
            leave_out="s-current",
            limit=10,
            source="chat",
        )
        assert [h.session_id for h in hits_8d] == ["s-tiers"]
        assert len(embed_calls) == 2


@pytest.mark.anyio
async def test_past_chats_respects_compacted_leave_out_source_and_time_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = _test_model()
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: model)

    async def fake_embed(
        m: Any, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        return _semantic_embed(texts, dim=m.dimensions)

    monkeypatch.setattr(hybrid_search, "_embed", fake_embed)

    with closing(db.connect()) as conn:
        t1, t2, compacted_id = _seed_past_chat_fixture(conn)

        compacted_hits = await hybrid_search.hybrid_search_past_chats(
            conn,
            "infosec questionnaire",
            roles=("user", "assistant"),
            leave_out="s-current",
            limit=10,
        )
        assert [h.session_id for h in compacted_hits] == ["s-current"]
        assert compacted_hits[0].message_id == compacted_id

        chat_only = await hybrid_search.hybrid_search_past_chats(
            conn,
            "pricing quote",
            roles=("user", "assistant"),
            leave_out="s-current",
            limit=10,
            source="chat",
        )
        assert [h.session_id for h in chat_only] == ["s-tiers"]

        may_onward = await hybrid_search.hybrid_search_past_chats(
            conn,
            "pricing quote",
            roles=("user", "assistant"),
            leave_out="s-current",
            limit=10,
            since=t2,
        )
        assert [h.session_id for h in may_onward] == ["s-job"]

        april_only = await hybrid_search.hybrid_search_past_chats(
            conn,
            "pricing quote",
            roles=("user", "assistant"),
            leave_out="s-current",
            limit=10,
            until=t1 + 60,
        )
        assert [h.session_id for h in april_only] == ["s-tiers"]


@pytest.mark.anyio
async def test_rolodex_paraphrase_reembed_on_edit_prune_on_delete_and_handle_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = _test_model()
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: model)
    embed_calls: list[tuple[bool, list[str]]] = []

    async def fake_embed(
        m: Any, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        embed_calls.append((is_query, list(texts)))
        return _semantic_embed(texts, dim=m.dimensions)

    monkeypatch.setattr(hybrid_search, "_embed", fake_embed)

    rolodex_pages.write(
        [
            _page_change(
                "person",
                "priya-shah",
                "Priya Shah",
                "VP Finance reviewing annual contract tiers and multi-year discounts.",
                extra='handles: ["priya@northwind.com"]\n',
            ),
            _page_change(
                "company",
                "harwick",
                "Harwick Labs",
                "Completed SOC2 compliance audit with full encryption controls.",
            ),
        ],
        by="atlas",
        why="seed pages",
    )

    with closing(db.connect()) as conn:
        ctx = _context(conn, "s-now", datetime(2026, 10, 15, 12, 0, tzinfo=UTC))

        res = json.loads(await rolodex_page_reads.search({"words": "pricing quote"}, ctx))
        assert [p["path"] for p in res["pages"]] == ["people/priya-shah.md"]
        assert "contract tiers" in res["pages"][0]["said"]
        assert len(embed_calls) == 2

        embed_calls.clear()
        res2 = json.loads(await rolodex_page_reads.search({"words": "infosec questionnaire"}, ctx))
        assert [p["path"] for p in res2["pages"]] == ["companies/harwick.md"]
        assert len(embed_calls) == 1

        unknown = json.loads(
            await rolodex_page_reads.search({"words": "nobody@northwind.com"}, ctx)
        )
        assert unknown["pages"] == []

        page = rolodex_pages.read("people/priya-shah.md")
        assert page is not None
        rolodex_pages.write(
            [
                Change(
                    "people/priya-shah.md",
                    page.text.replace(
                        "annual contract tiers and multi-year discounts",
                        "series B investors and runway term sheet",
                    ),
                    base=page.version,
                )
            ],
            by="atlas",
            why="update priya",
        )
        embed_calls.clear()
        res3 = json.loads(await rolodex_page_reads.search({"words": "venture fundraise"}, ctx))
        assert [p["path"] for p in res3["pages"]] == ["people/priya-shah.md"]
        doc_embeds = [texts for is_q, texts in embed_calls if not is_q]
        assert len(doc_embeds) == 1 and len(doc_embeds[0]) == 1

        harwick = rolodex_pages.read("companies/harwick.md")
        assert harwick is not None
        rolodex_pages.write(
            [Change("companies/harwick.md", None, base=harwick.version)],
            by="atlas",
            why="delete harwick",
        )
        await hybrid_search.hybrid_search_rolodex(conn, "venture fundraise", limit=10)
        cached = search_embeddings.load_rolodex_vectors(conn, model.id)
        assert "companies/harwick.md" not in cached
        assert "people/priya-shah.md" in cached


@pytest.mark.anyio
async def test_graceful_fallback_when_embeddings_off_or_backend_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rolodex_pages.write(
        [_page_change("person", "dana-lee", "Dana Lee", "Handles Northwind pricing renewal.")],
        by="atlas",
        why="seed",
    )
    with closing(db.connect()) as conn:
        sessions.create_session(conn, "s-acme", source="chat", model="gpt-5", now=100.0)
        sessions.add_message(
            conn, "s-acme", sessions.Message("user", "Acme pricing decision"), now=101.0
        )
        conn.commit()
        ctx = _context(conn, "s-now", datetime(2026, 10, 15, 12, 0, tzinfo=UTC))

        monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: None)

        async def should_not_run(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("_embed must not be called when embeddings are off")

        monkeypatch.setattr(hybrid_search, "_embed", should_not_run)

        chat_off = json.loads(await session_search.session_search({"query": "Acme pricing"}, ctx))
        assert [r["session_id"] for r in chat_off["results"]] == ["s-acme"]
        rolodex_off = json.loads(await rolodex_page_reads.search({"words": "Dana pricing"}, ctx))
        assert [p["path"] for p in rolodex_off["pages"]] == ["people/dana-lee.md"]

        monkeypatch.setattr(config_embeddings, "active_embedding_model", _test_model)

        async def broken_embed(*args: Any, **kwargs: Any) -> Any:
            raise TimeoutError("embedding provider timed out")

        monkeypatch.setattr(hybrid_search, "_embed", broken_embed)

        chat_err = json.loads(await session_search.session_search({"query": "Acme pricing"}, ctx))
        assert chat_err["success"] is True
        assert [r["session_id"] for r in chat_err["results"]] == ["s-acme"]
        rolodex_err = json.loads(await rolodex_page_reads.search({"words": "Dana pricing"}, ctx))
        assert [p["path"] for p in rolodex_err["pages"]] == ["people/dana-lee.md"]


async def _score_benchmark_pass(
    conn: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
    model: CloudEmbeddingModel,
    *,
    enabled: bool,
) -> dict[str, float]:
    monkeypatch.setattr(
        config_embeddings,
        "active_embedding_model",
        (lambda: model) if enabled else (lambda: None),
    )
    chat_hits, chat_para, chat_exact, chat_rr = 0, 0, 0, 0.0
    for query, expected, is_exact in _CHAT_BENCHMARK_QUERIES:
        found = await hybrid_search.hybrid_search_past_chats(
            conn, query, roles=("user", "assistant"), leave_out="current", limit=3
        )
        ids = [m.session_id for m in found]
        if expected in ids:
            chat_hits += 1
            chat_rr += 1.0 / (ids.index(expected) + 1)
            if not is_exact:
                chat_para += 1
        if is_exact and ids[:1] == [expected]:
            chat_exact += 1

    rolo_hits, rolo_para, rolo_exact, rolo_rr = 0, 0, 0, 0.0
    for query, expected, is_exact in _ROLODEX_BENCHMARK_QUERIES:
        found = await hybrid_search.hybrid_search_rolodex(conn, query, limit=3)
        paths = [h.page.path for h in found.hits]
        if expected in paths:
            rolo_hits += 1
            rolo_rr += 1.0 / (paths.index(expected) + 1)
            if not is_exact:
                rolo_para += 1
        if is_exact and paths[:1] == [expected]:
            rolo_exact += 1

    return {
        "chat_recall3": chat_hits / len(_CHAT_BENCHMARK_QUERIES),
        "chat_para_recall3": chat_para / 8,
        "chat_exact_top1": chat_exact / 4,
        "chat_mrr": chat_rr / len(_CHAT_BENCHMARK_QUERIES),
        "rolodex_recall3": rolo_hits / len(_ROLODEX_BENCHMARK_QUERIES),
        "rolodex_para_recall3": rolo_para / 8,
        "rolodex_exact_top1": rolo_exact / 4,
        "rolodex_mrr": rolo_rr / len(_ROLODEX_BENCHMARK_QUERIES),
    }


@pytest.mark.anyio
async def test_before_vs_after_recall_benchmark_past_chats_and_rolodex(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deterministic Before (FTS5-only) vs After (Hybrid RRF) recall benchmark over 12 past chat
    sessions and 12 Rolodex pages, with 8 zero-overlap paraphrased queries + 4 exact-keyword
    queries per corpus, repeated across 5 interleaved trials."""
    chat_text = {sid: f"{title} {body}" for sid, title, body in _CHAT_BENCHMARK_CORPUS}
    for query, expected, is_exact in _CHAT_BENCHMARK_QUERIES:
        if not is_exact:
            assert _tokens(query).isdisjoint(_tokens(chat_text[expected])), query

    rolodex_text = {
        f"{_FOLDER_BY_KIND[kind]}/{slug}.md": f"{name} {body}"
        for kind, slug, name, body in _ROLODEX_BENCHMARK_SPEC
    }
    for query, expected, is_exact in _ROLODEX_BENCHMARK_QUERIES:
        if not is_exact:
            assert _tokens(query).isdisjoint(_tokens(rolodex_text[expected])), query

    rolodex_pages.write(
        [
            _page_change(kind, slug, name, body)
            for kind, slug, name, body in _ROLODEX_BENCHMARK_SPEC
        ],
        by="atlas",
        why="benchmark",
    )

    model = _test_model()

    async def fake_embed(
        m: Any, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        return _semantic_embed(texts, dim=m.dimensions)

    monkeypatch.setattr(hybrid_search, "_embed", fake_embed)

    with closing(db.connect()) as conn:
        for idx, (sid, title, body) in enumerate(_CHAT_BENCHMARK_CORPUS):
            ts = 1_750_000_000.0 + idx * 60.0
            sessions.create_session(conn, sid, source="chat", model="gpt-5", now=ts)
            sessions.add_message(conn, sid, sessions.Message("user", body), now=ts)
            sessions.set_title(conn, sid, title, source="llm")
        conn.commit()

        before_runs: list[dict[str, float]] = []
        after_runs: list[dict[str, float]] = []
        for _ in range(5):
            before_runs.append(await _score_benchmark_pass(conn, monkeypatch, model, enabled=False))
            after_runs.append(await _score_benchmark_pass(conn, monkeypatch, model, enabled=True))

        assert all(run == before_runs[0] for run in before_runs)
        assert all(run == after_runs[0] for run in after_runs)

        before, after = before_runs[0], after_runs[0]
        assert before["chat_para_recall3"] == 0.0
        assert before["chat_exact_top1"] == 1.0
        assert before["chat_recall3"] == pytest.approx(4 / 12)
        assert before["chat_mrr"] == pytest.approx(4 / 12)
        assert before["rolodex_para_recall3"] == 0.0
        assert before["rolodex_exact_top1"] == 1.0
        assert before["rolodex_recall3"] == pytest.approx(4 / 12)
        assert before["rolodex_mrr"] == pytest.approx(4 / 12)

        assert after["chat_para_recall3"] == 1.0
        assert after["chat_exact_top1"] == 1.0
        assert after["chat_recall3"] == 1.0
        assert after["chat_mrr"] == 1.0
        assert after["rolodex_para_recall3"] == 1.0
        assert after["rolodex_exact_top1"] == 1.0
        assert after["rolodex_recall3"] == 1.0
        assert after["rolodex_mrr"] == 1.0

        assert conn.execute("SELECT count(*) FROM message_embeddings").fetchone() == (12,)
        assert conn.execute("SELECT count(*) FROM rolodex_embeddings").fetchone() == (12,)
