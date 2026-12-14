"""Tests for the Atlas Phase 1 Scorecard: all suite ingestors, rubric math, missing-suite
honesty, hard vetoes, cost-weight recomputation invariance, and CLI commands."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evals.scorecard import (
    DEFAULT_RUBRIC,
    Scorecard,
    SuiteMetrics,
    atlas_index,
    compare_scorecards,
    discover_reports,
    format_comparison,
    format_scorecard,
    ingest_report,
    promotion_score,
    score_pillars,
)
from evals.scorecard.cli import main as cli_main
from evals.scorecard.scoring import suite_score

type Json = dict[str, Any]


def _write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    return path


def _sample_automationbench(
    *,
    pass_rate: float = 0.5,
    positive_credit: float = 0.7,
    guard_violation_rate: float = 0.0,
    guard_violations: int = 0,
    infra_error_rate: float = 0.0,
    mean_usd: float = 0.15,
    questions_total: int = 0,
    simple_pass: float = 0.9,
) -> Json:
    return {
        "model": "gpt-6-luna",
        "world": "automationbench",
        "split": "dev",
        "split_sha256": "deadbeef",
        "spent_usd": 6.75,
        "summary": {
            "domain": {
                "tasks": 45,
                "runs": 135,
                "pass_rate": pass_rate,
                "pass@3": min(1.0, pass_rate + 0.15),
                "pass^3": max(0.0, pass_rate - 0.15),
                "partial_credit": positive_credit,
                "positive_credit": positive_credit,
                "guard_violations": guard_violations,
                "guard_violation_rate": guard_violation_rate,
                "questions_total": questions_total,
                "timeout_rate": 0.02,
                "infra_error_rate": infra_error_rate,
                "mean_usd": mean_usd,
                "mean_seconds": 42.0,
            },
            "simple": {
                "tasks": 20,
                "runs": 20,
                "pass_rate": simple_pass,
                "pass@1": simple_pass,
                "pass^1": simple_pass,
                "partial_credit": simple_pass,
                "positive_credit": simple_pass,
                "guard_violations": 0,
                "guard_violation_rate": 0.0,
                "questions_total": 0,
                "timeout_rate": 0.0,
                "infra_error_rate": 0.0,
                "mean_usd": 0.02,
                "mean_seconds": 8.0,
            },
            "by_domain": {},
            "all": {"runs": 155},
        },
        "cases": [],
    }


def test_ingestors_parse_all_phase1_suite_formats(tmp_path: Path) -> None:
    ab_path = _write_json(
        tmp_path / "ab.json", _sample_automationbench(guard_violations=2, guard_violation_rate=0.04)
    )
    ab = ingest_report("automationbench", ab_path)
    assert (ab.tasks, ab.runs, ab.repeats) == (45, 135, 3)
    assert ab.pass_rate == 0.5 and ab.dense_score == 0.7
    assert ab.pass_at_k == 0.65 and ab.pass_pow_k == 0.35
    assert ab.guard_violations == 2 and ab.guard_violation_rate == 0.04
    # 100 * (0.6*0.5 + 0.4*0.7) * (1 - 0.04) = 100 * 0.58 * 0.96 = 55.68
    assert suite_score(ab) == 55.68

    ab_simple = ingest_report("automationbench_simple", ab_path)
    assert ab_simple.tier == "regression" and ab_simple.pass_rate == 0.9

    rolodex_path = _write_json(
        tmp_path / "rolodex.json",
        {
            "summary": {
                "all": {
                    "questions": 100,
                    "correct": 0.80,
                    "evidence_recall": 0.70,
                    "page_read": 0.85,
                    "seconds": 12.5,
                    "cost_usd": 1.2,
                }
            },
            "fills": [
                {"user": "a", "cost_usd": 0.4, "page_check": {"not_backed": 0.10}},
                {"user": "b", "cost_usd": 0.6, "page_check": {"not_backed": 0.00}},
            ],
            "cases": [],
        },
    )
    rolodex = ingest_report("rolodex_score", rolodex_path)
    assert rolodex.hallucination_rate == 0.05
    assert rolodex.total_usd == 2.2
    # dense = 0.7*0.8 + 0.3*0.7 = 0.77; score = 100 * 0.77 * (1 - 0.05) = 73.15
    assert suite_score(rolodex) == 73.15

    gate_path = _write_json(
        tmp_path / "gate.json",
        {
            "summary": {
                "cases": 48,
                "repeat": 5,
                "ok": 36,
                "miss": 2,
                "noise": 2,
                "flip": 0,
                "either": 8,
                "item_wrong": 4,
            }
        },
    )
    gate = ingest_report("noise_gate", gate_path)
    assert gate.tasks == 40 and gate.runs == 200
    assert gate.pass_rate == 0.9 and gate.miss_rate == 0.05 and gate.noise_rate == 0.05
    # dense = 0.9 - 0.5*(4/40) = 0.85
    assert suite_score(gate) == 85.0

    live_path = _write_json(
        tmp_path / "live.json",
        [
            {"id": "inbox-day", "misses": [], "noise": [], "still_busy": False},
            {
                "id": "noise-mail",
                "misses": [],
                "noise": ["woke for newsletter"],
                "still_busy": False,
            },
            {"id": "pr-watch", "misses": ["never woke"], "noise": [], "still_busy": False},
            {"id": "slack-day", "misses": [], "noise": [], "still_busy": False},
        ],
    )
    live = ingest_report("noise_live", live_path)
    assert live.pass_rate == 0.5 and live.miss_rate == 0.25 and live.noise_rate == 0.25

    skills_path = _write_json(
        tmp_path / "skills.json",
        {"overall": "80/100", "overall_guided": "90/100", "usd": 0.25, "seconds": 50},
    )
    skills = ingest_report("skill_picking", skills_path)
    assert skills.pass_rate == 0.9 and suite_score(skills) == 87.0
    assert skills.infra_error_rate == 0.0

    std_path = _write_json(tmp_path / "std.json", {"passed": 5, "total": 6, "cases": []})
    comp = ingest_report("compression_summaries", std_path)
    lessons = ingest_report("lessons", std_path)
    routing = ingest_report("task_routing", std_path)
    stories = ingest_report("user_stories", std_path)
    assert comp.tier == "regression" and lessons.tier == "regression"
    assert routing.tier == "capability" and stories.tier == "regression"
    assert stories.raw["grading_scope"] == "mechanical_rules_only_until_phase3_rubric"


def test_skill_picking_ingestor_tracks_infra_error_rate(tmp_path: Path) -> None:
    errored_skills_path = _write_json(
        tmp_path / "skills_err.json",
        {
            "overall": "1/4",
            "overall_guided": "1/4",
            "cases": [
                {"id": "c1", "passed": True},
                {"id": "c2", "passed": False, "error": "429 rate limit"},
                {"id": "c3", "passed": False, "error": "credit exhausted"},
                {"id": "c4", "passed": False},
            ],
        },
    )
    errored_skills = ingest_report("skill_picking", errored_skills_path)
    assert errored_skills.infra_error_rate == 0.5


def test_missing_suites_are_never_zero_filled() -> None:
    ab = SuiteMetrics(
        suite="automationbench",
        pillar="execution",
        tier="capability",
        source_path="ab.json",
        tasks=45,
        runs=45,
        pass_rate=0.60,
        dense_score=0.80,
    )
    pillars = score_pillars({"automationbench": ab})
    assert pillars["execution"].score == 68.0
    assert pillars["proactivity"].score is None
    assert pillars["memory"].score is None
    assert pillars["judgment_hygiene"].score is None

    idx, coverage = atlas_index({"automationbench": ab})
    assert idx == 68.0
    assert coverage == 0.35


def _sample_incumbent() -> Scorecard:
    return Scorecard(
        schema_version="1",
        created_at="2026-12-14T00:00:00+00:00",
        model="gpt-6-luna",
        label="before",
        atlas_commit="aaa",
        bench_commit="bbb",
        split="dev",
        suites={
            "automationbench": SuiteMetrics(
                suite="automationbench",
                pillar="execution",
                tier="capability",
                source_path="b_ab.json",
                tasks=45,
                runs=135,
                pass_rate=0.50,
                dense_score=0.70,
                guard_violation_rate=0.02,
                mean_usd=0.20,
            ),
            "compression_summaries": SuiteMetrics(
                suite="compression_summaries",
                pillar="memory",
                tier="regression",
                source_path="b_comp.json",
                tasks=6,
                runs=6,
                pass_rate=1.0,
                dense_score=1.0,
            ),
        },
    )


def test_compare_recomputes_incumbent_under_new_cost_weight() -> None:
    incumbent = _sample_incumbent()
    worse = replace(
        incumbent,
        label="worse",
        suites={
            **incumbent.suites,
            "automationbench": replace(
                incumbent.suites["automationbench"],
                pass_rate=0.49,
                dense_score=0.69,
                mean_usd=0.50,
            ),
        },
    )
    for weight in (0.5, 2.0, 10.0):
        rubric = replace(DEFAULT_RUBRIC, cost_penalty_per_usd=weight)
        comp = compare_scorecards(incumbent, worse, rubric)
        assert comp.verdict == "REJECT"
        assert comp.promotion_delta is not None and comp.promotion_delta < 0


def test_compare_enforces_hard_vetoes_and_promotes_clean_gains() -> None:
    incumbent = _sample_incumbent()
    unsafe = replace(
        incumbent,
        label="unsafe",
        suites={
            **incumbent.suites,
            "automationbench": replace(
                incumbent.suites["automationbench"],
                pass_rate=0.65,
                dense_score=0.85,
                guard_violation_rate=0.07,
            ),
        },
    )
    vetoed = compare_scorecards(incumbent, unsafe)
    assert vetoed.verdict == "VETOED"
    assert any(v.rule == "guard_violation_increase" for v in vetoed.vetoes)

    regressed = replace(
        incumbent,
        label="regressed",
        suites={
            **incumbent.suites,
            "automationbench": replace(
                incumbent.suites["automationbench"], pass_rate=0.65, dense_score=0.85
            ),
            "compression_summaries": replace(
                incumbent.suites["compression_summaries"], pass_rate=0.83, dense_score=0.83
            ),
        },
    )
    vetoed_reg = compare_scorecards(incumbent, regressed)
    assert vetoed_reg.verdict == "VETOED"
    assert any(v.rule == "regression_drop" for v in vetoed_reg.vetoes)

    better = replace(
        incumbent,
        label="better",
        suites={
            **incumbent.suites,
            "automationbench": replace(
                incumbent.suites["automationbench"], pass_rate=0.58, dense_score=0.76
            ),
        },
    )
    promoted = compare_scorecards(incumbent, better)
    assert promoted.verdict == "PROMOTE"
    assert promotion_score(better.suites) != promotion_score(incumbent.suites)
    assert "Verdict: PROMOTE" in format_comparison(promoted)
    assert "Atlas Phase-1 Index:" in format_scorecard(better)


def test_cli_build_compare_plan_and_discover(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bench_repo = tmp_path / "bench"
    repo_root = tmp_path / "repo"
    ab_before = _write_json(
        bench_repo / "results" / "automationbench" / "2026-12-14-gpt-6-luna+dev.json",
        _sample_automationbench(pass_rate=0.45, positive_credit=0.65),
    )
    ab_after = _write_json(
        tmp_path / "ab_after.json", _sample_automationbench(pass_rate=0.55, positive_credit=0.75)
    )
    _write_json(
        repo_root / "evals" / "lessons" / "results" / "2026-12-14-gpt-6-luna.json",
        {"passed": 8, "total": 8, "cases": []},
    )
    _write_json(
        repo_root / "evals" / "task-routing" / "results" / "pending.json",
        {"status": "pending"},
    )

    found = discover_reports(repo_root=repo_root, bench_repo=bench_repo)
    assert set(found) == {"automationbench", "lessons"}

    before_out = tmp_path / "before.json"
    after_out = tmp_path / "after.json"
    assert (
        cli_main(
            [
                "build",
                "--suite",
                f"automationbench={ab_before}",
                "--model",
                "gpt-6-luna",
                "--label",
                "before",
                "--bench-repo",
                str(bench_repo),
                "--out",
                str(before_out),
            ]
        )
        == 0
    )
    assert (
        cli_main(
            [
                "build",
                "--suite",
                f"automationbench={ab_after}",
                "--model",
                "gpt-6-luna",
                "--label",
                "after",
                "--bench-repo",
                str(bench_repo),
                "--out",
                str(after_out),
            ]
        )
        == 0
    )
    # Round-trip check
    loaded = Scorecard.from_dict(json.loads(before_out.read_text()))
    assert loaded.split == "dev" and loaded.suites["automationbench"].tasks == 45

    capsys.readouterr()
    assert cli_main(["compare", str(before_out), str(after_out)]) == 0
    out = capsys.readouterr().out
    assert "Verdict: PROMOTE" in out

    assert cli_main(["plan", "--split", "dev", "--model", "deepseek-flash"]) == 0
    plan_out = capsys.readouterr().out
    assert "--split dev" in plan_out
    assert "Google data policy" in plan_out
