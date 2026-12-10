"""Hypothesis stateful writer suites covering open items, wake-ups, mailboxes, jobs, and logins."""

from __future__ import annotations

import sqlite3
from collections import Counter
from contextlib import suppress
from typing import ClassVar, Literal

from hypothesis import strategies as st
from hypothesis.stateful import initialize, invariant

from atlas.store import (
    approvals,
    atlas_mailboxes,
    jobs,
    observations,
    open_item_health,
    open_items,
    research_runs,
    saved_login_rows,
    sessions,
    tasks,
)
from atlas.store.lifecycles import (
    ATLAS_MAILBOX_ORDERS,
    JOB_RUNS,
    OPEN_ITEMS,
    SAVED_LOGIN_ROWS,
)
from atlas.store.observations import Observation
from atlas.store.proactive_lifecycles import WAKE_UPS
from tests.store.test_lifecycle_writers import Writers, in_random_order, moves_to, writer


def seed_task(database: sqlite3.Connection, session_id: str, owner: str, now: float) -> tasks.Task:
    message = sessions.add_message(
        database, session_id, sessions.Message("user", "Lifecycle check"), now=now
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction="Lifecycle check",
        trigger="chat",
        toolset="chat",
        owner=owner,
        now=now,
    )


def create_card(
    database: sqlite3.Connection, session_id: str, tool_call_id: str, now: float
) -> approvals.Card:
    return approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=None,
        account="rowan@example.com",
        kind="email.send",
        payload={"to": ["a@example.com"], "subject": "Hi", "body": "Body"},
        summary="Email to a@example.com",
        now=now,
    )


class OpenItemWriters(Writers):
    """Drives OPEN_ITEMS and OPEN_ITEM_MONITORING across add, revision-fenced change, and reopen."""

    lifecycle = OPEN_ITEMS
    moves = {
        "change_item": (
            moves_to(("open",), "fulfilled")
            | moves_to(("open",), "dropped")
            | moves_to(("open",), "not_applicable")
        ),
        "reopen_item": moves_to(("fulfilled", "dropped", "not_applicable"), "open"),
    }
    promises = ("declared", "own moves", "revision monotonic")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.task_id = ""
        self.item_id: str | None = None
        self.last_revision = 0

    @initialize()
    def seed_task_row(self) -> None:
        self.task_id = seed_task(self.database, self.session, "e-1", self.now).id

    def _row(self) -> tuple[str, str, int] | None:
        if self.item_id is None:
            return None
        row = self.database.execute(
            "SELECT status, monitoring, revision FROM open_items WHERE id = ?", (self.item_id,)
        ).fetchone()
        return (str(row[0]), str(row[1]), int(row[2])) if row else None

    @writer()
    def add_item(self) -> None:
        if self.item_id is not None:
            return
        self.now += 1.0
        created = open_items.add(
            self.database,
            {
                "goal_key": "acme-follow-up",
                "text": "Follow up with Acme",
                "done_when": "Acme replies",
                "next": "Wait for reply",
                "waiting_on": "them",
                "people": ["Alice"],
            },
            evidence="user asked",
            task_id=self.task_id,
            now=self.now,
        )
        self.item_id = created.id
        self.ids.append(created.id)
        self.last_revision = created.revision

    @writer(
        resolution=st.sampled_from([None, "fulfilled", "dropped", "not_applicable"]),
        monitoring=st.sampled_from(["active", "paused", "stopped"]),
        stale=st.booleans(),
    )
    def change_item(self, resolution: str | None, monitoring: str, stale: bool) -> None:
        row = self._row()
        if row is None or self.item_id is None:
            return
        self.now += 1.0
        expected = max(0, row[2] - 1) if stale else row[2]
        payload: dict[str, object] = {"monitoring": monitoring}
        if monitoring != "active":
            payload["inactive_reason"] = "paused by test"
        with suppress(ValueError):
            result = open_items.change(
                self.database,
                self.item_id,
                expected,
                payload,
                evidence="checked",
                task_id=self.task_id,
                now=self.now,
                resolution=resolution,
            )
            if stale and expected != row[2]:
                assert result is None or result.revision >= row[2]

    @writer(status=st.sampled_from(["open", "done", "blocked"]))
    def replace_steps(self, status: Literal["open", "done", "blocked"]) -> None:
        if self.item_id is None:
            return
        self.now += 1.0
        open_item_health.replace_steps(
            self.database,
            self.item_id,
            [{"title": "Follow up step", "status": status}],
            now=self.now,
        )

    @writer()
    def reopen_item(self) -> None:
        if self.item_id is None:
            return
        self.now += 1.0
        with suppress(ValueError):
            open_items.reopen(
                self.database,
                self.item_id,
                {"next": "Follow up again"},
                evidence="reopened",
                task_id=self.task_id,
                now=self.now,
            )

    @invariant()
    def revision_never_decreases(self) -> None:
        row = self._row()
        if row is not None:
            assert row[2] >= self.last_revision
            self.last_revision = row[2]
            self.kept("revision monotonic")


