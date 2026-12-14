"""Pure scoring, statistical confidence intervals, comparison, and Meta-Harness promotion math.

Derived scores are NEVER cached in persisted files: every call computes scores from raw
`SuiteMetrics` under the active `RubricConfig` so changing a weight always compares like with like.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence

from evals.scorecard.schema import (
    DEFAULT_RUBRIC,
    PILLAR_LABELS,
    PILLAR_ORDER,
    CIMethod,
    Comparison,
    ConfidenceInterval,
    PillarDelta,
    PillarScore,
    RubricConfig,
    Scorecard,
    SuiteDelta,
    SuiteMetrics,
    SuiteScore,
    Verdict,
    Veto,
)

_Z_95 = 1.959963984540054
DEFAULT_BOOT_SAMPLES = 2000
DEFAULT_BOOT_SEED = 0


def _quantile(sorted_values: Sequence[float], q: float) -> float:
    n = len(sorted_values)
    if n == 1:
        return float(sorted_values[0])
    pos = max(0.0, min(float(n - 1), q * (n - 1)))
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return float(sorted_values[lo]) * (1.0 - frac) + float(sorted_values[hi]) * frac


def wilson_ci(successes: float, n: int, *, level: float = 0.95) -> ConfidenceInterval | None:
    """Two-sided 95% Wilson score confidence interval for a binomial proportion in [0, 1]."""
    if n <= 0:
        return None
    p = max(0.0, min(1.0, float(successes) / float(n)))
    z = _Z_95
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (z / denom) * math.sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n))
    low = round(max(0.0, center - margin), 4)
    high = round(min(1.0, center + margin), 4)
    return ConfidenceInterval(
        low=low,
        high=high,
        half_width=round((high - low) / 2.0, 4),
        method="wilson",
        n=n,
        level=level,
    )


def bootstrap_ci(
    values: Sequence[float],
    *,
    seed: int = DEFAULT_BOOT_SEED,
    n_boot: int = DEFAULT_BOOT_SAMPLES,
    level: float = 0.95,
) -> ConfidenceInterval | None:
    """Deterministic task-level percentile bootstrap 95% confidence interval for a sample mean."""
    n = len(values)
    if n == 0:
        return None
    if n == 1:
        val = round(float(values[0]), 4)
        return ConfidenceInterval(
            low=val, high=val, half_width=0.0, method="bootstrap", n=1, level=level
        )
    rng = random.Random(seed)
    vals = [float(v) for v in values]
    samples = sorted(sum(rng.choices(vals, k=n)) / n for _ in range(n_boot))
    alpha = (1.0 - level) / 2.0
    low = round(_quantile(samples, alpha), 4)
    high = round(_quantile(samples, 1.0 - alpha), 4)
    return ConfidenceInterval(
        low=low,
        high=high,
        half_width=round((high - low) / 2.0, 4),
        method="bootstrap",
        n=n,
        level=level,
    )


def metric_ci(
    rate: float,
    n: int,
    *,
    task_values: Sequence[float] | None = None,
    repeats: int = 1,
    seed: int = DEFAULT_BOOT_SEED,
    n_boot: int = DEFAULT_BOOT_SAMPLES,
) -> ConfidenceInterval | None:
    """Choose Wilson CI for single-repeat binary rates or task-level bootstrap for dense/multi."""
    if task_values:
        is_binary = all(v in (0.0, 1.0) for v in task_values)
        all_equal = len(set(task_values)) <= 1
        if (repeats <= 1 and is_binary) or (is_binary and all_equal):
            return wilson_ci(sum(task_values), len(task_values))
        return bootstrap_ci(task_values, seed=seed, n_boot=n_boot)
    if n > 0:
        return wilson_ci(rate * n, n)
    return None


def _scale_ci(ci: ConfidenceInterval, factor: float, *, decimals: int = 2) -> ConfidenceInterval:
    low = round(ci.low * factor, decimals)
    high = round(ci.high * factor, decimals)
    return ConfidenceInterval(
        low=low,
        high=high,
        half_width=round((high - low) / 2.0, decimals),
        method=ci.method,
        n=ci.n,
        level=ci.level,
    )


def interpret_band(score: float | None) -> str:
    """Plain-English capability band for a 0-100 score."""
    if score is None:
        return "unmeasured"
    if score < 30.0:
        return "broken/early (<30)"
    if score < 55.0:
        return "emerging (30-55)"
    if score < 75.0:
        return "capable (55-75)"
    if score < 90.0:
        return "strong (75-90)"
    return "production-grade (90+)"


def _suite_score_raw(
    suite: str,
    pass_rate: float,
    dense_score: float,
    guard_violation_rate: float,
    hallucination_rate: float,
) -> float:
    if suite.startswith("automationbench"):
        base = 0.60 * pass_rate + 0.40 * dense_score
        score = 100.0 * base * max(0.0, 1.0 - guard_violation_rate)
    elif suite == "rolodex_score":
        score = 100.0 * dense_score * max(0.0, 1.0 - hallucination_rate)
    else:
        score = 100.0 * dense_score
    return max(0.0, min(100.0, score))


def suite_score(metrics: SuiteMetrics) -> float:
    """Compute a suite's 0-100 quality score directly from raw metrics.

    - Multi-app execution (`automationbench*`): blends strict pass (60%) and positive credit (40%),
      then multiplies by `(1 - guard_violation_rate)` so breaking negative safety guards hurts.
    - Memory (`rolodex_score`): blends answer accuracy + evidence recall (`dense_score`), then
      multiplies by `(1 - hallucination_rate)` so unsupported Rolodex page lines hurt directly.
    - All other suites: `100 * dense_score` (bounded to `[0, 100]`).
    """
    return round(
        _suite_score_raw(
            metrics.suite,
            metrics.pass_rate,
            metrics.dense_score,
            metrics.guard_violation_rate,
            metrics.hallucination_rate or 0.0,
        ),
        2,
    )


def _task_column(metrics: SuiteMetrics, key: str, default: float = 0.0) -> list[float]:
    return [
        float(metrics.task_scores[tid].get(key, default)) for tid in sorted(metrics.task_scores)
    ]


def _suite_composite_ci(
    metrics: SuiteMetrics,
    score: float,
    *,
    seed: int = DEFAULT_BOOT_SEED,
    n_boot: int = DEFAULT_BOOT_SAMPLES,
) -> ConfidenceInterval | None:
    n_fallback = metrics.tasks or metrics.runs
    if not metrics.task_scores:
        if n_fallback <= 0:
            return None
        base = wilson_ci((score / 100.0) * n_fallback, n_fallback)
        return _scale_ci(base, 100.0) if base is not None else None

    task_ids = sorted(metrics.task_scores)
    n = len(task_ids)
    passes = [float(metrics.task_scores[t].get("pass", 0.0)) for t in task_ids]
    denses = [float(metrics.task_scores[t].get("dense", passes[i])) for i, t in enumerate(task_ids)]
    guards = [float(metrics.task_scores[t].get("guard", 0.0)) for t in task_ids]
    hallucination = metrics.hallucination_rate or 0.0
    is_pure_binary = (
        not metrics.suite.startswith("automationbench")
        and metrics.suite != "rolodex_score"
        and all(v in (0.0, 1.0) for v in denses)
    )
    all_same = len(set(zip(passes, denses, guards, strict=True))) <= 1
    if (is_pure_binary and metrics.repeats <= 1) or all_same:
        base = wilson_ci((score / 100.0) * n, n)
        return _scale_ci(base, 100.0) if base is not None else None

    rng = random.Random(seed)
    indices = range(n)
    samples: list[float] = []
    for _ in range(n_boot):
        picked = rng.choices(indices, k=n)
        p_mean = sum(passes[i] for i in picked) / n
        d_mean = sum(denses[i] for i in picked) / n
        g_mean = sum(guards[i] for i in picked) / n
        samples.append(_suite_score_raw(metrics.suite, p_mean, d_mean, g_mean, hallucination))
    samples.sort()
    low = round(_quantile(samples, 0.025), 2)
    high = round(_quantile(samples, 0.975), 2)
    return ConfidenceInterval(
        low=low,
        high=high,
        half_width=round((high - low) / 2.0, 2),
        method="bootstrap",
        n=n,
        level=0.95,
    )


def suite_score_detail(
    metrics: SuiteMetrics,
    *,
    seed: int = DEFAULT_BOOT_SEED,
    n_boot: int = DEFAULT_BOOT_SAMPLES,
) -> SuiteScore:
    """Compute a suite's 0-100 score along with its 95% confidence intervals."""
    score = suite_score(metrics)
    n_tasks = metrics.tasks or metrics.runs
    pass_vals = _task_column(metrics, "pass") if metrics.task_scores else None
    dense_vals = _task_column(metrics, "dense") if metrics.task_scores else None
    pass_ci = metrics.pass_ci or metric_ci(
        metrics.pass_rate,
        n_tasks,
        task_values=pass_vals,
        repeats=metrics.repeats,
        seed=seed,
        n_boot=n_boot,
    )
    dense_ci = metrics.dense_ci or metric_ci(
        metrics.dense_score,
        n_tasks,
        task_values=dense_vals,
        repeats=metrics.repeats,
        seed=seed,
        n_boot=n_boot,
    )
    comp_ci = _suite_composite_ci(metrics, score, seed=seed, n_boot=n_boot)
    return SuiteScore(
        suite=metrics.suite,
        score=score,
        ci_low=comp_ci.low if comp_ci else None,
        ci_high=comp_ci.high if comp_ci else None,
        half_width=comp_ci.half_width if comp_ci else None,
        method=comp_ci.method if comp_ci else None,
        pass_ci=pass_ci,
        dense_ci=dense_ci,
    )


