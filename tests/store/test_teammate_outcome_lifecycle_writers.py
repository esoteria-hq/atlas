"""Hypothesis stateful writer suite for TEAMMATE_OUTCOMES and TEAMMATE_OUTCOME_CARDS."""

from __future__ import annotations

from collections import Counter
from contextlib import suppress
from typing import ClassVar

from hypothesis import strategies as st
from hypothesis.stateful import initialize

from atlas.store import teammate_outcome_spend, teammate_outcomes, teammates
from atlas.store.chat_lifecycles import TEAMMATE_OUTCOMES
from atlas.store.teammate_outcome_models import (
    EndMode,
    MetricAnswer,
    OutcomeBudgetPeriod,
    OutcomeTask,
    PlanDecision,
)
from atlas.store.teammate_outcomes import (
    BudgetUpdateOptions,
    MetricProposalOptions,
    PlanDecisionOptions,
    PlanProposalOptions,
)
from atlas.store.teammates import TeammateCreateOptions
from tests.store.test_lifecycle_writers import Writers, in_random_order, moves_to, writer

_ACTIVE = ("proposed", "scoping", "awaiting_approval", "running", "paused_budget")


class TeammateOutcomeWriters(Writers):
    """Drives TEAMMATE_OUTCOMES and co-driven TEAMMATE_OUTCOME_CARDS through every store writer."""

    lifecycle = TEAMMATE_OUTCOMES
    ended = ("completed", "stopped")
    moves = {
        "propose_metric": frozenset(),
        "answer_metric": moves_to(("proposed",), "scoping", "stopped"),
        "propose_plan": (
            moves_to(("scoping",), "awaiting_approval")
            | moves_to(("awaiting_approval",), "awaiting_approval")
            | moves_to(("running",), "running")
            | moves_to(("paused_budget",), "paused_budget")
        ),
        "decide_plan": (
            moves_to(("awaiting_approval",), "scoping", "running", "paused_budget")
            | moves_to(("running",), "running", "paused_budget")
            | moves_to(("paused_budget",), "paused_budget", "running")
            | moves_to(_ACTIVE, "completed", "stopped")
        ),
        "propose_end": (
            moves_to(("proposed", "scoping"), "stopped")
            | moves_to(("awaiting_approval",), "awaiting_approval")
            | moves_to(("running",), "running")
            | moves_to(("paused_budget",), "paused_budget")
        ),
        "update_budget": (
            moves_to(("proposed",), "proposed")
            | moves_to(("scoping",), "scoping")
            | moves_to(("awaiting_approval",), "awaiting_approval")
            | moves_to(("running",), "running", "paused_budget")
            | moves_to(("paused_budget",), "paused_budget", "running")
        ),
        "check_budget_pause": moves_to(("running",), "paused_budget"),
        "direct_end": moves_to(_ACTIVE, "completed", "stopped"),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.seq = 0
        self.teammate_id = ""
        self.teammate_session = ""

    @initialize()
    def seed_teammate(self) -> None:
        self.now += 1.0
        member = teammates.create_teammate(
            self.database,
            TeammateCreateOptions(name="OutcomeFuzzer", is_primary=True),
            now=self.now,
        )
        self.teammate_id = member.id
        self.teammate_session = member.session_id
        self.propose_metric()

    @writer()
    def propose_metric(self) -> None:
        if len(self.ids) >= 3:
            return
        self.now += 1.0
        self.seq += 1
        with suppress(ValueError):
            created, _ = teammate_outcomes.propose_metric(
                self.database,
                self.teammate_id,
                self.teammate_session,
                MetricProposalOptions(
                    metric_name=f"Metric {self.seq}",
                    unit="items",
                    baseline=2.0,
                ),
                now=self.now,
            )
            self.ids.append(created.id)

    @writer(
        pick=st.integers(min_value=0, max_value=9), answer=st.sampled_from(("track", "dismiss"))
    )
    def answer_metric(self, pick: int, answer: MetricAnswer) -> None:
        if not self.ids:
            return
        self.now += 1.0
        with suppress(LookupError, ValueError):
            teammate_outcomes.answer_metric(
                self.database, self.ids[pick % len(self.ids)], answer, now=self.now
            )

    @writer(
        pick=st.integers(min_value=0, max_value=9),
        budget_period=st.sampled_from(("none", "lifetime", "monthly")),
        budget_usd=st.sampled_from((None, 1.0, 25.0)),
    )
    def propose_plan(
        self, pick: int, budget_period: OutcomeBudgetPeriod, budget_usd: float | None
    ) -> None:
        if not self.ids:
            return
        self.now += 1.0
        effective_usd = None if budget_period == "none" else (budget_usd or 10.0)
        with suppress(LookupError, ValueError):
            teammate_outcomes.propose_plan(
                self.database,
                self.ids[pick % len(self.ids)],
                PlanProposalOptions(
                    goal="Reach target",
                    target=15.0,
                    budget_period=budget_period,
                    budget_usd=effective_usd,
                    tasks=(OutcomeTask(title="Step 1", expected_effect="+5"),),
                ),
                now=self.now,
            )

    @writer(
        pick=st.integers(min_value=0, max_value=9),
        decision=st.sampled_from(("approve", "decline")),
        stale=st.booleans(),
    )
    def decide_plan(self, pick: int, decision: PlanDecision, stale: bool) -> None:
        if not self.ids:
            return
        self.now += 1.0
        outcome_id = self.ids[pick % len(self.ids)]
        found = teammate_outcomes.get_outcome(self.database, outcome_id)
        if found is None:
            return
        revision = 1 if stale else found.revision
        with suppress(LookupError, ValueError):
            teammate_outcomes.decide_plan(
                self.database,
                outcome_id,
                PlanDecisionOptions(revision=revision, decision=decision),
                now=self.now,
            )

    @writer(
        pick=st.integers(min_value=0, max_value=9),
        mode=st.sampled_from(("complete", "stop")),
    )
    def propose_end(self, pick: int, mode: EndMode) -> None:
        if not self.ids:
            return
        self.now += 1.0
        outcome_id = self.ids[pick % len(self.ids)]
        with suppress(LookupError, ValueError):
            if mode == "complete":
                teammate_outcomes.propose_complete(self.database, outcome_id, now=self.now)
            else:
                teammate_outcomes.propose_stop(self.database, outcome_id, now=self.now)

    @writer(
        pick=st.integers(min_value=0, max_value=9),
        budget_period=st.sampled_from(("none", "lifetime", "monthly")),
        budget_usd=st.sampled_from((1.0, 50.0)),
    )
    def update_budget(
        self, pick: int, budget_period: OutcomeBudgetPeriod, budget_usd: float
    ) -> None:
        if not self.ids:
            return
        self.now += 1.0
        effective_usd = None if budget_period == "none" else budget_usd
        with suppress(LookupError, ValueError):
            teammate_outcomes.update_budget(
                self.database,
                self.ids[pick % len(self.ids)],
                BudgetUpdateOptions(budget_period=budget_period, budget_usd=effective_usd),
                now=self.now,
            )

    @writer()
    def check_budget_pause(self) -> None:
        self.now += 1.0
        teammate_outcome_spend.check_budget_pause(self.database, self.teammate_id, now=self.now)

    @writer(
        pick=st.integers(min_value=0, max_value=9),
        mode=st.sampled_from(("complete", "stop")),
    )
    def direct_end(self, pick: int, mode: EndMode) -> None:
        if not self.ids:
            return
        self.now += 1.0
        with suppress(LookupError, ValueError):
            teammate_outcomes.direct_end(
                self.database, self.ids[pick % len(self.ids)], mode=mode, now=self.now
            )


def test_teammate_outcomes_stay_declared() -> None:
    in_random_order(TeammateOutcomeWriters)
