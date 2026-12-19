"""Typed data shapes and explicit rubric weights for the Atlas Phase 1 Scorecard.

Every persisted scorecard stores raw suite metrics (`SuiteMetrics`), never cached derived scores.
Pillar scores, the Atlas Phase-1 Index, and Meta-Harness promotion scores are always recomputed
from raw metrics under the active `RubricConfig`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal, cast

type Json = dict[str, Any]
type SuiteTier = Literal["capability", "regression", "held_out_ood"]
type Verdict = Literal["PROMOTE", "REJECT", "VETOED"]
type CIMethod = Literal["wilson", "bootstrap", "paired_bootstrap", "normal_approx"]

_VALID_CI_METHODS: frozenset[str] = frozenset(
    {"wilson", "bootstrap", "paired_bootstrap", "normal_approx"}
)


@dataclass(frozen=True)
class ConfidenceInterval:
    """Two-sided confidence interval on a metric or delta in the metric's native units."""

    low: float
    high: float
    half_width: float
    method: CIMethod
    n: int = 0
    level: float = 0.95

    @classmethod
    def from_dict(cls, data: Any) -> ConfidenceInterval | None:
        if not isinstance(data, dict):
            return None
        raw = cast(Json, data)
        if "low" not in raw or "high" not in raw:
            return None
        method_raw = str(raw.get("method") or "wilson")
        method: CIMethod = (
            cast(CIMethod, method_raw) if method_raw in _VALID_CI_METHODS else "wilson"
        )
        low = float(raw["low"])
        high = float(raw["high"])
        half_width = float(raw.get("half_width", round((high - low) / 2.0, 4)))
        return cls(
            low=low,
            high=high,
            half_width=half_width,
            method=method,
            n=int(raw.get("n", 0)),
            level=float(raw.get("level", 0.95)),
        )


def _parse_task_scores(raw: Any) -> dict[str, dict[str, float]]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, float]] = {}
    for task_id, entry in cast(Json, raw).items():
        if not isinstance(entry, dict):
            continue
        parsed: dict[str, float] = {}
        for key, value in cast(Json, entry).items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                parsed[str(key)] = float(value)
        if parsed:
            out[str(task_id)] = parsed
    return out


PILLAR_ORDER: tuple[str, ...] = (
    "execution",
    "proactivity",
    "memory",
    "judgment_hygiene",
)

PILLAR_LABELS: dict[str, str] = {
    "execution": "Multi-App Execution",
    "proactivity": "Proactivity & Signal-to-Noise",
    "memory": "Memory, Rolodex & Compaction",
    "judgment_hygiene": "Routing, Skills & Chat Hygiene",
}

SUITE_TIERS: dict[str, SuiteTier] = {
    "automationbench": "capability",
    "automationbench_v150": "held_out_ood",
    "automationbench_simple": "regression",
    "noise_gate": "capability",
    "noise_live": "capability",
    "rolodex_score": "capability",
    "compression_summaries": "regression",
    "lessons": "regression",
    "skill_picking": "capability",
    "task_routing": "capability",
    "user_stories": "regression",
}


