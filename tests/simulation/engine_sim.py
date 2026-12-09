"""Seeded deterministic simulation engine (DST) for Atlas's SQLite WAL durability and recovery.

Drives real SQLite WAL persistence, all 36 declared lifecycle triggers, `MovableClock`, task
leasing/recovery, approval authority + `failed_yeses` retry, periodic worker jobs, routine retry
caps, hard crash/restart settlement, stale-owner races, and `forget_hold` lock contention from a
single deterministic seed.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from atlas.approvals import approvals as approval_ops
from atlas.harness import run_record
from atlas.store import (
    allowances,
    computer_costs,
    db,
    failed_yeses,
    forget_hold,
    jobs,
    routine_recovery,
    runs,
    sessions,
    tasks,
    traces,
)
from atlas.store import approvals as store_approvals
from atlas.store.lifecycle import Lifecycle
from atlas.store.lifecycles import DECLARED
from atlas.store.runs import Ending
from atlas.store.usage import Usage
from tests.fakes.clock import MovableClock

_EPOCH = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
_JOB_LEASE = 120.0
_CARD_PREFIX = "sim-card-"


@dataclass(frozen=True)
class SimConfig:
    seed: int
    steps: int = 70
    crash_rate: float = 0.14
    fault_rate: float = 0.30
    hold_rate: float = 0.08


@dataclass(frozen=True)
class SimSummary:
    seed: int
    steps_run: int
    crashes: int
    stale_rejections: int
    side_effects: int
    transitions_checked: int
    digest: str


def watch_every_lifecycle(database: sqlite3.Connection) -> None:
    """Attach TEMP triggers logging every INSERT/UPDATE across all 36 declared lifecycles."""
    database.execute(
        "CREATE TEMP TABLE IF NOT EXISTS written "
        "(lifecycle INTEGER, key TEXT, added INTEGER, was TEXT, now TEXT)"
    )
    for number, each in enumerate(DECLARED):
        noted = f"INSERT INTO written VALUES ({number}, NEW.{each.key}"
        database.execute(
            f"CREATE TEMP TRIGGER IF NOT EXISTS added_{number} "
            f"AFTER INSERT ON main.{each.table} BEGIN "
            f"{noted}, 1, NULL, NEW.{each.column}); END"
        )
        database.execute(
            f"CREATE TEMP TRIGGER IF NOT EXISTS moved_{number} "
            f"AFTER UPDATE OF {each.column} ON main.{each.table} BEGIN "
            f"{noted}, 0, OLD.{each.column}, NEW.{each.column}); END"
        )


def verify_logged_lifecycles(database: sqlite3.Connection) -> int:
    """Verify every logged transition against `DECLARED` and clear the temp log."""
    rows: list[tuple[int, str, int, str | None, str | None]] = database.execute(
        "SELECT lifecycle, key, added, was, now FROM written"
    ).fetchall()
    for number, key, added, was, now in rows:
        lifecycle: Lifecycle[Any, Any] = DECLARED[number]
        was_state = lifecycle.unset if was is None else was
        now_state = lifecycle.unset if now is None else now
        if added:
            if now_state not in lifecycle.starts:
                raise AssertionError(
                    f"illegal start in {lifecycle.table}.{lifecycle.column} "
                    f"for {key}: {now_state!r} not in {lifecycle.starts}"
                )
        elif was_state != now_state:
            allowed = lifecycle.moves.get(was_state, ())
            if now_state not in allowed:
                raise AssertionError(
                    f"illegal move in {lifecycle.table}.{lifecycle.column} "
                    f"for {key}: {was_state!r} -> {now_state!r} (allowed: {allowed})"
                )
    database.execute("DELETE FROM written")
    return len(rows)


def _settle_after_crash(database: sqlite3.Connection, now: float) -> None:
    """Run Atlas's startup crash-settlement sequence (matching `atlas/api/app.py`)."""
    approval_ops.settle_interrupted(database)
    traces.settle_interrupted(database)
    run_record.settle_interrupted(database, now=now)
    allowances.settle_interrupted(database, now=now)
    computer_costs.settle_interrupted(database, now=now)


def _connect_in_home(home: Path) -> sqlite3.Connection:
    prev = os.environ.get("ATLAS_HOME")
    os.environ["ATLAS_HOME"] = str(home)
    try:
        return db.connect()
    finally:
        if prev is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = prev


