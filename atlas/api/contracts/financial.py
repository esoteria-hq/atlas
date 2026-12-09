"""Prepared-card financial assessments and the two canonical Home totals."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.worth import Book, ProductivityCategory, WorthTallyParams
from atlas.work_areas import WorkArea

type FinancialBasis = Literal["observed", "estimated", "user"]


class FinancialExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str
    goal: str
    success_condition: str
    sources: list[str]
    assumptions: list[str]
    uncertainty: str
    calculation: str
    relevance: str


class FinancialRecognition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str
    book: Book
    currency: str
    allocation: str
    coverage_start: float | None = None
    coverage_end: float | None = None
    stage: str
    amount_cents: int
    effective_at: float | None
    observed_at: float
    evidence: list[str]


class FinancialView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    revision: int
    assessed_revision: int | None
    eligible: bool
    category: ProductivityCategory | None
    amount_cents: int | None
    currency: str | None
    aggregate_cents: int | None = None
    remaining_cents: int | None = None
    cadence: str | None
    basis: FinancialBasis | None = None
    outcome_id: str | None
    assessment: FinancialExplanation | None
    error: str | None
    history: list[FinancialRecognition] = Field(default_factory=list[FinancialRecognition])


class FinancialFigure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    book: Book
    currency: str
    amount_cents: int


class FinancialSummaryParams(WorthTallyParams):
    """The month's money; with `area`, only the money of that work area's work."""

    area: WorkArea | None = None


class FinancialSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str
    in_play: list[FinancialFigure]
    realized: list[FinancialFigure]
    unknown_aggregates: int = 0
    outcomes: list["FinancialEntry"] = Field(default_factory=list["FinancialEntry"])


class FinancialChangedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int


class FinancialEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    category: ProductivityCategory
    currency: str | None
    amount_cents: int | None
    aggregate_cents: int | None
    remaining_cents: int | None
    realized_cents: int
    card_keys: list[str]
    explanation: FinancialExplanation
    history: list[FinancialRecognition] = Field(default_factory=list[FinancialRecognition])


FinancialSummary.model_rebuild()