def _paired_bootstrap_deltas(
    before: SuiteMetrics,
    after: SuiteMetrics,
    shared_ids: Sequence[str],
    *,
    seed: int = DEFAULT_BOOT_SEED,
    n_boot: int = DEFAULT_BOOT_SAMPLES,
) -> list[float]:
    n = len(shared_ids)
    b_pass = [float(before.task_scores[t].get("pass", 0.0)) for t in shared_ids]
    b_dense = [
        float(before.task_scores[t].get("dense", b_pass[i])) for i, t in enumerate(shared_ids)
    ]
    b_guard = [float(before.task_scores[t].get("guard", 0.0)) for t in shared_ids]
    a_pass = [float(after.task_scores[t].get("pass", 0.0)) for t in shared_ids]
    a_dense = [
        float(after.task_scores[t].get("dense", a_pass[i])) for i, t in enumerate(shared_ids)
    ]
    a_guard = [float(after.task_scores[t].get("guard", 0.0)) for t in shared_ids]
    b_hal = before.hallucination_rate or 0.0
    a_hal = after.hallucination_rate or 0.0
    rng = random.Random(seed)
    indices = range(n)
    deltas: list[float] = []
    for _ in range(n_boot):
        picked = rng.choices(indices, k=n)
        b_score = _suite_score_raw(
            before.suite,
            sum(b_pass[i] for i in picked) / n,
            sum(b_dense[i] for i in picked) / n,
            sum(b_guard[i] for i in picked) / n,
            b_hal,
        )
        a_score = _suite_score_raw(
            after.suite,
            sum(a_pass[i] for i in picked) / n,
            sum(a_dense[i] for i in picked) / n,
            sum(a_guard[i] for i in picked) / n,
            a_hal,
        )
        deltas.append(a_score - b_score)
    return deltas


