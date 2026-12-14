"""Empirical self-improvement benchmark suite for Atlas.

Runs six scenarios spanning security/privacy boundaries, skill retrieval coverage, card & lesson
intelligence, draft/revision/voice adaptation, skill evolution & bundled overlays, and continual
harness closed-loop evaluation & auto-rollback.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from dataclasses import asdict

from evals.self_improvement.common import HERE, CheckResult
from evals.self_improvement.live import run_live_scenarios
from evals.self_improvement.scenarios_core import (
    run_scenario_1_security,
    run_scenario_2_skill_retrieval,
    run_scenario_3_cards_and_lessons,
)
from evals.self_improvement.scenarios_harness import (
    run_scenario_4_revisions_and_voice,
    run_scenario_5_skills_and_overlays,
    run_scenario_6_continual_harness,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--model", default="deepseek-flash")
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()

    started = time.monotonic()
    all_results: list[CheckResult] = [
        *run_scenario_1_security(),
        *run_scenario_2_skill_retrieval(),
        *run_scenario_3_cards_and_lessons(),
        *run_scenario_4_revisions_and_voice(),
        *run_scenario_5_skills_and_overlays(),
        *run_scenario_6_continual_harness(),
    ]
    if args.live:
        all_results.extend(asyncio.run(run_live_scenarios(args.model, args.repeat)))

    elapsed = round(time.monotonic() - started, 2)
    det = [r for r in all_results if r.kind == "deterministic"]
    live = [r for r in all_results if r.kind == "live"]
    det_pass = sum(r.passed for r in det)
    live_pass = sum(r.passed for r in live)

    print(f"\n=== Self-Improvement Benchmark [{args.label}] ({elapsed}s) ===")
    for r in all_results:
        status = "PASS" if r.passed else "FAIL"
        print(f"[{status}] ({r.kind:13s}) {r.scenario}.{r.name}: {r.detail}")
    print(
        f"\nSUMMARY [{args.label}]: deterministic={det_pass}/{len(det)}"
        + (f", live({args.model})={live_pass}/{len(live)}" if live else "")
    )

    out_dir = HERE / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{args.label}.json"
    out_path.write_text(
        json.dumps(
            {
                "label": args.label,
                "model": args.model if args.live else None,
                "repeat": args.repeat if args.live else 0,
                "elapsed_s": elapsed,
                "deterministic_passed": det_pass,
                "deterministic_total": len(det),
                "live_passed": live_pass,
                "live_total": len(live),
                "results": [asdict(r) for r in all_results],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Saved report -> {out_path}")


if __name__ == "__main__":
    main()
