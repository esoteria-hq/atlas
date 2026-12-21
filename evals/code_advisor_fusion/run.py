"""Benchmark runner comparing single-model Atlas Code vs. `CodeAdvisor` Fusion Pairing.

Drives real Atlas Code sessions (`Agent(..., surface="code", toolset="code")`) inside isolated
temporary git repositories and evaluates each run against hidden `pytest` suites while measuring
pass rate, USD cost, prompt cache hit rate, and `CodeAdvisor` phase counts."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast

from atlas import config, paths
from atlas.harness.agent import Agent
from atlas.harness.events import ToolComplete, ToolStart
from atlas.harness.openai_transport import client_from_config
from atlas.store import code_sessions
from atlas.store.code_sessions import CodeAdvisorEffort, CodeSession
from atlas.store.db import connect
from atlas.store.sessions import create_session, set_title
from evals.code_advisor_fusion.tasks import (
    TASKS,
    TASKS_BY_ID,
    CodingTask,
    materialize_task,
    run_hidden_tests,
)
from evals.runner import vault_key

type RunMode = Literal["single", "fusion"]
_SCRIPT_PATH = str(Path(__file__).resolve())
_REPO_ROOT = str(Path(__file__).resolve().parents[2])


@dataclass(frozen=True)
class TaskMetrics:
    """Measured outcome of running one coding task in one harness mode."""

    task_id: str
    category: str
    mode: RunMode
    passed: bool
    writer_model: str
    advisor_model: str | None
    advisor_effort: str
    cost_usd: float
    input_tokens: int
    cached_input_tokens: int
    cache_hit_pct: float
    tool_calls: int
    advisor_calls: int
    advisor_phases: dict[str, int]
    elapsed_s: float
    verifier_tail: str
    uncached_input_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    model_calls: int = 0
    tool_errors: int = 0


@dataclass(frozen=True)
class ModeSummary:
    """Aggregate benchmark summary for one mode (`single` or `fusion`)."""

    mode: RunMode
    tasks: int
    passed: int
    pass_rate_pct: float
    avg_cost_usd: float
    total_cost_usd: float
    cache_hit_pct: float
    avg_elapsed_s: float
    advisor_calls: int
    avg_input_tokens: int = 0
    avg_output_tokens: int = 0
    avg_model_calls: float = 0.0
    total_tool_errors: int = 0


def summarize_mode(mode: RunMode, results: Sequence[TaskMetrics]) -> ModeSummary:
    """Compute aggregate pass rate, cost, tokens, cache hit %, errors, and timing for `results`."""
    count = len(results)
    if count == 0:
        return ModeSummary(mode, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
    passed = sum(1 for item in results if item.passed)
    total_cost = sum(item.cost_usd for item in results)
    total_in = sum(item.input_tokens for item in results)
    total_cached = sum(item.cached_input_tokens for item in results)
    total_out = sum(item.output_tokens for item in results)
    total_calls = sum(item.model_calls for item in results)
    total_errors = sum(item.tool_errors for item in results)
    total_elapsed = sum(item.elapsed_s for item in results)
    total_advisor = sum(item.advisor_calls for item in results)
    return ModeSummary(
        mode=mode,
        tasks=count,
        passed=passed,
        pass_rate_pct=round((passed / count) * 100.0, 1),
        avg_cost_usd=round(total_cost / count, 5),
        total_cost_usd=round(total_cost, 5),
        cache_hit_pct=round((total_cached / total_in) * 100.0, 1) if total_in else 0.0,
        avg_elapsed_s=round(total_elapsed / count, 2),
        advisor_calls=total_advisor,
        avg_input_tokens=round(total_in / count),
        avg_output_tokens=round(total_out / count),
        avg_model_calls=round(total_calls / count, 1),
        total_tool_errors=total_errors,
    )


def format_comparison_markdown(
    single_results: Sequence[TaskMetrics],
    fusion_results: Sequence[TaskMetrics],
) -> str:
    """Render a side-by-side Markdown report for single vs. fusion runs."""
    lines = ["# Atlas Code `CodeAdvisor` Fusion Benchmark", ""]
    summaries: list[ModeSummary] = []
    if single_results:
        summaries.append(summarize_mode("single", single_results))
    if fusion_results:
        summaries.append(summarize_mode("fusion", fusion_results))

    lines.append(
        "| Mode | Pass rate | Passed | Avg cost ($) | Avg in tok | Avg out tok "
        "| Cache hit % | Avg calls | Tool errs | Avg time (s) | Advisor calls |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for s in summaries:
        lines.append(
            f"| `{s.mode}` | {s.pass_rate_pct:.1f}% | {s.passed}/{s.tasks} | "
            f"${s.avg_cost_usd:.5f} | {s.avg_input_tokens:,} | {s.avg_output_tokens:,} | "
            f"{s.cache_hit_pct:.1f}% | {s.avg_model_calls:.1f} | {s.total_tool_errors} | "
            f"{s.avg_elapsed_s:.2f} | {s.advisor_calls} |"
        )

    if single_results and fusion_results:
        s_sum = summaries[0]
        f_sum = summaries[1]
        delta_pp = round(f_sum.pass_rate_pct - s_sum.pass_rate_pct, 1)
        delta_cost = round(f_sum.avg_cost_usd - s_sum.avg_cost_usd, 5)
        sign_pp = "+" if delta_pp >= 0 else ""
        sign_cost = "+" if delta_cost >= 0 else ""
        lines.extend(
            [
                "",
                f"**Fusion delta:** {sign_pp}{delta_pp:.1f} pp pass rate, "
                f"{sign_cost}${delta_cost:.5f} avg cost/task.",
            ]
        )

    lines.extend(["", "## Per-task breakdown", ""])
    lines.append(
        "| Task | Category | Mode | Pass | Cost ($) | In tok | Out tok "
        "| Cache % | Calls | Tool errs | Advisor | Time (s) |"
    )
    lines.append(
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
    )
    for item in [*single_results, *fusion_results]:
        verdict = "PASS" if item.passed else "FAIL"
        lines.append(
            f"| `{item.task_id}` | {item.category} | `{item.mode}` | {verdict} | "
            f"${item.cost_usd:.5f} | {item.input_tokens:,} | {item.output_tokens:,} | "
            f"{item.cache_hit_pct:.1f}% | {item.model_calls} | {item.tool_errors} | "
            f"{item.advisor_calls} | {item.elapsed_s:.2f} |"
        )
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class _UsageTotals:
    cost_usd: float
    uncached_input_tokens: int
    cached_tokens: int
    cache_write_tokens: int
    output_tokens: int
    reasoning_tokens: int
    model_calls: int

    @property
    def total_input_tokens(self) -> int:
        return self.uncached_input_tokens + self.cached_tokens + self.cache_write_tokens


def _usage_totals(connection: object, session_id: str) -> _UsageTotals:
    import sqlite3

    db = cast(sqlite3.Connection, connection)
    row = db.execute(
        "SELECT COALESCE(SUM(cost_usd), 0.0), COALESCE(SUM(input_tokens), 0), "
        "COALESCE(SUM(cached_tokens), 0), COALESCE(SUM(cache_write_tokens), 0), "
        "COALESCE(SUM(output_tokens), 0), COALESCE(SUM(reasoning_tokens), 0), "
        "COUNT(*) FROM usage WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    if row is None:
        return _UsageTotals(0.0, 0, 0, 0, 0, 0, 0)
    return _UsageTotals(
        cost_usd=float(row[0]),
        uncached_input_tokens=int(row[1]),
        cached_tokens=int(row[2]),
        cache_write_tokens=int(row[3]),
        output_tokens=int(row[4]),
        reasoning_tokens=int(row[5]),
        model_calls=int(row[6]),
    )


def _seed_api_keys_from_keys_env() -> None:
    """Populate missing provider API keys from `~/.atlas/keys.env` before swapping `ATLAS_HOME`."""
    key_file = paths.atlas_home() / "keys.env"
    if not key_file.is_file():
        return
    try:
        lines = key_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        key = name.strip()
        val = value.strip().strip('"').strip("'")
        if key and val and not os.environ.get(key):
            os.environ[key] = val


@dataclass(frozen=True)
class _RunTurnStats:
    usage: _UsageTotals
    tool_calls: int
    tool_errors: int
    advisor_calls: int
    advisor_phases: dict[str, int]


def _build_dry_run_client(task: CodingTask, mode: RunMode) -> object:
    from tests.fakes.fake_openai import FakeOpenAI, ToolCall

    fake = FakeOpenAI()
    if mode == "fusion":
        fake.reply(
            ToolCall(
                "CodeAdvisor",
                {"question": f"Plan approach for {task.task_id}.", "phase": "plan"},
            )
        )
        fake.reply("Start by checking edge cases and running pytest.")
        fake.reply(
            ToolCall(
                "CodeAdvisor",
                {"question": f"Verify final diff for {task.task_id}.", "phase": "verify"},
            )
        )
        fake.reply("Dry-run verification complete.")
    fake.reply(f"Completed dry-run for {task.task_id}.")
    return fake.client()


async def _execute_code_turn(
    task: CodingTask,
    repo: Path,
    *,
    mode: RunMode,
    writer_model: str,
    effective_advisor: str | None,
    advisor_effort: CodeAdvisorEffort,
    step_budget: int,
    dry_run: bool,
) -> _RunTurnStats:
    from openai import AsyncOpenAI

    lm = replace(config.language_model(), model=writer_model)
    openai_client = (
        cast(AsyncOpenAI, _build_dry_run_client(task, mode))
        if dry_run
        else client_from_config(writer_model)
    )
    tool_calls = 0
    tool_errors = 0
    advisor_calls = 0
    advisor_phases: dict[str, int] = {"plan": 0, "working": 0, "verify": 0}
    with closing(connect()) as connection:
        session_id = f"eval-{mode}-{task.task_id}"
        now_ts = datetime.now(UTC).timestamp()
        create_session(
            connection,
            session_id,
            source="chat",
            model=writer_model,
            now=now_ts,
            surface="code",
        )
        set_title(connection, session_id, task.task_id, source="rep")
        code_sessions.upsert(
            connection,
            CodeSession(
                session_id=session_id,
                workspace_root=str(repo),
                branch="main",
                repo=task.task_id,
                approval_mode="auto",
                advisor_model=effective_advisor,
                advisor_effort=advisor_effort if effective_advisor else None,
                model_override=writer_model,
                step_budget=step_budget,
                updated_at=now_ts,
            ),
        )
        agent = Agent(
            connection,
            openai_client,
            language_model=lm,
            profile="eval",
            clock=lambda: datetime.now(UTC),
        )
        run = agent.run(
            session_id,
            task.prompt,
            trigger="chat",
            toolset="code",
            surface="code",
        )
        async for event in run.events:
            if isinstance(event, ToolStart):
                tool_calls += 1
                if event.name == "CodeAdvisor":
                    advisor_calls += 1
                    phase = str(event.arguments.get("phase") or "")
                    if phase in advisor_phases:
                        advisor_phases[phase] += 1
            elif isinstance(event, ToolComplete) and not event.ok:
                tool_errors += 1
        await agent.aclose()
        usage = _usage_totals(connection, session_id)
    return _RunTurnStats(
        usage=usage,
        tool_calls=tool_calls,
        tool_errors=tool_errors,
        advisor_calls=advisor_calls,
        advisor_phases=advisor_phases,
    )


async def run_one_task(
    task: CodingTask,
    *,
    mode: RunMode,
    writer_model: str,
    advisor_model: str | None,
    advisor_effort: CodeAdvisorEffort,
    step_budget: int = 40,
    dry_run: bool = False,
) -> TaskMetrics:
    """Execute `task` inside an isolated throwaway profile and git repo, then run hidden tests."""
    started = time.monotonic()
    effective_advisor = advisor_model if mode == "fusion" else None
    if not dry_run:
        _seed_api_keys_from_keys_env()
    previous_home = os.environ.get("ATLAS_HOME")
    previous_vault = os.environ.get("ATLAS_VAULT_KEY")
    cleared_keys: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix=f"atlas-fusion-eval-{task.task_id}-") as root_str:
        root = Path(root_str)
        home = root / "home"
        home.mkdir()
        repo = materialize_task(task, root / "workspaces")
        os.environ["ATLAS_HOME"] = str(home)
        os.environ["ATLAS_VAULT_KEY"] = vault_key()
        if dry_run:
            for key_name in config.API_KEYS.values():
                if key_name in os.environ:
                    cleared_keys[key_name] = os.environ.pop(key_name)
        try:
            stats = await _execute_code_turn(
                task,
                repo,
                mode=mode,
                writer_model=writer_model,
                effective_advisor=effective_advisor,
                advisor_effort=advisor_effort,
                step_budget=step_budget,
                dry_run=dry_run,
            )
            passed, verifier_out = run_hidden_tests(task, repo)
        finally:
            if previous_home is None:
                os.environ.pop("ATLAS_HOME", None)
            else:
                os.environ["ATLAS_HOME"] = previous_home
            if previous_vault is None:
                os.environ.pop("ATLAS_VAULT_KEY", None)
            else:
                os.environ["ATLAS_VAULT_KEY"] = previous_vault
            os.environ.update(cleared_keys)

    elapsed = round(time.monotonic() - started, 2)
    usage = stats.usage
    total_input = usage.total_input_tokens
    cache_pct = round((usage.cached_tokens / total_input) * 100.0, 1) if total_input else 0.0
    tail = "\n".join(verifier_out.splitlines()[-6:])
    return TaskMetrics(
        task_id=task.task_id,
        category=task.category,
        mode=mode,
        passed=passed,
        writer_model=writer_model,
        advisor_model=effective_advisor,
        advisor_effort=advisor_effort if effective_advisor else "",
        cost_usd=round(usage.cost_usd, 6),
        input_tokens=total_input,
        cached_input_tokens=usage.cached_tokens,
        cache_hit_pct=cache_pct,
        tool_calls=stats.tool_calls,
        advisor_calls=stats.advisor_calls,
        advisor_phases=stats.advisor_phases,
        elapsed_s=elapsed,
        verifier_tail=tail,
        uncached_input_tokens=usage.uncached_input_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        output_tokens=usage.output_tokens,
        reasoning_tokens=usage.reasoning_tokens,
        model_calls=usage.model_calls,
        tool_errors=stats.tool_errors,
    )


async def _run_task_subprocess(
    task: CodingTask,
    *,
    mode: RunMode,
    writer_model: str,
    advisor_model: str,
    advisor_effort: CodeAdvisorEffort,
    step_budget: int,
    dry_run: bool,
) -> TaskMetrics:
    cmd = [
        sys.executable,
        _SCRIPT_PATH,
        "--worker-task",
        task.task_id,
        "--mode",
        mode,
        "--writer-model",
        writer_model,
        "--advisor-model",
        advisor_model,
        "--advisor-effort",
        advisor_effort,
        "--step-budget",
        str(step_budget),
    ]
    if dry_run:
        cmd.append("--dry-run")
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "PYTHONPATH": _REPO_ROOT},
    )
    stdout_bytes, stderr_bytes = await proc.communicate()
    if proc.returncode != 0:
        err = stderr_bytes.decode("utf-8", errors="replace").strip()
        raise subprocess.CalledProcessError(proc.returncode or 1, cmd, stderr=err)
    lines = [ln for ln in stdout_bytes.decode("utf-8", errors="replace").splitlines() if ln.strip()]
    data = json.loads(lines[-1])
    return TaskMetrics(**data)


async def run_suite(
    tasks: Sequence[CodingTask],
    *,
    mode: Literal["single", "fusion", "compare"],
    writer_model: str,
    advisor_model: str,
    advisor_effort: CodeAdvisorEffort,
    step_budget: int = 40,
    dry_run: bool = False,
    concurrency: int = 1,
) -> tuple[list[TaskMetrics], list[TaskMetrics]]:
    """Run all selected `tasks` in `single`, `fusion`, or both (`compare`) modes."""
    single_out: list[TaskMetrics] = []
    fusion_out: list[TaskMetrics] = []
    modes: tuple[RunMode, ...] = ("single", "fusion") if mode == "compare" else (mode,)
    jobs: list[tuple[RunMode, CodingTask]] = [
        (run_mode, task) for run_mode in modes for task in tasks
    ]

    if concurrency <= 1:
        results = [
            await run_one_task(
                task,
                mode=run_mode,
                writer_model=writer_model,
                advisor_model=advisor_model,
                advisor_effort=advisor_effort,
                step_budget=step_budget,
                dry_run=dry_run,
            )
            for run_mode, task in jobs
        ]
    else:
        sem = asyncio.Semaphore(concurrency)

        async def _bounded(run_mode: RunMode, task: CodingTask) -> TaskMetrics:
            async with sem:
                return await _run_task_subprocess(
                    task,
                    mode=run_mode,
                    writer_model=writer_model,
                    advisor_model=advisor_model,
                    advisor_effort=advisor_effort,
                    step_budget=step_budget,
                    dry_run=dry_run,
                )

        results = list(await asyncio.gather(*(_bounded(m, t) for m, t in jobs)))

    for result in results:
        if result.mode == "single":
            single_out.append(result)
        else:
            fusion_out.append(result)
    return single_out, fusion_out


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark Atlas Code single vs. Fusion Pairing")
    parser.add_argument("--mode", choices=("single", "fusion", "compare"), default="compare")
    parser.add_argument("--writer-model", default=config.language_model().model)
    parser.add_argument("--advisor-model", default="auto")
    parser.add_argument(
        "--advisor-effort",
        choices=("low", "medium", "high", "xhigh", "max"),
        default="max",
    )
    parser.add_argument("--step-budget", type=int, default=40)
    parser.add_argument("--tasks", default="", help="Comma-separated task ids (default: all)")
    parser.add_argument("--concurrency", type=int, default=1, help="Parallel worker processes")
    parser.add_argument("--worker-task", default="", help=argparse.SUPPRESS)
    parser.add_argument("--dry-run", action="store_true", help="Run offline on FakeOpenAI ($0)")
    parser.add_argument("--save", action="store_true", help="Write JSON and Markdown into results/")
    return parser.parse_args(argv)


def _save_report(
    args: argparse.Namespace,
    single_out: Sequence[TaskMetrics],
    fusion_out: Sequence[TaskMetrics],
    report: str,
) -> None:
    results_dir = Path(__file__).parent / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    tag = f"{stamp}-{args.mode}{'-dry' if args.dry_run else ''}"
    payload = {
        "timestamp_utc": stamp,
        "mode": args.mode,
        "writer_model": args.writer_model,
        "advisor_model": args.advisor_model,
        "advisor_effort": args.advisor_effort,
        "dry_run": args.dry_run,
        "single": [asdict(item) for item in single_out],
        "fusion": [asdict(item) for item in fusion_out],
    }
    (results_dir / f"{tag}.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (results_dir / f"{tag}.md").write_text(report, encoding="utf-8")
    print(f"Saved results to {results_dir / tag}.{{json,md}}")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.worker_task:
        task = TASKS_BY_ID[args.worker_task]
        run_mode: RunMode = "single" if args.mode == "single" else "fusion"
        metric = asyncio.run(
            run_one_task(
                task,
                mode=run_mode,
                writer_model=args.writer_model,
                advisor_model=args.advisor_model,
                advisor_effort=cast(CodeAdvisorEffort, args.advisor_effort),
                step_budget=args.step_budget,
                dry_run=args.dry_run,
            )
        )
        print(json.dumps(asdict(metric)))
        return 0

    if args.tasks.strip():
        selected: list[CodingTask] = []
        for raw_id in args.tasks.split(","):
            task_id = raw_id.strip()
            if task_id not in TASKS_BY_ID:
                print(f"Unknown task id: {task_id!r}", file=sys.stderr)
                return 2
            selected.append(TASKS_BY_ID[task_id])
    else:
        selected = list(TASKS)

    single_out, fusion_out = asyncio.run(
        run_suite(
            selected,
            mode=args.mode,
            writer_model=args.writer_model,
            advisor_model=args.advisor_model,
            advisor_effort=cast(CodeAdvisorEffort, args.advisor_effort),
            step_budget=args.step_budget,
            dry_run=args.dry_run,
            concurrency=max(1, args.concurrency),
        )
    )
    report = format_comparison_markdown(single_out, fusion_out)
    print(report)
    if args.save:
        _save_report(args, single_out, fusion_out, report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
