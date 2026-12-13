"""Comprehensive edge-case test matrix for open items: parsing, validation, health, escalations,
Rounds surfacing, hybrid/cloud embeddings, and near-duplicate detection."""

import base64
import json
from contextlib import closing
from typing import Any, cast

import httpx
import numpy as np
import pytest

from atlas.embedding_models import OPENAI_SMALL
from atlas.integrations import cloud_embeddings
from atlas.proactive import round_messages
from atlas.source_refs import SourceRef
from atlas.store import (
    open_item_health,
    open_item_search,
    open_items,
    open_items_file,
    sessions,
)
from atlas.store.db import connect
from atlas.tools import open_items as oi_tool
from atlas.tools import second_items
from tests.store.work_origins import NOW

FUTURE = NOW + 86_400.0
PAST = NOW - 3_600.0


def _block(
    *,
    heading: str = "Chase Acme Q4 MSA",
    done_when: str = "Signed MSA received.",
    deadline: str = "none",
    opened: str | None = "2026-12-12",
    people: str = "Jordan",
    move: str = "them",
    tracking: str = "active",
    next_check: str = "2027-01-20 09:00 (check reply)",
    sources: str | None = None,
    notes: str = "",
) -> str:
    lines = [
        f"## {heading}",
        f"- Done when: {done_when}",
        f"- Deadline: {deadline}",
        *([f"- Opened: {opened}"] if opened is not None else []),
        f"- People: {people}",
        f"- Whose move: {move}",
        f"- Tracking: {tracking}",
        f"- Next check: {next_check}",
        *([f"- Sources: {sources}"] if sources is not None else []),
    ]
    if notes:
        lines += ["", notes]
    return "\n".join(lines) + "\n"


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