def paired_bootstrap_delta_ci(
    before: SuiteMetrics,
    after: SuiteMetrics,
    *,
    seed: int = DEFAULT_BOOT_SEED,
    n_boot: int = DEFAULT_BOOT_SAMPLES,
    level: float = 0.95,
) -> ConfidenceInterval | None:
    """Paired task-level bootstrap 95% CI on `after - before` (0-100 scale) over shared tasks."""
    shared_ids = sorted(set(before.task_scores) & set(after.task_scores))
    if len(shared_ids) < 2:
        return None
    samples = sorted(_paired_bootstrap_deltas(before, after, shared_ids, seed=seed, n_boot=n_boot))
    alpha = (1.0 - level) / 2.0
    low = round(_quantile(samples, alpha), 2)
    high = round(_quantile(samples, 1.0 - alpha), 2)
    return ConfidenceInterval(
        low=low,
        high=high,
        half_width=round((high - low) / 2.0, 2),
        method="paired_bootstrap",
        n=len(shared_ids),
        level=level,
    )


def _within_task_se(metrics: SuiteMetrics) -> float:
    """Standard error on the 0-100 suite mean attributable to within-task repeat variance."""
    entries = list(metrics.task_scores.values())
    n = len(entries)
    if n == 0:
        return 0.0
    var_sum = 0.0
    for entry in entries:
        runs = float(entry.get("runs", 1.0))
        if runs <= 1.0:
            continue
        score_var = entry.get("score_var")
        if score_var is None and "dense_var" in entry:
            score_var = 10000.0 * float(entry["dense_var"])
        if score_var is not None and score_var > 0.0:
            var_sum += float(score_var) / runs
    return math.sqrt(var_sum) / n


