"""End-to-end API, chat, and proactivity edge-case tests for open-item maintenance."""

import time
from contextlib import closing
from typing import Any, cast

import numpy as np
import pytest
from fastapi.testclient import TestClient

from atlas import config_embeddings, paths
from atlas.embedding_models import OPENAI_SMALL
from atlas.harness import run_surface_text
from atlas.integrations import cloud_embeddings
from atlas.store import open_items
from atlas.store.db import connect
from atlas.tools import registry
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import an_open_item
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.api.test_cards_belong_to_open_items import wake_up
from tests.api.test_linear_events import ambient
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def _block(
    heading: str,
    *,
    item_id: str = "",
    done_when: str = "Confirmed complete.",
    deadline: str = "none",
    include_opened: bool = True,
    people: str = "Jordan",
    move: str = "them",
    next_check: str = "2027-01-20 09:00 (check reply)",
    sources: str = "",
    notes: str = "",
) -> str:
    lines = [
        f"## {heading}{f' (id: {item_id})' if item_id else ''}",
        f"- Done when: {done_when}",
        f"- Deadline: {deadline}",
        *(["- Opened: 2026-12-12"] if include_opened else []),
        f"- People: {people}",
        f"- Whose move: {move}",
        "- Tracking: active",
        f"- Next check: {next_check}",
        *([f"- Sources: {sources}"] if sources else []),
    ]
    if notes:
        lines += ["", notes]
    return "\n".join(lines) + "\n"


def test_tool_description_and_schema_document_all_capabilities() -> None:
    tool = next(t for t in registry.definitions("proactive") if t["name"] == "UpdateOpenItems")
    desc = str(tool["description"])
    for phrase in (
        "steps",
        "attempt",
        "user_confirmed",
        "read with query",
        "billing or security alert",
        "optional; Atlas stamps it automatically",
    ):
        assert phrase in desc, phrase
    params = cast(dict[str, Any], tool["parameters"])
    props = cast(dict[str, Any], params["properties"])
    assert props["block"]["maxLength"] == 16000
    assert "limit" in props and "include_closed" in props


def test_create_without_opened_and_large_block_over_6000_chars(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("No Opened line item", include_opened=False),
            "evidence": "Created without Opened.",
        },
    )
    assert "error" not in created, created
    assert "- Opened:" in created["block"]

    thirty = "; ".join(f"file · saved/doc-{i:02d}-{'x' * 120}.txt" for i in range(25))
    big_block = _block(
        "Rich large item",
        done_when="d" * 900,
        sources=thirty,
        notes="n" * 1800,
    )
    assert len(big_block) > 6000
    large = perform(
        fake_openai,
        rpc,
        session,
        {"action": "write", "block": big_block, "evidence": "Large block test."},
    )
    assert "error" not in large, large
    assert large["item"]["text"] == "Rich large item"


def test_chat_maintenance_retitle_notes_stale_version_and_source_removal(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    s1 = rpc.call("session.create")["session_id"]
    s2 = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "write",
            "block": _block(
                "Claude $200 billing renewal",
                move="user",
                sources="file · saved/invoice-1.txt; file · saved/invoice-2.txt",
                notes="Card declined on Dec 9.",
            ),
            "evidence": "Billing alert.",
        },
    )
    item_id, v1 = created["item"]["id"], created["version"]

    retitle_refused = perform(
        fake_openai,
        rpc,
        s2,
        {
            "action": "write",
            "id": item_id,
            "version": v1,
            "old_string": "## Claude $200 billing renewal",
            "new_string": "## Completely unrelated topic",
            "evidence": "Trying to hijack.",
        },
    )
    assert "error" in retitle_refused

    dropped_notes = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "write",
            "id": item_id,
            "version": v1,
            "block": _block(
                "Claude $200 billing renewal",
                item_id=item_id,
                move="user",
                sources="file · saved/invoice-1.txt",
                notes="",
            ),
            "evidence": "Rewrote without notes or invoice-2.",
        },
    )
    assert "error" not in dropped_notes, dropped_notes
    assert "Card declined on Dec 9." in dropped_notes.get("note", "")
    assert "invoice-2.txt" in dropped_notes.get("note", "")

    stale = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "write",
            "id": item_id,
            "version": v1,
            "old_string": "- Whose move: user",
            "new_string": "- Whose move: nobody",
            "evidence": "Stale version edit.",
        },
    )
    assert "error" in stale and f"version {dropped_notes['version']}" in stale["error"]

    removed = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "write",
            "id": item_id,
            "version": dropped_notes["version"],
            "remove_sources": ["file · saved/invoice-2.txt"],
            "evidence": "invoice-2 was duplicate.",
        },
    )
    assert "error" not in removed, removed
    assert [r["resource"] for r in removed["item"]["source_refs"]] == ["saved/invoice-1.txt"]


