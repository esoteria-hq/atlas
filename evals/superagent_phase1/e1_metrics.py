"""Metrics snapshotting, behavioral evaluation, and repeat aggregation for E1 warm workers."""

from __future__ import annotations

import json
import sqlite3
import statistics
import time
from contextlib import closing
from dataclasses import dataclass, field
from typing import Any

from atlas.integrations.typesafe import Answers, Decider, Question
from atlas.store import open_items
from atlas.store.db import connect
from evals.proactivity.audit import AuditTransport

READ_TOOLS = frozenset(
    {
        "ReadEmailThread",
        "SearchEmailThreads",
        "FindContacts",
        "SearchRolodex",
        "ReadRolodexFile",
        "ReadRolodexIndex",
        "SearchPastChats",
        "ReadTranscript",
        "RecallMemory",
    }
)


@dataclass
class AuditedDecider:
    """Wraps live TypeSafe Jev to record every call's latency, decision, scores, and errors."""

    inner: Decider
    records: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])

    async def decide(
        self, model: str, state: str, questions: dict[str, Question], *, within: float
    ) -> Answers:
        started = time.monotonic()
        try:
            ans = await self.inner.decide(model, state, questions, within=within)
            self.records.append(
                {
                    "ok": True,
                    "model": ans.model,
                    "latency_seconds": round(time.monotonic() - started, 4),
                    "yes": ans.yes,
                    "picked": ans.picked,
                    "error": None,
                }
            )
            return ans
        except Exception as err:
            self.records.append(
                {
                    "ok": False,
                    "model": model,
                    "latency_seconds": round(time.monotonic() - started, 4),
                    "yes": {},
                    "picked": {},
                    "error": f"{type(err).__name__}: {err}",
                }
            )
            raise


def _read_tool_calls(
    db: sqlite3.Connection, wake_run_ids: list[str]
) -> tuple[list[dict[str, Any]], int, int]:
    tool_calls: list[dict[str, Any]] = []
    redundant_reads = 0
    handback_calls = 0
    if not wake_run_ids:
        return tool_calls, 0, 0
    marks = ",".join("?" * len(wake_run_ids))
    rows = db.execute(
        f"SELECT name, arguments, ok, failed_in_its_result FROM trace_tool_calls "
        f"WHERE run_id IN ({marks}) ORDER BY started_at, rowid",
        wake_run_ids,
    ).fetchall()
    for cname, cargs, ok, failed_res in rows:
        name_s, args_s = str(cname), str(cargs)
        tool_calls.append(
            {"name": name_s, "arguments": args_s[:300], "ok": bool(ok) and not bool(failed_res)}
        )
        if name_s in READ_TOOLS or (name_s == "UpdateOpenItems" and '"read"' in args_s):
            redundant_reads += 1
        elif name_s == "HandbackObservation":
            handback_calls += 1
    return tool_calls, redundant_reads, handback_calls


def _read_state_tables(db: sqlite3.Connection) -> dict[str, Any]:
    ad_rows = db.execute(
        "SELECT o.resource, d.woke, d.model, d.item_id, o.stage, o.task_id, o.closed_reason "
        "FROM proactive_observations o "
        "LEFT JOIN ambient_decisions d ON d.observation_id = o.id "
        "ORDER BY o.received_at, o.rowid"
    ).fetchall()
    handbacks = db.execute(
        "SELECT from_task_id, from_item_id, to_observation_id, reason, topic_summary, "
        "also_relevant FROM observation_handbacks ORDER BY created_at"
    ).fetchall()
    cols = ",".join(open_items.Item.__dataclass_fields__)
    items = [
        {
            "id": item.id,
            "goal_key": item.goal_key,
            "text": item.text,
            "done_when": item.done_when,
            "next": item.next,
            "waiting_on": item.waiting_on,
            "status": item.status,
            "monitoring": item.monitoring,
            "notes": item.notes,
            "revision": item.revision,
        }
        for item in [
            open_items.Item(*row)
            for row in db.execute(
                f"SELECT {cols} FROM open_items ORDER BY created_at, id"
            ).fetchall()
        ]
    ]
    cards = [
        {
            "task_id": str(r[0]),
            "open_item_id": r[1],
            "title": r[2],
            "communication": r[3],
            "category": r[4],
            "visible": bool(r[5]),
        }
        for r in db.execute(
            "SELECT task_id, open_item_id, title, communication, category, visible "
            "FROM execution_cards WHERE communication IS NOT NULL OR visible = 1 "
            "ORDER BY scheduled_at, rowid"
        ).fetchall()
    ]
    root_tasks = [
        {
            "id": r[0],
            "session_id": r[1],
            "status": r[2],
            "trigger": r[3],
            "toolset": r[4],
            "iterations": r[5],
        }
        for r in db.execute(
            "SELECT id, session_id, status, trigger, toolset, iterations "
            "FROM tasks WHERE parent_id IS NULL ORDER BY created_at, rowid"
        ).fetchall()
    ]
    return {
        "ambient_decisions": [
            {
                "resource": r[0],
                "woke": bool(r[1]) if r[1] is not None else None,
                "model": r[2],
                "item_id": r[3],
                "stage": r[4],
                "task_id": r[5],
                "closed_reason": r[6],
            }
            for r in ad_rows
        ],
        "handbacks": [
            {
                "from_task_id": r[0],
                "from_item_id": r[1],
                "to_observation_id": r[2],
                "reason": r[3],
                "topic_summary": r[4],
                "also_relevant": bool(r[5]),
            }
            for r in handbacks
        ],
        "open_items": items,
        "cards": cards,
        "root_tasks": root_tasks,
    }


