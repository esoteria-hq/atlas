"""Seeded random sequences of the store's allowance, routine-state and campaign writers on a
migrated database: every state written across all 36 lifecycles is a declared move, and each
domain keeps its own invariants (spend cap, Pause never loosens Stop, Stop on a campaign is
terminal)."""

from collections import Counter
from contextlib import suppress
from datetime import UTC, datetime
from typing import ClassVar

from hypothesis import strategies as st
from hypothesis.stateful import initialize, invariant

from atlas.campaign_types import Plan
from atlas.store import (
    allowances,
    campaigns,
    checkpoints,
    routine_automation,
    routine_states,
    routines,
    sessions,
    tasks,
)
from atlas.store.campaign_lifecycles import CAMPAIGNS
from atlas.store.lifecycles import ALLOWANCES, ROUTINE_AUTOMATION
from tests import seeded_cases
from tests.store.test_lifecycle_writers import (
    PICK,
    Writers,
    in_random_order,
    moves_to,
    writer,
)

AMOUNTS = st.sampled_from((0.25, 0.5, 1.0, 2.5))
CAPS = st.sampled_from((1.0, 3.0, 10.0))


class AllowanceWriters(Writers):
    lifecycle = ALLOWANCES
    ended = ("billed",)
    moves = {
        "settle_billed": moves_to(("reserved", "uncertain"), "billed"),
        "settle_uncertain": moves_to(("reserved",), "uncertain"),
        "settle_interrupted": moves_to(("reserved",), "uncertain"),
    }
    promises = (
        "declared",
        "own moves",
        "ended stays ended",
        "cap held",
        "billed total exact",
        "double settle ignored",
    )
    checked: ClassVar[Counter[str]]

    @initialize()
    def seed_task(self) -> None:
        message = sessions.add_message(
            self.database, self.session, sessions.Message("user", "Budgeted work"), now=self.now
        )
        task = tasks.begin(
            self.database,
            session_id=self.session,
            message_id=message,
            instruction="Budgeted work",
            trigger="chat",
            toolset="chat",
            owner="one",
            now=self.now,
        )
        self.task_id = task.id
        self.scope = allowances.ExecutionAllowance(
            self.database, self.task_id, lambda: datetime.fromtimestamp(self.now, tz=UTC)
        )
        self.reservations: list[tuple[allowances.ExecutionAllowance, str]] = []
        self.cap: float | None = None
        self.expected_billed = 0.0

    @writer(cap=CAPS)
    def set_cap(self, cap: float) -> None:
        allowances.set_spend_cap(self.database, self.task_id, cap)
        self.cap = cap

    @writer(amount=AMOUNTS)
    def reserve_call(self, amount: float) -> None:
        billed, pending = allowances.totals(self.database, self.task_id)
        try:
            made = allowances.reserve(amount, profile=self.scope)
        except allowances.AllowanceExceeded:
            assert self.cap is not None and billed + pending + amount > self.cap
            self.kept("cap held")
            return
        assert made is not None
        if self.cap is not None:
            assert billed + pending + amount <= self.cap + 1e-9
            self.kept("cap held")
        self.reservations.append(made)
        self.ids.append(made[1])

    @writer(pick=PICK, actual=AMOUNTS)
    def settle_billed(self, pick: int, actual: float) -> None:
        if not self.reservations:
            return
        entry = self.reservations[pick % len(self.reservations)]
        was = self.database.execute(
            "SELECT status FROM call_allowances WHERE id=?", (entry[1],)
        ).fetchone()[0]
        allowances.settle(entry, actual)
        if was == "billed":
            self.kept("double settle ignored")
        else:
            self.expected_billed += actual

    @writer(pick=PICK)
    def settle_uncertain(self, pick: int) -> None:
        if not self.reservations:
            return
        entry = self.reservations[pick % len(self.reservations)]
        allowances.settle(entry, None)

    @writer()
    def settle_interrupted(self) -> None:
        allowances.settle_interrupted(self.database, now=self.now)

    @invariant()
    def billed_matches_ledger(self) -> None:
        billed, pending = allowances.totals(self.database, self.task_id)
        assert abs(billed - self.expected_billed) < 1e-6
        assert pending >= -1e-9
        if billed > 0:
            self.kept("billed total exact")