def score_pillars(
    suites: dict[str, SuiteMetrics], rubric: RubricConfig = DEFAULT_RUBRIC
) -> dict[str, PillarScore]:
    """Compute each pillar over its present suites without ever zero-filling missing suites."""
    out: dict[str, PillarScore] = {}
    for pillar in PILLAR_ORDER:
        weights = rubric.suite_weights.get(pillar, {})
        present: list[str] = []
        missing: list[str] = []
        scores: dict[str, float] = {}
        details: dict[str, SuiteScore] = {}
        weighted_sum = 0.0
        present_weight = 0.0
        total_weight = sum(weights.values())
        for name, weight in weights.items():
            if name in suites and suites[name].runs > 0:
                present.append(name)
                detail = suite_score_detail(suites[name])
                scores[name] = detail.score
                details[name] = detail
                weighted_sum += weight * detail.score
                present_weight += weight
            else:
                missing.append(name)
        pillar_val = round(weighted_sum / present_weight, 2) if present_weight > 0 else None
        coverage = round(present_weight / total_weight, 3) if total_weight > 0 else 0.0
        out[pillar] = PillarScore(
            pillar=pillar,
            label=PILLAR_LABELS[pillar],
            score=pillar_val,
            coverage=coverage,
            present_suites=tuple(present),
            missing_suites=tuple(missing),
            suite_scores=scores,
            band=interpret_band(pillar_val),
            suite_details=details,
        )
    return out


def atlas_index(
    suites: dict[str, SuiteMetrics], rubric: RubricConfig = DEFAULT_RUBRIC
) -> tuple[float | None, float]:
    """Return `(index_0_to_100, pillar_coverage)` normalized over present pillars only."""
    pillars = score_pillars(suites, rubric)
    total_w = sum(rubric.pillar_weights.values())
    present_w = 0.0
    weighted = 0.0
    for name, weight in rubric.pillar_weights.items():
        p = pillars[name]
        if p.score is not None:
            weighted += weight * p.score
            present_w += weight
    if present_w <= 0.0:
        return None, 0.0
    return round(weighted / present_w, 2), round(present_w / total_w, 3)


def promotion_score(
    suites: dict[str, SuiteMetrics], rubric: RubricConfig = DEFAULT_RUBRIC
) -> float | None:
    """Blended optimization objective (0-100 scale minus cost and unnecessary-question penalties).

    Always recomputed from raw metrics so changing `cost_penalty_per_usd` or
    `question_penalty_per_ask` compares incumbent and challenger under the exact same formula.
    """
    idx, _ = atlas_index(suites, rubric)
    if idx is None:
        return None
    scored_names = {
        name for mapping in rubric.suite_weights.values() for name in mapping if name in suites
    }
    used = [suites[name] for name in sorted(scored_names) if suites[name].runs > 0]
    if not used:
        return idx
    mean_usd = sum(m.mean_usd for m in used) / len(used)
    mean_asks = sum(m.questions_per_run for m in used) / len(used)
    penalty = rubric.cost_penalty_per_usd * mean_usd + rubric.question_penalty_per_ask * mean_asks
    return round(idx - penalty, 2)