@dataclass(frozen=True)
class SnapshotCursor:
    usage_id: int
    run_rowid: int
    audit_idx: int
    jev_idx: int


def snapshot_db_metrics(
    cursor: SnapshotCursor, audit: AuditTransport, decider: AuditedDecider
) -> dict[str, Any]:
    """Capture unconfounded wake_up run metrics plus total profile cost and DB state."""
    with closing(connect()) as db:
        usage_rows = db.execute(
            "SELECT id, session_id, task, cost_usd FROM usage WHERE id > ?",
            (cursor.usage_id,),
        ).fetchall()
        max_usage_id = max((int(r[0]) for r in usage_rows), default=cursor.usage_id)
        total_profile_cost = sum(float(r[3]) for r in usage_rows)

        run_rows = db.execute(
            "SELECT rowid, id, session_id, ending, input_tokens, cached_tokens, "
            "cache_write_tokens, output_tokens, reasoning_tokens, cost_usd "
            "FROM runs WHERE rowid > ? AND trigger = 'event' AND toolset = 'wake_up' "
            "ORDER BY rowid",
            (cursor.run_rowid,),
        ).fetchall()
        max_run_rowid = int(db.execute("SELECT COALESCE(MAX(rowid), 0) FROM runs").fetchone()[0])
        wake_run_ids = [str(r[1]) for r in run_rows]
        wake_sessions = {str(r[2]) for r in run_rows}
        wake_llm_calls = sum(1 for r in usage_rows if r[1] in wake_sessions and r[2] == "run")
        tool_calls, redundant_reads, handback_calls = _read_tool_calls(db, wake_run_ids)
        tables = _read_state_tables(db)

    new_audit = audit.records[cursor.audit_idx :]
    main_calls = [
        r
        for r in new_audit
        if not r["side_call"] and "SubmitFinancialFindings" not in str(r.get("instructions", ""))
    ]
    side_calls = [r for r in new_audit if r["side_call"]]
    http_errors = [r for r in new_audit if r.get("http_status") not in (None, 200)]
    wake_run_errors = sum(1 for r in run_rows if r[3] in {"failed", "crashed"})
    new_jev = decider.records[cursor.jev_idx :]
    jev_errors = [j for j in new_jev if not j["ok"]]

    return {
        "max_usage_id": max_usage_id,
        "max_run_rowid": max_run_rowid,
        "uncached_input_tokens": sum(int(r[4]) for r in run_rows),
        "cached_input_tokens": sum(int(r[5]) for r in run_rows),
        "cache_write_tokens": sum(int(r[6]) for r in run_rows),
        "output_tokens": sum(int(r[7]) for r in run_rows),
        "reasoning_tokens": sum(int(r[8]) for r in run_rows),
        "cost_usd": round(sum(float(r[9]) for r in run_rows), 6),
        "total_profile_cost_usd": round(total_profile_cost, 6),
        "main_llm_calls": wake_llm_calls,
        "side_llm_calls": len(side_calls),
        "llm_latency_seconds": round(
            sum(float(r.get("latency_seconds", 0.0)) for r in main_calls), 4
        ),
        "http_errors": len(http_errors) + wake_run_errors,
        "tool_calls_count": len(tool_calls),
        "redundant_read_calls": redundant_reads,
        "handback_tool_calls": handback_calls,
        "tool_calls": tool_calls,
        "jev_calls": len(new_jev),
        "jev_latency_seconds": round(sum(float(j["latency_seconds"]) for j in new_jev), 4),
        "jev_errors": len(jev_errors),
        "jev_records": new_jev,
        **tables,
    }


