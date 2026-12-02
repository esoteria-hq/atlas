"""Run AutomationBench's tasks through Atlas and write the report: each task's strict pass (every
check holds), its partial credit, and, over repeats, pass^k (every repeat passed).

    PYTHONPATH=. uv run python evals/automationbench/run.py --domain simple --limit 5
    PYTHONPATH=. uv run python evals/automationbench/run.py --shard 1/4 --label all   # and 2/4...
    PYTHONPATH=. uv run python evals/automationbench/run.py --combine <report.json>...

The world and the reports live in the atlas-bench repo (`--bench-repo`, `~/code/atlas-bench` by
default). Every run is billed to the model's own key (DEEPSEEK_API_KEY for deepseek-flash,
OPENAI_API_KEY for gpt-6-luna); --max-usd stops the whole run once Atlas's own spend reaches
it, and --task-usd fences each task's model calls (reserved worst case).
"""

import argparse
import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from evals.automationbench.run_task import SUPPORTED, Outcome, run_task
from evals.automationbench.world import BENCH_REPO, started

type Json = dict[str, Any]

DOMAINS = ["sales", "marketing", "operations", "support", "finance", "hr", "simple"]


def main() -> None:
    from atlas import config
    from atlas.harness.model_apis import api_of
    from evals.bounded_model import EvaluationBudget, bounded_client

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", action="append", choices=DOMAINS, dest="domains")
    parser.add_argument("--task", action="append", type=int, dest="tasks", help="example_id")
    parser.add_argument("--limit", type=int, help="run only the first N chosen tasks")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--model", default=config.language_model().model)
    parser.add_argument("--label", default="")
    parser.add_argument("--without-rules", action="store_true", help="send the request alone")
    parser.add_argument("--max-usd", type=float, default=20.0)
    parser.add_argument("--task-usd", default="3")
    parser.add_argument("--task-calls", type=int, default=80)
    parser.add_argument("--task-seconds", type=float, default=900)
    parser.add_argument("--bench-repo", type=Path, default=BENCH_REPO)
    parser.add_argument(
        "--shard", type=shard, help="i/n: run every n-th chosen task, from the i-th"
    )
    parser.add_argument("--combine", nargs="+", type=Path, help="merge these reports into one")
    args = parser.parse_args()
    if args.combine:
        combine(args)
        return

    with started(args.bench_repo) as world:
        chosen = [
            t
            for t in world.tasks(args.domains or DOMAINS)
            if set(t["apps"]) <= SUPPORTED and (not args.tasks or t["example_id"] in args.tasks)
        ][: args.limit]
        if args.shard:
            index, count = args.shard
            chosen = chosen[index - 1 :: count]
            args.label = "+".join(filter(None, [args.label, f"shard{index}of{count}"]))
        print(f"{len(chosen)} tasks, {args.repeats} run(s) each, on {args.model}")
        api = api_of(args.model)
        cases: list[Json] = []
        spent = 0.0
        for listed in chosen:
            runs: list[Json] = []
            request = ""
            for _ in range(args.repeats):
                if spent >= args.max_usd:
                    break
                task = world.load(listed["domain"], listed["example_id"])
                request = task.request
                budget = EvaluationBudget(args.task_calls, Decimal(args.task_usd))
                outcome = run_task(
                    world,
                    task,
                    model=args.model,
                    openai=bounded_client(os.environ[api.key_name], budget, base_url=api.base_url),
                    with_rules=not args.without_rules,
                    limit_seconds=args.task_seconds,
                )
                spent += outcome.spent_usd
                runs.append(_run(outcome, budget.blocked))
                mark = "pass" if outcome.score["passed"] else "fail"
                print(
                    f"  {listed['example_id']} {listed['task_name']}: {mark}"
                    f" ({outcome.score['partial_credit']:.2f}, {outcome.seconds}s,"
                    f" ${outcome.spent_usd:.2f}; total ${spent:.2f})"
                )
            if runs:
                cases.append({**listed, "request": request, "runs": runs})
        _write(args, cases, spent)


def _run(outcome: Outcome, blocked: int) -> Json:
    failed = [a for a in outcome.score["assertions"] if not a["passed"] and not a.get("excluded")]
    return {
        "passed": outcome.score["passed"],
        "partial_credit": outcome.score["partial_credit"],
        "failed_checks": failed,
        "status": outcome.status,
        "wait_reason": outcome.wait_reason,
        "timed_out": outcome.timed_out,
        "seconds": outcome.seconds,
        "spent_usd": outcome.spent_usd,
        "model_calls_refused": blocked,
        "tools": outcome.tools,
        "cards_approved": outcome.cards,
        "questions_answered": outcome.questions,
        "answer": outcome.answers[-1] if outcome.answers else "",
        "world_errors": [asdict(c) for c in outcome.calls if c.status >= 400],
        "world_calls": [f"{c.method} {c.url} {c.status} {c.sent}".strip() for c in outcome.calls],
        "cards_left": outcome.cards_left,
        "turns": outcome.turns,
    }


def summary(cases: list[Json]) -> Json:
    """Strict pass rate over every run, mean partial credit, and pass^k: the share of tasks whose
    every one of their k runs passed (k the fewest runs any task had)."""
    runs = [run for case in cases for run in case["runs"]]
    if not runs:
        return {"runs": 0}
    k = min(len(case["runs"]) for case in cases)
    every = sum(all(run["passed"] for run in case["runs"][:k]) for case in cases)
    return {
        "tasks": len(cases),
        "runs": len(runs),
        "pass_rate": round(sum(run["passed"] for run in runs) / len(runs), 3),
        "partial_credit": round(sum(run["partial_credit"] for run in runs) / len(runs), 3),
        f"pass^{k}": round(every / len(cases), 3),
    }


def shard(given: str) -> tuple[int, int]:
    index, _, count = given.partition("/")
    if not (index.isdigit() and count.isdigit() and 1 <= int(index) <= int(count)):
        raise argparse.ArgumentTypeError("a shard is i/n, such as 2/4")
    return int(index), int(count)


def combine(args: argparse.Namespace) -> None:
    """One report from several (a run's shards): their cases together, their spend added."""
    reports = [json.loads(path.read_text()) for path in args.combine]
    args.model = reports[0]["model"]
    args.without_rules = not reports[0]["with_rules"]
    args.label = args.label or "combined"
    cases = [case for report in reports for case in report["cases"]]
    _write(args, cases, sum(float(report["spent_usd"]) for report in reports))


def _write(args: argparse.Namespace, cases: list[Json], spent: float) -> None:
    report: Json = {
        "model": args.model,
        "label": args.label,
        "with_rules": not args.without_rules,
        "run_at": datetime.now(UTC).isoformat(),
        "spent_usd": round(spent, 2),
        "summary": summary(cases),
        "cases": cases,
    }
    name = "+".join(filter(None, [args.model, args.label]))
    results = args.bench_repo / "results" / "automationbench"
    out = results / f"{datetime.now(UTC):%Y-%m-%d}-{name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"]), "->", out)


if __name__ == "__main__":
    main()