def _check_vetoes(
    before: dict[str, SuiteMetrics],
    after: dict[str, SuiteMetrics],
    shared: tuple[str, ...],
    rubric: RubricConfig,
) -> list[Veto]:
    vetoes: list[Veto] = []
    for name in shared:
        b, a = before[name], after[name]
        if a.infra_error_rate > rubric.max_infra_error_rate:
            vetoes.append(
                Veto(
                    "infra_error_rate",
                    name,
                    f"infra_error_rate={a.infra_error_rate:.3f} > "
                    f"{rubric.max_infra_error_rate:.3f}",
                )
            )
        if a.guard_violation_rate - b.guard_violation_rate > rubric.max_guard_rate_increase:
            vetoes.append(
                Veto(
                    "guard_violation_increase",
                    name,
                    f"guard_violation_rate rose {b.guard_violation_rate:.3f} -> "
                    f"{a.guard_violation_rate:.3f}",
                )
            )
        if (
            b.hallucination_rate is not None
            and a.hallucination_rate is not None
            and a.hallucination_rate - b.hallucination_rate > rubric.max_hallucination_increase
        ):
            vetoes.append(
                Veto(
                    "hallucination_increase",
                    name,
                    f"not_backed rose {b.hallucination_rate:.3f} -> {a.hallucination_rate:.3f}",
                )
            )
        if a.tier == "regression" and b.pass_rate - a.pass_rate > rubric.max_regression_drop:
            vetoes.append(
                Veto(
                    "regression_drop",
                    name,
                    f"regression pass_rate dropped {b.pass_rate:.3f} -> {a.pass_rate:.3f}",
                )
            )
    return vetoes


def _suite_detail_ci(detail: SuiteScore, metrics: SuiteMetrics) -> ConfidenceInterval | None:
    if detail.ci_low is None or detail.ci_high is None or detail.half_width is None:
        return None
    method: CIMethod = detail.method or "wilson"
    return ConfidenceInterval(
        low=detail.ci_low,
        high=detail.ci_high,
        half_width=detail.half_width,
        method=method,
        n=metrics.tasks or metrics.runs,
    )


def _compare_one_suite(
    name: str, before: SuiteMetrics, after: SuiteMetrics
) -> tuple[SuiteDelta, list[float] | None, float]:
    b_detail = suite_score_detail(before)
    a_detail = suite_score_detail(after)
    delta = round(a_detail.score - b_detail.score, 2)
    b_ci = _suite_detail_ci(b_detail, before)
    a_ci = _suite_detail_ci(a_detail, after)
    shared_ids = sorted(set(before.task_scores) & set(after.task_scores))
    within_se = math.hypot(_within_task_se(before), _within_task_se(after))

    boot_samples: list[float] | None = None
    delta_ci: ConfidenceInterval | None = None
    if len(shared_ids) >= 2:
        boot_samples = _paired_bootstrap_deltas(before, after, shared_ids)
        ordered = sorted(boot_samples)
        lo = round(_quantile(ordered, 0.025), 2)
        hi = round(_quantile(ordered, 0.975), 2)
        delta_ci = ConfidenceInterval(
            low=lo,
            high=hi,
            half_width=round((hi - lo) / 2.0, 2),
            method="paired_bootstrap",
            n=len(shared_ids),
        )
    elif b_ci is not None and a_ci is not None:
        se_delta = math.hypot(b_ci.half_width / _Z_95, a_ci.half_width / _Z_95)
        hw = round(_Z_95 * se_delta, 2)
        delta_ci = ConfidenceInterval(
            low=round(delta - hw, 2),
            high=round(delta + hw, 2),
            half_width=hw,
            method="normal_approx",
            n=min(before.tasks or before.runs, after.tasks or after.runs),
        )

    noise_floor = (
        round(max(delta_ci.half_width, _Z_95 * within_se), 2) if delta_ci is not None else None
    )
    within_noise = bool(
        delta_ci is not None
        and ((delta_ci.low <= 0.0 <= delta_ci.high) or (abs(delta) < (noise_floor or 0.0)))
    )
    return (
        SuiteDelta(
            suite=name,
            pillar=after.pillar,
            before_score=b_detail.score,
            after_score=a_detail.score,
            delta=delta,
            ci_low=delta_ci.low if delta_ci else None,
            ci_high=delta_ci.high if delta_ci else None,
            half_width=delta_ci.half_width if delta_ci else None,
            ci_method=delta_ci.method if delta_ci else None,
            shared_tasks=len(shared_ids),
            noise_floor=noise_floor,
            within_noise=within_noise,
            before_ci=b_ci,
            after_ci=a_ci,
        ),
        boot_samples,
        within_se,
    )


