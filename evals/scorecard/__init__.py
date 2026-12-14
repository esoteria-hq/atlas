"""Atlas Phase 1 Evaluation Scorecard: typed raw-metrics ledger, rubric math, and comparisons."""

from evals.scorecard.ingestors import SUITES, discover_reports, ingest_report
from evals.scorecard.schema import (
    DEFAULT_RUBRIC,
    Comparison,
    PillarScore,
    RubricConfig,
    Scorecard,
    SuiteMetrics,
)
from evals.scorecard.scoring import (
    atlas_index,
    compare_scorecards,
    format_comparison,
    format_scorecard,
    interpret_band,
    promotion_score,
    score_pillars,
)

__all__ = [
    "DEFAULT_RUBRIC",
    "SUITES",
    "Comparison",
    "PillarScore",
    "RubricConfig",
    "Scorecard",
    "SuiteMetrics",
    "atlas_index",
    "compare_scorecards",
    "discover_reports",
    "format_comparison",
    "format_scorecard",
    "ingest_report",
    "interpret_band",
    "promotion_score",
    "score_pillars",
]
