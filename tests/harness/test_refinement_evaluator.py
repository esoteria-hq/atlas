"""Tests for closed-loop refinement evaluation, promotion, auto-rollback, and TTL pruning."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.api import upkeep_jobs
from atlas.config import language_model
from atlas.connections.reach import Using
from atlas.harness import refinement_evaluator as ev
from atlas.harness.memory_upkeep import MemoryUpkeep
from atlas.harness.openai_transport import OpenAITransport
from atlas.integrations.providers import Providers
from atlas.memory import continual_harness as ch
from atlas.memory.store import convert_old_files
from atlas.store import db, forget_hold, jobs
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

NOW = 1_765_641_600.0
DAY = 86_400.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as conn:
        yield conn


def _ledger_status(database: sqlite3.Connection, refinement_id: str) -> tuple[str, float | None]:
    row = database.execute(
        "SELECT status, evaluated_at FROM refinement_ledger WHERE id = ?", (refinement_id,)
    ).fetchone()
    assert row is not None, f"missing refinement {refinement_id}"
    return str(row[0]), (float(row[1]) if row[1] is not None else None)


def _create_candidate(
    database: sqlite3.Connection,
    *,
    entry_id: str,
    title: str = "Candidate rule",
    content: str = "Keep replies short and direct.",
    baseline_metric: float | None = 0.60,
    created_at: float = NOW,
) -> ch.CommitResult:
    return ch.commit_refinement(
        database,
        trigger="test_candidate",
        rationale=f"Test candidate {entry_id}",
        expected_outcome="Improve metric",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="harness_note",
                id=entry_id,
                title=title,
                content=content,
                scope="candidate",
                target="draft:email",
            )
        ],
        baseline_versions={},
        baseline_metric=baseline_metric,
        now=created_at,
    )


def test_record_invocation_outcome_and_entry_stats_math(database: sqlite3.Connection) -> None:
    assert ev.entry_stats(database, [], since=NOW) is None
    assert ev.entry_stats(database, ["harness_note:none"], since=NOW) is None

    old_id = ev.record_invocation_outcome(
        database,
        entry_key="harness_note:math",
        edit_ratio=0.99,
        acted_on=False,
        failed=True,
        run_id="run_old",
        card_id="card_old",
        now=NOW - 10.0,
    )
    assert old_id.startswith("out_")

    ev.record_invocation_outcome(
        database,
        entry_key="harness_note:math",
        edit_ratio=0.20,
        acted_on=True,
        failed=False,
        run_id="run_1",
        card_id="card_1",
        now=NOW,
    )
    ev.record_invocation_outcome(
        database,
        entry_key="harness_note:math",
        edit_ratio=None,
        acted_on=True,
        failed=False,
        now=NOW + 1.0,
    )
    ev.record_invocation_outcome(
        database,
        entry_key="harness_note:math",
        edit_ratio=None,
        acted_on=False,
        failed=False,
        now=NOW + 2.0,
    )
    ev.record_invocation_outcome(
        database,
        entry_key="harness_note:math",
        edit_ratio=0.30,
        acted_on=True,
        failed=True,
        now=NOW + 3.0,
    )
    ev.record_invocation_outcome(
        database,
        entry_key="harness_note:math",
        edit_ratio=0.80,
        acted_on=False,
        failed=True,
        now=NOW + 4.0,
    )

    stats = ev.entry_stats(database, ["harness_note:math"], since=NOW)
    assert stats is not None
    assert stats.entry_key == "harness_note:math"
    assert stats.sample_count == 5
    # Costs: 0.20, 0.00, 1.00, min(1.0, 0.30+0.50)=0.80, min(1.0, 0.80+0.50)=1.00 -> avg 0.60
    assert stats.avg_metric == pytest.approx(0.60)
    assert stats.acted_rate == pytest.approx(3 / 5)
    assert stats.fail_rate == pytest.approx(2 / 5)


def test_evaluate_pending_promotes_improved_candidate(database: sqlite3.Connection) -> None:
    created = _create_candidate(
        database,
        entry_id="short_buyer_emails",
        title="Short buyer emails",
        content="Keep buyer follow-ups under 3 sentences.",
        baseline_metric=0.60,
        created_at=NOW,
    )
    for i in range(5):
        ev.record_invocation_outcome(
            database,
            entry_key="harness_note:short_buyer_emails",
            edit_ratio=0.10,
            acted_on=True,
            failed=False,
            now=NOW + 10 + i,
        )

    summary = ev.evaluate_pending(database, now=NOW + 100)

    assert summary == {"evaluated": 1, "promoted": 1, "rolled_back": 0, "pruned": 0, "pending": 0}
    entry = ch.load_state().entries["harness_note"].get("short_buyer_emails")
    assert entry is not None
    assert entry.scope == "global"
    status, evaluated_at = _ledger_status(database, created.id)
    assert status == "confirmed"
    assert evaluated_at == NOW + 100


def test_evaluate_pending_auto_rolls_back_regressed_candidate(
    database: sqlite3.Connection,
) -> None:
    created = _create_candidate(
        database,
        entry_id="emoji_legal",
        title="Emoji legal",
        content="Add celebratory emojis to legal notices.",
        baseline_metric=0.10,
        created_at=NOW,
    )
    for i in range(5):
        ev.record_invocation_outcome(
            database,
            entry_key="harness_note:emoji_legal",
            edit_ratio=0.85,
            acted_on=False,
            failed=False,
            now=NOW + 10 + i,
        )

    summary = ev.evaluate_pending(database, now=NOW + 100)

    assert summary == {"evaluated": 1, "promoted": 0, "rolled_back": 1, "pruned": 0, "pending": 0}
    assert "emoji_legal" not in ch.load_state().entries["harness_note"]
    status, evaluated_at = _ledger_status(database, created.id)
    assert status == "rolled_back"
    assert evaluated_at == NOW + 100


def test_evaluate_pending_auto_rolls_back_on_high_failure_rate(
    database: sqlite3.Connection,
) -> None:
    created = _create_candidate(
        database,
        entry_id="flaky_rule",
        title="Flaky rule",
        content="Use experimental payload formatting.",
        baseline_metric=0.60,
        created_at=NOW,
    )
    for i in range(5):
        ev.record_invocation_outcome(
            database,
            entry_key="harness_note:flaky_rule",
            edit_ratio=0.05,
            acted_on=True,
            failed=(i < 2),
            now=NOW + 10 + i,
        )

    summary = ev.evaluate_pending(database, now=NOW + 100)

    assert summary == {"evaluated": 1, "promoted": 0, "rolled_back": 1, "pruned": 0, "pending": 0}
    assert "flaky_rule" not in ch.load_state().entries["harness_note"]
    status, _ = _ledger_status(database, created.id)
    assert status == "rolled_back"


def test_evaluate_pending_prunes_unused_candidate_past_ttl(database: sqlite3.Connection) -> None:
    created = _create_candidate(
        database,
        entry_id="stale_candidate",
        title="Stale candidate",
        content="Never triggered in production.",
        baseline_metric=0.50,
        created_at=NOW,
    )
    for i in range(2):
        ev.record_invocation_outcome(
            database,
            entry_key="harness_note:stale_candidate",
            edit_ratio=0.20,
            acted_on=True,
            failed=False,
            now=NOW + 10 + i,
        )

    before_ttl = ev.evaluate_pending(database, now=NOW + 10 * DAY, ttl_days=21)
    assert before_ttl == {
        "evaluated": 0,
        "promoted": 0,
        "rolled_back": 0,
        "pruned": 0,
        "pending": 1,
    }
    assert ch.load_state().entries["harness_note"]["stale_candidate"].scope == "candidate"

    after_ttl = ev.evaluate_pending(database, now=NOW + 21 * DAY, ttl_days=21)
    assert after_ttl == {"evaluated": 1, "promoted": 0, "rolled_back": 0, "pruned": 1, "pending": 0}
    entry = ch.load_state().entries["harness_note"].get("stale_candidate")
    assert entry is not None
    assert entry.scope == "archived"
    status, evaluated_at = _ledger_status(database, created.id)
    assert status == "pruned"
    assert evaluated_at == NOW + 21 * DAY

    repeat = ev.evaluate_pending(database, now=NOW + 22 * DAY, ttl_days=21)
    assert repeat == {"evaluated": 0, "promoted": 0, "rolled_back": 0, "pruned": 0, "pending": 0}


def test_evaluate_pending_neutral_candidate_waits_then_prunes_at_ttl(
    database: sqlite3.Connection,
) -> None:
    created = _create_candidate(
        database,
        entry_id="neutral_candidate",
        baseline_metric=None,
        created_at=NOW,
    )
    for i in range(5):
        ev.record_invocation_outcome(
            database,
            entry_key="harness_note:neutral_candidate",
            edit_ratio=0.40,
            acted_on=True,
            failed=False,
            now=NOW + 10 + i,
        )

    still_pending = ev.evaluate_pending(database, now=NOW + 5 * DAY, ttl_days=21)
    assert still_pending["pending"] == 1
    assert still_pending["evaluated"] == 0

    pruned = ev.evaluate_pending(database, now=NOW + 21 * DAY, ttl_days=21)
    assert pruned["pruned"] == 1
    assert ch.load_state().entries["harness_note"]["neutral_candidate"].scope == "archived"
    status, _ = _ledger_status(database, created.id)
    assert status == "pruned"


def test_evaluate_pending_confirms_refinement_when_no_live_entries_remain(
    database: sqlite3.Connection,
) -> None:
    created = _create_candidate(database, entry_id="removed_entry", created_at=NOW)
    ch.commit_refinement(
        database,
        trigger="manual_delete",
        rationale="User deleted candidate",
        expected_outcome="Removed",
        edits=[ch.HarnessEdit(action="delete", kind="harness_note", id="removed_entry")],
        baseline_versions=ch.load_state().versions(),
        now=NOW + 5,
    )

    summary = ev.evaluate_pending(database, now=NOW + 50)
    assert summary == {"evaluated": 0, "promoted": 0, "rolled_back": 0, "pruned": 0, "pending": 0}
    status, evaluated_at = _ledger_status(database, created.id)
    assert status == "confirmed"
    assert evaluated_at == NOW + 50


def test_evaluate_pending_respects_forget_hold(database: sqlite3.Connection) -> None:
    created = _create_candidate(
        database,
        entry_id="held_candidate",
        baseline_metric=0.60,
        created_at=NOW,
    )
    for i in range(5):
        ev.record_invocation_outcome(
            database,
            entry_key="harness_note:held_candidate",
            edit_ratio=0.05,
            acted_on=True,
            failed=False,
            now=NOW + 10 + i,
        )

    with forget_hold.holding():
        summary = ev.evaluate_pending(database, now=NOW + 100)

    assert summary == {
        "evaluated": 0,
        "promoted": 0,
        "rolled_back": 0,
        "pruned": 0,
        "pending": 0,
        "held": 1,
    }
    assert ch.load_state().entries["harness_note"]["held_candidate"].scope == "candidate"
    status, _ = _ledger_status(database, created.id)
    assert status == "pending_eval"


@pytest.mark.anyio
async def test_memory_upkeep_job_runs_refinement_evaluator_and_survives_errors(
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    convert_old_files()
    clock = MovableClock(datetime.fromtimestamp(NOW + 200, UTC))
    transport = OpenAITransport(
        fake_openai.client(), model=language_model().model, profile="dana", database=database
    )
    worker = upkeep_jobs.memory_upkeep(
        Using(database, Providers(), clock),
        MemoryUpkeep(database, transport, effort="low", clock=clock),
    )

    _create_candidate(
        database,
        entry_id="upkeep_promoted",
        baseline_metric=0.60,
        created_at=NOW,
    )
    for i in range(5):
        ev.record_invocation_outcome(
            database,
            entry_key="harness_note:upkeep_promoted",
            edit_ratio=0.10,
            acted_on=True,
            failed=False,
            now=NOW + 10 + i,
        )

    await worker.look()

    entry = ch.load_state().entries["harness_note"]["upkeep_promoted"]
    assert entry.scope == "global"
    runs = [run for run in jobs.job_runs(database) if run.job_id == "memory.upkeep"]
    assert len(runs) == 1
    assert runs[0].status == "ok"
    assert runs[0].summary["refinement_promoted"] == 1
    assert runs[0].summary["refinement_evaluated"] == 1

    def _boom(*_args: object, **_kwargs: object) -> dict[str, int]:
        raise RuntimeError("synthetic evaluator failure")

    monkeypatch.setattr(ev, "evaluate_pending", _boom)
    clock.now = datetime.fromtimestamp(NOW + 4000, UTC)
    await worker.look()

    runs = [run for run in jobs.job_runs(database) if run.job_id == "memory.upkeep"]
    assert len(runs) == 2
    assert runs[1].status == "ok"