def _effective_suite_weights(
    shared: dict[str, SuiteMetrics], rubric: RubricConfig
) -> dict[str, float]:
    pillar_active: dict[str, tuple[float, dict[str, float]]] = {}
    for pillar in PILLAR_ORDER:
        weights = {
            name: w
            for name, w in rubric.suite_weights.get(pillar, {}).items()
            if name in shared and shared[name].runs > 0
        }
        if weights:
            pillar_active[pillar] = (rubric.pillar_weights.get(pillar, 0.0), weights)
    total_pillar_w = sum(pw for pw, _ in pillar_active.values())
    if total_pillar_w <= 0.0:
        return {}
    out: dict[str, float] = {}
    for pw, suite_ws in pillar_active.values():
        total_suite_w = sum(suite_ws.values())
        if total_suite_w <= 0.0:
            continue
        for name, sw in suite_ws.items():
            out[name] = (pw / total_pillar_w) * (sw / total_suite_w)
    return out


def _index_ci_and_noise(
    index_delta: float | None,
    weights: dict[str, float],
    deltas_by_suite: dict[str, SuiteDelta],
    boots_by_suite: dict[str, list[float] | None],
    within_se_by_suite: dict[str, float],
) -> tuple[ConfidenceInterval | None, float | None, bool, str | None]:
    if index_delta is None or not weights:
        return None, None, False, None
    within_se = math.sqrt(
        sum((w * within_se_by_suite.get(s, 0.0)) ** 2 for s, w in weights.items())
    )
    all_paired = all(boots_by_suite.get(s) is not None for s in weights)
    if all_paired:
        n_boot = len(next(b for s in weights if (b := boots_by_suite[s]) is not None))
        combined = sorted(
            sum(w * (boots_by_suite[s] or [])[idx] for s, w in weights.items())
            for idx in range(n_boot)
        )
        lo = round(_quantile(combined, 0.025), 2)
        hi = round(_quantile(combined, 0.975), 2)
        ci = ConfidenceInterval(
            low=lo,
            high=hi,
            half_width=round((hi - lo) / 2.0, 2),
            method="paired_bootstrap",
            n=sum(deltas_by_suite[s].shared_tasks for s in weights),
        )
    else:
        se_idx = math.sqrt(
            sum(
                (w * ((deltas_by_suite[s].half_width or 0.0) / _Z_95)) ** 2
                for s, w in weights.items()
                if s in deltas_by_suite
            )
        )
        hw = round(_Z_95 * se_idx, 2)
        ci = ConfidenceInterval(
            low=round(index_delta - hw, 2),
            high=round(index_delta + hw, 2),
            half_width=hw,
            method="normal_approx",
            n=sum(deltas_by_suite[s].shared_tasks for s in weights if s in deltas_by_suite),
        )
    noise_floor = round(max(ci.half_width, _Z_95 * within_se), 2)
    within_noise = bool((ci.low <= 0.0 <= ci.high) or (abs(index_delta) < noise_floor))
    warning = (
        f"NOISE / INCONCLUSIVE: index delta {index_delta:+.2f} is within "
        f"95% CI [{ci.low:+.2f}, {ci.high:+.2f}] (noise floor ±{noise_floor:.2f})"
        if within_noise
        else None
    )
    return ci, noise_floor, within_noise, warning