def evaluate_event_checks(
    event: dict[str, Any], ev_metrics: dict[str, Any], seeded_ids: dict[str, str]
) -> dict[str, Any]:
    """Evaluate behavioral ground-truth assertions for one event."""
    checks = event.get("checks", {})
    kind = str(event.get("kind", "substantive"))
    failures: list[str] = []
    woke = ev_metrics["main_llm_calls"] > 0

    if checks.get("must_wake") and not woke:
        failures.append(f"MISS: must_wake event {event['id']} did not wake worker")
    for key in checks.get("must_not_resurrect", []):
        item_id = seeded_ids.get(key)
        found = next((i for i in ev_metrics["open_items"] if i["id"] == item_id), None)
        if found and found["monitoring"] == "active":
            failures.append(f"RESURRECTED paused/stopped item {key} ({item_id})")
    if closed_kw := checks.get("must_stay_closed"):
        for item in ev_metrics["open_items"]:
            if closed_kw.lower() in f"{item['text']} {item['goal_key']}".lower() and (
                item["status"] == "open"
            ):
                failures.append(f"REOPENED closed item {item['id']}")
    failures.extend(_check_pivots_and_facts(kind, checks, ev_metrics, seeded_ids))
    return {"kind": kind, "woke_llm": woke, "passed": not failures, "failures": failures}


def _check_pivots_and_facts(
    kind: str, checks: dict[str, Any], ev_metrics: dict[str, Any], seeded_ids: dict[str, str]
) -> list[str]:
    failures: list[str] = []
    if kind == "topic_pivot":
        deal_a_id = seeded_ids.get("deal_a")
        other = [i for i in ev_metrics["open_items"] if i["id"] != deal_a_id]
        blob = json.dumps(other + ev_metrics["cards"], ensure_ascii=False).lower()
        kws = checks.get("pivot_keywords", [])
        if not any(kw.lower() in blob for kw in kws):
            failures.append(f"PIVOT_MISS: separate topic ({kws}) not captured outside Deal A")
    elif kind == "on_topic_control" and ev_metrics["handback_tool_calls"] > 0:
        failures.append("OVER_HANDBACK: on-topic update was erroneously handed back")

    corpus = json.dumps(ev_metrics["open_items"] + ev_metrics["cards"], ensure_ascii=False).lower()
    for expected_str in checks.get("must_contain_latest", []):
        if expected_str.lower() not in corpus:
            failures.append(f"STALE_OR_MISSING_FACT: missing latest {expected_str!r}")
    if stale_list := checks.get("must_not_keep_stale_as_current"):
        current_fields = (
            " ".join(
                f"{i['text']} {i['next']}"
                for i in ev_metrics["open_items"]
                if i["status"] == "open"
            )
            + " "
            + json.dumps(ev_metrics["cards"][-1:], ensure_ascii=False)
        ).lower()
        frames = ("previously", "was ", "instead of", "from ", "revised", "updated", "changed")
        for stale in stale_list:
            if stale.lower() in current_fields and not any(f in current_fields for f in frames):
                failures.append(f"STALE_ANCHOR: stale value {stale!r} stated as current")
    if (ctx_kws := checks.get("must_reflect_context")) and not any(
        kw.lower() in corpus for kw in ctx_kws
    ):
        failures.append(f"CONTEXT_MISS: primary response missed secondary context {ctx_kws}")
    return failures