class RoutineStateWriters(Writers):
    lifecycle = ROUTINE_AUTOMATION
    ended = ()
    moves = {
        "pause": moves_to(("active", "completed"), "paused"),
        "stop": moves_to(("active", "paused", "completed", "expired"), "stopped"),
        "resume": moves_to(("paused",), "active", "expired"),
        "expire": moves_to(("active", "stopped"), "expired"),
        "hold_pause": moves_to(("active", "completed", "expired", "stopped"), "paused"),
        "hold_stop": moves_to(("active", "paused", "completed", "expired"), "stopped"),
        "follow_active": moves_to(("paused", "stopped", "completed", "expired"), "active"),
        "follow_completed": moves_to(("active", "paused", "stopped", "expired"), "completed"),
    }
    promises = (
        "declared",
        "own moves",
        "pause never loosens stop",
    )
    checked: ClassVar[Counter[str]]

    @initialize()
    def seed_routine(self) -> None:
        message = sessions.add_message(
            self.database, self.session, sessions.Message("user", "Watch deal"), now=self.now
        )
        task = tasks.begin(
            self.database,
            session_id=self.session,
            message_id=message,
            instruction="Watch deal",
            trigger="chat",
            toolset="chat",
            owner="one",
            now=self.now,
        )
        routine = routines.save(
            self.database,
            routine_id=None,
            name="watch deal",
            instruction="Check deal updates",
            schedule="0 * * * *",
            timezone="UTC",
            enabled=True,
            next_at=self.now + 60,
            now=self.now,
        )
        routine_automation.save(
            self.database,
            routine.id,
            routine_automation.Automation(
                subject="deal:acme",
                reason="follow deal",
                goal="notify on change",
                explicit_timing=False,
                completion_condition="deal closes",
                unbounded=False,
                state="active",
            ),
            "{}",
            f"match-{routine.id}",
            routine_automation.Origin(
                creator_task_id=task.id,
                owner_task_id=task.id,
                source_routine_id=None,
                request="watch deal",
                trigger="chat",
                created_at=self.now,
            ),
            f"dispatch-{routine.id}",
        )
        self.routine_id = routine.id
        self.ids.append(routine.id)

    def _fence(self) -> str | None:
        row = self.database.execute(
            "SELECT state FROM routine_controls WHERE routine_id=?", (self.routine_id,)
        ).fetchone()
        return str(row[0]) if row else None

    @writer()
    def pause(self) -> None:
        was = self._fence()
        ok = routine_states.pause(self.database, self.routine_id)
        if was == "stopped":
            assert not ok
            assert self._fence() == "stopped"
            self.kept("pause never loosens stop")

    @writer()
    def stop(self) -> None:
        routine_states.stop(self.database, self.routine_id)

    @writer()
    def lift_pause(self) -> None:
        was = self._fence()
        routine_states.lift_pause(self.database, self.routine_id)
        if was == "stopped":
            assert self._fence() == "stopped"
            self.kept("pause never loosens stop")

    @writer(expired=st.booleans())
    def resume(self, expired: bool) -> None:
        routine_states.resume(
            self.database, self.routine_id, next_at=self.now + 60, expired=expired
        )

    @writer()
    def switched_on(self) -> None:
        routine_states.switched_on(self.database, self.routine_id)

    @writer()
    def renewed(self) -> None:
        routine_states.renewed(self.database, self.routine_id)

    @writer()
    def expire(self) -> None:
        routine_states.expired(self.database, self.routine_id)

    @writer()
    def hold_pause(self) -> None:
        was = self._fence()
        routine_states.hold(self.database, self.routine_id, "paused")
        if was == "stopped":
            assert self._fence() == "stopped"
            self.kept("pause never loosens stop")

    @writer()
    def hold_stop(self) -> None:
        routine_states.hold(self.database, self.routine_id, "stopped")

    @writer()
    def follow_active(self) -> None:
        routine_states.follow(self.database, self.routine_id, "active")

    @writer()
    def follow_completed(self) -> None:
        routine_states.follow(self.database, self.routine_id, "completed")


