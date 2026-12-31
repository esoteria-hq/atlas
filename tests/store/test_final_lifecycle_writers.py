"""Hypothesis stateful writer suites for secure forms, card areas, compaction, and controls."""

from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any, ClassVar, Literal, cast

from hypothesis import strategies as st
from hypothesis.stateful import initialize

from atlas.harness.compression import Compressor
from atlas.harness.openai_transport import ModelError, ModelReply, OpenAITransport
from atlas.secure_form_fields import FormField, FormRequest, FormTarget
from atlas.store import (
    approvals,
    chat_areas,
    model_setup_cards,
    onepassword_broker,
    routine_states,
    routines,
    secure_forms,
    sessions,
    work_area_rules,
)
from atlas.store.campaign_lifecycles import CAMPAIGN_CRM_EVENTS
from atlas.store.chat_lifecycles import (
    CARD_WORK_AREAS,
    COMPACTION_ATTEMPTS,
    DEMONSTRATIONS,
    ONEPASSWORD_LOGIN_REQUESTS,
    SECRET_REQUESTS,
    TEAMMATE_OUTCOME_CARDS,
    WORK_AREAS,
)
from atlas.store.lifecycles import (
    CONNECTIONS,
    COORDINATOR_REPORTS,
    DECLARED,
    MODEL_SETUP_CARDS,
    OPEN_ITEM_MONITORING,
    OPEN_ITEM_STEPS,
    RESEARCH_RUNS,
    ROLODEX_NOTES,
    ROUND_SLOTS,
    ROUTINE_CONTROLS,
    RUNS,
    SECURE_FORMS,
    SENT_MESSAGES,
    TASK_STEPS,
    TRACE_CALLS,
    WRITE_UP_PARTS,
    SecureFormState,
)
from atlas.store.proactive_lifecycles import FAILED_YESES
from atlas.work_areas import WorkArea
from tests.store.test_campaign_and_money_lifecycle_writers import (
    CampaignControlWriters,
    CampaignOperationWriters,
    FinancialCardWriters,
)
from tests.store.test_commerce_lifecycle_writers import (
    CommerceWatchWriters,
    ShoppingCartItemWriters,
)
from tests.store.test_lifecycle_writers import (
    CardWriters,
    TaskWriters,
    Writers,
    in_random_order,
    moves_to,
    writer,
)
from tests.store.test_more_lifecycle_writers import (
    AllowanceWriters,
    CampaignWriters,
    RoutineStateWriters,
)
from tests.store.test_remaining_lifecycle_writers import (
    JobRunWriters,
    OpenItemWriters,
    SavedLoginAndResearchWriters,
    WakeUpWriters,
    create_card,
    seed_task,
)
from tests.store.test_teammate_outcome_lifecycle_writers import TeammateOutcomeWriters
from tests.store.test_terminal_lifecycle_writers import (
    RecordingDemoConnectionWriters,
    TerminalLifecycleWriters,
)

_AREAS: tuple[WorkArea, ...] = ("make", "sales", "marketing", "finance", "operations")


