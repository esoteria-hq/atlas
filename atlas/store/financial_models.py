"""Checked financial findings shared by persistence, assessment tools and typed projections."""

from decimal import ROUND_HALF_UP, Decimal
from statistics import mean, median
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


FORGOTTEN_QUOTE = "(forgotten)"


class Evidence(Finding):
    source: str = Field(
        min_length=1,
        max_length=2000,
        description="Where quote is: 'card', 'context' or a retrieved tool call's id.",
    )
    quote: str = Field(
        min_length=1,
        max_length=4000,
        description=(
            "The source's exact words, copied, and nothing else. A piece of evidence has no note:"
            " what a lookup found or didn't goes in uncertainty, and why it matters in reason."
        ),
    )


class BenefitIdentity(Finding):
    source: str = Field(
        default="card",
        max_length=2000,
        description="Where resource is written: 'card', 'context' or a retrieved call id.",
    )
    existing_outcome: str | None = Field(
        default=None,
        max_length=100,
        description=(
            "To link this card to a benefit already found, so its money counts once: that "
            "benefit's outcome_id as a SearchFinancialFindings call in this research returned "
            "it, with match_evidence quoting both that result and this card's own work. Leave it"
            " out for a new benefit."
        ),
    )
    match_reason: str = Field(default="", max_length=2000)
    match_evidence: list[Evidence] = Field(default_factory=list[Evidence], max_length=16)
    resource: str = Field(
        min_length=1,
        max_length=1000,
        description=(
            "The resource's name exactly as its source writes it (an order number, a deal's "
            "name, an address), never a description of it."
        ),
    )
    scope: str = Field(min_length=1, max_length=1000)
    period: str = Field(default="", max_length=200)