class CampaignWriters(Writers):
    lifecycle = CAMPAIGNS
    ended = ("stopped",)
    moves = {
        "pause": moves_to(("draft", "running", "completed"), "paused"),
        "resume": moves_to(("draft", "paused", "completed"), "running"),
        "stop": moves_to(("draft", "running", "paused", "completed"), "stopped"),
        "pause_for_safety": moves_to(("draft", "running", "completed"), "paused"),
        "stop_tasks": moves_to(("draft", "running", "paused", "completed"), "stopped"),
        "finish_if_done": moves_to(("draft", "running"), "completed"),
    }
    promises = (
        "declared",
        "own moves",
        "ended stays ended",
        "stale revision refused",
        "stopped refuses resume",
        "expired owner refused",
    )
    checked: ClassVar[Counter[str]]

    @initialize()
    def seed_campaign(self) -> None:
        message = sessions.add_message(
            self.database, self.session, sessions.Message("user", "Run campaign"), now=self.now
        )
        self.task = tasks.begin(
            self.database,
            session_id=self.session,
            message_id=message,
            instruction="Run campaign",
            trigger="chat",
            toolset="chat",
            owner="one",
            now=self.now,
        )
        plan = Plan(
            name="Q4 outreach",
            mode="draft",
            audience="CTOs",
            desired_count=10,
        )
        self.direction = checkpoints.revision(self.database, self.task)
        made = campaigns.create(self.database, self.task, plan, {}, self.direction, now=self.now)
        self.campaign_id = made.id
        self.ids.append(made.id)
        self.last_revision = made.revision

    def _current(self) -> tuple[str, int]:
        found = campaigns.find(self.database, self.campaign_id)
        assert found is not None
        return found.status, found.revision

    def _apply_control(self, action: str, stale: bool) -> None:
        status, rev = self._current()
        expected = rev - 1 if stale else rev
        if not tasks.owned(self.database, self.task, now=self.now):
            with suppress(ValueError):
                campaigns.control(
                    self.database,
                    self.task,
                    self.campaign_id,
                    expected,
                    action,
                    self.direction,
                    now=self.now,
                )
                raise AssertionError("expired owner was accepted")
            self.kept("expired owner refused")
            return
        if stale:
            with suppress(ValueError):
                campaigns.control(
                    self.database,
                    self.task,
                    self.campaign_id,
                    expected,
                    action,
                    self.direction,
                    now=self.now,
                )
                raise AssertionError("stale revision was accepted")
            self.kept("stale revision refused")
            return
        if status == "stopped" and action != "stop":
            with suppress(ValueError):
                campaigns.control(
                    self.database,
                    self.task,
                    self.campaign_id,
                    expected,
                    action,
                    self.direction,
                    now=self.now,
                )
                raise AssertionError("stopped campaign accepted non-stop action")
            self.kept("stopped refuses resume")
            return
        campaigns.control(
            self.database,
            self.task,
            self.campaign_id,
            expected,
            action,
            self.direction,
            now=self.now,
        )

    @writer()
    def renew_lease(self) -> None:
        tasks.heartbeat(self.database, "one", now=self.now, active_ids=frozenset({self.task.id}))

    @writer(stale=st.booleans())
    def pause(self, stale: bool) -> None:
        self._apply_control("pause", stale)

    @writer(stale=st.booleans())
    def resume(self, stale: bool) -> None:
        self._apply_control("resume", stale)

    @writer(stale=st.booleans())
    def stop(self, stale: bool) -> None:
        self._apply_control("stop", stale)

    @writer()
    def pause_for_safety(self) -> None:
        campaigns.pause_for_safety(self.database, self.campaign_id, self.task.id, now=self.now)

    @writer()
    def stop_tasks(self) -> None:
        campaigns.stop_tasks(self.database, [self.task.id], now=self.now)

    @writer()
    def finish_if_done(self) -> None:
        campaigns.finish_if_done(self.database, self.campaign_id, now=self.now)

    @invariant()
    def revision_never_decreases(self) -> None:
        _, rev = self._current()
        assert rev >= self.last_revision
        self.last_revision = rev


def test_allowances_written_in_random_order_stay_declared_and_keep_cap() -> None:
    in_random_order(AllowanceWriters)


def test_routine_states_written_in_random_order_stay_declared_and_keep_stop() -> None:
    in_random_order(RoutineStateWriters)


def test_campaigns_written_in_random_order_stay_declared_and_keep_stop() -> None:
    in_random_order(CampaignWriters)


def test_seeded_cases_profile_is_loaded() -> None:
    assert seeded_cases is not None