def test_closed_item_snippet_refusal_replay_protection_and_reopen(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    s1 = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "write",
            "block": _block(
                "Stripe card verification",
                move="user",
                sources="file · saved/stripe-alert.txt",
            ),
            "steps": [
                {"title": "Update card", "status": "done"},
                {"title": "Confirm receipt", "status": "done"},
            ],
            "evidence": "Billing alert.",
        },
    )
    item_id = created["item"]["id"]

    closed = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "close",
            "id": item_id,
            "why": "done",
            "user_confirmed": True,
            "evidence": "User updated card and Stripe confirmed.",
        },
    )
    assert closed["item"]["status"] == "fulfilled"

    closed_snippet = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "write",
            "id": item_id,
            "version": closed["version"],
            "old_string": "- Whose move: user",
            "new_string": "- Whose move: them",
            "evidence": "Snippet on closed item.",
        },
    )
    assert "error" in closed_snippet and "whole block" in closed_snippet["error"]

    replayed = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "write",
            "block": _block(
                "Stripe card verification",
                move="user",
                sources="file · saved/stripe-alert.txt",
            ),
            "steps": [{"title": "Should not overwrite", "status": "open"}],
            "evidence": "Stale duplicate.",
        },
    )
    assert replayed["item"]["id"] == item_id and replayed["item"]["status"] == "fulfilled"
    assert "already closed" in replayed.get("note", "")
    assert "Update card" in replayed["block"] and "Confirm receipt" in replayed["block"]
    assert "Should not overwrite" not in replayed["block"]

    reopened = perform(
        fake_openai,
        rpc,
        s1,
        {
            "action": "write",
            "id": item_id,
            "version": closed["version"],
            "block": _block(
                "Stripe card verification",
                item_id=item_id,
                move="user",
                sources="file · saved/stripe-alert.txt",
                notes="New charge failed again.",
            ),
            "evidence": "New billing failure.",
        },
    )
    assert "error" not in reopened and reopened["item"]["status"] == "open"


def test_secret_in_open_item_is_blocked(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    refused = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "Rotate API key", notes="Use key sk-ant-api03-AbCdEf1234567890GhIjKlMnOpQr"
            ),
            "evidence": "Key rotation.",
        },
    )
    assert "error" in refused and "credentials" in refused["error"].lower()


def test_search_closed_uses_hybrid_paraphrased_search_and_exact_fallback(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "Collect Hooli overdue invoice payment",
                done_when="Wire confirmed in bank.",
                sources="file · saved/hooli-inv-99.pdf",
                notes="Finance owes $12,000 wire.",
            ),
            "evidence": "Invoice sent.",
        },
    )
    item_id = created["item"]["id"]
    perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "close",
            "id": item_id,
            "why": "done",
            "user_confirmed": True,
            "evidence": "Wire #8821 cleared.",
        },
    )

    # Paraphrased query ("unpaid bill wire") must find the closed "overdue invoice payment" item.
    paraphrased = perform(
        fake_openai, rpc, session, {"action": "search_closed", "query": "unpaid bill wire Hooli"}
    )
    assert len(paraphrased["closed"]) == 1 and item_id in paraphrased["closed"][0]

    # Exact source/id substring fallback still works.
    by_source = perform(
        fake_openai, rpc, session, {"action": "search_closed", "query": "hooli-inv-99.pdf"}
    )
    assert len(by_source["closed"]) == 1 and item_id in by_source["closed"][0]

    # Empty query returns recent closed items.
    empty = perform(fake_openai, rpc, session, {"action": "search_closed", "query": ""})
    assert len(empty["closed"]) == 1 and item_id in empty["closed"][0]


