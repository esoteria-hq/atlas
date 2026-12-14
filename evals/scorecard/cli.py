"""CLI for building, comparing, and planning Atlas Phase 1 Scorecard runs.

Examples:
    PYTHONPATH=. uv run python -m evals.scorecard plan --split dev --model gpt-6-luna
    PYTHONPATH=. uv run python -m evals.scorecard build --discover --model gpt-6-luna --label main
    PYTHONPATH=. uv run python -m evals.scorecard compare before.json after.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from evals.automationbench.world import BENCH_REPO
from evals.scorecard.ingestors import REPO_ROOT, SUITES, discover_reports, ingest_report
from evals.scorecard.schema import DEFAULT_RUBRIC, RubricConfig, Scorecard, SuiteMetrics
from evals.scorecard.scoring import compare_scorecards, format_comparison, format_scorecard


def _git_head(repo: Path) -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def _parse_suite_arg(raw: str) -> tuple[str, Path]:
    name, sep, path = raw.partition("=")
    if not sep or name not in SUITES:
        raise argparse.ArgumentTypeError(
            f"expected SUITE=PATH with SUITE in {sorted(SUITES)}, got {raw!r}"
        )
    return name, Path(path)


def plan_commands(
    *, split: str, model: str, repeats: int, bench_repo: Path, label: str
) -> list[tuple[str, str]]:
    """Ordered shell commands to generate all Phase 1 suite reports for a scorecard snapshot."""
    tag = label or split
    cmds: list[tuple[str, str]] = [
        (
            f"automationbench ({split})",
            f"PYTHONPATH=. uv run python evals/automationbench/run.py --split {split} "
            f"--repeats {repeats} --model {model} --label {tag} --bench-repo {bench_repo} "
            f"--save-traces {bench_repo}/traces/{tag}",
        )
    ]
    if split == "smoke":
        return cmds
    cmds.extend(
        [
            (
                "rolodex_score",
                f"PYTHONPATH=. uv run python evals/rolodex-score/run.py --model {model} "
                f"--tries {min(repeats, 2)} --label {tag}",
            ),
            (
                "skill_picking",
                f"PYTHONPATH=. uv run python -m evals.skill_picking.run --model {model} "
                f"--label {tag}",
            ),
            (
                "noise_gate",
                f"PYTHONPATH=. uv run python -m evals.noise.gate --repeat {max(repeats, 3)}",
            ),
            (
                "noise_live",
                f"PYTHONPATH=. uv run python -m evals.noise.live --repeat {min(repeats, 2)}",
            ),
            (
                "compression_summaries",
                f"PYTHONPATH=. uv run python evals/compression-summaries/run.py --model {model}",
            ),
            (
                "lessons",
                f"PYTHONPATH=. uv run python -m evals.lessons.run --model {model} "
                f"--repeat {repeats}",
            ),
            (
                "task_routing",
                f"PYTHONPATH=. uv run python evals/task-routing/run.py --model {model}",
            ),
            (
                "user_stories",
                f"PYTHONPATH=. uv run python evals/user-stories/run.py --model {model} "
                f"--label {tag}",
            ),
        ]
    )
    return cmds


def _cmd_build(args: argparse.Namespace) -> int:
    paths: dict[str, Path] = {}
    if args.discover:
        paths.update(discover_reports(repo_root=REPO_ROOT, bench_repo=args.bench_repo))
    suite_args: list[tuple[str, Path]] = list(args.suites or [])
    for name, path in suite_args:
        paths[name] = path
    if not paths:
        raise SystemExit("No suite reports found. Pass --suite NAME=PATH or --discover.")
    metrics: dict[str, SuiteMetrics] = {
        name: ingest_report(name, path) for name, path in sorted(paths.items())
    }
    inferred_split = args.split
    if inferred_split is None and "automationbench" in metrics:
        raw_split = metrics["automationbench"].raw.get("split")
        inferred_split = str(raw_split) if raw_split else None
    card = Scorecard(
        schema_version="1",
        created_at=datetime.now(UTC).isoformat(),
        model=args.model,
        label=args.label,
        atlas_commit=_git_head(REPO_ROOT),
        bench_commit=_git_head(args.bench_repo),
        split=inferred_split,
        suites=metrics,
    )
    print(format_scorecard(card, DEFAULT_RUBRIC))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(card.to_dict(), indent=2) + "\n")
        print(f"\nWrote {args.out}")
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    before = Scorecard.from_dict(json.loads(args.before.read_text()))
    after = Scorecard.from_dict(json.loads(args.after.read_text()))
    rubric: RubricConfig = replace(
        DEFAULT_RUBRIC,
        min_delta=args.min_delta,
        cost_penalty_per_usd=args.cost_weight,
        question_penalty_per_ask=args.ask_weight,
    )
    comp = compare_scorecards(before, after, rubric)
    print(format_comparison(comp))
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    commands = plan_commands(
        split=args.split,
        model=args.model,
        repeats=args.repeats,
        bench_repo=args.bench_repo,
        label=args.label,
    )
    print(
        f"Phase 1 Scorecard Plan | split={args.split} | model={args.model} | repeats={args.repeats}"
    )
    if "deepseek" in args.model.lower():
        print(
            "NOTE: Atlas's Google data policy blocks Connect Google on DeepSeek's standard API "
            "(atlas/api/data_recipients.py). Use gpt-6-luna / gpt-5.6-luna (or OpenRouter "
            "no-training routing) for Google-connected suites."
        )
    print()
    for name, cmd in commands:
        print(f"# {name}")
        print(cmd)
    print()
    print("# Then assemble the scorecard:")
    out_name = f"{datetime.now(UTC):%Y-%m-%d}-{args.model}+{args.label or args.split}.json"
    print(
        f"PYTHONPATH=. uv run python -m evals.scorecard build --discover --model {args.model} "
        f"--label {args.label or args.split} --bench-repo {args.bench_repo} "
        f"--out {args.bench_repo}/results/scorecards/{out_name}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="ingest suite reports into one raw-metrics scorecard")
    p_build.add_argument("--suite", action="append", type=_parse_suite_arg, dest="suites")
    p_build.add_argument("--discover", action="store_true", help="auto-pick newest reports")
    p_build.add_argument("--model", default="")
    p_build.add_argument("--label", default="")
    p_build.add_argument("--split", default=None)
    p_build.add_argument("--bench-repo", type=Path, default=BENCH_REPO)
    p_build.add_argument("--out", type=Path, default=None)

    p_cmp = sub.add_parser("compare", help="compare two scorecards under the current rubric")
    p_cmp.add_argument("before", type=Path)
    p_cmp.add_argument("after", type=Path)
    p_cmp.add_argument("--min-delta", type=float, default=DEFAULT_RUBRIC.min_delta)
    p_cmp.add_argument("--cost-weight", type=float, default=DEFAULT_RUBRIC.cost_penalty_per_usd)
    p_cmp.add_argument("--ask-weight", type=float, default=DEFAULT_RUBRIC.question_penalty_per_ask)

    p_plan = sub.add_parser("plan", help="print exact commands to run a Phase 1 snapshot")
    p_plan.add_argument("--split", choices=("smoke", "dev", "test", "test_v150"), default="dev")
    p_plan.add_argument("--model", default="gpt-6-luna")
    p_plan.add_argument("--repeats", type=int, default=3)
    p_plan.add_argument("--label", default="")
    p_plan.add_argument("--bench-repo", type=Path, default=BENCH_REPO)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "build":
        return _cmd_build(args)
    if args.command == "compare":
        return _cmd_compare(args)
    return _cmd_plan(args)
