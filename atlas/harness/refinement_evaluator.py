"""Closed-loop outcome recording, evaluation, promotion, auto-rollback, and TTL pruning
for continual harness refinements."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Required, TypedDict, Unpack

from atlas.memory import continual_harness
from atlas.memory.continual_harness import (
    ENTRY_KINDS,
    EntryKind,
    HarnessEdit,
    HarnessState,
    RefinementRecord,
)
from atlas.store import forget_hold
from atlas.store.db import transaction

DEFAULT_BASELINE_METRIC = 0.40
FAILURE_PENALTY = 0.5
MAX_PROMOTE_FAIL_RATE = 0.25
MIN_ROLLBACK_FAIL_RATE = 0.40
SECONDS_PER_DAY = 86_400

_INSERT_OUTCOME_SQL = (
    "INSERT INTO harness_entry_outcomes "
    "(id, entry_key, run_id, card_id, edit_ratio, acted_on, failed, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
)
_UPDATE_PRUNED_SQL = "UPDATE refinement_ledger SET status = ?, evaluated_at = ? WHERE id = ?"

_Verdict = Literal["promoted", "rolled_back", "pruned", "pending", "cleared"]


@dataclass(frozen=True)
class EntryStats:
    """Aggregated post-refinement invocation outcomes for one or more harness entries."""

    entry_key: str
    sample_count: int
    avg_metric: float
    acted_rate: float
    fail_rate: float


class _OutcomeOptions(TypedDict, total=False):
    """Typed keyword arguments accepted by `record_invocation_outcome`."""

    entry_key: Required[str]
    edit_ratio: float | None
    acted_on: bool
    failed: bool
    run_id: str | None
    card_id: str | None
    now: Required[float]


@dataclass(frozen=True)
class _EvalConfig:
    now: float
    min_samples: int
    ttl_days: int
    improvement_margin: float


@dataclass(frozen=True)
class _PendingTarget:
    record: RefinementRecord
    live_entries: tuple[tuple[EntryKind, str], ...]
    state: HarnessState


def record_invocation_outcome(
    database: sqlite3.Connection, **kwargs: Unpack[_OutcomeOptions]
) -> str:
    """Record one observed invocation outcome for a harness entry and return its row id."""
    outcome_id = f"out_{uuid.uuid4().hex[:12]}"
    with transaction(database):
        database.execute(
            _INSERT_OUTCOME_SQL,
            (
                outcome_id,
                kwargs["entry_key"],
                kwargs.get("run_id"),
                kwargs.get("card_id"),
                kwargs.get("edit_ratio"),
                int(bool(kwargs.get("acted_on", False))),
                int(bool(kwargs.get("failed", False))),
                kwargs["now"],
            ),
        )
    return outcome_id


def entry_stats(
    database: sqlite3.Connection,
    entry_keys: Sequence[str],
    *,
    since: float,
) -> EntryStats | None:
    """Aggregate composite cost, acted rate, and failure rate for `entry_keys` since `since`."""
    keys = tuple(dict.fromkeys(key for key in entry_keys if key))
    if not keys:
        return None
    placeholders = ", ".join("?" for _ in keys)
    rows = database.execute(
        f"SELECT edit_ratio, acted_on, failed FROM harness_entry_outcomes "
        f"WHERE entry_key IN ({placeholders}) AND created_at >= ?",
        (*keys, since),
    ).fetchall()
    if not rows:
        return None

    total_cost = 0.0
    acted_count = 0
    failed_count = 0
    for raw_edit_ratio, raw_acted_on, raw_failed in rows:
        acted = bool(raw_acted_on)
        failed = bool(raw_failed)
        base_cost = float(raw_edit_ratio) if raw_edit_ratio is not None else (0.0 if acted else 1.0)
        cost = base_cost + (FAILURE_PENALTY if failed else 0.0)
        total_cost += min(1.0, max(0.0, cost))
        if acted:
            acted_count += 1
        if failed:
            failed_count += 1

    sample_count = len(rows)
    return EntryStats(
        entry_key=",".join(keys),
        sample_count=sample_count,
        avg_metric=total_cost / sample_count,
        acted_rate=acted_count / sample_count,
        fail_rate=failed_count / sample_count,
    )


def _live_entries(
    record: RefinementRecord, state: HarnessState
) -> tuple[tuple[EntryKind, str], ...]:
    found: list[tuple[EntryKind, str]] = []
    seen: set[tuple[EntryKind, str]] = set()
    for edit in record.edits:
        if edit.get("applied") is not True or edit.get("action") not in ("create", "update"):
            continue
        raw_kind = edit.get("kind")
        entry_id = edit.get("id")
        if raw_kind not in ENTRY_KINDS or not isinstance(entry_id, str) or not entry_id:
            continue
        kind: EntryKind = raw_kind
        entry = state.entries[kind].get(entry_id)
        if entry is None or entry.scope == "archived":
            continue
        pair = (kind, entry_id)
        if pair not in seen:
            seen.add(pair)
            found.append(pair)
    return tuple(found)


def _mark_pruned(database: sqlite3.Connection, refinement_id: str, *, now: float) -> None:
    # `continual_harness.mark_evaluated` currently rejects `"pruned"`; fall back to a direct
    # ledger update while `LEDGER_STATUSES` excludes it.
    try:
        continual_harness.mark_evaluated(database, refinement_id, status="pruned", now=now)
    except ValueError:
        with transaction(database):
            database.execute(_UPDATE_PRUNED_SQL, ("pruned", now, refinement_id))


def _prune_refinement(
    database: sqlite3.Connection, target: _PendingTarget, config: _EvalConfig
) -> None:
    continual_harness.commit_refinement(
        database,
        trigger="evaluator_prune",
        rationale=f"Unused candidate refinement {target.record.id} past {config.ttl_days}d TTL",
        expected_outcome="Remove unused harness notes",
        edits=[
            HarnessEdit(action="archive", kind=kind, id=entry_id)
            for kind, entry_id in target.live_entries
        ],
        baseline_versions=target.state.versions(),
        now=config.now,
    )
    _mark_pruned(database, target.record.id, now=config.now)


def _promote_refinement(
    database: sqlite3.Connection,
    target: _PendingTarget,
    stats: EntryStats,
    baseline: float,
    now: float,
) -> None:
    continual_harness.commit_refinement(
        database,
        trigger="evaluator_promote",
        rationale=(
            f"Confirmed improvement for {target.record.id}: "
            f"metric {stats.avg_metric:.2f} vs baseline {baseline:.2f}"
        ),
        expected_outcome="Promote verified harness rule to global scope",
        edits=[
            HarnessEdit(action="promote", kind=kind, id=entry_id, scope="global")
            for kind, entry_id in target.live_entries
        ],
        baseline_versions=target.state.versions(),
        now=now,
    )
    continual_harness.mark_evaluated(database, target.record.id, status="confirmed", now=now)


def _apply_sampled_verdict(
    database: sqlite3.Connection,
    target: _PendingTarget,
    stats: EntryStats,
    *,
    expired: bool,
    config: _EvalConfig,
) -> _Verdict:
    baseline = (
        target.record.baseline_metric
        if target.record.baseline_metric is not None
        else DEFAULT_BASELINE_METRIC
    )
    if (
        stats.avg_metric >= baseline + config.improvement_margin
        or stats.fail_rate >= MIN_ROLLBACK_FAIL_RATE
    ):
        continual_harness.rollback_refinement(
            database,
            target.record.id,
            reason=(
                f"Auto-rollback: metric regressed ({stats.avg_metric:.2f} vs baseline "
                f"{baseline:.2f}, fail_rate={stats.fail_rate:.2f})"
            ),
            now=config.now,
        )
        return "rolled_back"

    if (
        stats.avg_metric <= baseline - config.improvement_margin
        and stats.fail_rate <= MAX_PROMOTE_FAIL_RATE
    ):
        _promote_refinement(database, target, stats, baseline, config.now)
        return "promoted"

    if expired:
        _prune_refinement(database, target, config)
        return "pruned"
    return "pending"


def _evaluate_one(
    database: sqlite3.Connection,
    record: RefinementRecord,
    config: _EvalConfig,
) -> _Verdict:
    state = continual_harness.load_state()
    live_entries = _live_entries(record, state)
    if not live_entries:
        continual_harness.mark_evaluated(database, record.id, status="confirmed", now=config.now)
        return "cleared"

    target = _PendingTarget(record=record, live_entries=live_entries, state=state)
    entry_keys = [f"{kind}:{entry_id}" for kind, entry_id in live_entries]
    stats = entry_stats(database, entry_keys, since=record.created_at)
    expired = (config.now - record.created_at) >= config.ttl_days * SECONDS_PER_DAY

    if stats is None or stats.sample_count < config.min_samples:
        if expired:
            _prune_refinement(database, target, config)
            return "pruned"
        return "pending"

    return _apply_sampled_verdict(database, target, stats, expired=expired, config=config)


def evaluate_pending(
    database: sqlite3.Connection,
    *,
    now: float,
    min_samples: int = 5,
    ttl_days: int = 21,
    improvement_margin: float = 0.05,
) -> dict[str, int]:
    """Evaluate pending candidate refinements, promoting improvements, rolling back regressions,
    and pruning expired candidates."""
    if not forget_hold.free():
        return {
            "evaluated": 0,
            "promoted": 0,
            "rolled_back": 0,
            "pruned": 0,
            "pending": 0,
            "held": 1,
        }

    config = _EvalConfig(
        now=now,
        min_samples=min_samples,
        ttl_days=ttl_days,
        improvement_margin=improvement_margin,
    )
    pending = continual_harness.list_refinements(database, limit=100, status="pending_eval")
    counts = {"evaluated": 0, "promoted": 0, "rolled_back": 0, "pruned": 0, "pending": 0}
    for record in pending:
        if not forget_hold.free():
            counts["held"] = 1
            break
        verdict = _evaluate_one(database, record, config)
        if verdict in ("promoted", "rolled_back", "pruned"):
            counts["evaluated"] += 1
            counts[verdict] += 1
        elif verdict == "pending":
            counts["pending"] += 1
    return counts