class AmountInputs(Finding):
    unit_amount: Decimal = Field(ge=0, lt=Decimal("1000000000"))
    unit_divisor: Literal[1, 100] = Field(
        default=1,
        description=(
            "Use source denomination: major units, or evidenced hundredths. No currency conversion."
        ),
    )
    baseline_divisor: Literal[1, 100] = 1
    cost_divisor: Literal[1, 100] = 1
    method: Literal["direct", "mean", "median"] = "direct"
    comparables: list[Decimal] = Field(default_factory=list[Decimal], max_length=32)
    comparability: str = Field(default="", max_length=4000)
    quantity: Decimal = Field(default=Decimal(1), gt=0, lt=Decimal("1000000000"))
    baseline: Decimal = Field(default=Decimal(0), ge=0)
    direct_cost: Decimal = Field(default=Decimal(0), ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    cadence: Literal["once", "hour", "day", "week", "month", "year"] = "once"
    aggregate_quantity: Decimal | None = Field(
        default=None,
        gt=0,
        description=(
            "Finite cumulative evidenced coverage of this benefit, including its already "
            "recognized portions. A later period extends supported coverage; a rate alone supplies "
            "no duration."
        ),
    )
    period_start: float | None = None
    period_end: float | None = None
    basis: Literal["observed", "estimated", "user"] = "observed"

    @model_validator(mode="after")
    def bounded(self) -> Self:
        if self.method != "direct":
            if not self.comparables or not self.comparability:
                raise ValueError(
                    "Derived prices need researched comparables and their applicability."
                )
            computed = mean(self.comparables) if self.method == "mean" else median(self.comparables)
            if self.unit_amount != computed:
                raise ValueError("The unit price must equal the checked comparable calculation.")
        if (
            self.cadence != "once"
            and self.aggregate_quantity is not None
            and self.net() * self.aggregate_quantity >= Decimal("1000000000")
        ):
            raise ValueError("The finite aggregate is outside the supported monetary range.")
        if self.net() < 0:
            raise ValueError(
                "Benefit must subtract baseline and direct costs without going negative."
            )
        if (
            self.cadence != "once"
            and self.aggregate_quantity is not None
            and (
                self.period_start is None
                or self.period_end is None
                or self.period_end <= self.period_start
            )
        ):
            raise ValueError("Recurring allocations need an evidenced finite period.")
        if self.net() >= Decimal("1000000000"):
            raise ValueError("Benefit is outside the supported monetary range.")
        return self

    def net(self) -> Decimal:
        return (
            self.unit_amount / self.unit_divisor * self.quantity
            - self.baseline / self.baseline_divisor
            - self.direct_cost / self.cost_divisor
        )

    def cents(self) -> int:
        return int((self.net() * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    def aggregate(self) -> int | None:
        if self.cadence == "once":
            return self.cents()
        if self.aggregate_quantity is None:
            return None
        return int(
            (self.net() * self.aggregate_quantity * 100).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            )
        )


class Realization(Finding):
    evidence_divisor: Literal[1, 100] = Field(
        default=1,
        description=(
            "Use 1 when evidence quotes major units (e.g. $3,000), or 100 for evidenced minor "
            "units (cents)."
        ),
    )
    coverage_start: float | None = Field(
        default=None,
        description=(
            "Unix timestamp (seconds) starting the covered recurring period; required for "
            "recurring cadences."
        ),
    )
    coverage_end: float | None = Field(
        default=None,
        description=(
            "Unix timestamp (seconds) ending the covered recurring period; required for "
            "recurring cadences."
        ),
    )
    corrects_event: str | None = Field(
        default=None,
        max_length=500,
        description="Original event_id when making a timing correction; omit for new realizations.",
    )
    event_id: str = Field(
        min_length=1,
        max_length=500,
        description=(
            "Stable unique identifier for this realization or adjustment event (never starting "
            "with 'timing:')."
        ),
    )
    amount_cents: int = Field(
        description=(
            "Amount in minor units (cents, e.g. 300000 for $3,000). Cumulative value of this "
            "allocation for secured/earned/received; signed delta for correction/reversal."
        ),
    )
    effective_at: float | None = Field(
        default=None,
        description=(
            "Unix timestamp (seconds, <= now) when the realization took effect from the evidence; "
            "needed for monthly realized totals. Leave null only if the date is genuinely unknown."
        ),
    )
    stage: Literal["secured", "earned", "received", "correction", "reversal"] = Field(
        description=(
            "Financial stage established by independent proof: secured (binding commitment/"
            "signed), earned (delivered/invoiced), received (paid/credited), or correction/"
            "reversal."
        ),
    )
    evidence: list[Evidence] = Field(
        min_length=1,
        max_length=32,
        description=(
            "Exact passages from independently retrieved external tool calls (never 'card', "
            "'context', 'user' or 'profile') naming identity.resource and the realized amount."
        ),
    )
    allocation: str = Field(
        min_length=1,
        max_length=500,
        description=(
            "Stable label for the distinct portion of the benefit (e.g. 'full-deal', "
            "'first-delivery', '2026-11'); reuse the same allocation when advancing a portion "
            "from secured to earned to received."
        ),
    )


def _unescaped(said: str) -> str:
    return said.replace('\\"', '"')


class Relevance(Finding):
    evidence: list[Evidence] = Field(default_factory=list[Evidence], max_length=32)
    decision: Literal["show", "defer", "suppress"] = "show"
    reason: str = Field(default="", max_length=2000)
    optional: bool = False
    obligation: bool = False
    explicit_request: bool = False
    requires_decision: bool = False

    @field_validator("reason")
    @classmethod
    def read_unescaped(cls, said: str) -> str:
        return _unescaped(said)


_READ = (
    " The user reads this under How?: plain words about this card's own work (not another"
    " card's), money as the app shows it ($40,000, €12,000, 9,500 CHF), never in cents; never"
    " an id, a field name, a tool name or a word only the engine uses (payload, card kind)."
)
READ_FIELDS = (
    "reason",
    "goal",
    "success_condition",
    "unknown_reason",
    "assumptions",
    "uncertainty",
)


class Assessment(Finding):
    category: Literal["grow", "save", "answer"] = Field(
        description="Required. grow, save or answer, for the outcome the evidence supports."
    )
    reason: str = Field(
        min_length=1,
        max_length=4000,
        description="Required. Why that category, in a sentence." + _READ,
    )
    goal: str = Field(
        min_length=1,
        max_length=2000,
        description="Required. The financial goal the card serves." + _READ,
    )
    success_condition: str = Field(
        min_length=1,
        max_length=2000,
        description="Required. What would show the goal was reached." + _READ,
    )
    evidence: list[Evidence] = Field(
        min_length=1,
        max_length=32,
        description="Required. The exact passages the findings rest on, each with its source.",
    )
    identity: BenefitIdentity | None = Field(
        default=None,
        description="The evidenced financial resource, in its real account and period; required"
        " unless the category is answer.",
    )
    amount: AmountInputs | None = Field(
        default=None,
        description="The calculation inputs for the amount; leave out when it is unknown. Its"
        " assumptions go in assumptions, beside it, not inside it.",
    )
    reopen_evidence: Evidence | None = Field(
        default=None, description="The evidence for reopening a finding that was settled."
    )
    goal_status: Literal["active", "achieved", "lost", "cancelled"] = Field(
        default="active", description="Where the goal stands; default active."
    )
    unknown_reason: str = Field(
        default="",
        max_length=2000,
        description="Why the amount is unknown; required when there is no amount." + _READ,
    )
    assumptions: list[str] = Field(
        default_factory=list[str],
        max_length=32,
        description="The assumptions the calculation makes." + _READ,
    )
    uncertainty: str = Field(
        default="", max_length=4000, description="What remains uncertain." + _READ
    )
    relevance: Relevance = Field(
        default_factory=Relevance, description="How the findings bear on this card."
    )
    realizations: list[Realization] = Field(
        default_factory=list[Realization],
        max_length=64,
        description=(
            "Evidence-backed realizations (secured, earned, received) once independent external "
            "records show the success condition or a portion of it was met, and signed adjustments "
            "(correction, reversal) to earlier realizations."
        ),
    )

    @field_validator(*READ_FIELDS)
    @classmethod
    def read_unescaped(cls, said: str | list[str]) -> str | list[str]:
        return [_unescaped(s) for s in said] if isinstance(said, list) else _unescaped(said)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.category == "answer" and (
            self.amount
            or any(
                not r.corrects_event
                and (r.stage not in {"correction", "reversal"} or r.amount_cents > 0)
                for r in self.realizations
            )
        ):
            raise ValueError(
                "Answer has no new monetary benefit; only prior-credit adjustments are allowed."
            )
        if self.realizations and self.identity is None:
            raise ValueError("Financial adjustments need the original benefit's identity.")
        if self.category != "answer" and self.identity is None:
            raise ValueError("Financial findings need a distinct benefit identity.")
        if self.category != "answer" and self.amount is None and not self.unknown_reason:
            raise ValueError("Explain why the amount remains unknown.")
        return self
