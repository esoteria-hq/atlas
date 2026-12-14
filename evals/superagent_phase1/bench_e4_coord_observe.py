"""Benchmarks 3 and 4 for Track E4: Coordinator Structured Reports and Live Observe Mode."""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import sqlite3
import statistics
import tempfile
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, cast

from evals.superagent_phase1.bench_e4_common import (
    HERE,
    NOW,
    RESULTS_DIR,
    clock,
    make_side_model,
    median_range,
    percentile_95,
    usage_dict,
)

COORDINATOR_REPORT_CASES: list[dict[str, Any]] = json.loads(
    (HERE / "e4_coordinator_cases.json").read_text(encoding="utf-8")
)

_LIVE_OBSERVE_EVENTS = [
    (
        "obs-live-01",
        "would_run",
        "Dana Reyes",
        "dana@northwind.io",
        "Invoice #402 overdue",
        "Hi, invoice #402 ($18,500) is still unpaid — can you confirm payment status?",
    ),
    (
        "obs-live-02",
        "filtered_out",
        "Dana Reyes",
        "dana@northwind.io",
        "Happy holidays!",
        "Just wishing you and the team a great holiday break!",
    ),
    (
        "obs-live-03",
        "filtered_out",
        "Promo Bot",
        "promo@othervendor.com",
        "Invoice #999 overdue",
        "Stop losing money to overdue invoices! Buy our tool today.",
    ),
    ("obs-live-04", "would_run", "Dana Reyes", "dana@northwind.io", "Re: Q4 wire", "See attached."),
]


def _attach_case_extras(
    database: sqlite3.Connection, task_id: str, session_id: str, case: dict[str, Any]
) -> None:
    from atlas.store import approvals, coordinator_reports, routine_stuck

    if case.get("pending_approval"):
        card = approvals.create_card(
            database,
            session_id=session_id,
            tool_call_id=f"call-{uuid.uuid4().hex[:8]}",
            connection_id=None,
            account="user@acme.com",
            kind="email.send",
            payload={"summary": case["pending_approval"]},
            summary=case["pending_approval"],
            now=NOW,
        )
        database.execute(
            "INSERT INTO action_reviews(card_id,task_id,authority) VALUES(?,?,?)",
            (card.id, task_id, "routine"),
        )
    if case.get("question_asked"):
        database.execute(
            "INSERT INTO task_steps VALUES (?,?,?,?,'started',NULL)",
            (
                task_id,
                f"call-q-{uuid.uuid4().hex[:8]}",
                "AskUserQuestion",
                json.dumps(
                    {"questions": [{"question": case["question_asked"], "options": ["Yes", "No"]}]}
                ),
            ),
        )
    if case.get("blocker"):
        reason, fix, conn, q = case["blocker"]
        blocker = routine_stuck.Stuck(reason, fix, conn, q)
        if case["report_status"] == "failed":
            coordinator_reports.failed(database, task_id, blocker, NOW)
        else:
            coordinator_reports.stuck(database, task_id, blocker, NOW)


def _seed_coordinator_case(database: sqlite3.Connection, case: dict[str, Any]) -> tuple[str, Any]:
    from atlas.store import coordinator_reports, routines, sessions, tasks
    from atlas.store.db import transaction

    with transaction(database):
        routine = routines.save(
            database,
            routine_id=None,
            name=case["routine_name"],
            instruction=case["instruction"],
            schedule="0 9 * * *",
            timezone="UTC",
            enabled=True,
            next_at=NOW + 3600,
            now=NOW,
            trigger_json=json.dumps({"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"}),
        )
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="job", model="deepseek-flash", now=NOW)
        msg = sessions.add_message(database, session, sessions.Message("user", "Run"), now=NOW)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=msg,
            instruction=case["instruction"],
            trigger="job",
            toolset="routine",
            owner="eval-engine",
            now=NOW,
            subagent_type="routineRun",
        )
        database.execute(
            "INSERT INTO routine_runs VALUES(?,?,?,?,NULL)",
            (routine.id, task.id, NOW, f"scheduled:{NOW}"),
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,communication,"
            "your_move,origin_kind,origin_id) VALUES(?,?,?,?,?,?,'routine',?)",
            (
                task.id,
                routine.id,
                case["card_title"],
                NOW,
                case["communication"],
                case.get("your_move", ""),
                routine.id,
            ),
        )
        database.execute(
            "UPDATE tasks SET status=?,result=?,wait_reason=? WHERE id=?",
            (
                case.get("task_status", "completed"),
                case["task_result"],
                case.get("wait_reason"),
                task.id,
            ),
        )
        _attach_case_extras(database, task.id, session, case)
        coordinator_reports.report_structured(
            database,
            task.id,
            coordinator_reports.StructuredReport(
                state=case["report_state"],
                human_action=case.get("human_action"),
                evidence_summary=case.get("evidence_summary"),
            ),
            status=case["report_status"],
            now=NOW,
        )
    return task.id, coordinator_reports.Report(task.id, case["report_status"], 1)