class SimWorld:
    """Deterministic multi-actor simulation over a real Atlas SQLite WAL database."""

    def __init__(self, home: Path, config: SimConfig) -> None:
        self.home = home
        self.config = config
        self.rng = random.Random(config.seed)
        self.clock = MovableClock(_EPOCH)
        self.database: sqlite3.Connection = _connect_in_home(home)
        watch_every_lifecycle(self.database)

        self.generation = 1
        self.owner = f"engine-{self.generation}"
        self.dead_owners: set[str] = set()
        self.seq = 0
        self.crashes = 0
        self.stale_rejections = 0
        self.transitions_checked = 0
        self.side_effects: Counter[str] = Counter()
        self.trace_events: list[str] = []

        self.session_ids: list[str] = []
        self.active_tasks: dict[str, tasks.Task] = {}
        self.active_runs: dict[str, str] = {}
        self.stopped_tasks: set[str] = set()
        self.card_ids: list[str] = []
        self.job_ids: list[str] = []
        self.active_claims: list[jobs.Claim] = []
        self.stale_tasks: list[tasks.Task] = []
        self.stale_claims: list[jobs.Claim] = []

        self._bootstrap()

    def _next_id(self, prefix: str) -> str:
        self.seq += 1
        return f"{prefix}{self.seq}"

    @property
    def now(self) -> float:
        return self.clock().timestamp()

    def _bootstrap(self) -> None:
        for _ in range(2):
            sid = self._next_id("sim-sess-")
            sessions.create_session(
                self.database, sid, source="chat", model="gpt-6-luna", now=self.now
            )
            self.session_ids.append(sid)
        for idx in range(2):
            jid = f"sim-job-{idx + 1}"
            jobs.add_job(
                self.database, jid, "sync", every_seconds=300.0, next_run_at=self.now + idx * 10.0
            )
            self.job_ids.append(jid)

    def close(self) -> None:
        self.database.close()

    def _record(self, label: str) -> None:
        self.trace_events.append(label)

    def _step_clock(self) -> None:
        jump = self.rng.choice((1, 15, 65, 300, 960))
        self.clock.now = self.clock.now + timedelta(seconds=jump)
        self._record(f"clock:+{jump}")

    def _step_task_lifecycle(self) -> None:
        if not forget_hold.free():
            return
        action = self.rng.choice(("begin", "claim", "step_or_finish", "stop", "requeue"))
        if action == "begin" and len(self.active_tasks) < 4:
            sid = self.rng.choice(self.session_ids)
            msg_id = sessions.add_message(
                self.database,
                sid,
                sessions.Message(role="user", content="sim prompt"),
                now=self.now,
            )
            task = tasks.begin(
                self.database,
                session_id=sid,
                message_id=msg_id,
                instruction="sim work",
                trigger="chat",
                toolset="chat",
                owner=self.owner,
                now=self.now,
            )
            run = runs.begin(
                self.database,
                session_id=sid,
                task_id=task.id,
                trigger="chat",
                toolset="chat",
                surface="desktop",
                prompt_version="sim",
                model="gpt-6-luna",
                now=self.now,
            )
            self.active_tasks[task.id] = task
            self.active_runs[task.id] = run.id
            self._record("task:begin")
            return

        if action == "claim":
            for ready_task in tasks.ready(self.database, now=self.now):
                claimed = tasks.claim(self.database, ready_task.id, self.owner, now=self.now)
                if claimed is not None:
                    self.active_tasks[claimed.id] = claimed
                    self._record("task:claim")
            return

        if not self.active_tasks:
            return
        task_id = self.rng.choice(sorted(self.active_tasks))
        task = self.active_tasks[task_id]

        if action == "stop":
            tasks.stop(self.database, task_id, now=self.now)
            self.stopped_tasks.add(task_id)
            self._end_run(task_id, "cancelled")
            self.active_tasks.pop(task_id, None)
            self._record("task:stop")
            return

        if action == "requeue":
            tasks.requeue(self.database, task, now=self.now)
            self._end_run(task_id, "cancelled")
            self.active_tasks.pop(task_id, None)
            self._record("task:requeue")
            return

        call_id = self._next_id("call-")
        tasks.start_step(self.database, task, call_id, "sim_tool", "{}")
        if self.rng.random() >= self.config.fault_rate:
            tasks.complete_step(self.database, task, call_id, "ok")
            outcome = self.rng.choice(("completed", "failed"))
            ok = tasks.finish(self.database, task, outcome, now=self.now, result="done")
            if ok:
                self._end_run(task_id, "answered" if outcome == "completed" else "failed")
                self.active_tasks.pop(task_id, None)
            self._record(f"task:finish:{outcome}")
        else:
            tasks.heartbeat(
                self.database, self.owner, now=self.now, active_ids=frozenset(self.active_tasks)
            )
            self._record("task:step_uncertain")

    def _end_run(self, task_id: str, ending: Ending) -> None:
        run_id = self.active_runs.pop(task_id, None)
        if run_id is None:
            return
        found = runs.find(self.database, run_id)
        if found is not None and found.ending is None:
            runs.end(
                self.database,
                run_id,
                ending=ending,
                detail="sim",
                usage=Usage(),
                now=self.now,
            )

    def _step_approval_lifecycle(self) -> None:
        action = self.rng.choice(("propose", "approve_and_send", "dismiss", "retry_due"))
        if action == "propose" and len(self.card_ids) < 6:
            sid = self.rng.choice(self.session_ids)
            card_id = self._next_id(_CARD_PREFIX)
            store_approvals.create_card(
                self.database,
                session_id=sid,
                tool_call_id=self._next_id("tc-"),
                connection_id=None,
                account="user@example.com",
                kind="email.send",
                payload={"to": ["a@example.com"], "subject": "hi", "body": "hello"},
                summary="Send email",
                now=self.now,
                card_id=card_id,
            )
            self.card_ids.append(card_id)
            self._record("card:propose")
            return

        if action == "retry_due":
            for card_id in failed_yeses.due(self.database, now=self.now):
                if failed_yeses.claim(self.database, card_id, now=self.now):
                    self._execute_card(card_id, allow_crash_mid_send=False)
                    self._record("card:auto_retry")
            return

        if not self.card_ids:
            return
        card_id = self.rng.choice(self.card_ids)
        card = store_approvals.find_card(self.database, card_id)
        if card is None:
            return

        if action == "dismiss" and card.status == "pending":
            store_approvals.dismiss(self.database, card_id, now=self.now, by="pressed")
            self._record("card:dismiss")
            return

        if card.status == "pending":
            started = store_approvals.start_sending(
                self.database,
                card_id,
                card.payload,
                now=self.now,
                by="pressed",
                expected_revision=card.content_revision,
            )
            # Duplicate concurrent approve race must always be refused once sending begins.
            duplicate = store_approvals.start_sending(
                self.database, card_id, card.payload, now=self.now, by="pressed"
            )
            assert duplicate is None, f"duplicate start_sending succeeded for {card_id}"
            if started is not None:
                self._execute_card(card_id, allow_crash_mid_send=True)
                self._record("card:approve")

    def _execute_card(self, card_id: str, *, allow_crash_mid_send: bool) -> None:
        if allow_crash_mid_send and self.rng.random() < self.config.crash_rate:
            # Leave card in `sending` across a hard crash: settlement must mark it `unknown`.
            self.hard_crash_and_restart()
            return
        if self.rng.random() < self.config.fault_rate:
            failed = store_approvals.finish(
                self.database, card_id, "failed", problem="transient 503"
            )
            if failed is not None:
                failed_yeses.settle(self.database, failed, now=self.now, can_tell=True)
            return
        self.side_effects[card_id] += 1
        store_approvals.finish(self.database, card_id, "sent", result_id=f"sent-{card_id}")

    def _step_worker_jobs(self) -> None:
        if not forget_hold.free():
            return
        if self.active_claims and self.rng.random() < 0.6:
            claim = self.active_claims.pop(0)
            if self.rng.random() < self.config.fault_rate:
                jobs.record_failure(self.database, claim, now=self.now, error="provider timeout")
                self._record("job:fail")
            else:
                jobs.record_success(self.database, claim, now=self.now, summary={"items": 1})
                self._record("job:ok")
            return
        claim = jobs.claim_due_job(self.database, now=self.now, leases={"sync": _JOB_LEASE})
        if claim is not None:
            self.active_claims.append(claim)
            self._record("job:claim")

    def _step_forget_hold(self) -> None:
        prev_home = os.environ.get("ATLAS_HOME")
        os.environ["ATLAS_HOME"] = str(self.home)
        try:
            with forget_hold.holding():
                assert not forget_hold.free(), "forget_hold.free() must be False while held"
                self._record("hold:active")
            assert forget_hold.free(), "forget_hold.free() must be True after release"
            self._record("hold:released")
        finally:
            if prev_home is None:
                os.environ.pop("ATLAS_HOME", None)
            else:
                os.environ["ATLAS_HOME"] = prev_home

    def hard_crash_and_restart(self) -> None:
        """Abruptly terminate the current engine without releasing leases, reopen WAL DB, settle,
        and verify stale pre-crash owner/claim writes are rejected after takeover."""
        self.crashes += 1
        self.transitions_checked += verify_logged_lifecycles(self.database)
        self.dead_owners.add(self.owner)
        self.stale_tasks.extend(self.active_tasks.values())
        self.stale_claims.extend(self.active_claims)
        self.active_tasks.clear()
        self.active_runs.clear()
        self.active_claims.clear()

        self.database.close()
        self.database = _connect_in_home(self.home)
        watch_every_lifecycle(self.database)
        _settle_after_crash(self.database, now=self.now)

        self.generation += 1
        self.owner = f"engine-{self.generation}"
        self._record(f"crash:gen{self.generation}")

        # Immediately verify post-settlement liveness invariants.
        assert runs.left_going(self.database) == [], "unfinished runs survived crash settlement"
        sending = self.database.execute(
            "SELECT id FROM approvals WHERE status='sending'"
        ).fetchall()
        assert sending == [], f"sending approvals survived crash settlement: {sending}"

    def _step_stale_owner_race(self) -> None:
        """Attempt late writes from crashed owners/claims after lease expiry and takeover."""
        if self.stale_tasks:
            stale = self.stale_tasks.pop(0)
            current = tasks.find(self.database, stale.id)
            if current is not None and current.status == "running" and current.owner != stale.owner:
                ok = tasks.finish(
                    self.database, stale, "completed", now=self.now, result="stale write"
                )
                assert ok is False, f"stale owner {stale.owner} finalized reclaimed task {stale.id}"
                self.stale_rejections += 1
                self._record("stale:task_rejected")
        if self.stale_claims:
            stale_claim = self.stale_claims.pop(0)
            row = self.database.execute(
                "SELECT id FROM job_runs WHERE id=? AND status='running'",
                (stale_claim.run_id,),
            ).fetchone()
            if row is None:
                ok = jobs.record_success(self.database, stale_claim, now=self.now, summary={})
                assert ok is False, f"stale job claim {stale_claim.run_id} succeeded after expiry"
                self.stale_rejections += 1
                self._record("stale:job_rejected")

    def check_invariants(self) -> None:
        """Assert every cross-subsystem safety and durability invariant."""
        self.transitions_checked += verify_logged_lifecycles(self.database)

        fk = self.database.execute("PRAGMA foreign_key_check").fetchall()
        assert fk == [], f"foreign key violation: {fk}"
        qc = self.database.execute("PRAGMA quick_check").fetchone()
        assert qc is not None and qc[0] == "ok", f"sqlite quick_check failed: {qc}"

        for card_id, count in self.side_effects.items():
            assert count <= 1, f"SentAtMostOnce violated: {card_id} executed {count} times"

        undecided_sent = self.database.execute(
            "SELECT id, status FROM approvals WHERE status IN ('sending', 'sent') "
            "AND decided_at IS NULL"
        ).fetchall()
        assert undecided_sent == [], f"NothingGoesWithoutYes violated: {undecided_sent}"

        # Matches TaskRuns.tla NothingOwnsIdleWork: UserStops leaves owner intact while unwinding.
        owned_idle = self.database.execute(
            "SELECT id, status, owner, lease_until FROM tasks "
            "WHERE status IN ('ready', 'waiting', 'completed', 'failed') "
            "AND (owner IS NOT NULL OR lease_until > 0)"
        ).fetchall()
        assert owned_idle == [], f"NothingOwnsIdleWork violated: {owned_idle}"

        for stopped_id in self.stopped_tasks:
            found = tasks.find(self.database, stopped_id)
            assert found is not None and found.status != "running", (
                f"StopStaysStopped violated for {stopped_id}: {found}"
            )

        over_retried = self.database.execute(
            "SELECT task_id, attempts FROM routine_retries WHERE attempts > ?",
            (routine_recovery.MOST_RETRIES,),
        ).fetchall()
        assert over_retried == [], f"BoundedRoutineRetries violated: {over_retried}"

    def drain_and_check_liveness(self) -> None:
        """Advance past all leases, reclaim dead-owner work, settle all retries, check liveness."""
        self.clock.now = self.clock.now + timedelta(seconds=max(tasks.LEASE, _JOB_LEASE) + 60.0)
        routine_recovery.wake(self.database, now=self.now)

        for ready_task in tasks.ready(self.database, now=self.now):
            claimed = tasks.claim(self.database, ready_task.id, self.owner, now=self.now)
            if claimed is not None:
                self.active_tasks[claimed.id] = claimed

        self._step_stale_owner_race()

        for task_id in list(self.active_tasks):
            task = self.active_tasks.pop(task_id)
            tasks.finish(self.database, task, "completed", now=self.now, result="drained")
            self._end_run(task_id, "answered")

        for claim in list(self.active_claims):
            jobs.record_success(self.database, claim, now=self.now, summary={"drained": 1})
        self.active_claims.clear()
        while (
            reclaimed := jobs.claim_due_job(
                self.database, now=self.now, leases={"sync": _JOB_LEASE}
            )
        ) is not None:
            jobs.record_success(self.database, reclaimed, now=self.now, summary={"reclaimed": 1})

        # Advance past 15-minute failed-yes retry window and drain any due auto-retries.
        self.clock.now = self.clock.now + timedelta(minutes=20)
        for card_id in failed_yeses.due(self.database, now=self.now):
            if failed_yeses.claim(self.database, card_id, now=self.now):
                self.side_effects[card_id] += 1
                store_approvals.finish(self.database, card_id, "sent", result_id=f"sent-{card_id}")

        self.check_invariants()

        if self.dead_owners:
            placeholders = ",".join("?" for _ in self.dead_owners)
            dead_running = self.database.execute(
                f"SELECT id, owner FROM tasks WHERE status='running' AND owner IN ({placeholders})",
                tuple(sorted(self.dead_owners)),
            ).fetchall()
            assert dead_running == [], f"CrashRecoveryLiveness violated: {dead_running}"

        assert runs.left_going(self.database) == [], "runs left open after drain"
        sending = self.database.execute(
            "SELECT id FROM approvals WHERE status='sending'"
        ).fetchall()
        assert sending == [], f"approvals left sending after drain: {sending}"

    def run(self) -> SimSummary:
        """Execute `config.steps` seeded steps followed by final drain and liveness verification."""
        for _ in range(self.config.steps):
            roll = self.rng.random()
            if roll < self.config.crash_rate:
                self.hard_crash_and_restart()
            elif roll < self.config.crash_rate + self.config.hold_rate:
                self._step_forget_hold()
            else:
                pick = self.rng.choice(
                    ("clock", "task", "approval", "job", "stale", "task", "approval")
                )
                if pick == "clock":
                    self._step_clock()
                elif pick == "task":
                    self._step_task_lifecycle()
                elif pick == "approval":
                    self._step_approval_lifecycle()
                elif pick == "job":
                    self._step_worker_jobs()
                else:
                    self._step_stale_owner_race()
            self.check_invariants()

        self.drain_and_check_liveness()
        canonical: dict[str, Any] = {
            "events": self.trace_events,
            "side_effects": sorted(self.side_effects.items()),
            "crashes": self.crashes,
            "stale_rejections": self.stale_rejections,
            "task_statuses": sorted(
                self.database.execute(
                    "SELECT status, COUNT(*) FROM tasks GROUP BY status"
                ).fetchall()
            ),
            "card_statuses": sorted(
                self.database.execute(
                    "SELECT status, COUNT(*) FROM approvals GROUP BY status"
                ).fetchall()
            ),
        }
        digest = hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()[:16]
        return SimSummary(
            seed=self.config.seed,
            steps_run=self.config.steps,
            crashes=self.crashes,
            stale_rejections=self.stale_rejections,
            side_effects=sum(self.side_effects.values()),
            transitions_checked=self.transitions_checked,
            digest=digest,
        )


def make_template_db(directory: Path) -> Path:
    """Create one cleanly migrated SQLite database file that seeds can copy for fast startup."""
    directory.mkdir(parents=True, exist_ok=True)
    conn = _connect_in_home(directory)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    return directory / "atlas.db"


def run_seed(home: Path, config: SimConfig, *, template_db: Path | None = None) -> SimSummary:
    """Run one deterministic simulation in `home` and close its SQLite connection cleanly."""
    home.mkdir(parents=True, exist_ok=True)
    if template_db is not None:
        shutil.copy2(template_db, home / "atlas.db")
    world = SimWorld(home, config)
    try:
        return world.run()
    finally:
        world.close()