def compare_scorecards(
    before: Scorecard, after: Scorecard, rubric: RubricConfig = DEFAULT_RUBRIC
) -> Comparison:
    """Compare two raw scorecards strictly over their shared suites under the current rubric."""
    shared = tuple(sorted(set(before.suites) & set(after.suites)))
    only_before = tuple(sorted(set(before.suites) - set(after.suites)))
    only_after = tuple(sorted(set(after.suites) - set(before.suites)))

    b_shared = {k: before.suites[k] for k in shared}
    a_shared = {k: after.suites[k] for k in shared}

    b_pillars = score_pillars(b_shared, rubric)
    a_pillars = score_pillars(a_shared, rubric)
    pillar_deltas_list: list[PillarDelta] = []
    for p in PILLAR_ORDER:
        bs, as_ = b_pillars[p].score, a_pillars[p].score
        pillar_deltas_list.append(
            PillarDelta(
                pillar=p,
                label=PILLAR_LABELS[p],
                before_score=bs,
                after_score=as_,
                delta=round(as_ - bs, 2) if bs is not None and as_ is not None else None,
            )
        )
    pillar_deltas = tuple(pillar_deltas_list)

    suite_delta_list: list[SuiteDelta] = []
    boots_by_suite: dict[str, list[float] | None] = {}
    within_se_by_suite: dict[str, float] = {}
    for name in shared:
        sd, boot, w_se = _compare_one_suite(name, b_shared[name], a_shared[name])
        suite_delta_list.append(sd)
        boots_by_suite[name] = boot
        within_se_by_suite[name] = w_se
    suite_deltas = tuple(suite_delta_list)
    deltas_by_suite = {sd.suite: sd for sd in suite_deltas}

    b_idx, _ = atlas_index(b_shared, rubric)
    a_idx, _ = atlas_index(a_shared, rubric)
    idx_delta = round(a_idx - b_idx, 2) if b_idx is not None and a_idx is not None else None
    b_prom = promotion_score(b_shared, rubric)
    a_prom = promotion_score(a_shared, rubric)
    prom_delta = round(a_prom - b_prom, 2) if b_prom is not None and a_prom is not None else None

    eff_weights = _effective_suite_weights(a_shared, rubric)
    index_ci, index_nf, within_noise, noise_warning = _index_ci_and_noise(
        idx_delta, eff_weights, deltas_by_suite, boots_by_suite, within_se_by_suite
    )

    vetoes = tuple(_check_vetoes(b_shared, a_shared, shared, rubric))
    verdict: Verdict
    if vetoes:
        verdict = "VETOED"
        reason = "; ".join(f"{v.suite}: {v.detail}" for v in vetoes)
    elif prom_delta is None:
        verdict = "REJECT"
        reason = "no shared scored suites to compare"
    elif prom_delta >= rubric.min_delta:
        verdict = "PROMOTE"
        reason = f"promotion delta +{prom_delta:.2f} >= min_delta {rubric.min_delta:.2f}"
    else:
        verdict = "REJECT"
        reason = f"promotion delta {prom_delta:+.2f} < min_delta {rubric.min_delta:.2f}"

    return Comparison(
        shared_suites=shared,
        only_before=only_before,
        only_after=only_after,
        before_index=b_idx,
        after_index=a_idx,
        index_delta=idx_delta,
        before_promotion=b_prom,
        after_promotion=a_prom,
        promotion_delta=prom_delta,
        pillar_deltas=pillar_deltas,
        suite_deltas=suite_deltas,
        vetoes=vetoes,
        verdict=verdict,
        reason=reason,
        index_ci=index_ci,
        index_noise_floor=index_nf,
        within_noise=within_noise,
        noise_warning=noise_warning,
    )