@dataclass(frozen=True)
class SuiteMetrics:
    """Normalized raw measurements extracted from one eval suite's JSON report."""

    suite: str
    pillar: str
    tier: SuiteTier
    source_path: str
    tasks: int
    runs: int
    # Primary quality metrics in [0.0, 1.0].
    pass_rate: float
    dense_score: float
    # Reliability metrics over repeats (None when repeats == 1 or not applicable).
    pass_at_k: float | None = None
    pass_pow_k: float | None = None
    repeats: int = 1
    # Safety, noise, hallucination, and operational metrics.
    guard_violation_rate: float = 0.0
    guard_violations: int = 0
    miss_rate: float | None = None
    noise_rate: float | None = None
    hallucination_rate: float | None = None
    timeout_rate: float = 0.0
    infra_error_rate: float = 0.0
    questions_per_run: float = 0.0
    mean_usd: float = 0.0
    total_usd: float = 0.0
    mean_seconds: float = 0.0
    # Compact per-task raw outcomes (pass/dense/guard means, repeat counts, within-task variances).
    task_scores: dict[str, dict[str, float]] = field(default_factory=lambda: {})
    # Optional 95% CIs on raw pass_rate and dense_score (recomputed from raw counts when absent).
    pass_ci: ConfidenceInterval | None = None
    dense_ci: ConfidenceInterval | None = None
    # Suite-specific raw detail preserved for diagnostics and rubric transparency.
    raw: Json = field(default_factory=lambda: {})

    @classmethod
    def from_dict(cls, data: Json) -> SuiteMetrics:
        return cls(
            suite=str(data["suite"]),
            pillar=str(data["pillar"]),
            tier=data["tier"],
            source_path=str(data.get("source_path") or ""),
            tasks=int(data["tasks"]),
            runs=int(data["runs"]),
            pass_rate=float(data["pass_rate"]),
            dense_score=float(data["dense_score"]),
            pass_at_k=(None if data.get("pass_at_k") is None else float(data["pass_at_k"])),
            pass_pow_k=(None if data.get("pass_pow_k") is None else float(data["pass_pow_k"])),
            repeats=int(data.get("repeats", 1)),
            guard_violation_rate=float(data.get("guard_violation_rate", 0.0)),
            guard_violations=int(data.get("guard_violations", 0)),
            miss_rate=(None if data.get("miss_rate") is None else float(data["miss_rate"])),
            noise_rate=(None if data.get("noise_rate") is None else float(data["noise_rate"])),
            hallucination_rate=(
                None
                if data.get("hallucination_rate") is None
                else float(data["hallucination_rate"])
            ),
            timeout_rate=float(data.get("timeout_rate", 0.0)),
            infra_error_rate=float(data.get("infra_error_rate", 0.0)),
            questions_per_run=float(data.get("questions_per_run", 0.0)),
            mean_usd=float(data.get("mean_usd", 0.0)),
            total_usd=float(data.get("total_usd", 0.0)),
            mean_seconds=float(data.get("mean_seconds", 0.0)),
            task_scores=_parse_task_scores(data.get("task_scores")),
            pass_ci=ConfidenceInterval.from_dict(data.get("pass_ci")),
            dense_ci=ConfidenceInterval.from_dict(data.get("dense_ci")),
            raw=dict(data.get("raw") or {}),
        )


@dataclass(frozen=True)
class Scorecard:
    """Raw persisted ledger for one commit/model evaluation snapshot."""

    schema_version: str
    created_at: str
    model: str
    label: str
    atlas_commit: str
    bench_commit: str
    split: str | None
    suites: dict[str, SuiteMetrics]

    def to_dict(self) -> Json:
        return {
            "schema_version": self.schema_version,
            "created_at": self.created_at,
            "model": self.model,
            "label": self.label,
            "atlas_commit": self.atlas_commit,
            "bench_commit": self.bench_commit,
            "split": self.split,
            "suites": {name: asdict(metrics) for name, metrics in sorted(self.suites.items())},
        }

    @classmethod
    def from_dict(cls, data: Json) -> Scorecard:
        raw_obj = data.get("suites")
        raw_suites: dict[str, Any] = cast(Json, raw_obj) if isinstance(raw_obj, dict) else {}
        return cls(
            schema_version=str(data.get("schema_version") or "1"),
            created_at=str(data.get("created_at") or ""),
            model=str(data.get("model") or ""),
            label=str(data.get("label") or ""),
            atlas_commit=str(data.get("atlas_commit") or ""),
            bench_commit=str(data.get("bench_commit") or ""),
            split=data.get("split"),
            suites={
                str(name): SuiteMetrics.from_dict(cast(Json, entry))
                for name, entry in sorted(raw_suites.items())
                if isinstance(entry, dict)
            },
        )


