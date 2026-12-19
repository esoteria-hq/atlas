"""Regression tests for search, embedding, trace, and PCI scrubbing performance invariants."""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from atlas import config_embeddings, credential_values, pci_scrub
from atlas.embedding_models import OPENAI_PROVIDER, OPENAI_SMALL, CloudEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.store import (
    db,
    open_item_search,
    open_items,
    rolodex_page_index,
    rolodex_pages,
    run_search,
    runs,
    search_embeddings,
    session_search,
    sessions,
    trace_texts,
)
from atlas.store.rolodex_pages import Change
from atlas.store.usage import Usage
from atlas.tools import hybrid_search


def _plan_lines(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> list[str]:
    return [str(row[3]) for row in conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()]


def test_candidate_messages_query_plan_avoids_temp_btree_across_filters() -> None:
    with closing(db.connect()) as conn:
        for i in range(12):
            src = "chat" if i % 2 == 0 else "job"
            sessions.create_session(conn, f"s-{i}", source=src, model="gpt-5", now=1000.0 + i)
            for j in range(5):
                sessions.add_message(
                    conn,
                    f"s-{i}",
                    sessions.Message("user" if j % 2 == 0 else "assistant", f"msg {i}-{j}"),
                    now=1000.0 + i * 10 + j,
                )
        conn.commit()

        shown = sessions.shown("m")
        not_hidden = (
            "(m.display_metadata IS NULL OR "
            "coalesce(json_extract(m.display_metadata, '$.hidden'), 0) = 0)"
        )
        base = (
            "SELECT m.id, m.role, m.content, s.id, s.source, s.title, s.started_at"
            " FROM messages m CROSS JOIN sessions s ON s.id = m.session_id"
            f" WHERE {shown} AND {not_hidden} AND m.role IN (?, ?)"
            " AND length(trim(m.content)) > 0"
            " AND (m.session_id != ? OR m.compacted = 1)"
        )
        cases: list[tuple[str, tuple[object, ...]]] = [
            (
                base + " ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
                ("user", "assistant", "s-0", 10),
            ),
            (
                base + " AND m.created_at >= ? ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
                ("user", "assistant", "s-0", 1050.0, 10),
            ),
            (
                base + " AND s.source = ? ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
                ("user", "assistant", "s-0", "chat", 10),
            ),
            (
                base
                + " AND m.created_at >= ? AND s.source = ?"
                + " ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
                ("user", "assistant", "s-0", 1050.0, "chat", 10),
            ),
        ]
        for sql, params in cases:
            lines = _plan_lines(conn, sql, params)
            assert not any("TEMP B-TREE" in line for line in lines), lines
            assert any("messages_searchable_created_at" in line for line in lines), lines

        results = session_search.candidate_messages(
            conn,
            roles=("user", "assistant"),
            leave_out="s-0",
            source="chat",
            since=1050.0,
            limit=10,
        )
        assert len(results) == 10
        assert all(item.source == "chat" and item.session_id != "s-0" for item in results)
        ids = [item.message_id for item in results]
        assert ids == sorted(ids, reverse=True)


def test_rolodex_page_documents_uses_updated_index_without_fts_scan_or_temp_btree(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "rolodex"
    (folder / "people").mkdir(parents=True)
    for idx, day in enumerate(("2026-10-01", "2026-10-05", "2026-10-03")):
        (folder / "people" / f"p-{idx}.md").write_text(
            f"---\nkind: person\nname: Person {idx}\nupdated: {day}\n---\n\n"
            f"# Person {idx}\n\nNotes for 日本語 item {idx}.\n\nUncertainties: none.\n",
            encoding="utf-8",
        )

    index_file = tmp_path / "index.db"
    with closing(rolodex_page_index.open_index(index_file)) as index:
        rolodex_page_index.rebuild(index, folder, "head-1")
        lines = _plan_lines(
            index,
            "SELECT path, kind, name, top, updated, body FROM pages"
            " ORDER BY updated DESC, path LIMIT ?",
            (2,),
        )
        assert not any("TEMP B-TREE" in line for line in lines), lines
        assert not any("VIRTUAL TABLE" in line for line in lines), lines
        assert any("pages_by_updated" in line for line in lines), lines

        docs = rolodex_page_index.page_documents(index, limit=2)
        assert [doc.page.path for doc in docs] == ["people/p-1.md", "people/p-2.md"]
        fts_bodies = dict(index.execute("SELECT path, body FROM search").fetchall())
        for doc in docs:
            assert doc.body == fts_bodies[doc.page.path]


@pytest.mark.anyio
async def test_hybrid_search_rolodex_executes_zero_write_txns_on_clean_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = CloudEmbeddingModel(
        id="openai:test-4d",
        name="Test 4D",
        provider=OPENAI_PROVIDER,
        model="test-4d",
        dimensions=4,
        floor=0.25,
    )
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: model)

    async def fake_embed(
        _model: Any, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        del is_query
        rows = [
            [1.0, 0.0, 0.0, 0.0] if "pricing" in t.lower() else [0.0, 1.0, 0.0, 0.0] for t in texts
        ]
        return np.asarray(rows, dtype=np.float32)

    monkeypatch.setattr(hybrid_search, "_embed", fake_embed)

    rolodex_pages.write(
        [
            Change(
                "people/alex.md",
                "---\nkind: person\nname: Alex\nupdated: 2026-10-15\n---\n\n"
                "# Alex\n\nOwns enterprise pricing renewals.\n\nUncertainties: none.\n",
            ),
            Change(
                "people/jordan.md",
                "---\nkind: person\nname: Jordan\nupdated: 2026-10-14\n---\n\n"
                "# Jordan\n\nLeads security reviews.\n\nUncertainties: none.\n",
            ),
        ],
        by="atlas",
        why="seed rolodex",
    )

    with closing(db.connect()) as conn:
        first = await hybrid_search.hybrid_search_rolodex(conn, "pricing quote", limit=5)
        assert [hit.page.path for hit in first.hits] == ["people/alex.md"]

        writes: list[str] = []

        def trace(sql: str) -> None:
            head = sql.lstrip().upper()
            if head.startswith(("INSERT", "UPDATE", "DELETE", "BEGIN IMMEDIATE", "REPLACE")):
                writes.append(sql)

        conn.set_trace_callback(trace)
        try:
            for _ in range(3):
                again = await hybrid_search.hybrid_search_rolodex(conn, "pricing quote", limit=5)
                assert [hit.page.path for hit in again.hits] == ["people/alex.md"]
        finally:
            conn.set_trace_callback(None)

        assert writes == []

        jordan = rolodex_pages.read("people/jordan.md")
        assert jordan is not None
        rolodex_pages.write(
            [Change("people/jordan.md", None, base=jordan.version)],
            by="atlas",
            why="delete jordan",
        )
        await hybrid_search.hybrid_search_rolodex(conn, "pricing quote", limit=5)
        cached = search_embeddings.load_rolodex_vectors(conn, model.id)
        assert "people/jordan.md" not in cached
        assert "people/alex.md" in cached


def test_find_recently_closed_prefilters_by_source_before_embedding() -> None:
    with closing(db.connect()) as conn:
        for idx in range(6):
            item = open_items.add(
                conn,
                {
                    "goal_key": f"renewal-account-{idx}",
                    "text": f"Send contract renewal for account {idx}",
                    "done_when": "Signed contract received",
                    "next": "Follow up",
                    "waiting_on": "them",
                    "check_at": 2000.0,
                    "source_refs": [
                        {
                            "source": "gmail.thread",
                            "connection_id": "work",
                            "resource": f"thread-{idx}",
                        }
                    ],
                },
                evidence="Seeded",
                task_id="",
                now=1000.0 + idx,
            )
            open_items.change(
                conn,
                item.id,
                item.revision,
                {},
                evidence="Signed",
                task_id="",
                now=1500.0 + idx,
                resolution="fulfilled",
            )

        embed_calls: list[list[str]] = []

        def spy_embed(texts: list[str], is_query: bool) -> np.ndarray[Any, Any]:
            del is_query
            embed_calls.append(list(texts))
            return np.ones((len(texts), 4), dtype=np.float32) / 2.0

        no_match = open_item_search.find_recently_closed(
            conn,
            now=1600.0,
            text="Send contract renewal for account 0",
            source_refs=[{"source": "gmail.thread", "connection_id": "work", "resource": "other"}],
            embedder=spy_embed,
            model_name="spy",
        )
        assert no_match == []
        assert embed_calls == []
        assert conn.execute("SELECT count(*) FROM open_item_embeddings").fetchone() == (0,)

        matched = open_item_search.find_recently_closed(
            conn,
            now=1600.0,
            text="Send contract renewal for account 2",
            source_refs=[
                {"source": "gmail.thread", "connection_id": "work", "resource": "thread-2"}
            ],
            embedder=spy_embed,
            model_name="spy",
        )
        assert len(matched) == 1
        assert "account 2" in matched[0].item.text
        assert sum(len(batch) for batch in embed_calls) == 2
        assert conn.execute("SELECT count(*) FROM open_item_embeddings").fetchone() == (1,)


@pytest.mark.anyio
async def test_embed_cloud_concurrent_batches_preserve_exact_order() -> None:
    count = (
        cloud_embeddings._BATCH_SIZE  # pyright: ignore[reportPrivateUsage] - tests multiple batches
        * 2
        + 7
    )
    texts = [f"text-{idx}" for idx in range(count)]
    seen_batches: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        batch: list[str] = payload["input"]
        seen_batches.append(len(batch))
        data: list[dict[str, object]] = []
        for idx, text in enumerate(batch):
            num = float(int(text.split("-")[1]) + 1)
            vec = np.array([num, 1.0], dtype="<f4")
            data.append({"index": idx, "embedding": base64.b64encode(vec.tobytes()).decode()})
        return httpx.Response(200, json={"data": data})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await cloud_embeddings.embed_cloud(OPENAI_SMALL, "sk-test", texts, http=client)

    assert len(seen_batches) == 3
    assert result.shape == (count, 2)
    for idx in range(count):
        num = float(idx + 1)
        expected = np.array([num, 1.0], dtype=np.float32)
        expected /= np.linalg.norm(expected)
        assert np.allclose(result[idx], expected, atol=1e-6)


def test_run_search_found_batches_into_single_query() -> None:
    with closing(db.connect()) as conn:
        sessions.create_session(conn, "s-runs", source="chat", model="gpt-5", now=100.0)
        created_ids: list[str] = []
        for idx in range(15):
            started = runs.begin(
                conn,
                session_id="s-runs",
                task_id=None,
                trigger="chat",
                toolset="chat",
                surface="desktop",
                prompt_version="v1",
                model="gpt-5",
                now=200.0 + idx,
            )
            runs.end(
                conn,
                started.id,
                ending="answered",
                detail=None,
                usage=Usage(input_tokens=10 + idx, output_tokens=5),
                now=200.5 + idx,
            )
            created_ids.append(started.id)

        queries: list[str] = []
        conn.set_trace_callback(queries.append)
        try:
            listed = run_search.found(
                conn, run_search.Search(trigger="chat"), limit=15, from_start=False
            )
        finally:
            conn.set_trace_callback(None)

        assert len(queries) == 1
        assert [run.id for run in listed] == list(reversed(created_ids))
        for run in listed:
            assert run == runs.find(conn, run.id)


def test_trace_texts_scrubbed_caches_env_secret_remembering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PERF_TEST_API_KEY", "sk-perf-test-secret-987654")
    remember_calls = 0
    real_remember = credential_values.remember

    def counting_remember(value: str | None) -> None:
        nonlocal remember_calls
        remember_calls += 1
        real_remember(value)

    monkeypatch.setattr(trace_texts, "remember", counting_remember)

    first = trace_texts.scrubbed("token=sk-perf-test-secret-987654")
    assert "sk-perf-test-secret-987654" not in first
    after_first = remember_calls
    assert after_first >= 1

    for idx in range(25):
        out = trace_texts.scrubbed(f"msg {idx}: sk-perf-test-secret-987654")
        assert "sk-perf-test-secret-987654" not in out
    assert remember_calls == after_first

    monkeypatch.setenv("PERF_TEST_SECOND_TOKEN", "tok-second-secret-112233")
    second = trace_texts.scrubbed("second tok-second-secret-112233")
    assert "tok-second-secret-112233" not in second
    assert remember_calls > after_first


def test_pci_scrub_ascii_fast_path_matches_unicode_normalization_parity() -> None:
    samples = [
        "",
        "Plain ASCII text with no numbers at all.",
        "Just two digits 42 here.",
        "Timestamp 1734420000000 and phone +1 (415) 555-0199.",
        "Visa 4111-1111-1111-1111 exp 09/28 CVV 842",
        "SSN: 123-45-6789 and expiry 12/2029",
        "Order #4111111111111112 without card context stays",
        "Card 4111\u200b-\u200d1111\u00ad-1111\ufeff-1111, "
        "e\u200bxp 12/2029, C\u200bV\u200cV: 9\u200b01",
        "My card is \uff14\uff11\uff11\uff11\u2014\uff11\uff11\uff11\uff11\u2013"
        "\uff11\uff11\uff11\uff11\u2212\uff11\uff11\uff11\uff11",
        "Arabic digits card \u0664\u0661\u0661\u0661 \u0661\u0661\u0661\u0661 "
        "\u0661\u0661\u0661\u0661 \u0661\u0661\u0661\u0661",
        "Jos\u00e9 N\u00fa\u00f1ez sent invoice #99 for 4111-1111-1111-1111",
    ]
    for sample in samples:
        matches = pci_scrub.find_pci(sample)
        norm, index_map, obf_flags = pci_scrub._normalize_for_pci(  # pyright: ignore[reportPrivateUsage] - compares fast path against reference
            sample
        )
        expected = pci_scrub._find_card_matches(  # pyright: ignore[reportPrivateUsage] - compares fast path against reference
            norm, index_map, obf_flags, len(sample)
        )
        for kind, pattern in pci_scrub._LABELED_PATTERNS:  # pyright: ignore[reportPrivateUsage] - compares fast path against reference
            for m in pattern.finditer(norm):
                s, e, obf = pci_scrub._span_in_original(  # pyright: ignore[reportPrivateUsage] - compares fast path against reference
                    m.start(1), m.end(1), index_map, obf_flags, len(sample)
                )
                expected.append(
                    pci_scrub.PciMatch(kind, s, e, obf or any(obf_flags[m.start() : m.end()]))
                )
        expected = pci_scrub._merge_matches(  # pyright: ignore[reportPrivateUsage] - compares fast path against reference
            expected
        )
        assert matches == expected, sample