class WakeUpWriters(Writers):
    """Drives WAKE_UPS (proactive_observations.stage) across receive, wait, hold, admit, cancel."""

    lifecycle = WAKE_UPS
    ended = ("cancelled",)
    moves = {
        "wait_obs": moves_to(("pending",), "waiting"),
        "hold_obs": moves_to(("pending", "waiting"), "held"),
        "admit_obs": moves_to(("pending", "waiting", "held"), "admitted"),
        "take_over_obs": moves_to(("pending", "waiting", "held"), "admitted"),
        "cancel_obs": moves_to(("pending", "waiting", "held"), "cancelled"),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.task_id = ""
        self.task_id_2 = ""
        self.obs: Observation | None = None
        self.receipt_id: str | None = None

    @initialize()
    def seed_tasks(self) -> None:
        self.task_id = seed_task(self.database, self.session, "e-1", self.now).id
        self.task_id_2 = seed_task(self.database, self.session, "e-2", self.now).id

    @writer()
    def receive_obs(self) -> None:
        if self.receipt_id is not None:
            return
        self.now += 1.0
        self.obs = Observation(
            source="mail.changed",
            connection_id="conn-1",
            resource="msg-1",
            version="v1",
            occurred_at=self.now,
            context={},
        )
        receipt = observations.receive(self.database, self.obs, self.now)
        self.receipt_id = receipt.id
        self.ids.append(receipt.id)

    @writer()
    def wait_obs(self) -> None:
        if self.obs is None:
            return
        self.now += 1.0
        observations.waiting(self.database, self.obs, why="busy", now=self.now)

    @writer()
    def hold_obs(self) -> None:
        if self.receipt_id is None:
            return
        observations.hold(self.database, self.receipt_id, [("item-1", 1)])

    @writer()
    def admit_obs(self) -> None:
        if self.receipt_id is None:
            return
        observations.admit(self.database, self.receipt_id, self.task_id)

    @writer()
    def take_over_obs(self) -> None:
        if self.receipt_id is None:
            return
        observations.taken_over(self.database, self.receipt_id, self.task_id_2)

    @writer()
    def cancel_obs(self) -> None:
        if self.obs is None:
            return
        observations.cancel(self.database, self.obs, why="not relevant")


class MailboxWriters(Writers):
    """Drives ATLAS_MAILBOX_ORDERS and ATLAS_MAILBOXES across placement, recovery, and teardown."""

    lifecycle = ATLAS_MAILBOX_ORDERS
    ended = ("placed", "failed")
    moves = {
        "place_order": moves_to(("asking", "unknown"), "placed"),
        "fail_order": moves_to(("asking", "unknown"), "failed"),
        "unknown_order": moves_to(("asking",), "unknown"),
        "ask_again_order": moves_to(("unknown",), "asking"),
        "settle_interrupted": moves_to(("asking",), "unknown"),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.order_id: str | None = None
        self.addresses: list[str] = []

    @writer(recovered=st.booleans())
    def start_order(self, recovered: bool) -> None:
        if self.order_id is not None:
            return
        self.now += 1.0
        if recovered:
            atlas_mailboxes.recovered(
                self.database,
                "quote-1",
                connection_id="conn-mail",
                domains=["acme.test"],
                months=1,
                lines=[{"address": "hi@acme.test"}],
                at=self.now,
            )
            order = atlas_mailboxes.order_of(self.database, "quote-1")
        else:
            order = atlas_mailboxes.begin(
                self.database,
                "quote-1",
                connection_id="conn-mail",
                domains=["acme.test"],
                months=1,
                lines=[{"address": "hi@acme.test"}],
                at=self.now,
            )
        assert order is not None
        self.order_id = order.id
        self.ids.append(order.id)

    @writer()
    def place_order(self) -> None:
        if self.order_id is None:
            return
        self.now += 1.0
        atlas_mailboxes.placed(
            self.database,
            self.order_id,
            [("hi@acme.test", "mb-1")],
            ends_at=self.now + 86400.0,
            mailboxes_charged=1,
            domains_charged=1,
            look_at=self.now + 60.0,
        )
        self.addresses = ["hi@acme.test"]

    @writer()
    def fail_order(self) -> None:
        if self.order_id is None:
            return
        atlas_mailboxes.failed(self.database, self.order_id, "declined")

    @writer()
    def unknown_order(self) -> None:
        if self.order_id is None:
            return
        self.now += 1.0
        atlas_mailboxes.unknown(self.database, self.order_id, look_at=self.now + 30.0)

    @writer()
    def ask_again_order(self) -> None:
        if self.order_id is None:
            return
        atlas_mailboxes.ask_again(self.database, self.order_id)

    @writer()
    def settle_interrupted(self) -> None:
        self.now += 1.0
        atlas_mailboxes.settle_interrupted(self.database, look_at=self.now + 30.0)

    @writer()
    def mark_ready(self) -> None:
        if not self.addresses:
            return
        atlas_mailboxes.ready(self.database, self.addresses)

    @writer()
    def begin_ending(self) -> None:
        if self.order_id is None:
            return
        atlas_mailboxes.ending(self.database, self.order_id)

    @writer()
    def finish_ended(self) -> None:
        if not self.addresses:
            return
        atlas_mailboxes.ended(self.database, self.addresses)


class JobRunWriters(Writers):
    """Drives JOB_RUNS across add, claim, lease renewal, success, failure, release, and cut-off."""

    lifecycle = JOB_RUNS
    ended = ("ok", "failed", "cut_off")
    moves = {
        "claim_job": moves_to(("running",), "cut_off"),
        "succeed_job": moves_to(("running",), "ok"),
        "fail_job": moves_to(("running",), "failed") | moves_to(("running",), "cut_off"),
        "let_go_job": moves_to(("running",), "cut_off"),
        "cut_off_job": moves_to(("running",), "cut_off"),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.job_added = False
        self.claim: jobs.Claim | None = None

    @writer()
    def add_job(self) -> None:
        if self.job_added:
            return
        jobs.add_job(self.database, "job-1", "poll", every_seconds=10.0, next_run_at=self.now)
        self.job_added = True

    @writer()
    def claim_job(self) -> None:
        self.now += 15.0
        claimed = jobs.claim_due_job(self.database, now=self.now, leases={"poll": 60.0})
        if claimed is not None:
            self.claim = claimed
            self.ids.append(str(claimed.run_id))

    @writer()
    def renew_job(self) -> None:
        if self.claim is None:
            return
        jobs.renew_lease(self.database, self.claim, until=self.now + 60.0)

    @writer()
    def succeed_job(self) -> None:
        if self.claim is None:
            return
        self.now += 1.0
        jobs.record_success(self.database, self.claim, now=self.now, summary={"checked": 1})
        self.claim = None

    @writer(cut_off=st.booleans())
    def fail_job(self, cut_off: bool) -> None:
        if self.claim is None:
            return
        self.now += 1.0
        jobs.record_failure(self.database, self.claim, now=self.now, error="boom", cut_off=cut_off)
        self.claim = None

    @writer()
    def let_go_job(self) -> None:
        if self.claim is None:
            return
        self.now += 1.0
        jobs.let_go(self.database, self.claim, now=self.now)
        self.claim = None

    @writer()
    def cut_off_job(self) -> None:
        if not self.job_added:
            return
        self.now += 1.0
        jobs.cut_off_run(self.database, "job-1", now=self.now, error="shutdown")
        self.claim = None


class SavedLoginAndResearchWriters(Writers):
    """Drives SAVED_LOGIN_ROWS and RESEARCH_RUNS across creation, claims, settlement, cut-off."""

    lifecycle = SAVED_LOGIN_ROWS
    ended = ("filled", "failed", "declined", "ended")
    moves = {
        "claim_login": moves_to(("asking",), "filling"),
        "settle_login": (
            moves_to(("asking",), "declined")
            | moves_to(("asking",), "ended")
            | moves_to(("filling",), "filled")
            | moves_to(("filling",), "failed")
        ),
        "cut_off_logins": moves_to(("filling",), "failed"),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.login_row_id: str | None = None
        self.approval_id: str | None = None

    @writer(ask_first=st.booleans())
    def start_login(self, ask_first: bool) -> None:
        if self.login_row_id is not None:
            return
        self.now += 1.0
        if ask_first:
            row = saved_login_rows.ask(
                self.database,
                session_id=self.session,
                tool_call_id="tc-login",
                task_id=None,
                vault_entry="ve-1",
                origin="https://app.example.com",
                title="Example",
                saved_for=["app.example.com"],
                fields=[{"kind": "username"}],
                now=self.now,
            )
        else:
            row = saved_login_rows.start(
                self.database,
                session_id=self.session,
                tool_call_id="tc-login",
                task_id=None,
                source="vault",
                vault_entry="ve-1",
                origin="https://app.example.com",
                title="Example",
                now=self.now,
            )
        self.login_row_id = row.id
        self.ids.append(row.id)

    @writer()
    def claim_login(self) -> None:
        if self.login_row_id is None:
            return
        saved_login_rows.claim(self.database, self.login_row_id)

    @writer(state=st.sampled_from(["filled", "failed", "declined", "ended"]))
    def settle_login(self, state: Literal["filled", "failed", "declined", "ended"]) -> None:
        if self.login_row_id is None:
            return
        self.now += 1.0
        saved_login_rows.settle(self.database, self.login_row_id, state, self.now)

    @writer()
    def cut_off_logins(self) -> None:
        self.now += 1.0
        saved_login_rows.fail_cut_off(self.database, self.now)

    @writer()
    def begin_research(self) -> None:
        if self.approval_id is not None:
            return
        self.now += 1.0
        card = create_card(self.database, self.session, "tc-research", self.now)
        self.approval_id = card.id
        research_runs.begin_research(
            self.database,
            card.id,
            list_id="list-1",
            question="Revenue?",
            function_id="fn-1",
            balance_before=10.0,
            runs=[[{"name": "Acme"}]],
            now=self.now,
        )

    @writer(
        status=st.sampled_from(["starting", "running", "done", "refused", "unknown", "not_run"])
    )
    def record_research(
        self, status: Literal["starting", "running", "done", "refused", "unknown", "not_run"]
    ) -> None:
        if self.approval_id is None:
            return
        self.now += 1.0
        research_runs.record_run(
            self.database,
            self.approval_id,
            1,
            status,
            run_id="r-1",
            started_at=self.now,
        )


def test_open_item_writers_follow_lifecycle() -> None:
    in_random_order(OpenItemWriters)


def test_wake_up_writers_follow_lifecycle() -> None:
    in_random_order(WakeUpWriters)


def test_mailbox_writers_follow_lifecycle() -> None:
    in_random_order(MailboxWriters)


def test_job_run_writers_follow_lifecycle() -> None:
    in_random_order(JobRunWriters)


def test_saved_login_and_research_writers_follow_lifecycle() -> None:
    in_random_order(SavedLoginAndResearchWriters)
