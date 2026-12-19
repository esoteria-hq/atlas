"""Tests for live self-improvement hooks: card settlement outcomes, fast_refiner trigger, and
bundled skill overlay synchronization."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from atlas.api import self_improvement_hooks as hooks
from atlas.api import upkeep_jobs
from atlas.connections.reach import Using
from atlas.harness import fast_refiner
from atlas.harness.memory_upkeep import MemoryUpkeep
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.integrations.providers import Providers
from atlas.memory import continual_harness as ch
from atlas.memory.store import convert_old_files
from atlas.one_off_tasks import OneOffTasks
from atlas.side_model import SideModel
from atlas.skills import catalog, management
from atlas.store import draft_revisions, forget_hold, sessions
from atlas.store.approvals import Card
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as conn:
        yield conn


@pytest.fixture(autouse=True)
def _reset_fast_refiner_state() -> Iterator[None]:
    fast_refiner._IN_FLIGHT.clear()  # pyright: ignore[reportPrivateUsage] - isolate test state
    fast_refiner._LAST_RUN.clear()  # pyright: ignore[reportPrivateUsage] - isolate test state
    yield
    fast_refiner._IN_FLIGHT.clear()  # pyright: ignore[reportPrivateUsage] - isolate test state
    fast_refiner._LAST_RUN.clear()  # pyright: ignore[reportPrivateUsage] - isolate test state


class _FakeReplyTransport:
    def __init__(self, payload: dict[str, Any], *, model: str = "deepseek-flash") -> None:
        self.model = model
        self._payload = payload
        self.calls: list[ModelRequest] = []

    async def reply(self, request: ModelRequest) -> SimpleNamespace:
        self.calls.append(request)
        return SimpleNamespace(text=json.dumps(self._payload))


def _email_card(
    card_id: str,
    *,
    status: str = "sent",
    decided_by: str | None = "pressed",
    proposed_body: str | None = None,
    final_body: str = "Sarah,\n\nConfirmed for Thursday.\n\n- Vivek",
    kind: str = "email.send",
    session_id: str = "sess_1",
) -> Card:
    payload: dict[str, Any] = {
        "to": ["sarah@northwind.com"],
        "subject": "Re: Security review",
        "body": final_body,
    }
    proposed: dict[str, Any] | None = (
        {**payload, "body": proposed_body} if proposed_body is not None else None
    )
    return Card(
        id=card_id,
        session_id=session_id,
        tool_call_id=f"tc_{card_id}",
        connection_id="conn_mail",
        account="vivek@esoteria.ai",
        kind=cast(Any, kind),
        payload=payload,
        proposed_payload=proposed,
        summary="Reply to Sarah",
        status=cast(Any, status),
        problem="SMTP error" if status == "failed" else None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=NOW.timestamp() - 120,
        decided_at=NOW.timestamp() if decided_by else None,
        decided_by=cast(Any, decided_by),
    )


def _seed_entries(database: sqlite3.Connection) -> None:
    ch.commit_refinement(
        database,
        trigger="test",
        rationale="Seed rules",
        expected_outcome="Lower edit ratio",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="harness_note",
                id="short_emails",
                title="Keep emails short",
                content="Keep external emails under 3 sentences.",
                scope="candidate",
                target="draft:email",
            ),
            ch.HarnessEdit(
                action="create",
                kind="harness_note",
                id="hubspot_pipeline_b",
                title="HubSpot pipeline B",
                content="Use pipeline B for Contract Sent.",
                scope="candidate",
                target="tool:hubspot",
            ),
        ],
        baseline_versions={},
        baseline_metric=0.60,
        now=NOW.timestamp() - 600,
    )


def test_on_card_settled_records_matching_sent_edited_failed_dismissed_idempotently(
    database: sqlite3.Connection,
) -> None:
    _seed_entries(database)

    sent_clean = _email_card("apr_clean", status="sent")
    recorded = hooks.on_card_settled(database, sent_clean, now=NOW.timestamp())
    assert recorded == 1
    # Calling published/on_card_settled a second time for the same card is idempotent.
    assert hooks.on_card_settled(database, sent_clean, now=NOW.timestamp() + 1) == 0

    sent_edited = _email_card(
        "apr_edited",
        status="sent",
        proposed_body="Hi Sarah, hope this finds you well! Just circling back to touch base.",
        final_body="Sarah,\n\nThursday 2pm works.\n\n- Vivek",
    )
    assert hooks.on_card_settled(database, sent_edited, now=NOW.timestamp() + 2) == 1

    failed_card = _email_card("apr_fail", status="failed")
    assert hooks.on_card_settled(database, failed_card, now=NOW.timestamp() + 3) == 1

    dismissed_card = _email_card("apr_dismiss", status="dismissed", decided_by="pressed")
    assert hooks.on_card_settled(database, dismissed_card, now=NOW.timestamp() + 4) == 1

    withdrawn = _email_card("apr_withdrawn", status="dismissed", decided_by=None)
    assert hooks.on_card_settled(database, withdrawn, now=NOW.timestamp() + 5) == 0

    pending = _email_card("apr_pending", status="pending")
    assert hooks.on_card_settled(database, pending, now=NOW.timestamp() + 6) == 0

    rows = database.execute(
        "SELECT entry_key, card_id, edit_ratio, acted_on, failed "
        "FROM harness_entry_outcomes ORDER BY created_at"
    ).fetchall()
    assert len(rows) == 4
    # Only the email-targeted rule was scored, never the unrelated HubSpot rule.
    assert {row[0] for row in rows} == {"harness_note:short_emails"}
    by_card = {row[1]: row for row in rows}
    assert by_card["apr_clean"][2] == 0.0 and by_card["apr_clean"][3] == 1
    assert by_card["apr_edited"][2] >= 0.65 and by_card["apr_edited"][3] == 1
    assert by_card["apr_fail"][3] == 0 and by_card["apr_fail"][4] == 1
    assert by_card["apr_dismiss"][2] is None and by_card["apr_dismiss"][3] == 0


def test_on_card_settled_respects_forget_hold(database: sqlite3.Connection) -> None:
    _seed_entries(database)
    with forget_hold.holding():
        assert hooks.on_card_settled(database, _email_card("apr_held"), now=NOW.timestamp()) == 0
    count = database.execute("SELECT COUNT(*) FROM harness_entry_outcomes").fetchone()[0]
    assert count == 0


def test_sync_skill_overlays_writes_active_removes_rolled_back_preserves_manual(
    database: sqlite3.Connection,
) -> None:
    bundled = [s for s in catalog.catalog() if s.origin == "bundled" and s.enabled]
    assert bundled
    skill_name = bundled[0].name
    manual_skill = bundled[1].name if len(bundled) > 1 else "manual-custom-skill"

    management.save_overlay(manual_skill, "My hand-written personal note.")

    res = ch.commit_refinement(
        database,
        trigger="test",
        rationale="Add overlay",
        expected_outcome="Better output",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="skill_overlay",
                id="arr_totals",
                title="Include ARR totals",
                content="Always include quarterly ARR totals in the summary.",
                scope="candidate",
                target=f"skill:{skill_name}",
            )
        ],
        baseline_versions={},
        now=NOW.timestamp(),
    )
    synced = hooks.sync_skill_overlays()
    assert synced["written"] == 1
    loaded = catalog.load(skill_name)
    assert "Always include quarterly ARR totals in the summary." in loaded["content"]
    assert management.list_overlays().get(manual_skill) == "My hand-written personal note."

    ch.rollback_refinement(database, res.id, reason="regressed", now=NOW.timestamp() + 10)
    after_rb = hooks.sync_skill_overlays()
    assert after_rb["removed"] == 1
    reloaded = catalog.load(skill_name)
    assert "Always include quarterly ARR totals in the summary." not in reloaded["content"]
    # Manual overlay without continual-harness marker stays untouched.
    assert management.list_overlays().get(manual_skill) == "My hand-written personal note."


def test_maybe_trigger_fast_refinement_fires_at_threshold_and_syncs_overlays(
    database: sqlite3.Connection,
) -> None:
    bundled = [s for s in catalog.catalog() if s.origin == "bundled" and s.enabled]
    assert bundled
    skill_name = bundled[0].name

    async def _run() -> None:
        one_offs = OneOffTasks()
        transport = _FakeReplyTransport(
            {
                "summary": "Short emails + bundled overlay",
                "rationale": "User revised two drafts",
                "expected_outcome": "Lower edit distance",
                "edits": [
                    {
                        "action": "create",
                        "kind": "voice_rule",
                        "id": "signoff_vivek",
                        "title": "Sign off - Vivek",
                        "content": "End external emails with '- Vivek'.",
                        "target": "draft:email",
                    },
                    {
                        "action": "create",
                        "kind": "skill_overlay",
                        "id": "overlay_arr",
                        "title": "ARR line",
                        "content": "Always show ARR delta.",
                        "target": f"skill:{skill_name}",
                    },
                ],
            }
        )
        conn = SimpleNamespace(
            database=database,
            accounts=SimpleNamespace(side_model=SideModel(cast(OpenAITransport, transport), "low")),
            agent=SimpleNamespace(one_offs=one_offs),
        )
        draft_revisions.record(
            database,
            card_id="c1",
            card_kind="email.send",
            words="Sign off '- Vivek'.",
            before_payload={"body": "Hi Dan"},
            after_payload={"body": "Dan,\n\nOk.\n\n- Vivek"},
            now=NOW.timestamp() - 60,
        )
        assert not hooks.maybe_trigger_fast_refinement(cast(Any, conn), now=NOW.timestamp())

        draft_revisions.record(
            database,
            card_id="c2",
            card_kind="email.send",
            words="Keep it under 2 sentences and sign off '- Vivek'.",
            before_payload={"body": "Hi Priya"},
            after_payload={"body": "Priya,\n\nSounds good.\n\n- Vivek"},
            now=NOW.timestamp() - 30,
        )
        assert hooks.maybe_trigger_fast_refinement(cast(Any, conn), now=NOW.timestamp())
        await asyncio.sleep(0.05)
        await one_offs.aclose()

        state = ch.load_state()
        assert "signoff_vivek" in state.entries["voice_rule"]
        assert "overlay_arr" in state.entries["skill_overlay"]
        assert draft_revisions.count_unconsumed(database) == 0
        assert "Always show ARR delta." in catalog.load(skill_name)["content"]

    asyncio.run(_run())


def test_full_hands_free_closed_loop_promote_and_auto_rollback_via_upkeep(
    database: sqlite3.Connection, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    _ = isolated_home
    convert_old_files()
    bundled = [s for s in catalog.catalog() if s.origin == "bundled" and s.enabled]
    skill_name = bundled[0].name
    clock = MovableClock(NOW)
    transport = OpenAITransport(
        fake_openai.client(), model="deepseek-flash", profile="test", database=database
    )
    sessions.create_session(database, "sess_1", source="chat", model="deepseek-flash", now=0.0)

    good = ch.commit_refinement(
        database,
        trigger="draft_revisions",
        rationale="Short emails",
        expected_outcome="Lower edit ratio",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="harness_note",
                id="concise_email",
                title="Concise email",
                content="Keep emails under 3 sentences.",
                scope="candidate",
                target="draft:email",
            )
        ],
        baseline_versions={},
        baseline_metric=0.60,
        now=NOW.timestamp() - 100,
    )
    bad = ch.commit_refinement(
        database,
        trigger="noisy",
        rationale="Bad Slack overlay",
        expected_outcome="Higher engagement",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="skill_overlay",
                id="bad_overlay",
                title="Verbose Slack",
                content="Write 5-paragraph Slack messages.",
                scope="candidate",
                target=f"skill:{skill_name}",
            )
        ],
        baseline_versions={},
        baseline_metric=0.10,
        now=NOW.timestamp() - 90,
    )
    hooks.sync_skill_overlays()
    assert "Write 5-paragraph Slack messages." in catalog.load(skill_name)["content"]

    # Record 5 settled email cards (clean sends) via on_card_settled -> promotes concise_email!
    for i in range(5):
        hooks.on_card_settled(
            database,
            _email_card(f"apr_good_{i}", status="sent"),
            now=NOW.timestamp() + i,
        )
    # Record 5 failing outcomes on bad_overlay -> auto-rolls back & removes overlay file!
    from atlas.harness import refinement_evaluator

    for i in range(5):
        refinement_evaluator.record_invocation_outcome(
            database,
            entry_key="skill_overlay:bad_overlay",
            edit_ratio=0.90,
            acted_on=False,
            failed=True,
            card_id=f"apr_bad_{i}",
            now=NOW.timestamp() + i,
        )

    worker = upkeep_jobs.memory_upkeep(
        Using(database, Providers(), clock),
        MemoryUpkeep(database, transport, effort="low", clock=clock),
    )
    clock.now = datetime.fromtimestamp(NOW.timestamp() + 20, tz=UTC)
    asyncio.run(worker.look())

    final = ch.load_state()
    assert final.entries["harness_note"]["concise_email"].scope == "global"
    assert "bad_overlay" not in final.entries["skill_overlay"]
    assert "Write 5-paragraph Slack messages." not in catalog.load(skill_name)["content"]
    ledger = {r.id: r.status for r in ch.list_refinements(database, limit=10)}
    assert ledger[good.id] == "confirmed"
    assert ledger[bad.id] == "rolled_back"


def test_upkeep_safety_net_refines_single_unconsumed_revision(
    database: sqlite3.Connection,
) -> None:
    transport = _FakeReplyTransport(
        {
            "summary": "Direct subject lines",
            "rationale": "User revised email subject",
            "expected_outcome": "Shorter subjects",
            "edits": [
                {
                    "action": "create",
                    "kind": "harness_note",
                    "id": "direct_subject",
                    "title": "Direct email subjects",
                    "content": "Keep email subject lines under 6 words.",
                    "target": "draft:email",
                }
            ],
        }
    )
    upkeep = MemoryUpkeep(
        database,
        cast(OpenAITransport, transport),
        effort="low",
        clock=MovableClock(NOW),
    )
    draft_revisions.record(
        database,
        card_id="single_rev",
        card_kind="email.send",
        words="Keep subject lines under 6 words.",
        before_payload={"subject": "Following up on our earlier conversation about next week"},
        after_payload={"subject": "Next week follow-up"},
        now=NOW.timestamp() - 30,
    )
    counts = asyncio.run(hooks.run_upkeep_pass(database, upkeep, now=NOW.timestamp()))
    assert counts.get("fast_refiner_applied") == 1
    assert "direct_subject" in ch.load_state().entries["harness_note"]
    assert draft_revisions.count_unconsumed(database) == 0


def test_on_card_settled_matches_entry_shown_in_session_message_notes(
    database: sqlite3.Connection,
) -> None:
    sessions.create_session(database, "sess_notes", source="chat", model="deepseek-flash", now=0.0)
    (msg_id,) = database.execute(
        "INSERT INTO messages(session_id,role,content,created_at) "
        "VALUES('sess_notes','user','hi',1) RETURNING id"
    ).fetchone()
    database.execute(
        "INSERT INTO message_notes(message_id,note,created_at) VALUES(?,?,1)",
        (msg_id, "[Learned harness notes fp=abc123]\n- Custom workflow rule"),
    )
    database.commit()
    ch.commit_refinement(
        database,
        trigger="test",
        rationale="Custom rule",
        expected_outcome="Better drafts",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="harness_note",
                id="custom_wf",
                title="Custom workflow rule",
                content="Always include account ID.",
                scope="candidate",
                target="tool:custom_other",
            )
        ],
        baseline_versions={},
        now=NOW.timestamp() - 50,
    )
    card = _email_card("apr_session_match", status="sent", session_id="sess_notes")
    assert hooks.on_card_settled(database, card, now=NOW.timestamp()) == 1
    rows = database.execute(
        "SELECT entry_key FROM harness_entry_outcomes WHERE card_id='apr_session_match'"
    ).fetchall()
    assert rows == [("harness_note:custom_wf",)]
