"""Comprehensive edge-case test matrix for open items: parsing, validation, health, escalations,
Rounds surfacing, hybrid/cloud embeddings, and near-duplicate detection."""

import base64
import json
from contextlib import closing
from typing import Any

import httpx
import numpy as np
import pytest

from atlas.embedding_models import OPENAI_SMALL
from atlas.integrations import cloud_embeddings
from atlas.proactive import round_messages
from atlas.store import (
    open_item_health,
    open_item_search,
    open_items,
    open_items_file,
)
from atlas.store.db import connect
from tests.store.work_origins import NOW

FUTURE = NOW + 86_400.0
PAST = NOW - 3_600.0


def _seed(database: Any, goal_key: str, text: str, **extra: Any) -> open_items.Item:
    values: dict[str, Any] = {
        "goal_key": goal_key,
        "text": text,
        "done_when": "Confirmed complete.",
        "waiting_on": "them",
        "check_at": FUTURE,
        **extra,
    }
    return open_items.add(database, values, evidence="Seeded.", task_id="", now=NOW)


def test_rounds_and_listed_surface_deadline_steps_and_attention_and_wake_on_escalation() -> None:
    with closing(connect()) as database:
        item = _seed(
            database,
            "escalated-deal",
            "Finalize Acme pilot contract",
            deadline=PAST,
            check_at=FUTURE,
        )
        open_item_health.replace_steps(
            database,
            item.id,
            [
                {"title": "Send pricing", "status": "done"},
                {"title": "Legal redline", "status": "blocked", "note": "awaiting counsel"},
                {"title": "Countersign", "status": "open"},
            ],
            now=NOW,
        )
        for idx in range(3):
            open_item_health.record_attempt(
                database,
                item.id,
                summary=f"Check {idx + 1}",
                outcome="no_progress",
                now=NOW + idx,
            )
        open_item_health.mark_escalations(database, NOW + 10)

        assert round_messages.has_anything(database) is True
        listed = open_items_file.listed(database, now=NOW + 10)
        assert "steps: 1/3 done, 1 blocked" in listed
        assert "ATTENTION:" in listed and "stuck" in listed and "overdue" in listed

        opening = round_messages.opening(database, None, NOW + 10, now=NOW + 10)
        assert "deadline:" in opening.text
        assert (
            "steps: [x] Send pricing; [!] Legal redline (awaiting counsel); [ ] Countersign"
            in opening.text
        )
        assert (
            "ATTENTION:" in opening.text and "stuck" in opening.text and "overdue" in opening.text
        )


def test_embed_cloud_sync_base64_and_error_handling() -> None:
    vec = np.array([3.0, 4.0], dtype="<f4")
    b64 = base64.b64encode(vec.tobytes()).decode("ascii")

    def ok_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        data = [{"index": i, "embedding": b64} for i in range(len(body["input"]))]
        return httpx.Response(200, json={"data": data})

    with httpx.Client(transport=httpx.MockTransport(ok_handler)) as client:
        result = cloud_embeddings.embed_cloud_sync(
            OPENAI_SMALL, "sk-test", ["hello", "world"], http=client
        )
    assert result.shape == (2, 2)
    assert np.allclose(result[0], np.array([0.6, 0.8], dtype=np.float32))

    def err_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="unavailable")

    with (
        httpx.Client(transport=httpx.MockTransport(err_handler)) as client,
        pytest.raises(cloud_embeddings.CloudEmbeddingError, match="HTTP 503"),
    ):
        cloud_embeddings.embed_cloud_sync(OPENAI_SMALL, "sk-test", ["hello"], http=client)


def test_find_recently_closed_catches_shared_source_and_near_dup_and_respects_boundaries() -> None:
    thread_ref = [
        {"source": "mail.thread", "connection_id": "g-1", "resource": "different-customer-thread"}
    ]
    with closing(connect()) as database:
        closed = _seed(
            database,
            "acme-17-acceptance",
            "ACME-17 customer acceptance",
            done_when="Acme confirms acceptance of pilot quote ACME-17.",
            source_refs=thread_ref,
        )
        open_items.change(
            database,
            closed.id,
            closed.revision,
            {},
            evidence="Buyer approved ACME-17.",
            task_id="",
            now=NOW,
            resolution="fulfilled",
        )

        by_source = open_item_search.find_recently_closed(
            database,
            now=NOW + 60.0,
            text="ACME-17 pilot quote accepted",
            done_when="Acme confirms pilot quote ACME-17.",
            source_refs=thread_ref,
        )
        assert len(by_source) == 1 and by_source[0].item.id == closed.id

        assert (
            open_item_search.find_recently_closed(
                database,
                now=NOW + 60.0,
                text="Book flights to Lisbon offsite",
                done_when="Tickets booked.",
                source_refs=thread_ref,
            )
            == []
        )
        assert (
            open_item_search.find_recently_closed(
                database,
                now=NOW + 60.0,
                text="ACME-17 customer acceptance",
                done_when="Acme confirms acceptance of pilot quote ACME-17.",
                source_refs=[
                    {"source": "linear.issue", "connection_id": "lin-1", "resource": "ENG-42"}
                ],
            )
            == []
        )
        assert (
            open_item_search.find_recently_closed(
                database,
                now=NOW + 60.0,
                text="ACME-18 customer acceptance",
                done_when="Acme confirms acceptance of pilot quote ACME-18.",
                source_refs=thread_ref,
            )
            == []
        )
        assert (
            open_item_search.find_recently_closed(
                database,
                now=NOW + 60.0,
                text="ACME-17 pilot quote accepted",
                source_refs=thread_ref,
                separate_from=frozenset({closed.id}),
            )
            == []
        )
        assert (
            open_item_search.find_recently_closed(
                database,
                now=NOW + 8 * 86_400.0,
                text="ACME-17 customer acceptance",
                source_refs=thread_ref,
            )
            == []
        )