@pytest.mark.parametrize(
    ("kwargs", "expected_key", "expected_val"),
    [
        ({"opened": None}, "text", "Chase Acme Q4 MSA"),
        ({"opened": "2026-10-01"}, "text", "Chase Acme Q4 MSA"),
        ({"heading": "x" * 120}, "text", "x" * 120),
        ({"heading": "Pay $200 (urgent) (id: )"}, "text", "Pay $200 (urgent)"),
        ({"deadline": "2027-01-25"}, "deadline", 1800835200.0),
        ({"deadline": "none"}, "deadline", None),
        ({"people": "none"}, "people", []),
        ({"people": "Alice, Bob , Carol"}, "people", ["Alice", "Bob", "Carol"]),
        ({"move": "user"}, "waiting_on", "user"),
        ({"move": "THEM"}, "waiting_on", "them"),
        ({"move": "atlas"}, "waiting_on", "atlas"),
        ({"move": "nobody"}, "waiting_on", "none"),
        ({"tracking": "active"}, "monitoring", "active"),
        ({"tracking": "paused (on vacation)"}, "monitoring", "paused"),
        ({"tracking": "stopped (cancelled deal)"}, "monitoring", "stopped"),
        ({"tracking": "paused"}, "inactive_reason", "paused by the user"),
        ({"next_check": "now (reply arrived)"}, "check_at", "now"),
        ({"next_check": "none (waiting on reply)"}, "check_at", None),
        ({"next_check": "2027-01-20 09:00"}, "check_reason", "scheduled follow-up"),
        (
            {"next_check": "2027-01-20 09:00 (check (urgent) reply)"},
            "check_reason",
            "check (urgent) reply",
        ),
        ({"sources": "none"}, "source_refs", []),
        (
            {"sources": "rolodex · people/dana.md"},
            "source_refs",
            [{"source": "rolodex", "connection_id": "atlas", "resource": "people/dana.md"}],
        ),
        ({"sources": "email · user@acme.com · th-1"}, "source_ids", ["th-1"]),
        ({"sources": "gmail · user@acme.com · th-2"}, "source_ids", ["th-2"]),
        ({"sources": "outlook · user@acme.com · th-3"}, "source_ids", ["th-3"]),
        ({"sources": "mail.thread · th-4"}, "source_ids", ["th-4"]),
        ({"sources": "th-5"}, "source_ids", ["th-5"]),
        (
            {"notes": "Line 1\n- Done when: not a header"},
            "notes",
            "Line 1\n- Done when: not a header",
        ),
    ],
)
def test_parse_valid_block_variants(
    kwargs: dict[str, Any], expected_key: str, expected_val: Any
) -> None:
    parsed = open_items_file.parse(_block(**kwargs), now=NOW)
    assert parsed.values[expected_key] == expected_val


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"heading": "x" * 121}, "120"),
        ({"deadline": "tomorrow"}, "Deadline"),
        ({"move": "someone"}, "Whose move"),
        ({"tracking": "muted"}, "Tracking"),
        ({"next_check": "none"}, "brackets"),
        ({"next_check": f"2027-01-20 09:00 ({'a' * 301})"}, "300"),
        ({"next_check": "someday (reason)"}, "Next check"),
        ({"sources": "a · b · c · d"}, "Sources"),
        (
            {
                "move": "user",
                "deadline": "2027-01-16 12:00",
                "next_check": "2027-01-16 13:00 (late)",
            },
            "Deadline",
        ),
    ],
)
def test_parse_invalid_block_variants(kwargs: dict[str, Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        open_items_file.parse(_block(**kwargs), now=NOW)


@pytest.mark.parametrize(
    ("evidence", "user_confirmed", "user_directed", "has_source", "should_block"),
    [
        ("", False, False, True, True),
        ("done", False, False, True, True),
        ("Done.", False, True, True, True),
        ("ok!", False, False, True, True),
        ("resolved", False, False, True, True),
        ("all good", False, False, False, True),
        ("Drafted reply to Jordan.", False, False, True, True),
        ("Saved a draft in Gmail.", False, False, True, True),
        ("Prepared a draft follow-up.", False, False, True, True),
        ("Assumed done, will check later.", False, False, True, True),
        ("Probably paid by now.", False, False, True, True),
        ("No news yet from vendor.", False, False, True, True),
        ("Nothing heard so closing.", False, False, True, True),
        ("Sent the drafted reply and Jordan confirmed receipt.", False, False, True, False),
        ("Drafted email was approved and sent; wire cleared.", False, False, True, False),
        ("Vendor confirmed wire #442 cleared.", False, False, True, False),
        ("User confirmed on call.", False, True, False, False),
        ("done", True, False, False, False),
        ("Drafted reply, user confirmed done.", True, False, False, False),
        ("Vendor confirmed complete.", False, False, False, True),
    ],
)
def test_close_gate_edge_cases(
    evidence: str,
    user_confirmed: bool,
    user_directed: bool,
    has_source: bool,
    should_block: bool,
) -> None:
    with closing(connect()) as database:
        refs = (
            [{"source": "mail.thread", "connection_id": "g-1", "resource": "t-1"}]
            if has_source
            else []
        )
        item = _seed(database, "close-edge", "Collect payment", source_refs=refs)
        problem = open_item_health.close_gate_problem(
            database,
            item,
            evidence=evidence,
            source_refs=refs,
            user_confirmed=user_confirmed,
            user_directed=user_directed,
        )
        assert (problem is not None) is should_block, f"ev={evidence!r} got={problem!r}"


@pytest.mark.parametrize(
    ("source_kind", "is_orphan"),
    [
        ("mail.thread", False),
        ("mail.changed", False),
        ("linear.issue", False),
        ("slack.thread", False),
        ("github.pull_request", False),
        ("atlas.commitment", False),
        ("file", True),
        ("rolodex", True),
        ("glance", True),
        (None, True),
    ],
)
def test_orphan_detection_by_source_kind(source_kind: str | None, is_orphan: bool) -> None:
    with closing(connect()) as database:
        refs = (
            [{"source": source_kind, "connection_id": "c1", "resource": "r1"}]
            if source_kind
            else []
        )
        item = _seed(database, f"src-{source_kind}", "Track item", check_at=None, source_refs=refs)
        orphans = [each.id for each in open_item_health.find_orphans(database, NOW)]
        assert (item.id in orphans) is is_orphan


@pytest.mark.parametrize(
    ("steps_input", "valid"),
    [
        ([], True),
        ([{"title": "One", "status": "open"}], True),
        ([{"title": f"Step {i}", "status": "done"} for i in range(30)], True),
        ([{"title": f"Step {i}", "status": "open"} for i in range(31)], False),
        ([{"title": "", "status": "open"}], False),
        ([{"title": "x" * 301, "status": "open"}], False),
        ([{"title": "Valid", "status": "waiting"}], False),
        ([{"title": "Valid", "status": "blocked", "note": "n" * 501}], False),
        ([{"title": "A", "step_id": "dup"}, {"title": "B", "step_id": "dup"}], True),
        ("not-a-list", False),
    ],
)
def test_steps_validation_edge_cases(steps_input: object, valid: bool) -> None:
    with closing(connect()) as database:
        item = _seed(database, "steps-edge", "Multi-step item")
        if valid:
            saved = open_item_health.replace_steps(database, item.id, steps_input, now=NOW)
            assert isinstance(saved, list)
        else:
            with pytest.raises(ValueError):
                open_item_health.replace_steps(database, item.id, steps_input, now=NOW)


@pytest.mark.parametrize(
    ("summary", "outcome", "evidence", "valid"),
    [
        ("Checked mail", "progressed", "Got reply", True),
        ("Checked mail", "no_progress", "", True),
        ("Waiting on CFO", "blocked", "Needs sign-off", True),
        ("API 500", "failed", "Timeout", True),
        ("", "no_progress", "Empty summary", False),
        ("x" * 501, "no_progress", "", False),
        ("Checked", "unknown", "", False),
        ("Checked", "no_progress", "e" * 2001, False),
    ],
)
def test_attempt_validation_edge_cases(
    summary: str, outcome: str, evidence: str, valid: bool
) -> None:
    with closing(connect()) as database:
        item = _seed(database, "att-edge", "Attempt item")
        if valid:
            recorded = open_item_health.record_attempt(
                database, item.id, summary=summary, outcome=outcome, evidence=evidence, now=NOW
            )
            assert recorded.outcome == outcome
        else:
            with pytest.raises(ValueError):
                open_item_health.record_attempt(
                    database, item.id, summary=summary, outcome=outcome, evidence=evidence, now=NOW
                )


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


@pytest.mark.parametrize(
    ("existing_text", "existing_done", "new_text", "new_done", "should_match"),
    [
        (
            "Chase Acme PR #42 review",
            "PR #42 merged",
            "Chase Acme PR #43 review",
            "PR #43 merged",
            False,
        ),
        (
            "Acme purchase order",
            "Acme PO signed",
            "Globex purchase order",
            "Globex PO signed",
            False,
        ),
        (
            "Top up DeepSeek balance",
            "DeepSeek balance above $30",
            "Top up DeepSeek balance",
            "DeepSeek credits topped up",
            True,
        ),
        (
            "Collect Hooli overdue invoice",
            "Hooli wire paid",
            "Collect Hooli unpaid bill payment",
            "Hooli wire paid",
            True,
        ),
    ],
)
def test_near_duplicate_edge_cases(
    existing_text: str,
    existing_done: str,
    new_text: str,
    new_done: str,
    should_match: bool,
) -> None:
    with closing(connect()) as database:
        _seed(
            database,
            "existing-dup",
            existing_text,
            done_when=existing_done,
            source_refs=[{"source": "linear", "connection_id": "atlas", "resource": "L-1"}],
        )
        dups = open_item_search.find_near_duplicates(
            database,
            text=new_text,
            done_when=new_done,
            source_refs=[{"source": "mail.thread", "connection_id": "g-1", "resource": "T-2"}],
        )
        assert bool(dups) is should_match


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
    with closing(connect()) as database:
        closed = _seed(
            database,
            "acme-17-acceptance",
            "ACME-17 customer acceptance",
            done_when="Acme confirms acceptance of pilot quote ACME-17.",
            source_refs=[
                {
                    "source": "mail.thread",
                    "connection_id": "g-1",
                    "resource": "different-customer-thread",
                }
            ],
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

        # Same source on a new item matches with reason="source".
        by_source = open_item_search.find_recently_closed(
            database,
            now=NOW + 60.0,
            text="ACME-17 pilot quote accepted",
            source_refs=[
                {
                    "source": "mail.thread",
                    "connection_id": "g-1",
                    "resource": "different-customer-thread",
                }
            ],
        )
        assert len(by_source) == 1 and by_source[0].item.id == closed.id
        assert by_source[0].reason == "source"

        # Different source but same topic & ID matches lexically.
        by_text = open_item_search.find_recently_closed(
            database,
            now=NOW + 60.0,
            text="ACME-17 customer acceptance",
            done_when="Acme confirms acceptance of pilot quote ACME-17.",
            source_refs=[
                {"source": "linear.issue", "connection_id": "lin-1", "resource": "ENG-42"}
            ],
        )
        assert len(by_text) == 1 and by_text[0].item.id == closed.id

        # Conflicting ID (ACME-18) is NOT blocked.
        other_id = open_item_search.find_recently_closed(
            database,
            now=NOW + 60.0,
            text="ACME-18 customer acceptance",
            done_when="Acme confirms acceptance of pilot quote ACME-18.",
        )
        assert other_id == []

        # Passing separate_from bypasses the guard.
        separated = open_item_search.find_recently_closed(
            database,
            now=NOW + 60.0,
            text="ACME-17 pilot quote accepted",
            source_refs=[
                {
                    "source": "mail.thread",
                    "connection_id": "g-1",
                    "resource": "different-customer-thread",
                }
            ],
            separate_from=frozenset({closed.id}),
        )
        assert separated == []

        # Older than 7 days is outside the window.
        expired = open_item_search.find_recently_closed(
            database,
            now=NOW + 8 * 86_400.0,
            text="ACME-17 customer acceptance",
            source_refs=[
                {
                    "source": "mail.thread",
                    "connection_id": "g-1",
                    "resource": "different-customer-thread",
                }
            ],
        )
        assert expired == []


def test_background_close_attaches_read_email_threads_only() -> None:
    with closing(connect()) as database:
        item = _seed(
            database,
            "acme-close-mail",
            "ACME-17 customer acceptance",
            source_refs=[
                {"source": "linear.issue", "connection_id": "lin-1", "resource": "ENG-42"}
            ],
        )
        sessions.create_session(database, "s-bg", source="event", model="test", now=NOW)
        sessions.add_message(
            database,
            "s-bg",
            sessions.Message(
                role="tool",
                content="ok",
                source_refs=(
                    SourceRef(
                        tool="ReadEmailThread",
                        connection_id="g-1",
                        resource="different-customer-thread",
                    ),
                    SourceRef(
                        tool="SearchEmailThreads",
                        connection_id="g-1",
                        resource="unrelated-search-hit",
                    ),
                ),
            ),
            now=NOW,
        )

        bg_op = second_items.close_operation(
            database,
            {"id": item.id, "why": "done", "evidence": "Approved."},
            oi_tool._MERGED,  # pyright: ignore[reportPrivateUsage] - tests close_operation directly
            session_id="s-bg",
            attach_read_mail=True,
        )
        assert isinstance(bg_op, dict)
        refs_out = cast(list[dict[str, str]], bg_op["source_refs"])
        resources = [r["resource"] for r in refs_out]
        assert "ENG-42" in resources and "different-customer-thread" in resources
        assert "unrelated-search-hit" not in resources

        chat_op = second_items.close_operation(
            database,
            {"id": item.id, "why": "done", "evidence": "Approved."},
            oi_tool._MERGED,  # pyright: ignore[reportPrivateUsage] - tests close_operation directly
            session_id="s-bg",
            attach_read_mail=False,
        )
        assert isinstance(chat_op, dict) and "source_refs" not in chat_op