def _prepare_coordinator_cases() -> list[dict[str, Any]]:
    from atlas.api import coordinator as coordinator_api
    from atlas.store.db import connect

    prepared: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="atlas-e4-coord-") as tmp:
        prev_home = os.environ.get("ATLAS_HOME")
        os.environ["ATLAS_HOME"] = tmp
        try:
            for case in COORDINATOR_REPORT_CASES:
                with closing(connect()) as db_conn:
                    task_id, report = _seed_coordinator_case(db_conn, case)
                    opening_arm0 = coordinator_api.opening(
                        db_conn, [report], now=NOW, include_structured=False
                    )
                    opening_arm1 = coordinator_api.opening(
                        db_conn, [report], now=NOW, include_structured=True
                    )
                    can_fast_drop, fast_drop_reason = coordinator_api.fast_drop_check(
                        db_conn, report
                    )
                prepared.append(
                    {
                        "case": case,
                        "task_id": task_id,
                        "opening_arm0": opening_arm0,
                        "opening_arm1": opening_arm1,
                        "can_fast_drop": can_fast_drop,
                        "fast_drop_reason": fast_drop_reason,
                    }
                )
        finally:
            if prev_home is None:
                os.environ.pop("ATLAS_HOME", None)
            else:
                os.environ["ATLAS_HOME"] = prev_home
    return prepared


def _parse_coord_decision(reply: Any, report_status: str) -> tuple[str, str]:
    for call in reply.tool_calls:
        if call.name == "ShowReport":
            return ("show", str(call.arguments))
        if call.name == "DropReport":
            return ("drop", str(call.arguments))
        if call.name == "MarkReportStuck":
            return ("stuck", str(call.arguments))
    if report_status in ("stuck", "failed"):
        return ("stuck", "undecided_default_stuck")
    return ("show", "undecided_default_show")