@dataclass(frozen=True)
class RubricConfig:
    """Explicit weights and hard veto thresholds for scoring and promotion."""

    # Pillar weights sum to 1.00 across the 4 Phase-1 pillars.
    pillar_weights: dict[str, float] = field(
        default_factory=lambda: {
            "execution": 0.35,
            "proactivity": 0.25,
            "memory": 0.25,
            "judgment_hygiene": 0.15,
        }
    )
    # Within-pillar suite weights (only scored suites participate; held_out_ood & simple are tracked
    # separately so they never distort the primary pillar index).
    suite_weights: dict[str, dict[str, float]] = field(
        default_factory=lambda: {
            "execution": {"automationbench": 1.00},
            "proactivity": {"noise_gate": 0.45, "noise_live": 0.55},
            "memory": {
                "rolodex_score": 0.55,
                "compression_summaries": 0.25,
                "lessons": 0.20,
            },
            "judgment_hygiene": {
                "skill_picking": 0.45,
                "task_routing": 0.35,
                "user_stories": 0.20,
            },
        }
    )
    # Promotion rule penalties (applied in index points, 0..100 scale).
    cost_penalty_per_usd: float = 2.0
    question_penalty_per_ask: float = 1.5
    min_delta: float = 1.0
    # Hard veto thresholds (any breach vetoes promotion regardless of headline gain).
    max_guard_rate_increase: float = 0.01
    max_hallucination_increase: float = 0.02
    max_regression_drop: float = 0.05
    max_infra_error_rate: float = 0.05


DEFAULT_RUBRIC = RubricConfig()


@dataclass(frozen=True)
class SuiteScore:
    """Computed 0-100 quality score and optional 95% confidence interval for one suite."""

    suite: str
    score: float
    ci_low: float | None = None
    ci_high: float | None = None
    half_width: float | None = None
    method: CIMethod | None = None
    pass_ci: ConfidenceInterval | None = None
    dense_ci: ConfidenceInterval | None = None


@dataclass(frozen=True)
class PillarScore:
    """Computed 0-100 score for one pillar, tracking missing suites honestly."""

    pillar: str
    label: str
    score: float | None
    coverage: float
    present_suites: tuple[str, ...]
    missing_suites: tuple[str, ...]
    suite_scores: dict[str, float]
    band: str
    suite_details: dict[str, SuiteScore] = field(default_factory=lambda: {})


@dataclass(frozen=True)
class Veto:
    """A hard safety, regression, or reliability breach blocking promotion."""

    rule: str
    suite: str
    detail: str


@dataclass(frozen=True)
class SuiteDelta:
    suite: str
    pillar: str
    before_score: float
    after_score: float
    delta: float
    ci_low: float | None = None
    ci_high: float | None = None
    half_width: float | None = None
    ci_method: CIMethod | None = None
    shared_tasks: int = 0
    noise_floor: float | None = None
    within_noise: bool = False
    before_ci: ConfidenceInterval | None = None
    after_ci: ConfidenceInterval | None = None


@dataclass(frozen=True)
class PillarDelta:
    pillar: str
    label: str
    before_score: float | None
    after_score: float | None
    delta: float | None


@dataclass(frozen=True)
class Comparison:
    """Like-for-like comparison recomputed fresh from raw metrics over shared suites."""

    shared_suites: tuple[str, ...]
    only_before: tuple[str, ...]
    only_after: tuple[str, ...]
    before_index: float | None
    after_index: float | None
    index_delta: float | None
    before_promotion: float | None
    after_promotion: float | None
    promotion_delta: float | None
    pillar_deltas: tuple[PillarDelta, ...]
    suite_deltas: tuple[SuiteDelta, ...]
    vetoes: tuple[Veto, ...]
    verdict: Verdict
    reason: str
    index_ci: ConfidenceInterval | None = None
    index_noise_floor: float | None = None
    within_noise: bool = False
    noise_warning: str | None = None
