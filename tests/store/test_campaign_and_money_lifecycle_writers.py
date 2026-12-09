"""Hypothesis stateful writer suites covering FINANCIAL_CARDS and campaign lifecycles."""

from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import suppress
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar, Literal

import httpx
from hypothesis import strategies as st
from hypothesis.stateful import initialize

from atlas.campaign_types import Plan
from atlas.connections import campaign_controls
from atlas.connections.reach import Using
from atlas.integrations import instantly, tokens
from atlas.integrations.providers import Provider, Providers
from atlas.store import (
    approvals,
    campaign_cards,
    campaign_crm,
    campaign_events,
    campaign_messages,
    campaign_operations,
    campaign_providers,
    campaigns,
    checkpoints,
    connections,
    financial,
    financial_corrections,
    financial_forget,
    tasks,
)
from atlas.store.campaign_lifecycles import (
    CAMPAIGN_CONTROLS,
    CAMPAIGN_OPERATIONS,
    CampaignOperationStatus,
)
from atlas.store.financial_models import AmountInputs, Assessment, BenefitIdentity, Evidence
from atlas.store.money_lifecycles import FINANCIAL_CARDS
from tests.store.test_lifecycle_writers import Writers, in_random_order, moves_to, writer
from tests.store.test_remaining_lifecycle_writers import seed_task

_CARD_BODY = "order-7 pays 800 USD; direct costs 50 USD."
_CRM_STATUSES: tuple[CampaignOperationStatus, ...] = (
    "started",
    "completed",
    "failed",
    "uncertain",
    "waiting",
)


def _financial_assessment() -> Assessment:
    return Assessment(
        category="grow",
        reason="Order 7 brings new net revenue.",
        goal="Close order 7.",
        success_condition="Payment for order 7 arrives.",
        evidence=[Evidence(source="card", quote=_CARD_BODY)],
        identity=BenefitIdentity(source="card", resource="order-7", scope="order"),
        amount=AmountInputs(unit_amount=Decimal(800), direct_cost=Decimal(50), currency="USD"),
    )


async def _no_wait(_seconds: float) -> None:
    return None


