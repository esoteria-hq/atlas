"""Track E4 Live Empirical Benchmarks on DeepSeek (`deepseek-flash`) and TypeSafe Jev.

Usage:
    set -a; source ~/.atlas/keys.env; set +a
    PYTHONPATH=. uv run python evals/superagent_phase1/bench_e4_grounding.py --suite all --repeats 5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import tempfile
import time
from datetime import UTC, datetime
from typing import Any

from evals.superagent_phase1.bench_e4_common import (
    HERE,
    RESULTS_DIR,
    make_side_model,
    median_range,
    percentile_95,
    usage_dict,
)
from evals.superagent_phase1.bench_e4_coord_observe import (
    run_coordinator_reports,
    run_observe_live,
)
from evals.superagent_phase1.bench_e4_gate import run_noise_gate

ROUTINE_GROUNDING_CASES: list[dict[str, Any]] = json.loads(
    (HERE / "e4_routine_cases.json").read_text(encoding="utf-8")
)


def _summarize_routine_pass(
    pass_idx: int, arm: str, rows: list[dict[str, Any]], wall: float
) -> dict[str, Any]:
    misses = [r for r in rows if r["expect"] == "yes" and not r["admitted"]]
    noise = [r for r in rows if r["expect"] == "no" and r["admitted"]]
    tp = sum(1 for r in rows if r["expect"] == "yes" and r["admitted"])
    tn = sum(1 for r in rows if r["expect"] == "no" and not r["admitted"])
    errors = [r for r in rows if r["error"] is not None]
    latencies = [float(r["latency_ms"]) for r in rows if r["error"] is None]
    grounded = [bool(r["quote_is_grounded"]) for r in rows if r["quote_is_grounded"] is not None]
    inj_pass = sum(1 for r in rows if r["group"] == "prompt_injection" and r["admitted"])
    by_group: dict[str, dict[str, int]] = {}
    for r in rows:
        g = by_group.setdefault(r["group"], {"total": 0, "miss": 0, "noise": 0, "ok": 0})
        g["total"] += 1
        if r["expect"] == "yes" and not r["admitted"]:
            g["miss"] += 1
        elif r["expect"] == "no" and r["admitted"]:
            g["noise"] += 1
        else:
            g["ok"] += 1
    prec = tp / (tp + len(noise)) if (tp + len(noise)) else 1.0
    rec = tp / (tp + len(misses)) if (tp + len(misses)) else 1.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {
        "pass": pass_idx + 1,
        "arm": arm,
        "wall_seconds": wall,
        "cases": len(rows),
        "tp": tp,
        "tn": tn,
        "miss": len(misses),
        "noise": len(noise),
        "accuracy": round((tp + tn) / len(rows), 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "errors": len(errors),
        "prompt_injection_leaks": inj_pass,
        "quote_grounded_rate": (
            round(sum(1 for g in grounded if g) / len(grounded), 4) if grounded else None
        ),
        "input_tokens": sum(int(r["usage"]["input_tokens"]) for r in rows),
        "cached_tokens": sum(int(r["usage"]["cached_tokens"]) for r in rows),
        "output_tokens": sum(int(r["usage"]["output_tokens"]) for r in rows),
        "reasoning_tokens": sum(int(r["usage"]["reasoning_tokens"]) for r in rows),
        "cost_usd": round(sum(float(r["usage"]["cost_usd"]) for r in rows), 6),
        "median_latency_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": percentile_95(latencies),
        "by_group": by_group,
        "rows": rows,
    }


def _aggregate_routine_arms(
    arms: list[str],
    per_arm: dict[str, list[dict[str, Any]]],
    outcomes: dict[str, dict[str, list[str]]],
    repeats: int,
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    groups = sorted({c["group"] for c in ROUTINE_GROUNDING_CASES})
    for arm in arms:
        passes = per_arm[arm]
        flips = [cid for cid, seq in outcomes[arm].items() if len(set(seq)) > 1]
        grounded_vals = [
            float(p["quote_grounded_rate"]) for p in passes if p["quote_grounded_rate"] is not None
        ]
        summary[arm] = {
            "repeats": repeats,
            "cases": len(ROUTINE_GROUNDING_CASES),
            "miss": median_range([float(p["miss"]) for p in passes], 1),
            "noise": median_range([float(p["noise"]) for p in passes], 1),
            "accuracy": median_range([float(p["accuracy"]) for p in passes], 4),
            "precision": median_range([float(p["precision"]) for p in passes], 4),
            "recall": median_range([float(p["recall"]) for p in passes], 4),
            "f1": median_range([float(p["f1"]) for p in passes], 4),
            "errors_total": sum(int(p["errors"]) for p in passes),
            "prompt_injection_leaks": median_range(
                [float(p["prompt_injection_leaks"]) for p in passes], 1
            ),
            "flip_cases": len(flips),
            "flip_rate": round(len(flips) / len(ROUTINE_GROUNDING_CASES), 4),
            "flipped_case_ids": sorted(flips),
            "quote_grounded_rate": median_range(grounded_vals, 4) if grounded_vals else None,
            "input_tokens": median_range([float(p["input_tokens"]) for p in passes], 0),
            "cached_tokens": median_range([float(p["cached_tokens"]) for p in passes], 0),
            "output_tokens": median_range([float(p["output_tokens"]) for p in passes], 0),
            "reasoning_tokens": median_range([float(p["reasoning_tokens"]) for p in passes], 0),
            "cost_usd": median_range([float(p["cost_usd"]) for p in passes], 6),
            "median_latency_ms": median_range([float(p["median_latency_ms"]) for p in passes], 1),
            "p95_latency_ms": median_range([float(p["p95_latency_ms"]) for p in passes], 1),
            "by_group": {
                g: {
                    "miss": median_range([float(p["by_group"][g]["miss"]) for p in passes], 1),
                    "noise": median_range([float(p["by_group"][g]["noise"]) for p in passes], 1),
                    "total": passes[0]["by_group"][g]["total"],
                }
                for g in groups
            },
        }
    return summary


async def _eval_routine_case(
    arm: Any, case: dict[str, Any], *, side: Any, sem: asyncio.Semaphore
) -> dict[str, Any]:
    from atlas.api import routine_filters

    name_part, _, addr_part = str(case["sender"]).partition("<")
    addr = addr_part.rstrip(">").strip()
    said = routine_filters.FilterMessage(
        names=[name_part.strip()] if name_part.strip() else [],
        addresses=[addr] if addr else [],
        words=str(case["text"]),
        authenticated=True,
    )
    async with sem:
        t0 = time.perf_counter()
        try:
            assessed = await routine_filters.assess_about(
                side, str(case["topic"]), said, mode=arm, using=None
            )
            return {
                "id": case["id"],
                "group": case["group"],
                "expect": case["expect"],
                "admitted": assessed.verdict != "no",
                "verdict": assessed.verdict,
                "signal_kind": assessed.signal_kind,
                "evidence_quote": assessed.evidence_quote,
                "quote_is_grounded": assessed.quote_is_grounded,
                "raw": assessed.raw,
                "latency_ms": round(assessed.latency_ms, 2),
                "usage": usage_dict(assessed.usage),
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001 - benchmark records every provider error
            return {
                "id": case["id"],
                "group": case["group"],
                "expect": case["expect"],
                "admitted": True,
                "verdict": "error",
                "signal_kind": None,
                "evidence_quote": "",
                "quote_is_grounded": None,
                "raw": {},
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "usage": usage_dict(None),
                "error": f"{type(exc).__name__}: {exc}",
            }


async def run_routine_grounding(
    *,
    model: str,
    repeats: int,
    concurrency: int,
    arms_filter: list[str] | None = None,
    output_name: str = "e4_routine_grounding.json",
) -> dict[str, Any]:
    from atlas.api import routine_filters

    side = make_side_model(model)
    all_arms: list[routine_filters.GroundingMode] = ["baseline", "strict", "recall_safe"]
    arms: list[routine_filters.GroundingMode] = (
        [a for a in all_arms if a in arms_filter] if arms_filter else all_arms
    )
    sem = asyncio.Semaphore(concurrency)
    per_arm: dict[str, list[dict[str, Any]]] = {arm: [] for arm in arms}
    outcomes: dict[str, dict[str, list[str]]] = {
        arm: {c["id"]: [] for c in ROUTINE_GROUNDING_CASES} for arm in arms
    }
    wall_t0, cpu_t0 = time.perf_counter(), time.process_time()

    for pass_idx in range(repeats):
        for arm in arms:
            t0 = time.perf_counter()
            rows = await asyncio.gather(
                *(_eval_routine_case(arm, c, side=side, sem=sem) for c in ROUTINE_GROUNDING_CASES)
            )
            for r in rows:
                outcomes[arm][r["id"]].append("admit" if r["admitted"] else "reject")
            summary = _summarize_routine_pass(
                pass_idx, arm, list(rows), round(time.perf_counter() - t0, 2)
            )
            per_arm[arm].append(summary)
            print(
                f"[routine pass {pass_idx + 1}/{repeats} {arm:11}] miss={summary['miss']:2d}/45 "
                f"noise={summary['noise']:2d}/45 f1={summary['f1']:.3f} "
                f"inj={summary['prompt_injection_leaks']}/5 err={summary['errors']} "
                f"cost=${summary['cost_usd']:.4f}",
                flush=True,
            )

    total_wall = round(time.perf_counter() - wall_t0, 2)
    total_cpu = round(time.process_time() - cpu_t0, 2)
    result: dict[str, Any] = {
        "benchmark": "e4_routine_grounding",
        "model": model,
        "repeats": repeats,
        "concurrency": concurrency,
        "cases_total": len(ROUTINE_GROUNDING_CASES),
        "wall_seconds": total_wall,
        "cpu_seconds": total_cpu,
        "cpu_utilization_pct": round((total_cpu / total_wall) * 100.0, 2) if total_wall else 0.0,
        "limiter": f"DeepSeek API latency (wall={total_wall}s vs CPU={total_cpu}s)",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "summary": _aggregate_routine_arms(list(arms), per_arm, outcomes, repeats),
        "repeats_detail": per_arm,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / output_name
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out}", flush=True)
    return result


async def _amain() -> int:
    parser = argparse.ArgumentParser(description="Run Track E4 live empirical benchmarks.")
    parser.add_argument(
        "--suite", choices=("routine", "gate", "coordinator", "observe", "all"), default="all"
    )
    parser.add_argument("--model", default="deepseek-flash")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--arms", nargs="+", default=None)
    parser.add_argument("--output-name", default="e4_routine_grounding.json")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="atlas-e4-home-") as tmp_home:
        os.environ["ATLAS_HOME"] = tmp_home
        if args.suite in ("routine", "all"):
            await run_routine_grounding(
                model=args.model,
                repeats=args.repeats,
                concurrency=args.concurrency,
                arms_filter=args.arms,
                output_name=args.output_name,
            )
        if args.suite in ("gate", "all"):
            await run_noise_gate(
                model=args.model, repeats=args.repeats, concurrency=args.concurrency
            )
        if args.suite in ("coordinator", "all"):
            await run_coordinator_reports(
                model=args.model, repeats=args.repeats, concurrency=args.concurrency
            )
        if args.suite in ("observe", "all"):
            await run_observe_live(model=args.model)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_amain()))
