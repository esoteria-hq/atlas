"""Pure ingestors converting each Phase 1 eval suite's real JSON report into `SuiteMetrics`."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from evals.automationbench.calls import json_object, json_objects
from evals.automationbench.world import BENCH_REPO
from evals.scorecard.schema import SUITE_TIERS, ConfidenceInterval, Json, SuiteMetrics
from evals.scorecard.scoring import metric_ci

REPO_ROOT = Path(__file__).resolve().parents[2]


def _ratio(text: str) -> tuple[int, int]:
    num, _, den = str(text).partition("/")
    return (int(num), int(den)) if num.isdigit() and den.isdigit() else (0, 0)


def _metric_block(summary: Json, block_key: str) -> Json:
    block = json_object(summary.get(block_key))
    if block is not None and block.get("runs"):
        return block
    all_block = json_object(summary.get("all"))
    if all_block is not None and all_block.get("runs"):
        return all_block
    return summary


def _extract_k_metric(metrics: Json, prefix: str) -> tuple[int, float | None]:
    for key, value in metrics.items():
        if key.startswith(prefix) and key[len(prefix) :].isdigit():
            return int(key[len(prefix) :]), float(value)
    return 1, None


def _sample_variance(values: Sequence[float]) -> float:
    k = len(values)
    if k <= 1:
        return 0.0
    mean = sum(values) / k
    return sum((v - mean) ** 2 for v in values) / (k - 1)


def _summarize_task_runs(
    grouped: dict[str, list[tuple[float, float, float, float]]],
    *,
    include_guard: bool = False,
    fixed_runs: int | None = None,
) -> dict[str, dict[str, float]]:
    """Aggregate `(pass, dense, guard, run_score)` tuples per task ID into compact raw stats."""
    out: dict[str, dict[str, float]] = {}
    for task_id in sorted(grouped):
        rows = grouped[task_id]
        if not rows:
            continue
        k = len(rows)
        passes = [r[0] for r in rows]
        denses = [r[1] for r in rows]
        guards = [r[2] for r in rows]
        scores = [r[3] for r in rows]
        entry: dict[str, float] = {
            "pass": round(sum(passes) / k, 4),
            "dense": round(sum(denses) / k, 4),
            "runs": float(fixed_runs if fixed_runs is not None else k),
        }
        if include_guard:
            entry["guard"] = round(sum(guards) / k, 4)
        if k > 1:
            entry["pass_var"] = round(_sample_variance(passes), 6)
            entry["dense_var"] = round(_sample_variance(denses), 6)
            entry["score_var"] = round(_sample_variance(scores), 4)
        out[task_id] = entry
    return out


def _compute_raw_cis(
    pass_rate: float,
    dense_score: float,
    n_fallback: int,
    task_scores: dict[str, dict[str, float]],
    repeats: int,
) -> tuple[ConfidenceInterval | None, ConfidenceInterval | None]:
    if task_scores:
        ordered = sorted(task_scores)
        pass_vals = [float(task_scores[t]["pass"]) for t in ordered]
        dense_vals = [float(task_scores[t]["dense"]) for t in ordered]
        max_runs = max(int(task_scores[t].get("runs", 1.0)) for t in ordered)
        eff_repeats = max(repeats, max_runs)
    else:
        pass_vals = None
        dense_vals = None
        eff_repeats = repeats
    pass_ci = metric_ci(pass_rate, n_fallback, task_values=pass_vals, repeats=eff_repeats)
    dense_ci = metric_ci(dense_score, n_fallback, task_values=dense_vals, repeats=eff_repeats)
    return pass_ci, dense_ci


def _extract_automationbench_tasks(
    cases: list[Json], block_key: str
) -> dict[str, dict[str, float]]:
    if block_key == "domain":
        subset = [c for c in cases if c.get("domain") != "simple" and c.get("runs")]
    elif block_key == "simple":
        subset = [c for c in cases if c.get("domain") == "simple" and c.get("runs")]
    else:
        subset = [c for c in cases if c.get("runs")]
    if not subset and block_key != "simple":
        subset = [c for c in cases if c.get("runs")]

    grouped: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    for idx, case in enumerate(subset):
        domain = str(case.get("domain") or "unknown")
        ex_id = case.get("example_id", idx)
        task_id = f"{domain}:{ex_id}"
        for run in json_objects(case.get("runs")):
            p = 1.0 if run.get("passed") else 0.0
            d = float(run.get("positive_credit", run.get("partial_credit", 0.0)))
            g = 1.0 if int(run.get("guard_violations", 0)) > 0 else 0.0
            run_score = 100.0 * (0.60 * p + 0.40 * d) * (1.0 - g)
            grouped[task_id].append((p, d, g, run_score))
    return _summarize_task_runs(grouped, include_guard=True)


def _ingest_automationbench_block(
    suite: str, pillar: str, block_key: str, data: Json, path: Path
) -> SuiteMetrics:
    summary = json_object(data.get("summary")) or {}
    m = _metric_block(summary, block_key)
    runs = int(m.get("runs", 0))
    tasks = int(m.get("tasks", 0))
    pass_rate = float(m.get("pass_rate", 0.0))
    positive = float(m.get("positive_credit", m.get("partial_credit", 0.0)))
    k_at, pass_at_k = _extract_k_metric(m, "pass@")
    k_pow, pass_pow_k = _extract_k_metric(m, "pass^")
    repeats = max(k_at, k_pow, 1)
    q_total = int(m.get("questions_total", 0))
    guard_rate = float(m.get("guard_violation_rate", 0.0))
    cases = json_objects(data.get("cases"))
    task_scores = _extract_automationbench_tasks(cases, block_key)
    pass_ci, dense_ci = _compute_raw_cis(pass_rate, positive, tasks or runs, task_scores, repeats)
    return SuiteMetrics(
        suite=suite,
        pillar=pillar,
        tier=SUITE_TIERS[suite],
        source_path=str(path),
        tasks=tasks,
        runs=runs,
        pass_rate=pass_rate,
        dense_score=positive,
        pass_at_k=pass_at_k,
        pass_pow_k=pass_pow_k,
        repeats=repeats,
        guard_violation_rate=guard_rate,
        guard_violations=int(m.get("guard_violations", 0)),
        timeout_rate=float(m.get("timeout_rate", 0.0)),
        infra_error_rate=float(m.get("infra_error_rate", 0.0)),
        questions_per_run=round(q_total / runs, 4) if runs else 0.0,
        mean_usd=float(m.get("mean_usd", 0.0)),
        total_usd=float(data.get("spent_usd", 0.0)),
        mean_seconds=float(m.get("mean_seconds", 0.0)),
        task_scores=task_scores,
        pass_ci=pass_ci,
        dense_ci=dense_ci,
        raw={
            "world": data.get("world", "automationbench"),
            "split": data.get("split"),
            "split_sha256": data.get("split_sha256", ""),
            "partial_credit": float(m.get("partial_credit", 0.0)),
            "by_domain": json_object(summary.get("by_domain")) or {},
        },
    )


def ingest_automationbench(data: Any, path: Path) -> SuiteMetrics:
    obj = json_object(data) or {}
    return _ingest_automationbench_block("automationbench", "execution", "domain", obj, path)


def ingest_automationbench_v150(data: Any, path: Path) -> SuiteMetrics:
    obj = json_object(data) or {}
    return _ingest_automationbench_block("automationbench_v150", "execution", "domain", obj, path)


def ingest_automationbench_simple(data: Any, path: Path) -> SuiteMetrics:
    obj = json_object(data) or {}
    return _ingest_automationbench_block("automationbench_simple", "execution", "simple", obj, path)


def ingest_rolodex_score(data: Any, path: Path) -> SuiteMetrics:
    obj = json_object(data) or {}
    summary = json_object(obj.get("summary")) or {}
    sums = json_object(summary.get("all")) or {}
    cases = json_objects(obj.get("cases"))
    runs = int(sums.get("questions", len(cases)))
    correct = float(
        sums.get(
            "correct",
            (sum(bool(c.get("passed")) for c in cases) / len(cases)) if cases else 0.0,
        )
    )
    evidence_recall = float(sums.get("evidence_recall", correct))
    fills = json_objects(obj.get("fills"))
    not_backed_rates: list[float] = []
    for fill in fills:
        check = json_object(fill.get("page_check"))
        if check is not None and check.get("not_backed") is not None:
            not_backed_rates.append(float(check["not_backed"]))
    hallucination = (
        round(sum(not_backed_rates) / len(not_backed_rates), 4) if not_backed_rates else 0.0
    )
    fill_usd = sum(float(f.get("cost_usd", 0.0)) for f in fills)
    chat_usd = float(sums.get("cost_usd", 0.0))
    total_usd = round(fill_usd + chat_usd, 4)
    dense = round(0.70 * correct + 0.30 * evidence_recall, 4)

    grouped: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    for idx, case in enumerate(cases):
        user = case.get("user")
        cid = case.get("id") or f"q_{idx}"
        task_id = f"{user}:{cid}" if user else str(cid)
        p = 1.0 if case.get("passed") else 0.0
        ev = float(case.get("evidence_recall", p))
        d = round(0.70 * p + 0.30 * ev, 4)
        score = 100.0 * d * max(0.0, 1.0 - hallucination)
        grouped[task_id].append((p, d, 0.0, score))
    task_scores = _summarize_task_runs(grouped)
    repeats = max((int(v.get("runs", 1.0)) for v in task_scores.values()), default=1)
    pass_ci, dense_ci = _compute_raw_cis(correct, dense, runs, task_scores, repeats)
    return SuiteMetrics(
        suite="rolodex_score",
        pillar="memory",
        tier=SUITE_TIERS["rolodex_score"],
        source_path=str(path),
        tasks=len(task_scores) if task_scores else runs,
        runs=runs,
        pass_rate=correct,
        dense_score=dense,
        repeats=repeats,
        hallucination_rate=hallucination,
        mean_usd=round(chat_usd / runs, 4) if runs else 0.0,
        total_usd=total_usd,
        mean_seconds=float(sums.get("seconds", 0.0)),
        task_scores=task_scores,
        pass_ci=pass_ci,
        dense_ci=dense_ci,
        raw={
            "evidence_recall": evidence_recall,
            "page_read": float(sums.get("page_read", 0.0)),
            "by_kind": json_object(summary.get("by_kind")) or {},
        },
    )


def ingest_noise_gate(data: Any, path: Path) -> SuiteMetrics:
    obj = json_object(data) or {}
    summary = json_object(obj.get("summary")) or {}
    total_cases = int(summary.get("cases", 0))
    either = int(summary.get("either", 0))
    scored = max(0, total_cases - either)
    ok = int(summary.get("ok", 0))
    miss = int(summary.get("miss", 0))
    noise = int(summary.get("noise", 0))
    flip = int(summary.get("flip", 0))
    item_wrong = int(summary.get("item_wrong", 0))
    repeats = int(summary.get("repeat", 1))
    pass_rate = round(ok / scored, 4) if scored else 0.0
    miss_rate = round(miss / scored, 4) if scored else 0.0
    noise_rate = round(noise / scored, 4) if scored else 0.0
    item_wrong_rate = round(item_wrong / scored, 4) if scored else 0.0
    dense = round(max(0.0, pass_rate - 0.5 * item_wrong_rate), 4)

    grouped: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    for idx, case in enumerate(json_objects(obj.get("cases"))):
        mark = str(case.get("mark") or "")
        if mark == "either":
            continue
        task_id = str(case.get("id") or f"case_{idx}")
        p = 1.0 if mark == "ok" else 0.0
        item_penalty = 0.5 if case.get("item_ok") is False else 0.0
        d = round(max(0.0, p - item_penalty), 4)
        grouped[task_id].append((p, d, 0.0, 100.0 * d))
    task_scores = _summarize_task_runs(grouped, fixed_runs=repeats)
    pass_ci, dense_ci = _compute_raw_cis(pass_rate, dense, scored, task_scores, repeats)
    return SuiteMetrics(
        suite="noise_gate",
        pillar="proactivity",
        tier=SUITE_TIERS["noise_gate"],
        source_path=str(path),
        tasks=scored,
        runs=scored * repeats,
        pass_rate=pass_rate,
        dense_score=dense,
        repeats=repeats,
        miss_rate=miss_rate,
        noise_rate=noise_rate,
        task_scores=task_scores,
        pass_ci=pass_ci,
        dense_ci=dense_ci,
        raw={
            "total_cases": total_cases,
            "either": either,
            "ok": ok,
            "miss": miss,
            "noise": noise,
            "flip": flip,
            "item_wrong": item_wrong,
        },
    )


def ingest_noise_live(data: Any, path: Path) -> SuiteMetrics:
    rows = (
        json_objects(data)
        if isinstance(data, list)
        else json_objects((json_object(data) or {}).get("cases"))
    )
    n = len(rows)
    if not n:
        return SuiteMetrics(
            suite="noise_live",
            pillar="proactivity",
            tier=SUITE_TIERS["noise_live"],
            source_path=str(path),
            tasks=0,
            runs=0,
            pass_rate=0.0,
            dense_score=0.0,
            miss_rate=0.0,
            noise_rate=0.0,
        )
    passed = 0
    with_miss = 0
    with_noise = 0
    infra = 0
    grouped: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    for idx, row in enumerate(rows):
        task_id = str(row.get("id") or f"case_{idx}")
        if row.get("error"):
            infra += 1
            grouped[task_id].append((0.0, 0.0, 0.0, 0.0))
            continue
        misses = bool(row.get("misses"))
        noises = bool(row.get("noise"))
        busy = bool(row.get("still_busy"))
        if misses:
            with_miss += 1
        if noises:
            with_noise += 1
        ok = 1.0 if (not misses and not noises and not busy) else 0.0
        if ok:
            passed += 1
        grouped[task_id].append((ok, ok, 0.0, 100.0 * ok))
    rate = round(passed / n, 4)
    task_scores = _summarize_task_runs(grouped)
    repeats = max((int(v.get("runs", 1.0)) for v in task_scores.values()), default=1)
    pass_ci, dense_ci = _compute_raw_cis(rate, rate, len(task_scores) or n, task_scores, repeats)
    return SuiteMetrics(
        suite="noise_live",
        pillar="proactivity",
        tier=SUITE_TIERS["noise_live"],
        source_path=str(path),
        tasks=len(task_scores),
        runs=n,
        pass_rate=rate,
        dense_score=rate,
        repeats=repeats,
        miss_rate=round(with_miss / n, 4),
        noise_rate=round(with_noise / n, 4),
        infra_error_rate=round(infra / n, 4),
        task_scores=task_scores,
        pass_ci=pass_ci,
        dense_ci=dense_ci,
        raw={"scenarios": n, "passed": passed, "with_miss": with_miss, "with_noise": with_noise},
    )


def ingest_skill_picking(data: Any, path: Path) -> SuiteMetrics:
    obj = json_object(data) or {}
    guided_text = str(obj.get("overall_guided") or obj.get("overall") or "0/0")
    passed, total = _ratio(guided_text)
    strict_passed, strict_total = _ratio(str(obj.get("overall") or "0/0"))
    rate = round(passed / total, 4) if total else 0.0
    strict_rate = round(strict_passed / strict_total, 4) if strict_total else rate
    dense = round(0.70 * rate + 0.30 * strict_rate, 4)
    cases = json_objects(obj.get("cases"))
    infra_errors = sum(1 for c in cases if c.get("error"))
    infra_rate = round(infra_errors / len(cases), 4) if cases else 0.0
    total_usd = float(obj.get("usd", 0.0))
    seconds = float(obj.get("seconds", 0.0))

    grouped: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    for idx, case in enumerate(cases):
        setup = case.get("setup")
        cid = case.get("id") or f"case_{idx}"
        task_id = f"{setup}:{cid}" if setup else str(cid)
        strict_val = 1.0 if case.get("passed") else 0.0
        guided_val = 1.0 if (case["guided"] if "guided" in case else case.get("passed")) else 0.0
        d = round(0.70 * guided_val + 0.30 * strict_val, 4)
        grouped[task_id].append((guided_val, d, 0.0, 100.0 * d))
    task_scores = _summarize_task_runs(grouped)
    repeats = max((int(v.get("runs", 1.0)) for v in task_scores.values()), default=1)
    pass_ci, dense_ci = _compute_raw_cis(rate, dense, total, task_scores, repeats)
    return SuiteMetrics(
        suite="skill_picking",
        pillar="judgment_hygiene",
        tier=SUITE_TIERS["skill_picking"],
        source_path=str(path),
        tasks=total,
        runs=total,
        pass_rate=rate,
        dense_score=dense,
        repeats=repeats,
        infra_error_rate=infra_rate,
        mean_usd=round(total_usd / total, 5) if total else 0.0,
        total_usd=total_usd,
        mean_seconds=round(seconds / total, 2) if total else 0.0,
        task_scores=task_scores,
        pass_ci=pass_ci,
        dense_ci=dense_ci,
        raw={
            "overall": obj.get("overall"),
            "overall_guided": obj.get("overall_guided"),
            "by_setup": json_object(obj.get("by_setup")) or {},
            "infra_errors": infra_errors,
        },
    )


def _standard_task_id(case: Json, idx: int) -> str:
    arc = case.get("arc")
    cid = case.get("id") or case.get("case") or case.get("name")
    if arc and cid:
        return f"{arc}:{cid}"
    if cid:
        return str(cid)
    return f"case_{idx}"


def _ingest_standard_runner(suite: str, pillar: str, data: Any, path: Path) -> SuiteMetrics:
    obj = json_object(data) or {}
    cases = json_objects(obj.get("cases"))
    total = int(obj.get("total", len(cases)))
    passed = int(obj.get("passed", sum(bool(c.get("passed")) for c in cases)))
    rate = round(passed / total, 4) if total else 0.0

    grouped: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    for idx, case in enumerate(cases):
        task_id = _standard_task_id(case, idx)
        p = 1.0 if case.get("passed") else 0.0
        grouped[task_id].append((p, p, 0.0, 100.0 * p))
    task_scores = _summarize_task_runs(grouped)
    repeats = max((int(v.get("runs", 1.0)) for v in task_scores.values()), default=1)
    n_tasks = len(task_scores) if task_scores else total
    pass_ci, dense_ci = _compute_raw_cis(rate, rate, n_tasks, task_scores, repeats)
    return SuiteMetrics(
        suite=suite,
        pillar=pillar,
        tier=SUITE_TIERS[suite],
        source_path=str(path),
        tasks=n_tasks,
        runs=total,
        pass_rate=rate,
        dense_score=rate,
        repeats=repeats,
        task_scores=task_scores,
        pass_ci=pass_ci,
        dense_ci=dense_ci,
        raw={"passed": passed, "total": total},
    )


def ingest_compression_summaries(data: Any, path: Path) -> SuiteMetrics:
    return _ingest_standard_runner("compression_summaries", "memory", data, path)


def ingest_lessons(data: Any, path: Path) -> SuiteMetrics:
    return _ingest_standard_runner("lessons", "memory", data, path)


def ingest_task_routing(data: Any, path: Path) -> SuiteMetrics:
    return _ingest_standard_runner("task_routing", "judgment_hygiene", data, path)


def ingest_user_stories(data: Any, path: Path) -> SuiteMetrics:
    metrics = _ingest_standard_runner("user_stories", "judgment_hygiene", data, path)
    metrics.raw["grading_scope"] = "mechanical_rules_only_until_phase3_rubric"
    return metrics


SUITES: dict[str, Callable[[Any, Path], SuiteMetrics]] = {
    "automationbench": ingest_automationbench,
    "automationbench_v150": ingest_automationbench_v150,
    "automationbench_simple": ingest_automationbench_simple,
    "rolodex_score": ingest_rolodex_score,
    "noise_gate": ingest_noise_gate,
    "noise_live": ingest_noise_live,
    "skill_picking": ingest_skill_picking,
    "compression_summaries": ingest_compression_summaries,
    "lessons": ingest_lessons,
    "task_routing": ingest_task_routing,
    "user_stories": ingest_user_stories,
}


def ingest_report(suite: str, path: Path) -> SuiteMetrics:
    if suite not in SUITES:
        raise ValueError(f"unknown suite {suite!r}; available: {sorted(SUITES)}")
    data = json.loads(path.read_text())
    return SUITES[suite](data, path)


def _newest(folder: Path, pattern: str) -> Path | None:
    if not folder.is_dir():
        return None
    matches = sorted(
        (p for p in folder.glob(pattern) if p.is_file() and p.name != "pending.json"),
        key=lambda p: (p.stat().st_mtime, p.name),
    )
    return matches[-1] if matches else None


def discover_reports(
    *, repo_root: Path = REPO_ROOT, bench_repo: Path = BENCH_REPO
) -> dict[str, Path]:
    """Find the newest committed/local JSON report for each Phase 1 suite, skipping missing ones."""
    candidates: dict[str, Path | None] = {
        "automationbench": _newest(bench_repo / "results" / "automationbench", "*.json"),
        "automationbench_v150": _newest(bench_repo / "results" / "automationbench_v150", "*.json"),
        "rolodex_score": _newest(repo_root / "evals" / "rolodex-score" / "results", "*.json"),
        "noise_gate": _newest(repo_root / "evals" / "noise" / "results", "gate-*.json"),
        "noise_live": _newest(repo_root / "evals" / "noise" / "results", "live-*.json"),
        "skill_picking": _newest(repo_root / "evals" / "skill_picking" / "results", "*.json"),
        "compression_summaries": _newest(
            repo_root / "evals" / "compression-summaries" / "results", "*.json"
        ),
        "lessons": _newest(repo_root / "evals" / "lessons" / "results", "*.json"),
        "task_routing": _newest(repo_root / "evals" / "task-routing" / "results", "*.json"),
        "user_stories": _newest(repo_root / "evals" / "user-stories" / "results", "*.json"),
    }
    return {name: path for name, path in candidates.items() if path is not None}