class FinancialCardWriters(Writers):
    """Drives FINANCIAL_CARDS through start, submit, fail, ignore/show, forget, correct, revise."""

    lifecycle = FINANCIAL_CARDS
    ended = ("stopped", "blocked")
    moves = {
        "start": moves_to(("pending", "retry"), "researching", "stopped", "ignored"),
        "submit": moves_to(("researching",), "assessed"),
        "fail": moves_to(("researching",), "retry", "blocked", "stopped"),
        "never_shown": moves_to(("pending", "retry"), "ignored"),
        "results_shown": moves_to(("ignored",), "pending"),
        "profile_changed": moves_to(("researching",), "pending"),
        "forget_all": moves_to(("researching",), "pending"),
        "correct": moves_to(("pending", "retry", "ignored"), "assessed"),
        "revise_card": moves_to(("retry", "researching", "assessed", "ignored"), "pending"),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.task_id = ""
        self.card_id = ""
        self.card_key = ""
        self.active_session: str | None = None
        self.attempt_no = 0
        self.revision_no = 0

    @initialize()
    def seed_card(self) -> None:
        self.task_id = seed_task(self.database, self.session, "e-fin", self.now).id
        card = approvals.create_card(
            self.database,
            session_id=self.session,
            tool_call_id="fin-call-1",
            kind="email.send",
            summary="Send order-7 quote",
            payload={"to": ["buyer@example.com"], "subject": "Order 7", "body": _CARD_BODY},
            account="user@acme.com",
            connection_id=None,
            now=self.now,
        )
        self.card_id = card.id
        self.card_key = f"approval:{card.id}"
        self.ids.append(self.card_key)

    @writer()
    def start(self) -> None:
        self.now += 1.0
        req = financial.request(self.database, self.card_key)
        if req is None:
            return
        self.attempt_no += 1
        sid = f"fin-sess-{self.attempt_no}"
        if financial.start(self.database, self.card_key, int(req["revision"]), sid, self.now):
            self.active_session = sid
            financial.bind_profile(self.database, sid, "fp-1")

    @writer()
    def submit(self) -> None:
        if self.active_session is None:
            return
        self.now += 1.0
        with suppress(ValueError):
            financial.submit(self.database, self.active_session, _financial_assessment(), self.now)

    @writer()
    def fail(self) -> None:
        if self.active_session is None:
            return
        self.now += 1.0
        financial.fail(self.database, self.active_session, "transient timeout", self.now)

    @writer()
    def never_shown(self) -> None:
        financial.never_shown(self.database, self.card_id)

    @writer()
    def results_shown(self) -> None:
        self.now += 1.0
        financial.results_shown(self.database, [self.card_id], self.now)

    @writer()
    def profile_changed(self) -> None:
        if self.active_session is None:
            return
        with suppress(ValueError):
            financial.check_profile(self.database, self.active_session, "fp-2")

    @writer()
    def forget_all(self) -> None:
        financial_forget.forget_all(self.database)

    @writer()
    def correct(self) -> None:
        self.now += 1.0
        financial_corrections.say(self.database, self.card_key, 90_000, "USD", "grow", self.now)

    @writer()
    def revise_card(self) -> None:
        self.revision_no += 1
        approvals.revise(
            self.database,
            self.card_id,
            {
                "to": ["buyer@example.com"],
                "subject": f"Order 7 v{self.revision_no}",
                "body": _CARD_BODY,
            },
            summary=f"Send order-7 quote v{self.revision_no}",
        )

    @writer()
    def stop_task(self) -> None:
        self.now += 1.0
        tasks.stop(self.database, self.task_id, now=self.now)


class CampaignOperationWriters(Writers):
    """Drives CAMPAIGN_OPERATIONS and CAMPAIGN_CRM_EVENTS."""

    lifecycle = CAMPAIGN_OPERATIONS
    ended = ("completed",)
    moves = {
        "finish_op": moves_to(("started",), "completed", "failed", "uncertain", "waiting"),
        "settle_card": moves_to(
            ("started", "waiting", "uncertain", "failed"), "completed", "failed", "uncertain"
        ),
        "reconcile_contact": moves_to(("started", "failed", "uncertain"), "completed"),
    }
    promises = ("declared", "own moves", "ended stays ended", "crm event marked")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.task: tasks.Task | None = None
        self.campaign_id = ""
        self.direction: str | None = None
        self.conn_id = ""
        self.event_id = ""
        self.op_seq = 0
        self.bound_cards: dict[str, str] = {}

    @initialize()
    def seed_campaign(self) -> None:
        self.task = seed_task(self.database, self.session, "e-cop", self.now)
        self.direction = checkpoints.revision(self.database, self.task)
        plan = Plan(name="Q4", mode="draft", audience="CTOs", desired_count=5)
        made = campaigns.create(self.database, self.task, plan, {}, self.direction, now=self.now)
        self.campaign_id = made.id
        conn = connections.save_connection(
            self.database,
            provider="google",
            address="user@acme.com",
            name="User",
            scopes=(),
            now=self.now,
        )
        self.conn_id = conn.id
        first = campaign_operations.begin(
            self.database,
            made,
            self.task,
            self.direction,
            "SendEmail",
            {"step": "seed"},
            ("send",),
            now=self.now,
        )
        op_id = str(first["operation_id"])
        self.ids.append(op_id)
        campaign_messages.reserve(
            self.database,
            self.campaign_id,
            "lead@example.com",
            "intro",
            "p-1",
            op_id,
            self.conn_id,
            now=self.now,
        )
        campaign_events.record(
            self.database,
            campaign_id=self.campaign_id,
            operation_id=op_id,
            connection_id=self.conn_id,
            external_id="ext-1",
            kind="sent",
            thread_id="thr-1",
            occurred_at="2026-01-01T00:00:00Z",
            evidence={"ok": True},
            now=self.now,
        )
        self.event_id = str(campaign_events.list_events(self.database, self.campaign_id)[0]["id"])

    def _keep_alive(self) -> tasks.Task:
        assert self.task is not None
        tasks.heartbeat(self.database, "one", now=self.now, active_ids=frozenset({self.task.id}))
        return self.task

    @writer()
    def begin_op(self) -> None:
        self.now += 1.0
        task = self._keep_alive()
        camp = campaigns.find(self.database, self.campaign_id)
        if camp is None:
            return
        self.op_seq += 1
        with suppress(ValueError):
            receipt = campaign_operations.begin(
                self.database,
                camp,
                task,
                self.direction,
                "SendEmail",
                {"seq": self.op_seq},
                ("send",),
                now=self.now,
            )
            op_id = str(receipt["operation_id"])
            if op_id not in self.ids:
                self.ids.append(op_id)

    @writer(
        pick=st.integers(min_value=0, max_value=15),
        kind=st.sampled_from(["ok", "error", "uncertain", "waiting"]),
    )
    def finish_op(self, pick: int, kind: str) -> None:
        if not self.ids:
            return
        self.now += 1.0
        op_id = self.ids[pick % len(self.ids)]
        payloads: dict[str, dict[str, Any]] = {
            "ok": {"ok": True},
            "error": {"error": "refused"},
            "uncertain": {"uncertain": True, "error": "timeout"},
            "waiting": {"approval_id": "a-wait", "executed": False},
        }
        campaign_operations.finish(self.database, op_id, payloads[kind], now=self.now)

    @writer(
        pick=st.integers(min_value=0, max_value=15),
        ending=st.sampled_from(["sent", "failed", "unknown"]),
    )
    def settle_card(self, pick: int, ending: Literal["sent", "failed", "unknown"]) -> None:
        if not self.ids or self.task is None:
            return
        self.now += 1.0
        op_id = self.ids[pick % len(self.ids)]
        card_id = self.bound_cards.get(op_id)
        if card_id is None:
            card = approvals.create_card(
                self.database,
                session_id=self.session,
                tool_call_id=op_id,
                kind="email.send",
                summary="Send campaign email",
                payload={"to": ["lead@example.com"], "subject": "Hi", "body": "Hello"},
                account="user@acme.com",
                connection_id=self.conn_id,
                now=self.now,
            )
            campaign_cards.bind(self.database, card.id, self.task.id)
            card_id = card.id
            self.bound_cards[op_id] = card_id
        found = approvals.find_card(self.database, card_id)
        if found and found.status == "pending":
            approvals.start_sending(
                self.database,
                card_id,
                found.payload,
                now=self.now,
                by="pressed",
                expected_revision=found.content_revision,
            )
            approvals.finish(
                self.database,
                card_id,
                ending,
                result_id="res-1" if ending == "sent" else None,
                problem="err" if ending != "sent" else None,
            )
        campaign_operations.settle_card(self.database, card_id, now=self.now)

    @writer(retry_failed=st.booleans())
    def claim_contact(self, retry_failed: bool) -> None:
        self.now += 1.0
        task = self._keep_alive()
        camp = campaigns.find(self.database, self.campaign_id)
        if camp is None:
            return
        with suppress(ValueError):
            receipt = campaign_crm.claim_contact(
                self.database,
                camp,
                task,
                self.direction,
                {"email": "lead@example.com", "name": "Lead"},
                self.conn_id,
                now=self.now,
                retry_failed=retry_failed,
            )
            op_id = str(receipt["operation_id"])
            if op_id not in self.ids:
                self.ids.append(op_id)

    @writer(pick=st.integers(min_value=0, max_value=15), expired=st.booleans())
    def reconcile_contact(self, pick: int, expired: bool) -> None:
        if not self.ids:
            return
        self.now += 400.0 if expired else 1.0
        op_id = self.ids[pick % len(self.ids)]
        campaign_crm.reconcile_contact(self.database, op_id, {"id": "crm-1"}, now=self.now)

    @writer(status=st.sampled_from(_CRM_STATUSES))
    def mark_crm_event(self, status: CampaignOperationStatus) -> None:
        self.now += 1.0
        campaign_crm.mark(
            self.database,
            self.event_id,
            self.conn_id,
            "lead@example.com",
            {"operation_id": self.ids[0], "status": status},
            now=self.now,
        )
        self.kept("crm event marked")


class CampaignControlWriters(Writers):
    """Drives CAMPAIGN_CONTROLS via campaign_controls.pause over MockTransport responses."""

    lifecycle = CAMPAIGN_CONTROLS
    ended = ("completed",)
    moves = {
        "pause_provider": moves_to(("started",), "completed", "failed", "uncertain"),
    }
    promises = ("declared", "own moves", "ended stays ended", "completed pause is reused")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.campaign_id = ""
        self.conn_id = ""
        self.completed_once = False

    @initialize()
    def seed_provider_campaign(self) -> None:
        task = seed_task(self.database, self.session, "e-ctrl", self.now)
        direction = checkpoints.revision(self.database, task)
        plan = Plan(name="Q4 Inst", mode="draft", audience="CTOs", desired_count=5)
        camp = campaigns.create(self.database, task, plan, {}, direction, now=self.now)
        self.campaign_id = camp.id
        self.ids.append(camp.id)
        conn = connections.save_connection(
            self.database,
            provider="instantly",
            address="sales@acme.com",
            name="Instantly",
            scopes=(),
            now=self.now,
        )
        self.conn_id = conn.id
        tokens.save_key(conn.id, "test-instantly-key")
        prep_op = campaign_operations.begin(
            self.database,
            camp,
            task,
            direction,
            "SendEmail",
            {"step": "prep"},
            ("send",),
            now=self.now,
        )["operation_id"]
        launch_op = campaign_operations.begin(
            self.database,
            camp,
            task,
            direction,
            "SendEmail",
            {"step": "launch"},
            ("send",),
            now=self.now,
        )["operation_id"]
        campaign_providers.bind(
            self.database, camp.id, conn.id, "ext-camp-1", str(prep_op), camp.revision, {}, []
        )
        campaign_providers.launched(self.database, camp.id, "ext-camp-1", str(launch_op))
        campaigns.control(
            self.database, task, camp.id, camp.revision, "pause", direction, now=self.now
        )

    @writer(outcome=st.sampled_from(["ok", "bad_request", "network"]))
    def pause_provider(self, outcome: Literal["ok", "bad_request", "network"]) -> None:
        self.now += 1.0

        def _respond(request: httpx.Request) -> httpx.Response:
            if outcome == "ok":
                return httpx.Response(200, json={"status": "paused"})
            if outcome == "bad_request":
                return httpx.Response(400, json={"error": "bad request"})
            raise httpx.ConnectError("network down", request=request)

        now_dt = datetime.fromtimestamp(self.now, UTC)

        async def _run() -> dict[str, object] | None:
            async with httpx.AsyncClient(transport=httpx.MockTransport(_respond)) as client:
                providers = Providers(
                    Provider(instantly.instantly_app(), client),
                    wait=_no_wait,
                )
                using = Using(self.database, providers, lambda: now_dt)
                return await campaign_controls.pause(self.campaign_id, using)

        res = asyncio.run(_run())
        assert res is not None
        if self.completed_once:
            assert res.get("reused") is True
            assert res.get("status") == "completed"
            self.kept("completed pause is reused")
        if res.get("status") == "completed":
            self.completed_once = True


def test_financial_cards_written_in_random_order_stay_declared() -> None:
    in_random_order(FinancialCardWriters)


def test_campaign_operations_and_crm_events_stay_declared() -> None:
    in_random_order(CampaignOperationWriters)


def test_campaign_controls_stay_declared_and_reuse_completed() -> None:
    in_random_order(CampaignControlWriters)
