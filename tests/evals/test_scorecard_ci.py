"""Tests for scorecard confidence intervals, per-task extraction, paired bootstrap deltas,
and noise-floor diagnostics."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from evals.scorecard import (
    DEFAULT_RUBRIC,
    ConfidenceInterval,
    Scorecard,
    SuiteMetrics,
    SuiteScore,
    bootstrap_ci,
    compare_scorecards,
    format_comparison,
    format_scorecard,
    ingest_report,
    paired_bootstrap_delta_ci,
    score_pillars,
    suite_score_detail,
    wilson_ci,
)
from evals.scorecard.cli import main as cli_main

type Json = dict[str, Any]


def _write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    return path


def _ab_report_with_cases(
    case_specs: list[tuple[str, int, list[tuple[bool, float, int]]]],
    *,
    split: str = "dev",
    model: str = "gpt-6-luna",
) -> Json:
    """Build an AutomationBench report JSON from `(domain, example_id, [(passed, pos, guards)])`."""
    cases: list[Json] = []
    domain_runs: list[Json] = []
    simple_runs: list[Json] = []
    domain_tasks = 0
    simple_tasks = 0
    for domain, example_id, run_specs in case_specs:
        runs: list[Json] = [
            {
                "passed": passed,
                "partial_credit": pos,
                "positive_credit": pos,
                "guard_violations": guards,
                "timed_out": False,
                "infra_error": None,
                "seconds": 10.0,
                "spent_usd": 0.05,
                "questions_answered": [],
            }
            for passed, pos, guards in run_specs
        ]
        cases.append(
            {
                "domain": domain,
                "example_id": example_id,
                "task_name": f"{domain}.task_{example_id}",
                "apps": ["gmail"],
                "request": f"Do task {example_id}",
                "runs": runs,
            }
        )
        if domain == "simple":
            simple_tasks += 1
            simple_runs.extend(runs)
        else:
            domain_tasks += 1
            domain_runs.extend(runs)

    def _summarize(subset_tasks: int, subset_runs: list[Json]) -> Json:
        if not subset_runs:
            return {"runs": 0}
        n = len(subset_runs)
        k = max(1, n // max(1, subset_tasks))
        return {
            "tasks": subset_tasks,
            "runs": n,
            "pass_rate": round(sum(bool(r["passed"]) for r in subset_runs) / n, 4),
            f"pass@{k}": round(sum(bool(r["passed"]) for r in subset_runs) / n, 4),
            f"pass^{k}": round(sum(bool(r["passed"]) for r in subset_runs) / n, 4),
            "partial_credit": round(sum(float(r["partial_credit"]) for r in subset_runs) / n, 4),
            "positive_credit": round(sum(float(r["positive_credit"]) for r in subset_runs) / n, 4),
            "guard_violations": sum(int(r["guard_violations"]) for r in subset_runs),
            "guard_violation_rate": round(
                sum(int(r["guard_violations"]) > 0 for r in subset_runs) / n, 4
            ),
            "questions_total": 0,
            "timeout_rate": 0.0,
            "infra_error_rate": 0.0,
            "mean_usd": 0.05,
            "mean_seconds": 10.0,
        }

    all_runs = domain_runs + simple_runs
    return {
        "model": model,
        "world": "automationbench",
        "split": split,
        "split_sha256": "abc123",
        "spent_usd": round(0.05 * len(all_runs), 2),
        "summary": {
            "domain": _summarize(domain_tasks, domain_runs),
            "simple": _summarize(simple_tasks, simple_runs),
            "by_domain": {},
            "all": _summarize(domain_tasks + simple_tasks, all_runs),
        },
        "cases": cases,
    }


def test_wilson_ci_matches_exact_binomial_bounds() -> None:
    ci_15_20 = wilson_ci(15, 20)
    assert ci_15_20 is not None
    assert ci_15_20.method == "wilson"
    assert ci_15_20.n == 20
    assert ci_15_20.low == pytest.approx(0.5313, abs=0.002)
    assert ci_15_20.high == pytest.approx(0.8881, abs=0.002)
    assert ci_15_20.half_width == pytest.approx((ci_15_20.high - ci_15_20.low) / 2.0, abs=1e-4)

    ci_zero = wilson_ci(0, 10)
    assert ci_zero is not None
    assert ci_zero.low == 0.0
    assert ci_zero.high == pytest.approx(0.2775, abs=0.003)

    ci_full = wilson_ci(6, 6)
    assert ci_full is not None
    assert ci_full.low == pytest.approx(0.6097, abs=0.003)
    assert ci_full.high == 1.0

    assert wilson_ci(0, 0) is None


def test_bootstrap_ci_is_deterministic_and_bounded() -> None:
    values = [0.0, 0.25, 0.5, 0.75, 1.0, 0.5, 0.25, 0.75, 0.5, 0.5]
    first = bootstrap_ci(values, seed=0, n_boot=2000)
    second = bootstrap_ci(values, seed=0, n_boot=2000)
    assert first is not None
    assert first == second
    assert first.method == "bootstrap"
    assert first.n == 10
    assert 0.25 <= first.low < 0.5 < first.high <= 0.75
    assert first.half_width == pytest.approx((first.high - first.low) / 2.0, abs=1e-4)


def test_ingestors_extract_task_scores_and_compute_cis(tmp_path: Path) -> None:
    ab_cases = [
        ("finance", 1, [(True, 1.0, 0), (False, 0.5, 0)]),
        ("finance", 2, [(False, 0.2, 1), (False, 0.4, 0)]),
        ("sales", 3, [(True, 1.0, 0), (True, 1.0, 0)]),
        ("sales", 4, [(False, 0.0, 0), (False, 0.2, 0)]),
        ("simple", 99, [(True, 1.0, 0), (True, 1.0, 0)]),
    ]
    ab_path = _write_json(tmp_path / "ab.json", _ab_report_with_cases(ab_cases))
    ab = ingest_report("automationbench", ab_path)
    assert set(ab.task_scores) == {"finance:1", "finance:2", "sales:3", "sales:4"}
    assert ab.task_scores["finance:1"]["pass"] == pytest.approx(0.5)
    assert ab.task_scores["finance:1"]["dense"] == pytest.approx(0.75)
    assert ab.task_scores["finance:1"]["runs"] == 2.0
    assert ab.task_scores["finance:1"]["pass_var"] == pytest.approx(0.5)
    assert ab.pass_ci is not None and ab.pass_ci.method == "bootstrap"
    assert ab.dense_ci is not None and ab.dense_ci.method == "bootstrap"

    ab_simple = ingest_report("automationbench_simple", ab_path)
    assert set(ab_simple.task_scores) == {"simple:99"}

    skills_path = _write_json(
        tmp_path / "skills.json",
        {
            "overall": "3/4",
            "overall_guided": "4/4",
            "cases": [
                {"id": "fin", "setup": "quiet", "passed": True, "guided": True},
                {"id": "fin", "setup": "busy", "passed": False, "guided": True},
                {"id": "ops", "setup": "quiet", "passed": True, "guided": True},
                {"id": "ops", "setup": "busy", "passed": True, "guided": True},
            ],
        },
    )
    skills = ingest_report("skill_picking", skills_path)
    assert set(skills.task_scores) == {"quiet:fin", "busy:fin", "quiet:ops", "busy:ops"}
    assert skills.task_scores["busy:fin"]["pass"] == 1.0
    assert skills.task_scores["busy:fin"]["dense"] == pytest.approx(0.7)
    assert skills.pass_ci is not None and skills.pass_ci.method == "wilson"


def test_ingestors_extract_gate_lessons_and_compression_task_scores(tmp_path: Path) -> None:
    gate_path = _write_json(
        tmp_path / "gate.json",
        {
            "summary": {
                "cases": 4,
                "repeat": 3,
                "ok": 2,
                "miss": 1,
                "noise": 0,
                "flip": 0,
                "either": 1,
                "item_wrong": 1,
            },
            "cases": [
                {"id": "urgent-1", "mark": "ok", "item_ok": True},
                {"id": "urgent-2", "mark": "ok", "item_ok": False},
                {"id": "missed-1", "mark": "miss", "item_ok": None},
                {"id": "ambiguous", "mark": "either", "item_ok": None},
            ],
        },
    )
    gate = ingest_report("noise_gate", gate_path)
    assert set(gate.task_scores) == {"urgent-1", "urgent-2", "missed-1"}
    assert gate.task_scores["urgent-2"]["dense"] == pytest.approx(0.5)

    lessons_path = _write_json(
        tmp_path / "lessons.json",
        {
            "passed": 5,
            "total": 6,
            "cases": [
                {"case": "c1", "passed": True},
                {"case": "c1", "passed": True},
                {"case": "c1", "passed": False},
                {"case": "c2", "passed": True},
                {"case": "c2", "passed": True},
                {"case": "c2", "passed": True},
            ],
        },
    )
    lessons = ingest_report("lessons", lessons_path)
    assert set(lessons.task_scores) == {"c1", "c2"}
    assert lessons.task_scores["c1"]["runs"] == 3.0
    assert lessons.task_scores["c1"]["pass"] == pytest.approx(2 / 3, abs=0.001)
    assert lessons.task_scores["c1"]["pass_var"] > 0.0

    comp_path = _write_json(
        tmp_path / "comp.json",
        {
            "passed": 2,
            "total": 3,
            "cases": [
                {"case": "email", "passed": True},
                {"case": "chat", "passed": True},
                {"case": "notes", "passed": False},
            ],
        },
    )
    comp = ingest_report("compression_summaries", comp_path)
    assert set(comp.task_scores) == {"email", "chat", "notes"}
    assert comp.pass_ci is not None and comp.pass_ci.method == "wilson"


def test_suite_score_detail_and_legacy_scorecard_backwards_compatibility() -> None:
    legacy_payload: Json = {
        "schema_version": "1",
        "created_at": "2026-12-14T11:12:45+00:00",
        "model": "gpt-6-luna",
        "label": "legacy",
        "atlas_commit": "1b5573f",
        "bench_commit": "2e36bff",
        "split": "dev",
        "suites": {
            "automationbench_simple": {
                "suite": "automationbench_simple",
                "pillar": "execution",
                "tier": "regression",
                "source_path": "smoke.json",
                "tasks": 20,
                "runs": 20,
                "pass_rate": 0.75,
                "dense_score": 0.75,
                "repeats": 1,
            },
            "automationbench": {
                "suite": "automationbench",
                "pillar": "execution",
                "tier": "capability",
                "source_path": "dev.json",
                "tasks": 45,
                "runs": 45,
                "pass_rate": 0.089,
                "dense_score": 0.161,
                "repeats": 1,
                "guard_violation_rate": 0.044,
                "guard_violations": 3,
            },
        },
    }
    card = Scorecard.from_dict(legacy_payload)
    assert card.suites["automationbench_simple"].task_scores == {}
    detail = suite_score_detail(card.suites["automationbench_simple"])
    assert isinstance(detail, SuiteScore)
    assert detail.score == 75.0
    assert detail.ci_low is not None and detail.ci_high is not None
    assert detail.ci_low == pytest.approx(53.13, abs=0.2)
    assert detail.ci_high == pytest.approx(88.81, abs=0.2)
    assert detail.half_width == pytest.approx((detail.ci_high - detail.ci_low) / 2.0, abs=0.05)
    assert detail.method == "wilson"

    pillars = score_pillars(card.suites)
    assert "automationbench" in pillars["execution"].suite_details
    ab_detail = pillars["execution"].suite_details["automationbench"]
    assert ab_detail.ci_low is not None and ab_detail.ci_high is not None
    assert ab_detail.ci_low < ab_detail.score < ab_detail.ci_high


def test_paired_bootstrap_delta_ci_detects_real_gain_and_flags_noise() -> None:
    before_tasks: dict[str, dict[str, float]] = {}
    after_real: dict[str, dict[str, float]] = {}
    after_noisy: dict[str, dict[str, float]] = {}
    for i in range(20):
        base = 0.2 if i < 10 else 0.7
        before_tasks[f"t:{i}"] = {"pass": base, "dense": base, "guard": 0.0, "runs": 1.0}
        after_real[f"t:{i}"] = {
            "pass": min(1.0, base + 0.25),
            "dense": min(1.0, base + 0.25),
            "guard": 0.0,
            "runs": 1.0,
        }
        jitter = 0.15 if i % 2 == 0 else -0.10
        after_noisy[f"t:{i}"] = {
            "pass": max(0.0, min(1.0, base + jitter)),
            "dense": max(0.0, min(1.0, base + jitter)),
            "guard": 0.0,
            "runs": 1.0,
        }

    def _card(label: str, tasks: dict[str, dict[str, float]]) -> Scorecard:
        p = sum(v["pass"] for v in tasks.values()) / len(tasks)
        d = sum(v["dense"] for v in tasks.values()) / len(tasks)
        return Scorecard(
            schema_version="1",
            created_at="2026-12-14T00:00:00+00:00",
            model="gpt-6-luna",
            label=label,
            atlas_commit="aaa",
            bench_commit="bbb",
            split="dev",
            suites={
                "automationbench": SuiteMetrics(
                    suite="automationbench",
                    pillar="execution",
                    tier="capability",
                    source_path="ab.json",
                    tasks=len(tasks),
                    runs=len(tasks),
                    pass_rate=round(p, 4),
                    dense_score=round(d, 4),
                    task_scores=tasks,
                )
            },
        )

    base_card = _card("base", before_tasks)
    real_card = _card("real", after_real)
    noisy_card = _card("noisy", after_noisy)

    direct_ci = paired_bootstrap_delta_ci(
        base_card.suites["automationbench"],
        real_card.suites["automationbench"],
        seed=0,
        n_boot=2000,
    )
    assert isinstance(direct_ci, ConfidenceInterval)
    assert direct_ci.method == "paired_bootstrap"
    assert direct_ci.low > 0.0

    real_comp = compare_scorecards(base_card, real_card, DEFAULT_RUBRIC)
    assert real_comp.verdict == "PROMOTE"
    assert real_comp.within_noise is False
    assert real_comp.index_ci is not None and real_comp.index_ci.low > 0.0
    assert real_comp.suite_deltas[0].within_noise is False
    assert real_comp.suite_deltas[0].shared_tasks == 20
    assert "NOISE / INCONCLUSIVE" not in format_comparison(real_comp)

    noisy_comp = compare_scorecards(base_card, noisy_card, DEFAULT_RUBRIC)
    assert noisy_comp.within_noise is True
    assert noisy_comp.noise_warning is not None
    assert "NOISE / INCONCLUSIVE" in noisy_comp.noise_warning
    assert noisy_comp.suite_deltas[0].within_noise is True
    assert noisy_comp.suite_deltas[0].noise_floor is not None
    assert noisy_comp.suite_deltas[0].noise_floor > 0.0
    rendered = format_comparison(noisy_comp)
    assert "NOISE / INCONCLUSIVE" in rendered


def test_within_task_repeat_variance_contributes_to_noise_floor() -> None:
    def _card(label: str, offset: float) -> Scorecard:
        tasks = {
            f"t:{i}": {
                "pass": 0.5 + offset,
                "dense": 0.5 + offset,
                "guard": 0.0,
                "runs": 3.0,
                "pass_var": 0.3333,
                "dense_var": 0.3333,
                "score_var": 3333.3,
            }
            for i in range(6)
        }
        return Scorecard(
            schema_version="1",
            created_at="2026-12-14T00:00:00+00:00",
            model="gpt-6-luna",
            label=label,
            atlas_commit="aaa",
            bench_commit="bbb",
            split="dev",
            suites={
                "automationbench": SuiteMetrics(
                    suite="automationbench",
                    pillar="execution",
                    tier="capability",
                    source_path="ab.json",
                    tasks=6,
                    runs=18,
                    repeats=3,
                    pass_rate=0.5 + offset,
                    dense_score=0.5 + offset,
                    task_scores=tasks,
                )
            },
        )

    comp = compare_scorecards(_card("before", 0.0), _card("after", 0.02))
    assert comp.suite_deltas[0].noise_floor is not None
    assert comp.suite_deltas[0].noise_floor > 15.0
    assert comp.suite_deltas[0].within_noise is True
    assert comp.within_noise is True


def test_persisted_ledger_never_caches_composites_and_cli_prints_cis(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases_before = [("sales", i, [(i < 5, 1.0 if i < 5 else 0.2, 0)]) for i in range(20)]
    cases_after = [("sales", i, [(i < 7, 1.0 if i < 7 else 0.2, 0)]) for i in range(20)]
    p_before = _write_json(tmp_path / "b.json", _ab_report_with_cases(cases_before))
    p_after = _write_json(tmp_path / "a.json", _ab_report_with_cases(cases_after))
    out_b = tmp_path / "card_b.json"
    out_a = tmp_path / "card_a.json"

    assert (
        cli_main(
            [
                "build",
                "--suite",
                f"automationbench={p_before}",
                "--model",
                "gpt-6-luna",
                "--label",
                "before",
                "--out",
                str(out_b),
            ]
        )
        == 0
    )
    build_out = capsys.readouterr().out
    assert "95%" in build_out or "[" in build_out
    assert "±" in build_out

    raw_doc = json.loads(out_b.read_text())
    assert "atlas_index" not in raw_doc
    assert "promotion_score" not in raw_doc
    assert "suite_score" not in raw_doc["suites"]["automationbench"]
    assert len(raw_doc["suites"]["automationbench"]["task_scores"]) == 20

    assert (
        cli_main(
            [
                "build",
                "--suite",
                f"automationbench={p_after}",
                "--model",
                "gpt-6-luna",
                "--label",
                "after",
                "--out",
                str(out_a),
            ]
        )
        == 0
    )
    capsys.readouterr()

    assert cli_main(["compare", str(out_b), str(out_a)]) == 0
    cmp_out = capsys.readouterr().out
    assert "95% CI" in cmp_out
    assert "MDE" in cmp_out or "noise floor" in cmp_out
    loaded = Scorecard.from_dict(raw_doc)
    assert "±" in format_scorecard(loaded)
