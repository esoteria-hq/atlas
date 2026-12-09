"""Deterministic Simulation Testing (DST) suite for Atlas's SQLite WAL engine.

Runs seeded multi-actor crash, lease-takeover, approval-race, worker-job, and forget-hold
simulations against real SQLite WAL databases and all 36 declared lifecycle triggers.
Set `ATLAS_DST_SEEDS=<N>` (or `ATLAS_EXPLORE=1`) to scale seed count for deeper exploration.
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

import pytest

from atlas.store import approvals as store_approvals
from atlas.store import sessions, tasks
from tests.simulation.engine_sim import SimConfig, SimWorld, make_template_db, run_seed


def _seed_count() -> int:
    if raw := os.environ.get("ATLAS_DST_SEEDS"):
        return max(1, int(raw))
    return 100 if os.environ.get("ATLAS_EXPLORE") == "1" else 20


def test_seeded_engine_dst_holds_all_safety_and_liveness_invariants(tmp_path: Path) -> None:
    count = _seed_count()
    template = make_template_db(tmp_path / "template")
    total_crashes = 0
    total_transitions = 0
    for seed in range(1, count + 1):
        summary = run_seed(
            tmp_path / f"seed-{seed}", SimConfig(seed=seed, steps=60), template_db=template
        )
        total_crashes += summary.crashes
        total_transitions += summary.transitions_checked
    assert total_crashes >= count
    assert total_transitions > 0


def test_engine_dst_is_deterministic_for_identical_seed(tmp_path: Path) -> None:
    template = make_template_db(tmp_path / "template")
    first = run_seed(tmp_path / "run-a", SimConfig(seed=42, steps=60), template_db=template)
    second = run_seed(tmp_path / "run-b", SimConfig(seed=42, steps=60), template_db=template)
    assert first == second


def test_crash_while_sending_marks_unknown_and_never_double_executes(tmp_path: Path) -> None:
    world = SimWorld(tmp_path / "crash-send", SimConfig(seed=7, steps=1, crash_rate=1.0))
    try:
        card = store_approvals.create_card(
            world.database,
            session_id=world.session_ids[0],
            tool_call_id="tc-crash",
            connection_id=None,
            account="user@example.com",
            kind="email.send",
            payload={"to": ["a@example.com"], "subject": "hi", "body": "body"},
            summary="Send email",
            now=world.now,
            card_id="sim-card-crash",
        )
        started = store_approvals.start_sending(
            world.database,
            card.id,
            card.payload,
            now=world.now,
            by="pressed",
            expected_revision=card.content_revision,
        )
        assert started is not None and started.status == "sending"

        world.hard_crash_and_restart()
        settled = store_approvals.find_card(world.database, card.id)
        assert settled is not None and settled.status == "unknown"

        world.drain_and_check_liveness()
        assert world.side_effects[card.id] == 0
    finally:
        world.close()


def test_stale_pre_crash_owner_cannot_finalize_reclaimed_task(tmp_path: Path) -> None:
    world = SimWorld(tmp_path / "stale-owner", SimConfig(seed=9, steps=1))
    try:
        msg_id = sessions.add_message(
            world.database,
            world.session_ids[0],
            sessions.Message(role="user", content="work"),
            now=world.now,
        )
        original = tasks.begin(
            world.database,
            session_id=world.session_ids[0],
            message_id=msg_id,
            instruction="work",
            trigger="chat",
            toolset="chat",
            owner=world.owner,
            now=world.now,
        )
        world.active_tasks[original.id] = original

        world.hard_crash_and_restart()
        world.clock.now = world.clock.now + timedelta(seconds=tasks.LEASE + 5.0)
        reclaimed = tasks.claim(world.database, original.id, world.owner, now=world.now)
        assert reclaimed is not None and reclaimed.owner == world.owner
        assert reclaimed.epoch == original.epoch + 1

        assert tasks.finish(world.database, original, "completed", now=world.now) is False
        assert tasks.finish(world.database, reclaimed, "completed", now=world.now) is True
        world.check_invariants()
    finally:
        world.close()


def test_dst_invariant_checker_catches_planted_illegal_lifecycle_move(tmp_path: Path) -> None:
    world = SimWorld(tmp_path / "planted", SimConfig(seed=11, steps=1))
    try:
        card = store_approvals.create_card(
            world.database,
            session_id=world.session_ids[0],
            tool_call_id="tc-planted",
            connection_id=None,
            account="user@example.com",
            kind="email.send",
            payload={"to": ["a@example.com"], "subject": "hi", "body": "body"},
            summary="Send email",
            now=world.now,
            card_id="sim-card-planted",
        )
        # Plant an illegal jump directly from pending -> sent (bypassing sending).
        world.database.execute(
            "UPDATE approvals SET status='sent', decided_at=? WHERE id=?",
            (world.now, card.id),
        )
        with pytest.raises(AssertionError, match="illegal move in approvals.status"):
            world.check_invariants()
    finally:
        world.close()
