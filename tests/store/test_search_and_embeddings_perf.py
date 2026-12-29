"""Regression tests for search, embedding, trace, and PCI scrubbing performance invariants."""

from __future__ import annotations

import base64
import json
from contextlib import closing
from typing import Any

import httpx
import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, OPENAI_SMALL, CloudEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.store import (
    db,
    open_item_search,
    open_items,
    rolodex_pages,
    run_search,
    runs,
    search_embeddings,
    sessions,
)
from atlas.store.rolodex_pages import Change
from atlas.store.usage import Usage
from atlas.tools import hybrid_search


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