def test_cloud_embedding_model_powers_search_and_gracefully_falls_back(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = rpc.call("session.create")["session_id"]
    calls: list[list[str]] = []

    def fake_cloud_embed(
        model: Any, key: str, texts: list[str], *, http: Any = None
    ) -> np.ndarray[Any, Any]:
        del model, key, http
        calls.append(list(texts))
        rows: list[list[float]] = []
        for text in texts:
            low = text.lower()
            v = [
                1.0 if any(w in low for w in ("claude", "anthropic", "renewal")) else 0.05,
                1.0 if any(w in low for w in ("airbnb", "sakleshpur", "stay")) else 0.05,
            ]
            arr = np.array(v, dtype=np.float32)
            rows.append((arr / float(np.linalg.norm(arr))).tolist())
        return np.array(rows, dtype=np.float32)

    def fake_key(_key: str) -> str:
        return "sk-test"

    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: OPENAI_SMALL)
    monkeypatch.setattr(config_embeddings, "embedding_key_value", fake_key)
    monkeypatch.setattr(cloud_embeddings, "embed_cloud_sync", fake_cloud_embed)

    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Claude paid access paused", done_when="Access restored."),
            "evidence": "Billing alert.",
        },
    )
    item_id = created["item"]["id"]

    with closing(connect()) as database:
        count = database.execute("SELECT count(*) FROM open_item_embeddings").fetchone()[0]
    assert count == 1 and calls

    # Semantic search with zero lexical overlap ("Anthropic") matches via cloud embedding.
    found: dict[str, Any] = rpc.call("open_item.search", {"query": "Anthropic", "limit": 3})
    assert found["hits"] and found["hits"][0]["item"]["id"] == item_id
    assert found["hits"][0]["matched_by"] in {"semantic", "hybrid"}

    # Cloud failure falls back gracefully to lexical search without error.
    def broken_cloud(*_a: Any, **_kw: Any) -> np.ndarray[Any, Any]:
        raise cloud_embeddings.CloudEmbeddingError("HTTP 503")

    monkeypatch.setattr(cloud_embeddings, "embed_cloud_sync", broken_cloud)
    fallback: dict[str, Any] = rpc.call("open_item.search", {"query": "Claude paused", "limit": 3})
    assert fallback["hits"] and fallback["hits"][0]["item"]["id"] == item_id
    assert fallback["hits"][0]["matched_by"] == "lexical"


def test_publish_result_card_closes_item_with_user_confirmed(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item("ungrounded-confirm", "Confirm renewal manually.")
    with closing(connect()) as database:
        database.execute("UPDATE open_items SET sources_json='[]' WHERE id=?", (item,))
        database.commit()
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                **RESULT,
                "open_item": item,
                "closes_item": "done",
                "user_confirmed": True,
                "text": "User confirmed the renewal is complete.",
            },
        )
    )
    wake_up(rpc, browser, "one", time.time())
    with closing(connect()) as database:
        after = open_items.get(database, item)
    assert after is not None and after.status == "fulfilled"
    assert item in paths.closed_items_file().read_text()


def test_bare_next_check_timestamp_and_recently_closed_duplicate_guard(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "ACME-17 customer acceptance",
                done_when="Acme confirms acceptance of pilot quote ACME-17.",
                next_check="2027-01-20 09:00",
                sources="file · saved/acme-17-quote.txt",
            ),
            "evidence": "Sent quote ACME-17.",
        },
    )
    assert "error" not in created, created
    item_id = created["item"]["id"]
    assert "2027-01-20 09:00 (scheduled follow-up)" in created["block"]

    closed = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "close",
            "id": item_id,
            "why": "done",
            "user_confirmed": True,
            "evidence": "Buyer confirmed ACME-17.",
        },
    )
    assert closed["item"]["status"] == "fulfilled"

    # Re-creating a near-duplicate on a different source shortly after close is refused.
    refused = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "ACME-17 customer acceptance",
                done_when="Acme confirms acceptance of pilot quote ACME-17.",
                next_check="2027-01-22 09:00",
                sources="file · saved/acme-17-reply.txt",
            ),
            "evidence": "Late arrival on reply thread.",
        },
    )
    assert "error" in refused and "recently closed" in refused["error"]
    assert item_id in refused.get("found", [])

    # Passing separate_from allows genuine new follow-up work.
    allowed = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "ACME-17 customer acceptance",
                done_when="Acme confirms acceptance of pilot quote ACME-17.",
                next_check="2027-01-22 09:00",
                sources="file · saved/acme-17-reply.txt",
            ),
            "separate_from": [item_id],
            "evidence": "Explicit separate follow-up.",
        },
    )
    assert "error" not in allowed and allowed["item"]["id"] != item_id
    assert "ATTENTION" in run_surface_text.ROUND_WORK and "stuck" in run_surface_text.ROUND_WORK
