"""Run AutomationBench's tasks through Atlas and write the report: separated domain vs simple
scores, strict pass, pass@k / pass^k over repeats, credit and guard metrics, and provenance.

    PYTHONPATH=. uv run python evals/automationbench/run.py --domain simple --limit 5
    PYTHONPATH=. uv run python evals/automationbench/run.py --world automationbench_v150 --limit 5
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
import subprocess
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import openai

from evals.automationbench.run_task import SUPPORTED, Outcome, run_task
from evals.automationbench.transport import Call
from evals.automationbench.world import BENCH_REPO, started

type Json = dict[str, Any]

DOMAINS = ["sales", "marketing", "operations", "support", "finance", "hr", "simple"]
_TRANSIENT_ERRORS: tuple[type[BaseException], ...] = (
    httpx.HTTPError,
    TimeoutError,
    openai.APIConnectionError,
    openai.APITimeoutError,
    openai.InternalServerError,
    openai.RateLimitError,
)
_SHARD_FIELDS = ("model", "with_rules", "world", "atlas_commit")


def build_parser(default_model: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", action="append", choices=DOMAINS, dest="domains")
    parser.add_argument("--task", action="append", type=int, dest="tasks", help="example_id")
    parser.add_argument("--limit", type=int, help="run only the first N chosen tasks")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--model", default=default_model)
    parser.add_argument("--label", default="")
    parser.add_argument("--without-rules", action="store_true", help="send the request alone")
    parser.add_argument("--max-usd", type=float, default=20.0)
    parser.add_argument("--task-usd", default="3")
    parser.add_argument("--task-calls", type=int, default=80)
    parser.add_argument("--task-seconds", type=float, default=900)
    parser.add_argument("--bench-repo", type=Path, default=BENCH_REPO)
    parser.add_argument("--world", default="automationbench", help="world folder under worlds/")
    parser.add_argument(
        "--save-traces", type=Path, default=None, help="directory for per-run trace JSON files"
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=1,
        help="retries per run on transient provider/network errors",
    )
    parser.add_argument(
        "--shard", type=shard, help="i/n: run every n-th chosen task, from the i-th"
    )
    parser.add_argument("--combine", nargs="+", type=Path, help="merge these reports into one")
    return parser


def main() -> None:
    from atlas import config
    from atlas.harness.model_apis import api_of
    from evals.bounded_model import EvaluationBudget, bounded_client

    args = build_parser(config.language_model().model).parse_args()
    if args.combine:
        combine(args)
        return

    with started(args.bench_repo, world=args.world) as world:
        world_meta = world.meta()
        chosen = [
            t
            for t in world.tasks(args.domains or DOMAINS)
            if set(t["apps"]) <= SUPPORTED and (not args.tasks or t["example_id"] in args.tasks)
        ][: args.limit]
        if args.shard:
            index, count = args.shard
            chosen = chosen[index - 1 :: count]
            args.label = "+".join(filter(None, [args.label, f"shard{index}of{count}"]))
        print(f"{len(chosen)} tasks, {args.repeats} run(s) each, on {args.model} ({args.world})")
        api = api_of(args.model)
        cases: list[Json] = []
        spent = 0.0
        for listed in chosen:
            runs: list[Json] = []
            request = ""
            for repeat in range(args.repeats):
                if spent >= args.max_usd:
                    break
                trace_out = (
                    args.save_traces
                    / f"{listed['domain']}-{listed['example_id']}-run{repeat + 1}.json"
                    if args.save_traces
                    else None
                )
                last_request = request

                def attempt(
                    listed: Json = listed, trace_out: Path | None = trace_out
                ) -> tuple[str, Outcome, int]:
                    nonlocal last_request
                    task = world.load(listed["domain"], listed["example_id"])
                    last_request = task.request
                    budget = EvaluationBudget(args.task_calls, Decimal(args.task_usd))
                    outcome = run_task(
                        world,
                        task,
                        model=args.model,
                        openai=bounded_client(
                            os.environ[api.key_name], budget, base_url=api.base_url
                        ),
                        with_rules=not args.without_rules,
                        limit_seconds=args.task_seconds,
                        trace_out=trace_out,
                    )
                    return task.request, outcome, budget.blocked

                got_request, outcome, blocked = run_with_retries(attempt, retries=args.retries)
                request = got_request or last_request
                spent += outcome.spent_usd
                runs.append(_run(outcome, blocked))
                mark = (
                    "infra_error"
                    if outcome.infra_error
                    else ("pass" if outcome.score.get("passed") else "fail")
                )
                credit = float(outcome.score.get("partial_credit", 0.0))
                print(
                    f"  {listed['example_id']} {listed['task_name']}: {mark}"
                    f" ({credit:.2f}, {outcome.seconds}s,"
                    f" ${outcome.spent_usd:.2f}; total ${spent:.2f})"
                )
            if runs:
                cases.append({**listed, "request": request, "runs": runs})
        _write(args, cases, spent, world_meta=world_meta)


def _infra_outcome(error: str) -> Outcome:
    return Outcome(
        score={"passed": False, "partial_credit": 0.0, "positive_credit": 0.0, "assertions": []},
        status="failed",
        wait_reason=None,
        seconds=0.0,
        infra_error=error[:500],
    )


def run_with_retries(
    attempt: Callable[[], tuple[str, Outcome, int]], *, retries: int
) -> tuple[str, Outcome, int]:
    total = max(1, 1 + retries)
    last_error = ""
    for index in range(total):
        try:
            return attempt()
        except _TRANSIENT_ERRORS as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if index + 1 >= total:
                return "", _infra_outcome(last_error), 0
    return "", _infra_outcome(last_error), 0


def _format_call(call: Call) -> str:
    parts = [call.method, call.url, str(call.status)]
    if call.failed:
        parts.append("FAIL")
        if call.error:
            parts.append(call.error)
    if call.sent:
        parts.append(call.sent)
    return " ".join(parts)


def _run(outcome: Outcome, blocked: int) -> Json:
    assertions = outcome.score.get("assertions", [])
    failed = [a for a in assertions if not a.get("passed") and not a.get("excluded")]
    partial = float(outcome.score.get("partial_credit", 0.0))
    positive = (
        float(outcome.score["positive_credit"]) if "positive_credit" in outcome.score else partial
    )
    return {
        "passed": bool(outcome.score.get("passed", False)),
        "partial_credit": partial,
        "positive_credit": positive,
        "guard_violations": int(outcome.score.get("guard_violations", 0)),
        "assertion_errors": dict(outcome.score.get("assertion_errors") or {}),
        "failed_checks": failed,
        "status": outcome.status,
        "wait_reason": outcome.wait_reason,
        "timed_out": outcome.timed_out,
        "infra_error": outcome.infra_error,
        "seconds": outcome.seconds,
        "spent_usd": outcome.spent_usd,
        "model_calls_refused": blocked,
        "tools": outcome.tools,
        "cards_approved": outcome.cards,
        "questions_answered": outcome.questions,
        "answer": outcome.answers[-1] if outcome.answers else "",
        "world_errors": [asdict(c) for c in outcome.calls if c.failed],
        "world_calls": [_format_call(c) for c in outcome.calls],
        "cards_left": outcome.cards_left,
        "turns": outcome.turns,
    }


record_run = _run


def _metrics(subset: list[Json]) -> Json:
    cases = [case for case in subset if case.get("runs")]
    runs = [run for case in cases for run in case["runs"]]
    if not runs:
        return {"runs": 0}
    k = min(len(case["runs"]) for case in cases)
    any_pass = sum(any(run.get("passed") for run in case["runs"][:k]) for case in cases)
    all_pass = sum(all(run.get("passed") for run in case["runs"][:k]) for case in cases)
    n_runs = len(runs)
    n_tasks = len(cases)
    guards = [int(run.get("guard_violations", 0)) for run in runs]
    return {
        "tasks": n_tasks,
        "runs": n_runs,
        "pass_rate": round(sum(bool(run.get("passed")) for run in runs) / n_runs, 3),
        f"pass@{k}": round(any_pass / n_tasks, 3),
        f"pass^{k}": round(all_pass / n_tasks, 3),
        "partial_credit": round(
            sum(float(run.get("partial_credit", 0.0)) for run in runs) / n_runs, 3
        ),
        "positive_credit": round(
            sum(float(run.get("positive_credit", run.get("partial_credit", 0.0))) for run in runs)
            / n_runs,
            3,
        ),
        "guard_violations": sum(guards),
        "guard_violation_rate": round(sum(count > 0 for count in guards) / n_runs, 3),
        "questions_total": sum(len(run.get("questions_answered") or []) for run in runs),
        "timeout_rate": round(sum(bool(run.get("timed_out")) for run in runs) / n_runs, 3),
        "infra_error_rate": round(sum(bool(run.get("infra_error")) for run in runs) / n_runs, 3),
        "mean_usd": round(sum(float(run.get("spent_usd", 0.0)) for run in runs) / n_runs, 4),
        "mean_seconds": round(sum(float(run.get("seconds", 0.0)) for run in runs) / n_runs, 1),
    }


def summary(cases: list[Json]) -> Json:
    """Separated domain (multi-step business) vs simple scores, per-domain metrics, and overall."""
    domain_cases = [case for case in cases if case.get("domain") != "simple"]
    simple_cases = [case for case in cases if case.get("domain") == "simple"]
    domains = sorted({str(case["domain"]) for case in cases if case.get("domain")})
    by_domain = {d: _metrics([c for c in cases if c.get("domain") == d]) for d in domains}
    return {
        "domain": _metrics(domain_cases),
        "simple": _metrics(simple_cases),
        "by_domain": by_domain,
        "all": _metrics(cases),
    }


def shard(given: str) -> tuple[int, int]:
    index, _, count = given.partition("/")
    if not (index.isdigit() and count.isdigit() and 1 <= int(index) <= int(count)):
        raise argparse.ArgumentTypeError("a shard is i/n, such as 2/4")
    return int(index), int(count)


def _shard_value(report: Json, field: str) -> Any:
    if field == "world":
        return report.get("world", "automationbench")
    if field == "atlas_commit":
        return report.get("atlas_commit", "")
    return report.get(field)


def combine(args: argparse.Namespace) -> None:
    reports = [json.loads(path.read_text()) for path in args.combine]
    if not reports:
        raise ValueError("no shard reports to combine")
    first = reports[0]
    for path, report in zip(args.combine[1:], reports[1:], strict=True):
        for field in _SHARD_FIELDS:
            expected = _shard_value(first, field)
            actual = _shard_value(report, field)
            if actual != expected:
                raise ValueError(f"shard mismatch on {field} in {path}: {actual!r} != {expected!r}")
    args.model = first["model"]
    args.without_rules = not first["with_rules"]
    args.world = _shard_value(first, "world")
    args.label = args.label or "combined"
    cases = [case for report in reports for case in report["cases"]]
    _write(
        args,
        cases,
        sum(float(report["spent_usd"]) for report in reports),
        world_meta=dict(first.get("world_meta") or {}),
        atlas_commit=_shard_value(first, "atlas_commit"),
        bench_commit=str(first.get("bench_commit") or ""),
    )


def _git_commit(repo: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _write(
    args: argparse.Namespace,
    cases: list[Json],
    spent: float,
    *,
    world_meta: Json | None = None,
    atlas_commit: str | None = None,
    bench_commit: str | None = None,
) -> Path:
    world_name = str(getattr(args, "world", "automationbench") or "automationbench")
    report: Json = {
        "model": args.model,
        "label": args.label,
        "with_rules": not args.without_rules,
        "world": world_name,
        "world_meta": world_meta if world_meta is not None else {},
        "atlas_commit": (
            atlas_commit
            if atlas_commit is not None
            else _git_commit(Path(__file__).resolve().parents[2])
        ),
        "bench_commit": (
            bench_commit if bench_commit is not None else _git_commit(args.bench_repo)
        ),
        "run_at": datetime.now(UTC).isoformat(),
        "spent_usd": round(spent, 2),
        "summary": summary(cases),
        "cases": cases,
    }
    name = "+".join(filter(None, [args.model, args.label]))
    results = args.bench_repo / "results" / world_name
    out = results / f"{datetime.now(UTC):%Y-%m-%d}-{name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"]), "->", out)
    return out


if __name__ == "__main__":
    main()