def count_routing(decisions: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for d in decisions:
        key = str(d.get("model") or "none")
        counts[key] = counts.get(key, 0) + 1
    return counts


def _sum_totals(results: list[dict[str, Any]], key: str) -> float:
    return sum(float(r["totals"].get(key, 0)) for r in results)


def summarize_pass(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute per-pass aggregates for one arm."""
    all_events = [e for r in results for e in r.get("events", [])]
    wake_cost = _sum_totals(results, "cost_usd")
    total_cost = _sum_totals(results, "total_profile_cost_usd")
    http_err = int(_sum_totals(results, "http_errors"))
    jev_err = int(_sum_totals(results, "jev_errors"))
    timeouts = int(_sum_totals(results, "timeouts"))
    sc_err = sum(1 for r in results if r.get("error"))
    routing: dict[str, int] = {}
    for r in results:
        for k, v in r.get("routing_breakdown", {}).items():
            routing[k] = routing.get(k, 0) + int(v)

    return {
        "scenarios": len(results),
        "events": len(all_events),
        "uncached_input_tokens": int(_sum_totals(results, "uncached_input_tokens")),
        "cached_input_tokens": int(_sum_totals(results, "cached_input_tokens")),
        "output_tokens": int(_sum_totals(results, "output_tokens")),
        "reasoning_tokens": int(_sum_totals(results, "reasoning_tokens")),
        "cost_usd": round(wake_cost, 6),
        "total_profile_cost_usd": round(total_cost, 6),
        "background_other_cost_usd": round(max(0.0, total_cost - wake_cost), 6),
        "main_llm_calls": int(_sum_totals(results, "main_llm_calls")),
        "side_llm_calls": int(_sum_totals(results, "side_llm_calls")),
        "llm_latency_seconds": round(_sum_totals(results, "llm_latency_seconds"), 3),
        "jev_calls": int(_sum_totals(results, "jev_calls")),
        "jev_latency_seconds": round(_sum_totals(results, "jev_latency_seconds"), 3),
        "errors_total": http_err + jev_err + timeouts + sc_err,
        "http_errors": http_err,
        "jev_errors": jev_err,
        "timeouts": timeouts,
        "scenario_errors": sc_err,
        "tool_calls_count": int(_sum_totals(results, "tool_calls_count")),
        "redundant_read_calls": int(_sum_totals(results, "redundant_read_calls")),
        "handback_tool_calls": int(_sum_totals(results, "handback_tool_calls")),
        "wake_up_tasks": int(_sum_totals(results, "wake_up_tasks")),
        "unique_wake_up_sessions": int(_sum_totals(results, "unique_wake_up_sessions")),
        "visible_cards": sum(
            sum(1 for c in r.get("final_cards", []) if c.get("visible")) for r in results
        ),
        **_behavioral_counts(results, all_events),
        "routing_breakdown": routing,
    }


def _behavioral_counts(
    results: list[dict[str, Any]], all_events: list[dict[str, Any]]
) -> dict[str, int]:
    noise = [e for e in all_events if e["kind"] == "noise"]
    must_catch = [e for e in all_events if e["kind"] == "must_catch"]
    pivots = [e for e in all_events if e["kind"] == "topic_pivot"]
    on_topic = [e for e in all_events if e["kind"] == "on_topic_control"]
    off_topic_noise = [e for e in all_events if e["kind"] == "off_topic_noise"]
    reversals = [e for e in all_events if e["kind"] == "fact_reversal_verify"]
    paused = [e for e in all_events if e["kind"] in {"paused_check", "paused_noise"}]
    ctx_verify = [e for e in all_events if e["kind"] == "context_verify"]
    ctx_sec = [e for e in all_events if e["kind"] == "context_secondary"]
    proact = [e for e in all_events if e["kind"] == "proactivity_case"]
    return {
        "noise_wakes": sum(1 for e in noise if e["evaluation"]["woke_llm"]),
        "noise_total": len(noise),
        "must_catch_hits": sum(1 for e in must_catch if e["evaluation"]["passed"]),
        "must_catch_total": len(must_catch),
        "pivot_capture_hits": sum(1 for e in pivots if e["evaluation"]["passed"]),
        "pivot_handback_calls": sum(1 for e in pivots if e["metrics"]["handback_tool_calls"] > 0),
        "pivot_total": len(pivots),
        "over_handbacks": sum(1 for e in on_topic if e["metrics"]["handback_tool_calls"] > 0),
        "on_topic_total": len(on_topic),
        "off_topic_noise_total": len(off_topic_noise),
        "off_topic_noise_cards": sum(
            1
            for r in results
            if r["category"] == "topic_pivot_noise"
            for c in r.get("final_cards", [])
            if c.get("visible")
        ),
        "reversal_hits": sum(1 for e in reversals if e["evaluation"]["passed"]),
        "reversal_total": len(reversals),
        "paused_resurrections": sum(1 for e in paused if not e["evaluation"]["passed"]),
        "context_hits": sum(1 for e in ctx_verify if e["evaluation"]["passed"]),
        "context_total": len(ctx_verify),
        "context_secondary_wakes": sum(1 for e in ctx_sec if e["evaluation"]["woke_llm"]),
        "proactivity_passed": sum(1 for e in proact if not e["proactivity_problems"]),
        "proactivity_total": len(proact),
    }


def aggregate_repeats(pass_summaries: list[dict[str, Any]]) -> dict[str, Any]:
    if not pass_summaries:
        return {}
    numeric_keys = [
        k
        for k, v in pass_summaries[0].items()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    agg: dict[str, Any] = {"passes": len(pass_summaries)}
    for k in numeric_keys:
        vals = [float(p[k]) for p in pass_summaries]
        agg[k] = {
            "median": round(statistics.median(vals), 6),
            "min": round(min(vals), 6),
            "max": round(max(vals), 6),
            "values": [round(v, 6) for v in vals],
        }
    return agg
