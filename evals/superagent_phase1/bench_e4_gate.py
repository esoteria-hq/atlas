"""Benchmark 2 for Track E4: 48-case Atlas Noise Gate (live Jev vs LLMDecider Arm 0/1/2)."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import statistics
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from evals.superagent_phase1.bench_e4_common import (
    NOW,
    RESULTS_DIR,
    clock,
    make_side_model,
    median_range,
    percentile_95,
    usage_dict,
)


def _asked_words(_db: sqlite3.Connection, item: Any) -> str | None:
    return cast(str | None, getattr(item, "asked", None))


def _summarize_gate_pass(
    pass_idx: int, arm: str, rows: list[dict[str, Any]], wall: float
) -> dict[str, Any]:
    misses = [r for r in rows if r["expect"] == "wake" and not r["woke"]]
    noise = [r for r in rows if r["expect"] == "asleep" and r["woke"]]
    either_rows = [r for r in rows if r["expect"] == "either"]
    scored_rows = [r for r in rows if r["expect"] != "either"]
    ok = len(scored_rows) - len(misses) - len(noise)
    errors = [r for r in rows if r["error"] is not None]
    item_wrong = sum(1 for r in rows if r["item_ok"] is False)
    latencies = [float(r["latency_ms"]) for r in rows if r["error"] is None]
    grounded = [bool(r["quote_grounded"]) for r in rows if r["quote_grounded"] is not None]
    return {
        "pass": pass_idx + 1,
        "arm": arm,
        "wall_seconds": wall,
        "cases": len(rows),
        "scored_cases": len(scored_rows),
        "either_cases": len(either_rows),
        "ok": ok,
        "miss": len(misses),
        "noise": len(noise),
        "accuracy_scored": round(ok / len(scored_rows), 4),
        "item_wrong": item_wrong,
        "errors": len(errors),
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
        "rows": rows,
    }


def _aggregate_gate_arms(
    arms: list[str],
    cases: list[dict[str, Any]],
    per_arm: dict[str, list[dict[str, Any]]],
    outcomes: dict[str, dict[str, list[str]]],
    repeats: int,
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for arm in arms:
        passes = per_arm[arm]
        flips = [cid for cid, seq in outcomes[arm].items() if len(set(seq)) > 1]
        scored_flips = [
            cid for cid in flips if next(c["expect"] for c in cases if c["id"] == cid) != "either"
        ]
        grounded_vals = [
            float(p["quote_grounded_rate"]) for p in passes if p["quote_grounded_rate"] is not None
        ]
        summary[arm] = {
            "repeats": repeats,
            "cases": len(cases),
            "scored_cases": passes[0]["scored_cases"],
            "ok": median_range([float(p["ok"]) for p in passes], 1),
            "miss": median_range([float(p["miss"]) for p in passes], 1),
            "noise": median_range([float(p["noise"]) for p in passes], 1),
            "accuracy_scored": median_range([float(p["accuracy_scored"]) for p in passes], 4),
            "item_wrong": median_range([float(p["item_wrong"]) for p in passes], 1),
            "errors_total": sum(int(p["errors"]) for p in passes),
            "flip_cases_all": len(flips),
            "flip_cases_scored": len(scored_flips),
            "flip_rate_scored": round(len(scored_flips) / int(passes[0]["scored_cases"]), 4),
            "flipped_scored_ids": sorted(scored_flips),
            "quote_grounded_rate": median_range(grounded_vals, 4) if grounded_vals else None,
            "input_tokens": median_range([float(p["input_tokens"]) for p in passes], 0),
            "cached_tokens": median_range([float(p["cached_tokens"]) for p in passes], 0),
            "output_tokens": median_range([float(p["output_tokens"]) for p in passes], 0),
            "reasoning_tokens": median_range([float(p["reasoning_tokens"]) for p in passes], 0),
            "cost_usd": median_range([float(p["cost_usd"]) for p in passes], 6),
            "median_latency_ms": median_range([float(p["median_latency_ms"]) for p in passes], 1),
            "p95_latency_ms": median_range([float(p["p95_latency_ms"]) for p in passes], 1),
        }
    return summary


async def _eval_gate_case(
    arm: str,
    item_tuple: tuple[dict[str, Any], Any, str, dict[str, Any], list[Any]],
    *,
    jev_client: Any,
    side: Any,
    database: sqlite3.Connection,
    setting: Any,
    sem: asyncio.Semaphore,
) -> dict[str, Any]:
    from atlas.api import ambient_decision, llm_decider

    case, obs, st, asked, open_now = item_tuple
    async with sem:
        t0 = time.perf_counter()
        try:
            if arm == "jev":
                answers = await jev_client.decide(setting.model, st, asked, within=15.0)
                telem: dict[str, Any] = {
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "usage": usage_dict(None),
                    "grounding": {},
                    "quote_grounded": None,
                    "gate_rejected": False,
                }
            else:
                gmode = cast(
                    Any,
                    {
                        "llm_baseline": "baseline",
                        "llm_strict": "strict",
                        "llm_recall_safe": "recall_safe",
                    }[arm],
                )
                dec = llm_decider.LLMDecider(
                    side, database, clock, within=30.0, grounding_mode=gmode
                )
                answers = await dec.decide(setting.model, st, asked, within=30.0)
                telem = dec.last_telemetry
            settled_ans = ambient_decision.settled(obs, answers)
            picked = settled_ans.picked.get("which_item")
            watched = any(it.id == picked and it.asked for it in open_now)
            woke = ambient_decision.woke(settled_ans, setting) or watched
            return {
                "id": case["id"],
                "expect": case["expect"],
                "woke": woke,
                "item_expected": case.get("item"),
                "item_picked": picked,
                "item_ok": None if case.get("item") is None else (picked == case.get("item")),
                "stops": ambient_decision.stops(settled_ans, setting),
                "grounding": telem.get("grounding", {}),
                "quote_grounded": telem.get("quote_grounded"),
                "gate_rejected": telem.get("gate_rejected", False),
                "latency_ms": telem.get(
                    "latency_ms", round((time.perf_counter() - t0) * 1000.0, 2)
                ),
                "usage": telem.get("usage", usage_dict(None)),
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001 - benchmark records every provider error
            return {
                "id": case["id"],
                "expect": case["expect"],
                "woke": True,
                "item_expected": case.get("item"),
                "item_picked": None,
                "item_ok": False if case.get("item") else None,
                "stops": [],
                "grounding": {},
                "quote_grounded": None,
                "gate_rejected": False,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "usage": usage_dict(None),
                "error": f"{type(exc).__name__}: {exc}",
            }


async def run_noise_gate(*, model: str, repeats: int, concurrency: int) -> dict[str, Any]:
    from atlas import config
    from atlas.api import ambient_decision
    from atlas.integrations.typesafe import TypeSafe
    from atlas.store.db import connect
    from evals.noise import gate as noise_gate

    typesafe_key = os.environ.get("TYPESAFE_API_KEY", "")
    if not typesafe_key:
        raise RuntimeError("TYPESAFE_API_KEY is required for Benchmark 2 (Noise Gate).")
    side = make_side_model(model)
    corpus = noise_gate.load()
    cases: list[dict[str, Any]] = corpus["cases"]
    items: dict[str, Any] = corpus["items"]
    arms = ["jev", "llm_baseline", "llm_strict", "llm_recall_safe"]
    sem_llm, sem_jev = asyncio.Semaphore(concurrency), asyncio.Semaphore(min(8, concurrency))
    wall_t0, cpu_t0 = time.perf_counter(), time.process_time()
    per_arm: dict[str, list[dict[str, Any]]] = {arm: [] for arm in arms}
    outcomes: dict[str, dict[str, list[str]]] = {arm: {c["id"]: [] for c in cases} for arm in arms}

    with tempfile.TemporaryDirectory(prefix="atlas-e4-gate-") as tmp:
        prev_home = os.environ.get("ATLAS_HOME")
        os.environ["ATLAS_HOME"] = tmp
        orig_asked = ambient_decision.asked_words
        try:
            ambient_decision.asked_words = _asked_words
            database = connect()
            setting = config.decision_model()
            prepared: list[tuple[dict[str, Any], Any, str, dict[str, Any], list[Any]]] = []
            for case in cases:
                open_now = cast(Any, noise_gate)._world(Path(tmp), case, items)
                obs = cast(Any, noise_gate)._observation(case, NOW)
                asked = ambient_decision.questions(obs.source, open_now)
                reads = cast(Any, SimpleNamespace(database=database, clock=clock))
                prepared.append(
                    (case, obs, ambient_decision.state(reads, obs, open_now), asked, open_now)
                )
            jev_client = TypeSafe(typesafe_key)
            for pass_idx in range(repeats):
                for arm in arms:
                    t0 = time.perf_counter()
                    sem = sem_jev if arm == "jev" else sem_llm
                    rows = await asyncio.gather(
                        *(
                            _eval_gate_case(
                                arm,
                                item,
                                jev_client=jev_client,
                                side=side,
                                database=database,
                                setting=setting,
                                sem=sem,
                            )
                            for item in prepared
                        )
                    )
                    for r in rows:
                        outcomes[arm][r["id"]].append("wake" if r["woke"] else "asleep")
                    summary = _summarize_gate_pass(
                        pass_idx, arm, list(rows), round(time.perf_counter() - t0, 2)
                    )
                    per_arm[arm].append(summary)
                    print(
                        f"[gate pass {pass_idx + 1}/{repeats} {arm:15}] ok={summary['ok']:2d}/"
                        f"{summary['scored_cases']} miss={summary['miss']:2d} "
                        f"noise={summary['noise']:2d} err={summary['errors']} "
                        f"p50={summary['median_latency_ms']:.0f}ms cost=${summary['cost_usd']:.4f}",
                        flush=True,
                    )
            database.close()
        finally:
            ambient_decision.asked_words = orig_asked
            if prev_home is None:
                os.environ.pop("ATLAS_HOME", None)
            else:
                os.environ["ATLAS_HOME"] = prev_home

    total_wall = round(time.perf_counter() - wall_t0, 2)
    total_cpu = round(time.process_time() - cpu_t0, 2)
    result: dict[str, Any] = {
        "benchmark": "e4_noise_gate",
        "model": model,
        "repeats": repeats,
        "concurrency": concurrency,
        "cases_total": len(cases),
        "wall_seconds": total_wall,
        "cpu_seconds": total_cpu,
        "cpu_utilization_pct": round((total_cpu / total_wall) * 100.0, 2) if total_wall else 0.0,
        "limiter": f"External API latency (Jev + DeepSeek; wall={total_wall}s vs CPU={total_cpu}s)",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "summary": _aggregate_gate_arms(arms, cases, per_arm, outcomes, repeats),
        "repeats_detail": per_arm,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / "e4_noise_gate.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out}", flush=True)
    return result
