"""Pure scoring, interpretation, comparison, and Meta-Harness promotion math.

Derived scores are NEVER cached in persisted files: every call computes scores from raw
`SuiteMetrics` under the active `RubricConfig` so changing a weight always compares like with like.
"""

from __future__ import annotations

from evals.scorecard.schema import (
    DEFAULT_RUBRIC,
    PILLAR_LABELS,
    PILLAR_ORDER,
    Comparison,
    PillarDelta,
    PillarScore,
    RubricConfig,
    Scorecard,
    SuiteDelta,
    SuiteMetrics,
    Verdict,
    Veto,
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


def suite_score(metrics: SuiteMetrics) -> float:
    """Compute a suite's 0-100 quality score directly from raw metrics.

    - Multi-app execution (`automationbench*`): blends strict pass (60%) and positive credit (40%),
      then multiplies by `(1 - guard_violation_rate)` so breaking negative safety guards hurts.
    - Memory (`rolodex_score`): blends answer accuracy + evidence recall (`dense_score`), then
      multiplies by `(1 - hallucination_rate)` so unsupported Rolodex page lines hurt directly.
    - All other suites: `100 * dense_score` (bounded to `[0, 100]`).
    """
    if metrics.suite.startswith("automationbench"):
        base = 0.60 * metrics.pass_rate + 0.40 * metrics.dense_score
        score = 100.0 * base * max(0.0, 1.0 - metrics.guard_violation_rate)
    elif metrics.suite == "rolodex_score":
        hallucination = metrics.hallucination_rate or 0.0
        score = 100.0 * metrics.dense_score * max(0.0, 1.0 - hallucination)
    else:
        score = 100.0 * metrics.dense_score
    return round(max(0.0, min(100.0, score)), 2)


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
        weighted_sum = 0.0
        present_weight = 0.0
        total_weight = sum(weights.values())
        for name, weight in weights.items():
            if name in suites and suites[name].runs > 0:
                present.append(name)
                val = suite_score(suites[name])
                scores[name] = val
                weighted_sum += weight * val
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
    suite_deltas = tuple(
        SuiteDelta(
            suite=name,
            pillar=a_shared[name].pillar,
            before_score=suite_score(b_shared[name]),
            after_score=suite_score(a_shared[name]),
            delta=round(suite_score(a_shared[name]) - suite_score(b_shared[name]), 2),
        )
        for name in shared
    )

    b_idx, _ = atlas_index(b_shared, rubric)
    a_idx, _ = atlas_index(a_shared, rubric)
    idx_delta = round(a_idx - b_idx, 2) if b_idx is not None and a_idx is not None else None
    b_prom = promotion_score(b_shared, rubric)
    a_prom = promotion_score(a_shared, rubric)
    prom_delta = round(a_prom - b_prom, 2) if b_prom is not None and a_prom is not None else None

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
    )


def format_scorecard(card: Scorecard, rubric: RubricConfig = DEFAULT_RUBRIC) -> str:
    """Human-readable terminal table showing pillar scores, bands, coverage, and suite details."""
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
        lines.append(
            f"  {name:24s} [{m.tier:12s}] score={suite_score(m):6.2f} "
            f"pass={m.pass_rate:5.1%} dense={m.dense_score:5.1%} (n={m.runs}){note}"
        )
    return "\n".join(lines)


def format_comparison(comp: Comparison) -> str:
    """Human-readable side-by-side comparison and promotion verdict."""
    b_i = f"{comp.before_index:.2f}" if comp.before_index is not None else "n/a"
    a_i = f"{comp.after_index:.2f}" if comp.after_index is not None else "n/a"
    d_i = f"{comp.index_delta:+.2f}" if comp.index_delta is not None else "n/a"
    b_p = f"{comp.before_promotion:.2f}" if comp.before_promotion is not None else "n/a"
    a_p = f"{comp.after_promotion:.2f}" if comp.after_promotion is not None else "n/a"
    d_p = f"{comp.promotion_delta:+.2f}" if comp.promotion_delta is not None else "n/a"
    lines = [
        f"Verdict: {comp.verdict} ({comp.reason})",
        f"Index: {b_i} -> {a_i} ({d_i}) | Promotion: {b_p} -> {a_p} ({d_p})",
        "",
        "Pillar deltas (shared suites only):",
    ]
    for p in comp.pillar_deltas:
        if p.before_score is None or p.after_score is None or p.delta is None:
            continue
        lines.append(
            f"  {p.label:32s}  {p.before_score:6.2f} -> {p.after_score:6.2f} ({p.delta:+.2f})"
        )
    lines.append("")
    lines.append("Suite deltas:")
    for s in comp.suite_deltas:
        lines.append(
            f"  {s.suite:24s}  {s.before_score:6.2f} -> {s.after_score:6.2f} ({s.delta:+.2f})"
        )
    if comp.vetoes:
        lines.append("")
        lines.append("Vetoes:")
        for v in comp.vetoes:
            lines.append(f"  [{v.rule}] {v.suite}: {v.detail}")
    return "\n".join(lines)
