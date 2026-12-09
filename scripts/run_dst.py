"""CLI runner for Atlas's deterministic simulation harness (`tests/simulation/engine_sim.py`).

Usage:
    uv run python scripts/run_dst.py --seeds 50 --steps 80
    uv run python scripts/run_dst.py --seed 42 --steps 120
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tests.simulation.engine_sim import SimConfig, make_template_db, run_seed

    parser = argparse.ArgumentParser(description="Run Atlas deterministic engine simulations.")
    parser.add_argument("--seed", type=int, default=None, help="Replay a single seed.")
    parser.add_argument("--seeds", type=int, default=20, help="Number of consecutive seeds.")
    parser.add_argument("--steps", type=int, default=70, help="Steps per seed.")
    args = parser.parse_args(argv)

    seeds = [args.seed] if args.seed is not None else list(range(1, args.seeds + 1))
    total_crashes = 0
    total_transitions = 0
    total_stale = 0
    with tempfile.TemporaryDirectory(prefix="atlas-dst-") as scratch:
        base = Path(scratch)
        template = make_template_db(base / "template")
        for seed in seeds:
            summary = run_seed(
                base / f"seed-{seed}",
                SimConfig(seed=seed, steps=args.steps),
                template_db=template,
            )
            total_crashes += summary.crashes
            total_transitions += summary.transitions_checked
            total_stale += summary.stale_rejections
            if args.seed is not None:
                print(
                    f"dst: seed={summary.seed} steps={summary.steps_run} "
                    f"crashes={summary.crashes} stale_rejected={summary.stale_rejections} "
                    f"side_effects={summary.side_effects} "
                    f"transitions={summary.transitions_checked} digest={summary.digest}"
                )
    print(
        f"dst: {len(seeds)} seed(s) passed ({args.steps} steps each, "
        f"{total_crashes} crashes, {total_stale} stale rejections, "
        f"{total_transitions} lifecycle transitions verified)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
