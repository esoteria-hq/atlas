"""End-to-end tool, RPC, and tidy-up integration tests for watertight open_items."""

from contextlib import closing
from datetime import timedelta
from typing import Any

from atlas import paths
from atlas.store import open_item_health, open_items
from atlas.store.db import connect
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

BLOCK = (
    "## {heading}{id}\n"
    "- Done when: {done_when}\n"
    "- Deadline: {deadline}\n"
    "- Opened: 2026-10-09\n"
    "- People: {people}\n"
    "- Whose move: them\n"
    "- Tracking: active\n"
    "- Next check: {next_check}\n"
)


def _block(
    heading: str,
    *,
    item_id: str = "",
    done_when: str = "Signed agreement received.",
    deadline: str = "none",
    people: str = "Jordan Lee",
    next_check: str = "2026-10-12 09:00 (check for signed copy)",
    sources: str = "",
) -> str:
    text = BLOCK.format(
        heading=heading,
        id=f" (id: {item_id})" if item_id else "",
        done_when=done_when,
        deadline=deadline,
        people=people,
        next_check=next_check,
    )
    if sources:
        text += f"- Sources: {sources}\n"
    return text


def test_tool_close_gate_blocks_draft_only_and_allows_confirmed_close(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Chase Acme Corp for signed Q4 MSA"),
            "evidence": "User asked to track the signed MSA.",
        },
    )
    item_id = created["item"]["id"]

    draft_close = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "close",
            "id": item_id,
            "why": "done",
            "evidence": "Drafted reply to Acme legal and saved a draft.",
        },
    )
    assert "error" in draft_close
    assert "draft" in draft_close["error"].lower()

    speculative_close = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "close",
            "id": item_id,
            "why": "done",
            "evidence": "Assumed done, will check later.",
        },
    )
    assert "error" in speculative_close

    confirmed_close = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "close",
            "id": item_id,
            "why": "done",
            "user_confirmed": True,
            "evidence": "User confirmed Acme returned the signed Q4 MSA.",
        },
    )
    assert "error" not in confirmed_close
    assert confirmed_close["item"]["status"] == "fulfilled"


def test_tool_steps_attempts_orphan_guard_and_stuck_attention_render(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Close Acme pilot contract"),
            "steps": [
                {"title": "Send pricing sheet", "status": "done"},
                {"title": "Collect signed order form", "status": "open"},
            ],
            "attempt": {
                "summary": "Emailed pricing sheet",
                "outcome": "progressed",
                "evidence": "Sent pricing to Jordan.",
            },
            "evidence": "Started tracking Acme pilot.",
        },
    )
    item_id = created["item"]["id"]
    version = created["version"]
    assert "- Steps: [x] Send pricing sheet; [ ] Collect signed order form" in created["block"]
    assert "- Attempts:" in created["block"]

    refused_clear = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "Close Acme pilot contract",
                item_id=item_id,
                next_check="none (dropping reminder)",
            ),
            "version": version,
            "evidence": "Clearing check time.",
        },
    )
    assert "error" in refused_clear
    assert "Next check" in refused_clear["error"]

    for idx in range(open_item_health.STUCK_CHECK_THRESHOLD):
        updated = perform(
            fake_openai,
            rpc,
            session,
            {
                "action": "write",
                "id": item_id,
                "version": version,
                "attempt": {
                    "summary": f"Checked thread #{idx + 1}",
                    "outcome": "no_progress",
                    "evidence": "Still waiting.",
                },
                "evidence": f"Check {idx + 1} found no update.",
            },
        )
        assert "error" not in updated, updated
        version = updated["version"]

    fetched = perform(fake_openai, rpc, session, {"action": "read", "id": item_id})
    assert "- Steps: [x] Send pricing sheet; [ ] Collect signed order form" in fetched["block"]
    assert "- Attention: stuck (3 checks without progress)" in fetched["block"]
    assert "- Attention: stuck (3 checks without progress)" in paths.open_items_file().read_text()


def test_tool_near_duplicate_guard_and_paraphrased_search_rpc(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Chase Acme Corp for signed Q4 MSA"),
            "evidence": "User asked to follow the Q4 MSA.",
        },
    )
    first_id = first["item"]["id"]
    second = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "Collect Hooli overdue invoice payment",
                done_when="Wire payment confirmed.",
                people="Marco Silva",
            ),
            "evidence": "User asked to track Hooli invoice.",
        },
    )
    second_id = second["item"]["id"]

    blocked = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Follow up with Acme Corp on Q4 MSA signature"),
            "evidence": "Another note about the MSA.",
        },
    )
    assert "error" in blocked
    assert first_id in blocked["error"]
    assert "Chase Acme Corp for signed Q4 MSA" in blocked["error"]
    assert "separate_from" in blocked["error"]

    allowed = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Follow up with Acme Corp on Q4 MSA signature"),
            "separate_from": [first_id],
            "evidence": "User explicitly tracks a separate subsidiary MSA.",
        },
    )
    assert "error" not in allowed, allowed
    assert allowed["item"]["id"] != first_id

    tool_lookup = perform(
        fake_openai,
        rpc,
        session,
        {"action": "read", "query": "unpaid billing wire for Hooli"},
    )
    assert any(match["id"] == second_id for match in tool_lookup["matches"])

    rpc_lookup: dict[str, Any] = rpc.call(
        "open_item.search", {"query": "unpaid billing wire for Hooli", "limit": 3}
    )
    assert rpc_lookup["hits"]
    assert rpc_lookup["hits"][0]["item"]["id"] == second_id


def test_tidy_up_heals_aged_orphan_and_marks_overdue_attention(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    now = clock().timestamp()
    with closing(connect()) as database:
        orphan = open_items.add(
            database,
            {
                "goal_key": "aged-orphan",
                "text": "Confirm vendor contract renewal",
                "done_when": "Renewal signed.",
                "next": "Check vendor email.",
                "waiting_on": "them",
                "check_at": None,
                "deadline": now - 600,
            },
            evidence="Seeded orphan.",
            task_id="",
            now=now - 100_000,
        )

    clock.now += timedelta(hours=2)
    with closing(connect()) as database:
        healed = open_item_health.heal_orphans(database, clock().timestamp())
        escalated = open_item_health.mark_escalations(database, clock().timestamp())
        reloaded = open_items.get(database, orphan.id)

    assert orphan.id in healed
    assert any(esc.item_id == orphan.id for esc in escalated)
    assert reloaded is not None and reloaded.check_at is not None
    assert reloaded.check_at > clock().timestamp()
    _ = session