class SecureFormAndCardAreaWriters(Writers):
    """Drives SECURE_FORMS and CARD_WORK_AREAS."""

    lifecycle = SECURE_FORMS
    ended = ("filled", "declined", "on_screen", "ended")
    moves = {
        "settle_form": moves_to(("waiting",), "filled", "declined", "on_screen", "ended"),
    }
    promises = (
        "declared",
        "own moves",
        "ended stays ended",
        "submission claim blocks double claim",
        "card area set once",
    )
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.task_id = ""
        self.form_seq = 0
        self.card_id = ""
        self.first_card_area: WorkArea | None = None

    @initialize()
    def seed_work(self) -> None:
        self.task_id = seed_task(self.database, self.session, "e-sf", self.now).id
        self.card_id = create_card(self.database, self.session, "sf-card-1", self.now).id
        self.ask_form()

    @writer()
    def ask_form(self) -> None:
        if len(self.ids) >= 3:
            return
        self.now += 1.0
        self.form_seq += 1
        req = FormRequest(
            origin="https://example.com",
            reason="Sign in to account",
            fields=[
                FormField(
                    id="password",
                    label="Password",
                    kind="password",
                    target=FormTarget(label="Password"),
                )
            ],
        )
        form = secure_forms.ask(
            self.database,
            req,
            session_id=self.session,
            tool_call_id=f"sf-call-{self.form_seq}",
            task_id=self.task_id,
            now=self.now,
        )
        if form.id not in self.ids:
            self.ids.append(form.id)

    @writer(pick=st.integers(min_value=0, max_value=9))
    def begin_submission(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        form_id = self.ids[pick % len(self.ids)]
        before = secure_forms.find(self.database, form_id)
        claimed = secure_forms.begin_submission(self.database, form_id, now=self.now)
        if before and before.state == "waiting" and before.submission_started_at is not None:
            assert not claimed
            self.kept("submission claim blocks double claim")

    @writer(pick=st.integers(min_value=0, max_value=9))
    def refuse_submission(self, pick: int) -> None:
        if not self.ids:
            return
        form_id = self.ids[pick % len(self.ids)]
        secure_forms.submission_refused(self.database, form_id)

    @writer(
        pick=st.integers(min_value=0, max_value=9),
        state=st.sampled_from(["filled", "declined", "on_screen", "ended"]),
    )
    def settle_form(self, pick: int, state: SecureFormState) -> None:
        if not self.ids:
            return
        self.now += 1.0
        form_id = self.ids[pick % len(self.ids)]
        secure_forms.settle(self.database, form_id, state, self.now)

    @writer(area=st.sampled_from(_AREAS))
    def place_card_area(self, area: WorkArea) -> None:
        chat_areas.started_from(self.database, self.session, area=area, starter=None)
        card = approvals.find_card(self.database, self.card_id)
        assert card is not None
        work_area_rules.card_made(self.database, card)
        row = self.database.execute(
            "SELECT area FROM approvals WHERE id=?", (self.card_id,)
        ).fetchone()
        assert row is not None and row[0] is not None
        if self.first_card_area is None:
            self.first_card_area = cast(WorkArea, row[0])
        else:
            assert row[0] == self.first_card_area
            self.kept("card area set once")


class _FakeCompressionTransport:
    model = "gpt-test"

    def __init__(self) -> None:
        self.mode: Literal["ok", "empty", "fail", "stale"] = "ok"
        self.on_stale: Any = None

    def usable_tokens(self, _answer: int, _headroom: int) -> int:
        return 100_000

    async def reply(self, _request: Any) -> ModelReply:
        if self.mode == "fail":
            raise ModelError("summary failed", retryable=False)
        if self.mode == "empty":
            return ModelReply(model=self.model, text="")
        if self.mode == "stale" and self.on_stale is not None:
            self.on_stale()
        return ModelReply(model=self.model, text="Concise session summary.")


class CompactionWriters(Writers):
    """Drives COMPACTION_ATTEMPTS through real Compressor.compress outcomes."""

    lifecycle = COMPACTION_ATTEMPTS
    ended = ()
    moves = {
        "run_compress": (
            moves_to(("started",), "failed", "summarized", "rejected", "pruned")
            | moves_to(("failed",), "started", "rejected", "pruned")
            | moves_to(("summarized",), "applied", "stale", "started", "rejected", "pruned")
            | moves_to(("applied", "stale", "rejected", "pruned"), "started", "rejected", "pruned")
        ),
    }
    promises = ("declared", "own moves")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.transport = _FakeCompressionTransport()
        self.compressor: Compressor | None = None

    def _seed_messages(self) -> None:
        for i in range(6):
            self.now += 1.0
            sessions.add_message(
                self.database,
                self.session,
                sessions.Message("user", f"Turn {i}: " + ("x" * 20_000)),
                now=self.now,
            )

    @initialize()
    def seed_compaction(self) -> None:
        self._seed_messages()
        self.compressor = Compressor(
            self.database,
            cast(OpenAITransport, self.transport),
            threshold_tokens=100,
            effort="low",
            clock=lambda: datetime.fromtimestamp(self.now, UTC),
            rebuild_prompt=lambda _sid: "System prompt",
        )

    @writer(mode=st.sampled_from(["ok", "empty", "fail", "stale"]))
    def run_compress(self, mode: Literal["ok", "empty", "fail", "stale"]) -> None:
        assert self.compressor is not None
        self.now += 1.0
        plan = self.compressor.plan(self.session, overflowed=True)
        if plan is None:
            self._seed_messages()
            plan = self.compressor.plan(self.session, overflowed=True)
        if plan is None:
            return
        self.transport.mode = mode

        def _insert_competing_summary() -> None:
            sessions.add_message(
                self.database,
                self.session,
                sessions.Message("user", "Competing summary", summary=True),
                now=self.now,
            )

        self.transport.on_stale = _insert_competing_summary
        with suppress(ModelError):
            asyncio.run(self.compressor.compress(self.session, plan))
        rows = self.database.execute("SELECT boundary FROM compaction_attempts").fetchall()
        for (boundary,) in rows:
            if boundary not in self.ids:
                self.ids.append(boundary)


class RoutineControlWriters(Writers):
    """Drives ROUTINE_CONTROLS directly, verifying Pause never loosens Stop."""

    lifecycle = ROUTINE_CONTROLS
    ended = ("stopped",)
    moves = {
        "stop": moves_to(("paused",), "stopped"),
        "hold_stop": moves_to(("paused",), "stopped"),
        "fence_stop": moves_to(("paused",), "stopped"),
        "follow": moves_to(("paused",), "stopped"),
    }
    promises = ("declared", "own moves", "ended stays ended", "pause never loosens stop")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.routine_id = ""

    @initialize()
    def seed_routine(self) -> None:
        routine = routines.save(
            self.database,
            routine_id=None,
            name="check inbox",
            instruction="Check inbox",
            schedule="0 * * * *",
            timezone="UTC",
            enabled=True,
            next_at=self.now + 60.0,
            now=self.now,
        )
        self.routine_id = routine.id
        self.ids.append(routine.id)

    def _state(self) -> str | None:
        row = self.database.execute(
            "SELECT state FROM routine_controls WHERE routine_id=?", (self.routine_id,)
        ).fetchone()
        return str(row[0]) if row else None

    @writer()
    def pause(self) -> None:
        was = self._state()
        ok = routine_states.pause(self.database, self.routine_id)
        if was == "stopped":
            assert not ok
            assert self._state() == "stopped"
            self.kept("pause never loosens stop")

    @writer()
    def stop(self) -> None:
        routine_states.stop(self.database, self.routine_id)

    @writer()
    def fence_pause(self) -> None:
        was = self._state()
        got = routine_states.fence(self.database, self.routine_id, "paused")
        if was == "stopped":
            assert got == "stopped"
            self.kept("pause never loosens stop")

    @writer()
    def fence_stop(self) -> None:
        routine_states.fence(self.database, self.routine_id, "stopped")

    @writer()
    def hold_pause(self) -> None:
        was = self._state()
        routine_states.hold(self.database, self.routine_id, "paused")
        if was == "stopped":
            assert self._state() == "stopped"
            self.kept("pause never loosens stop")

    @writer()
    def hold_stop(self) -> None:
        routine_states.hold(self.database, self.routine_id, "stopped")

    @writer()
    def lift_pause(self) -> None:
        was = self._state()
        routine_states.lift_pause(self.database, self.routine_id)
        if was == "stopped":
            assert self._state() == "stopped"
            self.kept("pause never loosens stop")

    @writer()
    def switched_on(self) -> None:
        routine_states.switched_on(self.database, self.routine_id)

    @writer()
    def renewed(self) -> None:
        routine_states.renewed(self.database, self.routine_id)

    @writer(state=st.sampled_from(["active", "paused", "stopped", "completed"]))
    def follow(self, state: str) -> None:
        routine_states.follow(self.database, self.routine_id, state)


class ModelSetupCardWriters(Writers):
    """Drives model setup cards through waiting -> configured | not_now."""

    lifecycle = MODEL_SETUP_CARDS
    ended = ("configured", "not_now")
    moves = {
        "model_setup_card_flow": (
            moves_to(("waiting",), "configured") | moves_to(("waiting",), "not_now")
        ),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.card_id: str | None = None

    @writer(settle_state=st.sampled_from(["configured", "not_now"]))
    def model_setup_card_flow(self, settle_state: Literal["configured", "not_now"]) -> None:
        self.now += 1.0
        if self.card_id is None:
            self.card_id = model_setup_cards.ask(
                self.database,
                model_setup_cards.ModelSetupAsk(
                    session_id=self.session,
                    tool_call_id="tc-model-setup",
                    capability="image",
                    why="generate a picture",
                    now=self.now,
                ),
            ).id
            self.ids.append(self.card_id)
        else:
            model_setup_cards.settle(
                self.database,
                self.card_id,
                settle_state,
                self.now,
                configured_label="OpenAI · gpt-image-2" if settle_state == "configured" else "",
            )


def test_secure_forms_and_card_work_areas_stay_declared() -> None:
    in_random_order(SecureFormAndCardAreaWriters)


def test_compaction_attempts_stay_declared() -> None:
    in_random_order(CompactionWriters)


def test_routine_controls_stay_declared_and_preserve_stop() -> None:
    in_random_order(RoutineControlWriters)


def test_model_setup_cards_stay_declared() -> None:
    in_random_order(ModelSetupCardWriters)


class OnePasswordLoginRequestWriters(Writers):
    """Drives ONEPASSWORD_LOGIN_REQUESTS through pending -> approved/filling/filled/failed/ended."""

    lifecycle = ONEPASSWORD_LOGIN_REQUESTS
    ended = ("declined", "expired", "ended", "filled")
    moves = {
        "create_req": frozenset(),
        "approve": moves_to(("pending",), "approved"),
        "decline": moves_to(("pending",), "declined"),
        "begin_fill": moves_to(("approved", "failed"), "filling"),
        "finish_fill": moves_to(("filling",), "filled"),
        "fail_fill": moves_to(("filling",), "failed"),
        "expire": moves_to(("pending", "approved", "filling"), "expired"),
        "retry": moves_to(("failed",), "approved"),
        "end_waiting": moves_to(("pending", "approved", "filling", "failed"), "ended"),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.task_id = ""
        self.seq = 0

    @initialize()
    def seed_task(self) -> None:
        self.task_id = seed_task(self.database, self.session, "e-op", self.now).id
        self.create_req()

    @writer()
    def create_req(self) -> None:
        if len(self.ids) >= 3:
            return
        self.now += 1.0
        self.seq += 1
        created = onepassword_broker.create_request(
            self.database,
            spec=onepassword_broker.NewLoginRequest(
                session_id=self.session,
                task_id=self.task_id,
                tool_call_id=f"op-call-{self.seq}",
                goal="Sign in to Acme",
                reason="Check billing status",
                logins=[
                    onepassword_broker.RequestedLoginSpec(
                        site="acme.com",
                        origin="https://acme.com",
                        label="Acme",
                        parts=("username", "password"),
                    )
                ],
                expires_at=self.now + 600.0,
            ),
            now=self.now,
        )
        self.ids.append(created.id)

    @writer(pick=st.integers(min_value=0, max_value=9))
    def approve(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        onepassword_broker.approve_request(
            self.database, self.ids[pick % len(self.ids)], now=self.now
        )

    @writer(pick=st.integers(min_value=0, max_value=9))
    def decline(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        onepassword_broker.decline_request(
            self.database, self.ids[pick % len(self.ids)], now=self.now
        )

    @writer(pick=st.integers(min_value=0, max_value=9))
    def begin_fill(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        onepassword_broker.mark_filling(self.database, self.ids[pick % len(self.ids)], now=self.now)

    @writer(pick=st.integers(min_value=0, max_value=9))
    def finish_fill(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        onepassword_broker.mark_filled(self.database, self.ids[pick % len(self.ids)], now=self.now)

    @writer(pick=st.integers(min_value=0, max_value=9))
    def fail_fill(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        onepassword_broker.mark_failed(
            self.database,
            self.ids[pick % len(self.ids)],
            error_code="extension_sleeping",
            error_message="Wake 1Password extension.",
            now=self.now,
        )

    @writer(pick=st.integers(min_value=0, max_value=9))
    def expire(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        onepassword_broker.mark_expired(self.database, self.ids[pick % len(self.ids)], now=self.now)

    @writer(pick=st.integers(min_value=0, max_value=9))
    def retry(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        onepassword_broker.retry_fill(self.database, self.ids[pick % len(self.ids)], now=self.now)

    @writer(scoped=st.booleans())
    def end_waiting(self, scoped: bool) -> None:
        self.now += 1.0
        onepassword_broker.end_waiting_requests(
            self.database,
            self.session,
            now=self.now,
            task_ids={self.task_id} if scoped else None,
        )


def test_onepassword_login_requests_stay_declared() -> None:
    in_random_order(OnePasswordLoginRequestWriters)


def test_every_declared_lifecycle_is_covered_by_a_stateful_writer_suite() -> None:
    """Every lifecycle in `atlas.store.lifecycles.DECLARED` has a stateful Hypothesis suite."""
    primary = {
        (suite.lifecycle.table, suite.lifecycle.column)
        for suite in (
            TaskWriters,
            CardWriters,
            AllowanceWriters,
            RoutineStateWriters,
            CampaignWriters,
            OpenItemWriters,
            WakeUpWriters,
            JobRunWriters,
            SavedLoginAndResearchWriters,
            RecordingDemoConnectionWriters,
            TerminalLifecycleWriters,
            FinancialCardWriters,
            CampaignOperationWriters,
            CampaignControlWriters,
            SecureFormAndCardAreaWriters,
            CompactionWriters,
            RoutineControlWriters,
            ModelSetupCardWriters,
            OnePasswordLoginRequestWriters,
            CommerceWatchWriters,
            ShoppingCartItemWriters,
            TeammateOutcomeWriters,
        )
    }
    co_driven = {
        (lc.table, lc.column)
        for lc in (
            OPEN_ITEM_MONITORING,
            OPEN_ITEM_STEPS,
            TASK_STEPS,
            RESEARCH_RUNS,
            WRITE_UP_PARTS,
            CONNECTIONS,
            DEMONSTRATIONS,
            COORDINATOR_REPORTS,
            ROLODEX_NOTES,
            RUNS,
            TRACE_CALLS,
            ROUND_SLOTS,
            SENT_MESSAGES,
            SECRET_REQUESTS,
            WORK_AREAS,
            FAILED_YESES,
            CAMPAIGN_CRM_EVENTS,
            CARD_WORK_AREAS,
            TEAMMATE_OUTCOME_CARDS,
        )
    }
    assert primary | co_driven == {(lc.table, lc.column) for lc in DECLARED}