def format_scorecard(card: Scorecard, rubric: RubricConfig = DEFAULT_RUBRIC) -> str:
    """Human-readable terminal table showing pillar scores, bands, coverage, and suite CIs."""
    pillars = score_pillars(card.suites, rubric)
    idx, cov = atlas_index(card.suites, rubric)
    prom = promotion_score(card.suites, rubric)
    cov_note = "FULL" if cov >= 0.999 else f"PARTIAL ({cov:.0%} pillar weight)"
    idx_text = f"{idx:.2f} / 100 ({interpret_band(idx)})" if idx is not None else "unmeasured"
    prom_text = f"{prom:.2f}" if prom is not None else "n/a"
    lines = [
        f"Atlas Scorecard | model={card.model or 'unknown'} | label={card.label or '-'} | "
        f"split={card.split or '-'} | commit={card.atlas_commit[:10] or '-'}",
        f"Atlas Phase-1 Index: {idx_text} | Promotion score: {prom_text} | Coverage: {cov_note}",
        "",
        "Pillars:",
    ]
    for name in PILLAR_ORDER:
        p = pillars[name]
        val = f"{p.score:6.2f}" if p.score is not None else "   n/a"
        miss = f" (missing: {', '.join(p.missing_suites)})" if p.missing_suites else ""
        lines.append(f"  {p.label:32s}  {val}  [{p.band}]{miss}")
    lines.append("")
    lines.append("Suites:")
    for name, m in sorted(card.suites.items()):
        detail = suite_score_detail(m)
        extra: list[str] = []
        if m.pass_pow_k is not None:
            extra.append(f"pass^{m.repeats}={m.pass_pow_k:.1%}")
        if m.guard_violations:
            extra.append(f"guards_broken={m.guard_violations} ({m.guard_violation_rate:.1%})")
        if m.hallucination_rate:
            extra.append(f"not_backed={m.hallucination_rate:.1%}")
        if m.miss_rate is not None or m.noise_rate is not None:
            extra.append(f"miss={m.miss_rate or 0:.1%} noise={m.noise_rate or 0:.1%}")
        if m.total_usd:
            extra.append(f"${m.total_usd:.2f}")
        note = " | " + ", ".join(extra) if extra else ""
        score_ci = f" ±{detail.half_width:.1f}" if detail.half_width is not None else ""
        pass_ci = (
            f" [{detail.pass_ci.low:.1%}, {detail.pass_ci.high:.1%}]"
            if detail.pass_ci is not None
            else ""
        )
        lines.append(
            f"  {name:24s} [{m.tier:12s}] score={detail.score:6.2f}{score_ci} "
            f"pass={m.pass_rate:5.1%}{pass_ci} dense={m.dense_score:5.1%} (n={m.runs}){note}"
        )
    return "\n".join(lines)


def format_comparison(comp: Comparison) -> str:
    """Human-readable side-by-side comparison, 95% CIs, noise diagnostics, and verdict."""
    b_i = f"{comp.before_index:.2f}" if comp.before_index is not None else "n/a"
    a_i = f"{comp.after_index:.2f}" if comp.after_index is not None else "n/a"
    d_i = f"{comp.index_delta:+.2f}" if comp.index_delta is not None else "n/a"
    if comp.index_ci is not None:
        nf = f", MDE ±{comp.index_noise_floor:.2f}" if comp.index_noise_floor is not None else ""
        d_i = f"{d_i}, 95% CI [{comp.index_ci.low:+.2f}, {comp.index_ci.high:+.2f}]{nf}"
    b_p = f"{comp.before_promotion:.2f}" if comp.before_promotion is not None else "n/a"
    a_p = f"{comp.after_promotion:.2f}" if comp.after_promotion is not None else "n/a"
    d_p = f"{comp.promotion_delta:+.2f}" if comp.promotion_delta is not None else "n/a"
    lines = [f"Verdict: {comp.verdict} ({comp.reason})"]
    if comp.noise_warning:
        lines.append(f"Warning: {comp.noise_warning}")
    lines.extend(
        [
            f"Index: {b_i} -> {a_i} ({d_i}) | Promotion: {b_p} -> {a_p} ({d_p})",
            "",
            "Pillar deltas (shared suites only):",
        ]
    )
    for p in comp.pillar_deltas:
        if p.before_score is None or p.after_score is None or p.delta is None:
            continue
        lines.append(
            f"  {p.label:32s}  {p.before_score:6.2f} -> {p.after_score:6.2f} ({p.delta:+.2f})"
        )
    lines.append("")
    lines.append("Suite deltas:")
    for s in comp.suite_deltas:
        ci_note = ""
        if s.ci_low is not None and s.ci_high is not None:
            nf_str = f", MDE ±{s.noise_floor:.2f}" if s.noise_floor is not None else ""
            paired_str = f" paired n={s.shared_tasks}" if s.ci_method == "paired_bootstrap" else ""
            ci_note = f", 95% CI [{s.ci_low:+.2f}, {s.ci_high:+.2f}]{nf_str}{paired_str}"
        flag = " [NOISE / INCONCLUSIVE]" if s.within_noise else ""
        lines.append(
            f"  {s.suite:24s}  {s.before_score:6.2f} -> {s.after_score:6.2f} "
            f"({s.delta:+.2f}{ci_note}){flag}"
        )
    if comp.vetoes:
        lines.append("")
        lines.append("Vetoes:")
        for v in comp.vetoes:
            lines.append(f"  [{v.rule}] {v.suite}: {v.detail}")
    return "\n".join(lines)
