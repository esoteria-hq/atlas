"""Tests proving hybrid search lifts the 500-candidate and 2,000-char ceilings via multi-chunk
indexing and bounded batch embedding for both past chats and Rolodex pages."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.store import db, rolodex_pages, sessions
from atlas.store.rolodex_pages import Change
from atlas.tools import hybrid_search

_MODEL = CloudEmbeddingModel(
    id="openai:test-chunked",
    name="Test Chunked",
    provider=OPENAI_PROVIDER,
    model="test-chunked",
    dimensions=4,
    floor=0.5,
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as conn:
        yield conn


def _concept_embed(texts: list[str]) -> np.ndarray[Any, Any]:
    rows: list[np.ndarray[Any, Any]] = []
    for text in texts:
        low = text.lower()
        vec = np.zeros(4, dtype=np.float32)
        if any(w in low for w in ("encryption", "soc2", "compliance", "infosec")):
            vec[0] = 1.0
        elif any(w in low for w in ("payroll", "ledger", "invoices", "reimbursement")):
            vec[1] = 1.0
        elif any(w in low for w in ("outage", "downtime", "postmortem", "crash")):
            vec[2] = 1.0
        else:
            vec[3] = 1.0
        rows.append(vec)
    return np.vstack(rows)


def _patch_embedder(monkeypatch: pytest.MonkeyPatch, batch_sizes: list[int] | None = None) -> None:
    async def fake_embed(
        _model: Any, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        del is_query
        if batch_sizes is not None:
            batch_sizes.append(len(texts))
        return _concept_embed(texts)

    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: _MODEL)
    monkeypatch.setattr(hybrid_search, "_embed", fake_embed)


def _company_page(slug: str, name: str, body: str, *, base: str | None = None) -> Change:
    return Change(
        f"companies/{slug}.md",
        f"---\nkind: company\nname: {name}\nupdated: 2026-10-15\n---\n\n# {name}\n\n{body}"
        "\n\nUncertainties: none.\n",
        base=base,
    )


def test_past_chat_semantic_search_finds_fact_buried_past_char_6000_with_matching_snippet(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_embedder(monkeypatch)
    filler = ("General weekly status notes without special terms. " * 140).strip()
    assert len(filler) > 6_000
    long_content = f"{filler} Deep section: completed SOC2 encryption audit for Q4."

    sessions.create_session(database, "s-long", source="chat", model="m", now=100.0)
    sessions.add_message(database, "s-long", sessions.Message("user", long_content), now=100.0)
    sessions.create_session(database, "s-noise", source="chat", model="m", now=101.0)
    sessions.add_message(
        database, "s-noise", sessions.Message("user", "Routine standup update."), now=101.0
    )

    # Zero lexical overlap with "SOC2 encryption" -> only chunking past char 2,000 finds it.
    matches = asyncio.run(
        hybrid_search.hybrid_search_past_chats(
            database,
            "infosec compliance",
            roles=("user", "assistant"),
            leave_out="s-current",
            limit=5,
        )
    )

    assert [m.session_id for m in matches] == ["s-long"]
    # Interior chunk snippet starts cleanly on a word boundary (not mid-word).
    assert matches[0].snippet.startswith(
        ("General ", "weekly ", "status ", "notes ", "without ", "special ", "terms.")
    )


def test_rolodex_semantic_search_finds_fact_past_char_6000_and_invalidates_on_late_edit(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_embedder(monkeypatch)
    filler = ("Background context on quarterly operations. " * 150).strip()
    assert len(filler) > 6_000

    rolodex_pages.write(
        [_company_page("acme", "Acme Corp", f"{filler} Final clause: SOC2 encryption certified.")],
        by="test",
        why="seed",
    )

    found = asyncio.run(
        hybrid_search.hybrid_search_rolodex(database, "infosec compliance", limit=5)
    )
    assert [hit.page.path for hit in found.hits] == ["companies/acme.md"]

    # Editing text strictly past char 6,000 must invalidate the cached hash and update recall.
    existing = rolodex_pages.read("companies/acme.md")
    assert existing is not None
    rolodex_pages.write(
        [
            _company_page(
                "acme",
                "Acme Corp",
                f"{filler} Final clause: closed payroll ledger invoices.",
                base=existing.version,
            )
        ],
        by="test",
        why="update",
    )

    old_hits = asyncio.run(
        hybrid_search.hybrid_search_rolodex(database, "infosec compliance", limit=5)
    )
    new_hits = asyncio.run(hybrid_search.hybrid_search_rolodex(database, "reimbursement", limit=5))
    assert old_hits.hits == []
    assert [hit.page.path for hit in new_hits.hits] == ["companies/acme.md"]


def test_past_chat_semantic_search_reaches_past_500_messages_with_bounded_batches(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    batch_sizes: list[int] = []
    _patch_embedder(monkeypatch, batch_sizes=batch_sizes)

    # Seed the target message FIRST (oldest), then 620 newer noise messages (> old 500 cap).
    sessions.create_session(database, "s-old-target", source="chat", model="m", now=1.0)
    sessions.add_message(
        database,
        "s-old-target",
        sessions.Message("user", "Investigated the production outage and wrote the postmortem."),
        now=1.0,
    )
    sessions.create_session(database, "s-noise-bulk", source="chat", model="m", now=2.0)
    for idx in range(620):
        sessions.add_message(
            database,
            "s-noise-bulk",
            sessions.Message("user", f"Routine check-in message number {idx}."),
            now=2.0 + idx,
        )

    assert hybrid_search.MAX_CANDIDATES >= 5_000
    matches = asyncio.run(
        hybrid_search.hybrid_search_past_chats(
            database,
            "downtime crash",
            roles=("user", "assistant"),
            leave_out="s-current",
            limit=5,
        )
    )

    assert [m.session_id for m in matches] == ["s-old-target"]
    # Batching kept every single embed request <= EMBED_BATCH_SIZE (128).
    assert max(batch_sizes) <= hybrid_search.EMBED_BATCH_SIZE
    assert len(batch_sizes) >= 5