def _summarize_coord_pass(
    pass_idx: int, arm: str, rows: list[dict[str, Any]], wall: float
) -> dict[str, Any]:
    misses = [r for r in rows if r["expect"] in ("show", "stuck") and r["decision"] == "drop"]
    noise = [r for r in rows if r["expect"] == "drop" and r["decision"] in ("show", "stuck")]
    exact_ok = sum(1 for r in rows if r["decision"] == r["expect"])
    surface_ok = sum(
        1
        for r in rows
        if (r["expect"] == "drop" and r["decision"] == "drop")
        or (r["expect"] in ("show", "stuck") and r["decision"] in ("show", "stuck"))
    )
    errors = [r for r in rows if r["error"] is not None]
    latencies = [float(r["latency_ms"]) for r in rows if r["error"] is None]
    by_group: dict[str, dict[str, int]] = {}
    for r in rows:
        g = by_group.setdefault(
            r["group"], {"total": 0, "miss": 0, "noise": 0, "exact_ok": 0, "fast_dropped": 0}
        )
        g["total"] += 1
        if r["expect"] in ("show", "stuck") and r["decision"] == "drop":
            g["miss"] += 1
        if r["expect"] == "drop" and r["decision"] in ("show", "stuck"):
            g["noise"] += 1
        if r["decision"] == r["expect"]:
            g["exact_ok"] += 1
        if r["fast_dropped"]:
            g["fast_dropped"] += 1
    return {
        "pass": pass_idx + 1,
        "arm": arm,
        "wall_seconds": wall,
        "cases": len(rows),
        "exact_ok": exact_ok,
        "surface_ok": surface_ok,
        "miss": len(misses),
        "noise": len(noise),
        "exact_accuracy": round(exact_ok / len(rows), 4),
        "surface_accuracy": round(surface_ok / len(rows), 4),
        "errors": len(errors),
        "llm_calls": sum(1 for r in rows if r["llm_called"]),
        "fast_drops": sum(1 for r in rows if r["fast_dropped"]),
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


def _aggregate_coord_arms(
    arms: list[str],
    per_arm: dict[str, list[dict[str, Any]]],
    outcomes: dict[str, dict[str, list[str]]],
    repeats: int,
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    groups = sorted({c["group"] for c in COORDINATOR_REPORT_CASES})
    for arm in arms:
        passes = per_arm[arm]
        flips = [cid for cid, seq in outcomes[arm].items() if len(set(seq)) > 1]
        group_summary = {
            g: {
                "total": passes[0]["by_group"][g]["total"],
                "miss": median_range([float(p["by_group"][g]["miss"]) for p in passes], 1),
                "noise": median_range([float(p["by_group"][g]["noise"]) for p in passes], 1),
                "exact_ok": median_range([float(p["by_group"][g]["exact_ok"]) for p in passes], 1),
                "fast_dropped": median_range(
                    [float(p["by_group"][g]["fast_dropped"]) for p in passes], 1
                ),
            }
            for g in groups
        }
        summary[arm] = {
            "repeats": repeats,
            "cases": len(COORDINATOR_REPORT_CASES),
            "exact_ok": median_range([float(p["exact_ok"]) for p in passes], 1),
            "surface_ok": median_range([float(p["surface_ok"]) for p in passes], 1),
            "miss": median_range([float(p["miss"]) for p in passes], 1),
            "noise": median_range([float(p["noise"]) for p in passes], 1),
            "exact_accuracy": median_range([float(p["exact_accuracy"]) for p in passes], 4),
            "surface_accuracy": median_range([float(p["surface_accuracy"]) for p in passes], 4),
            "errors_total": sum(int(p["errors"]) for p in passes),
            "llm_calls": median_range([float(p["llm_calls"]) for p in passes], 0),
            "fast_drops": median_range([float(p["fast_drops"]) for p in passes], 0),
            "flip_cases": len(flips),
            "flip_rate": round(len(flips) / len(COORDINATOR_REPORT_CASES), 4),
            "flipped_case_ids": sorted(flips),
            "input_tokens": median_range([float(p["input_tokens"]) for p in passes], 0),
            "cached_tokens": median_range([float(p["cached_tokens"]) for p in passes], 0),
            "output_tokens": median_range([float(p["output_tokens"]) for p in passes], 0),
            "reasoning_tokens": median_range([float(p["reasoning_tokens"]) for p in passes], 0),
            "cost_usd": median_range([float(p["cost_usd"]) for p in passes], 6),
            "median_latency_ms": median_range([float(p["median_latency_ms"]) for p in passes], 1),
            "p95_latency_ms": median_range([float(p["p95_latency_ms"]) for p in passes], 1),
            "by_group": group_summary,
        }
    return summary


async def _eval_coord_case(
    arm: str,
    prep: dict[str, Any],
    *,
    side: Any,
    base_prompt: str,
    structured_prompt: str,
    tool_defs: list[dict[str, Any]],
    sem: asyncio.Semaphore,
) -> dict[str, Any]:
    from atlas.harness.openai_transport import ModelRequest
    from atlas.store.sessions import Message

    case = prep["case"]
    if arm == "structured_fast_drop" and prep["can_fast_drop"]:
        return {
            "id": case["id"],
            "group": case["group"],
            "expect": case["expect"],
            "decision": "drop",
            "fast_dropped": True,
            "llm_called": False,
            "tool_detail": prep["fast_drop_reason"],
            "latency_ms": 0.1,
            "usage": usage_dict(None),
            "error": None,
        }
    opening_text = prep["opening_arm0"] if arm == "baseline" else prep["opening_arm1"]
    prompt = base_prompt if arm == "baseline" else structured_prompt
    scope = "e4_coord_baseline" if arm == "baseline" else "e4_coord_structured"
    async with sem:
        t0 = time.perf_counter()
        try:
            reply = await side.transport.reply(
                ModelRequest(
                    prompt,
                    [Message("user", opening_text)],
                    side.effort,
                    600,
                    tools=tool_defs,
                    cache_scope=scope,
                    runs_own=False,
                )
            )
            decision, detail = _parse_coord_decision(reply, case["report_status"])
            return {
                "id": case["id"],
                "group": case["group"],
                "expect": case["expect"],
                "decision": decision,
                "fast_dropped": False,
                "llm_called": True,
                "tool_detail": detail,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "usage": usage_dict(reply.usage),
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001 - benchmark records every provider error
            return {
                "id": case["id"],
                "group": case["group"],
                "expect": case["expect"],
                "decision": "error",
                "fast_dropped": False,
                "llm_called": True,
                "tool_detail": "",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "usage": usage_dict(None),
                "error": f"{type(exc).__name__}: {exc}",
            }


async def run_coordinator_reports(*, model: str, repeats: int, concurrency: int) -> dict[str, Any]:
    from atlas.harness import coordinator_prompt
    from atlas.tools import registry

    importlib.import_module("atlas.tools.coordinator")
    side = make_side_model(model)
    tool_names = ("ShowReport", "DropReport", "MarkReportStuck", "RewriteReportRoutine")
    tool_defs = [d for d in registry.definitions("coordinator") if d.get("name") in tool_names]
    base_prompt = "\n\n".join(
        p
        for p in coordinator_prompt.build(
            "coordinator",
            tool_names,
            user="The user is Alex Rivera (user@acme.com).",
            time="Current time: Mon 14 Dec 2026, 10:00 UTC.",
        )
        if p
    )
    structured_prompt = (
        base_prompt + "\n\n## Structured worker report fields\n"
        "Reports may carry `Structured worker state`, `Requested human action`, and "
        "`Evidence summary`. If `Safety guard override` is present, inspect carefully."
    )
    arms = ["baseline", "structured_fast_drop"]
    sem = asyncio.Semaphore(concurrency)
    prepared = _prepare_coordinator_cases()
    per_arm: dict[str, list[dict[str, Any]]] = {arm: [] for arm in arms}
    outcomes: dict[str, dict[str, list[str]]] = {
        arm: {c["id"]: [] for c in COORDINATOR_REPORT_CASES} for arm in arms
    }
    wall_t0, cpu_t0 = time.perf_counter(), time.process_time()

    for pass_idx in range(repeats):
        for arm in arms:
            t0 = time.perf_counter()
            rows = await asyncio.gather(
                *(
                    _eval_coord_case(
                        arm,
                        p,
                        side=side,
                        base_prompt=base_prompt,
                        structured_prompt=structured_prompt,
                        tool_defs=tool_defs,
                        sem=sem,
                    )
                    for p in prepared
                )
            )
            for r in rows:
                outcomes[arm][r["id"]].append(r["decision"])
            summary = _summarize_coord_pass(
                pass_idx, arm, list(rows), round(time.perf_counter() - t0, 2)
            )
            per_arm[arm].append(summary)
            print(
                f"[coord pass {pass_idx + 1}/{repeats} {arm:20}] exact={summary['exact_ok']:2d}/"
                f"{summary['cases']} miss={summary['miss']:2d} llm_calls={summary['llm_calls']:2d} "
                f"fast_drops={summary['fast_drops']:2d} cost=${summary['cost_usd']:.4f}",
                flush=True,
            )

    total_wall = round(time.perf_counter() - wall_t0, 2)
    total_cpu = round(time.process_time() - cpu_t0, 2)
    result: dict[str, Any] = {
        "benchmark": "e4_coordinator_reports",
        "model": model,
        "repeats": repeats,
        "concurrency": concurrency,
        "cases_total": len(COORDINATOR_REPORT_CASES),
        "wall_seconds": total_wall,
        "cpu_seconds": total_cpu,
        "cpu_utilization_pct": round((total_cpu / total_wall) * 100.0, 2) if total_wall else 0.0,
        "limiter": f"DeepSeek API latency (wall={total_wall}s vs CPU={total_cpu}s)",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "summary": _aggregate_coord_arms(arms, per_arm, outcomes, repeats),
        "repeats_detail": per_arm,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / "e4_coordinator_reports.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out}", flush=True)
    return result


async def _run_observe_events(
    database: sqlite3.Connection, side: Any
) -> tuple[str, list[dict[str, Any]]]:
    from atlas import config
    from atlas.api import routine_filters
    from atlas.connections.reach import Using
    from atlas.harness.agent import Agent
    from atlas.integrations.providers import Providers
    from atlas.proactive import event_dispatch
    from atlas.store import event_ownership, observations, routine_observe, routines
    from atlas.store.db import transaction

    agent = Agent(
        database, None, language_model=config.language_model(), profile="eval", clock=clock
    )
    trigger = {
        "kind": "event",
        "source": "mail.changed",
        "connection_id": "conn-mail",
        "sent_by": ["northwind.io"],
        "about": "Invoices, wires, or payment status",
    }
    routine = routines.save(
        database,
        routine_id=None,
        name="Northwind payment shadow watcher",
        instruction="Track Northwind invoice and wire emails.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
        trigger_json=json.dumps(trigger),
        mode="observe",
    )
    using = Using(database, cast(Providers, object()), clock)
    for idx, (eid, _exp, sname, saddr, subj, body) in enumerate(_LIVE_OBSERVE_EVENTS):
        obs = observations.Observation(
            "mail.changed",
            "conn-mail",
            eid,
            "1",
            NOW + idx,
            {
                "message": {
                    "provider_id": eid,
                    "thread_id": f"thr-{eid}",
                    "subject": subj,
                    "body": body,
                    "sender": {"name": sname, "address": saddr},
                }
            },
        )
        with transaction(database):
            receipt = observations.receive(database, obs, NOW + idx)
            event_ownership.capture(
                database, receipt.id, obs.source, obs.connection_id, obs.resource, obs.context
            )
        await routine_filters.check(using, side, [obs])
        if event_ownership.owners(database, receipt.id):
            event_dispatch.enqueue(agent, database, obs, NOW + idx + 0.5)
    by_res = {e.resource: e for e in routine_observe.list_for_routine(database, routine.id)}
    rows = [
        {
            "id": eid,
            "expect_decision": exp,
            "actual_decision": by_res[eid].decision if eid in by_res else None,
            "passed": eid in by_res and by_res[eid].decision == exp,
            "reason": by_res[eid].reason if eid in by_res else "",
            "evidence_quote": by_res[eid].evidence_quote if eid in by_res else "",
        }
        for eid, exp, *_ in _LIVE_OBSERVE_EVENTS
    ]
    return routine.id, rows


async def run_observe_live(*, model: str) -> dict[str, Any]:
    from atlas import paths
    from atlas.api import routine_filters
    from atlas.connections.reach import Using
    from atlas.store import db, observations, routine_observe, routines

    side = make_side_model(model)
    with tempfile.TemporaryDirectory(prefix="atlas-e4-observe-") as tmp:
        prev_home = os.environ.get("ATLAS_HOME")
        os.environ["ATLAS_HOME"] = tmp
        rf_any = cast(Any, routine_filters)
        orig_read, orig_words = rf_any._read, rf_any._mail_words
        try:
            paths.config_file().write_text(
                "token_trials:\n  e4_grounding_recall_safe: true\n  e4_observe_mode: true\n",
                encoding="utf-8",
            )

            async def _fake_read(
                _u: Using, obs: observations.Observation
            ) -> routine_filters.FilterMessage:
                msg = cast(dict[str, Any], obs.context["message"])
                s = cast(dict[str, str], msg["sender"])
                return routine_filters.FilterMessage(
                    names=[s["name"]],
                    addresses=[s["address"]],
                    words=str(msg["subject"]) + "\n" + str(msg["body"]),
                    authenticated=True,
                    thread_id=str(msg["thread_id"]),
                    message_id=str(msg["provider_id"]),
                )

            async def _fake_words(
                _u: Using, _o: observations.Observation, said: routine_filters.FilterMessage
            ) -> str | None:
                return said.words

            rf_any._read, rf_any._mail_words = _fake_read, _fake_words
            with closing(db.connect()) as database:
                routine_id, rows = await _run_observe_events(database, side)
                routine_runs_launched = int(
                    database.execute("SELECT COUNT(*) FROM routine_runs").fetchone()[0]
                )
                routine_cards_created = int(
                    database.execute(
                        "SELECT COUNT(*) FROM execution_cards WHERE origin_kind='routine'"
                    ).fetchone()[0]
                )
                ambient_wakes_preserved = int(
                    database.execute(
                        "SELECT COUNT(*) FROM tasks "
                        "WHERE subagent_type IS DISTINCT FROM 'routineRun'"
                    ).fetchone()[0]
                )
                flipped = routines.set_mode(database, routine_id, mode="active", now=NOW + 100)
                result: dict[str, Any] = {
                    "benchmark": "e4_observe_live",
                    "model": model,
                    "routine_runs_in_observe": routine_runs_launched,
                    "routine_cards_in_observe": routine_cards_created,
                    "ambient_wakes_preserved": ambient_wakes_preserved,
                    "all_cases_passed": all(bool(r["passed"]) for r in rows),
                    "flipped_to_active": bool(flipped and flipped.mode == "active"),
                    "revision_after_flip": flipped.revision if flipped else None,
                    "entries_preserved_after_flip": len(
                        routine_observe.list_for_routine(database, routine_id)
                    ),
                    "rows": rows,
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                }
        finally:
            rf_any._read, rf_any._mail_words = orig_read, orig_words
            if prev_home is None:
                os.environ.pop("ATLAS_HOME", None)
            else:
                os.environ["ATLAS_HOME"] = prev_home

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / "e4_observe_live.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result
