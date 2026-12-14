"""Live empirical A/B/C benchmark for Track E1 (Warm Open-item workers + Pass-through + Handback).

Drives Atlas's real `create_app`, `FakeMicrosoft`, `FakeHubSpot`, real SQLite,
live `deepseek-flash`, and live Jev (`TypeSafe` `jev-latest` via `TYPESAFE_API_KEY`).

Usage (source ~/.atlas/keys.env first):
  uv run python -m evals.superagent_phase1.bench_e1_warm_workers --smoke
  uv run python -m evals.superagent_phase1.bench_e1_warm_workers --passes 3 --core-passes 5
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
import os
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx
import httpx2

from atlas import config, paths
from atlas.api.app import create_app
from atlas.harness.model_apis import api_of
from atlas.integrations.providers import Providers
from atlas.integrations.typesafe import TypeSafe
from atlas.proactive import warm_workers
from atlas.store import open_items, source_wakes
from atlas.store.db import connect
from evals.proactivity.audit import AuditTransport
from evals.proactivity.fixtures import connect_crm, seed
from evals.proactivity.scoring import score as score_proactivity
from evals.runner import vault_key
from evals.superagent_phase1.e1_metrics import (
    AuditedDecider,
    SnapshotCursor,
    aggregate_repeats,
    count_routing,
    evaluate_event_checks,
    snapshot_db_metrics,
    summarize_pass,
)
from tests.api.google_accounts import connect_microsoft
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail

HERE = Path(__file__).parent
RESULTS_DIR = HERE / "results"
PROACTIVITY_CASES = Path("evals/proactivity/cases.json")
STRESS_SCENARIOS = HERE / "e1_scenarios.json"
CORE_FOCUSED_IDS = frozenset(
    {
        "noise-trap-ooo-acks",
        "must-catch-ooo-escalations",
        "must-catch-short-confirmations",
        "pivots-batch-1",
        "pivot-off-topic-noise",
        "reversal-price-3x",
        "reversal-date-deadline",
        "paused-stopped-non-resurrection",
    }
)

type Arm = Literal["A_baseline", "B_warm_naive", "C_warm_smart"]
ARM_FLAGS: dict[Arm, str | None] = {
    "A_baseline": None,
    "B_warm_naive": "warm_open_item_naive",
    "C_warm_smart": "warm_open_item_smart",
}
ARMS: tuple[Arm, ...] = ("A_baseline", "B_warm_naive", "C_warm_smart")
_EVENT_METRIC_KEYS = (
    "uncached_input_tokens",
    "cached_input_tokens",
    "cache_write_tokens",
    "output_tokens",
    "reasoning_tokens",
    "cost_usd",
    "main_llm_calls",
    "side_llm_calls",
    "llm_latency_seconds",
    "http_errors",
    "tool_calls_count",
    "redundant_read_calls",
    "handback_tool_calls",
    "jev_calls",
    "jev_latency_seconds",
    "jev_errors",
)


def _enable_trial(flag: str | None) -> None:
    if flag is None:
        return
    cfg = paths.config_file()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    existing = cfg.read_text(encoding="utf-8") if cfg.is_file() else ""
    cfg.write_text(f"{existing}\ntoken_trials:\n  {flag}: true\n", encoding="utf-8")


def _wake_mail_poll(account: str, clock: MovableClock) -> None:
    clock.now = clock() + timedelta(seconds=5)
    with closing(connect()) as db:
        source_wakes.wake(db, account, "mail", clock().timestamp())


def _wait_bootstrap(rpc: Rpc, *, min_tasks: int = 1, timeout_s: float = 60.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        found = rpc.call("task.list")["tasks"]
        if len(found) >= min_tasks and not any(t["status"] in {"ready", "running"} for t in found):
            return
        time.sleep(0.05)


def _wait_observation_settled(
    msg_id: str, *, timeout_s: float = 90.0, settle_grace_s: float = 0.8
) -> dict[str, bool]:
    deadline = time.monotonic() + timeout_s
    seen_obs = False
    idle_since: float | None = None
    while time.monotonic() < deadline:
        with closing(connect()) as db:
            obs_row = db.execute(
                "SELECT id FROM proactive_observations WHERE resource = ? LIMIT 1",
                (msg_id,),
            ).fetchone()
            pending_obs = int(
                db.execute(
                    "SELECT COUNT(*) FROM proactive_observations "
                    "WHERE stage IN ('pending', 'waiting')"
                ).fetchone()[0]
            )
            active_tasks = int(
                db.execute(
                    "SELECT COUNT(*) FROM tasks "
                    "WHERE trigger = 'event' AND status IN ('ready', 'running')"
                ).fetchone()[0]
            )
        if obs_row is not None:
            seen_obs = True
        if seen_obs and pending_obs == 0 and active_tasks == 0:
            if idle_since is None:
                idle_since = time.monotonic()
            elif time.monotonic() - idle_since >= settle_grace_s:
                return {"settled": True, "timed_out": False}
        else:
            idle_since = None
        time.sleep(0.1)
    return {"settled": False, "timed_out": True}


def _seed_open_items(account: str, seeds: list[dict[str, Any]], now: float) -> dict[str, str]:
    seeded_ids: dict[str, str] = {}
    with closing(connect()) as db:
        for spec in seeds:
            refs = [
                {"source": "mail.thread", "connection_id": account, "resource": thread}
                for thread in spec.get("threads", [])
            ]
            monitoring = spec.get("monitoring", "active")
            item = open_items.add(
                db,
                {
                    "goal_key": spec["goal_key"],
                    "text": spec["text"],
                    "done_when": spec["done_when"],
                    "next": spec.get("next", ""),
                    "waiting_on": spec.get("waiting_on", "them"),
                    "check_at": None if monitoring != "active" else 4102444800,
                    "monitoring": monitoring,
                    "inactive_reason": spec.get("inactive_reason", ""),
                    "source_refs": refs,
                    "people": spec.get("people", []),
                    "notes": spec.get("notes", ""),
                },
                evidence=spec.get("evidence", "Seeded initial state."),
                task_id="",
                now=now,
            )
            seeded_ids[spec["key"]] = item.id
            for ctx_src in spec.get("context_sources", []):
                warm_workers.subscribe_context_source(
                    db,
                    item.id,
                    warm_workers.ContextSource(
                        source="mail.thread",
                        connection_id=account,
                        resource=ctx_src["thread"],
                        label=ctx_src.get("label", ""),
                    ),
                    now=now,
                )
    return seeded_ids


def _build_app(
    model: str,
    deepseek_key: str,
    audit: AuditTransport,
    jev: AuditedDecider,
    providers_list: list[Any],
    clock: MovableClock,
) -> Any:
    def public_unavailable(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "No public fixture."})

    lm = config.language_model()
    return create_app(
        openai=audit.client(deepseek_key),
        decider=jev,
        providers=Providers(
            *providers_list,
            public_http=httpx.AsyncClient(transport=httpx.MockTransport(public_unavailable)),
        ),
        clock=clock,
        language_model=config.LanguageModelConfig(
            model=model,
            effort=lm.effort,
            compress_at_tokens=lm.compress_at_tokens,
            reasoning_summary=lm.reasoning_summary,
        ),
        observe_sources=True,
        learn_your_voice=False,
        run_briefs=False,
    )


def _run_events(
    scenario: dict[str, Any],
    mailbox_addr: str,
    account: str,
    microsoft: FakeMicrosoft,
    clock: MovableClock,
    seeded_ids: dict[str, str],
    audit: AuditTransport,
    jev: AuditedDecider,
    base: SnapshotCursor,
    timeout_s: float,
) -> list[dict[str, Any]]:
    event_results: list[dict[str, Any]] = []
    cur = base
    for ev in scenario["events"]:
        if ev.get("advance_hours"):
            clock.now = clock() + timedelta(hours=float(ev["advance_hours"]))
        ev_start = time.monotonic()
        microsoft.mailbox(mailbox_addr).add(
            OutlookMail(
                ev["id"],
                ev["thread"],
                ev["sender"],
                ev["subject"],
                text=ev["body"],
                to=ev.get("to", [mailbox_addr]),
                cc=ev.get("cc", []),
                folder=ev.get("folder", "inbox"),
                received=clock().isoformat(),
                headers=ev.get("headers", {}),
            )
        )
        _wake_mail_poll(account, clock)
        settle_info = _wait_observation_settled(ev["id"], timeout_s=timeout_s)
        ev_wall = time.monotonic() - ev_start
        snap = snapshot_db_metrics(cur, audit, jev)
        cur = SnapshotCursor(
            snap["max_usage_id"], snap["max_run_rowid"], len(audit.records), len(jev.records)
        )
        proactivity_problems: list[str] = []
        if "expected" in ev:
            vis_cards = [
                {
                    "id": c["task_id"],
                    "category": c["category"],
                    "title": c["title"],
                    "text": c["communication"] or "",
                    "needs_you": c["visible"],
                }
                for c in snap["cards"]
                if c["visible"]
            ]
            proactivity_problems = score_proactivity(
                ev["expected"],
                vis_cards,
                [r for r in audit.records[base.audit_idx :] if not r["side_call"]],
            )
        event_results.append(
            {
                "event_id": ev["id"],
                "thread": ev["thread"],
                "kind": ev.get("kind", "substantive"),
                "wall_seconds": round(ev_wall, 3),
                "settled": settle_info["settled"],
                "timed_out": settle_info["timed_out"],
                "evaluation": evaluate_event_checks(ev, snap, seeded_ids),
                "proactivity_problems": proactivity_problems,
                "metrics": {k: snap[k] for k in _EVENT_METRIC_KEYS},
                "tool_calls": snap["tool_calls"],
            }
        )
    return event_results


def _execute_in_temp_home(
    scenario: dict[str, Any],
    arm: Arm,
    model: str,
    deepseek_key: str,
    audit: AuditTransport,
    jev: AuditedDecider,
    timeout_s: float,
    started: float,
) -> dict[str, Any]:
    config.save_rep_timezone("UTC")
    _enable_trial(ARM_FLAGS[arm])
    clock = MovableClock(datetime(2026, 10, 9, 15, tzinfo=UTC))
    microsoft, hubspot = FakeMicrosoft(clock), FakeHubSpot(clock)
    providers_list: list[Any] = [microsoft.provider()] + (
        [hubspot.provider()] if scenario.get("crm_contacts") else []
    )
    app = _build_app(model, deepseek_key, audit, jev, providers_list, clock)
    mailbox_addr = str(scenario.get("mailbox") or "user@contoso.com")
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, microsoft, mailbox_addr)
        _wait_bootstrap(rpc, timeout_s=timeout_s)
        if scenario.get("crm_contacts"):
            prior = len(rpc.call("task.list")["tasks"])
            connect_crm(rpc, browser, hubspot)
            _wait_bootstrap(rpc, min_tasks=prior + 1, timeout_s=timeout_s)
        if scenario.get("transcripts") or scenario.get("crm_contacts"):
            seed(scenario, microsoft, hubspot, clock)
        seeded_ids = _seed_open_items(account, scenario.get("seed_items", []), clock().timestamp())
        with closing(connect()) as db:
            base = SnapshotCursor(
                int(db.execute("SELECT COALESCE(MAX(id), 0) FROM usage").fetchone()[0]),
                int(db.execute("SELECT COALESCE(MAX(rowid), 0) FROM runs").fetchone()[0]),
                len(audit.records),
                len(jev.records),
            )
        event_results = _run_events(
            scenario,
            mailbox_addr,
            account,
            microsoft,
            clock,
            seeded_ids,
            audit,
            jev,
            base,
            timeout_s,
        )
        final_snap = snapshot_db_metrics(base, audit, jev)
        writes = [
            req.url.path
            for req in microsoft.requests
            if req.method not in {"GET", "HEAD"} and req.url.path != "/common/oauth2/v2.0/token"
        ]
        event_sessions = [
            t["session_id"]
            for t in final_snap["root_tasks"]
            if t["trigger"] == "event" and t["toolset"] == "wake_up"
        ]
        return {
            "scenario_id": scenario["id"],
            "category": scenario.get("category", "proactivity"),
            "arm": arm,
            "model": model,
            "wall_seconds": round(time.monotonic() - started, 3),
            "seeded_ids": seeded_ids,
            "event_count": len(scenario["events"]),
            "events": event_results,
            "totals": {
                **{k: final_snap[k] for k in _EVENT_METRIC_KEYS},
                "total_profile_cost_usd": final_snap["total_profile_cost_usd"],
                "timeouts": sum(1 for e in event_results if e["timed_out"]),
                "wake_up_tasks": len(event_sessions),
                "unique_wake_up_sessions": len(set(event_sessions)),
                "external_writes": len(writes) + len(hubspot.writes),
            },
            "routing_breakdown": count_routing(final_snap["ambient_decisions"]),
            "final_open_items": final_snap["open_items"],
            "final_cards": final_snap["cards"],
            "handbacks": final_snap["handbacks"],
            "ambient_decisions": final_snap["ambient_decisions"],
            "error": None,
        }


def run_one_scenario(
    scenario: dict[str, Any], arm: Arm, *, model: str = "deepseek-flash", timeout_s: float = 90.0
) -> dict[str, Any]:
    """Run one complete multi-event scenario in an isolated tempdir/SQLite/FakeMicrosoft app."""
    logging.getLogger("atlas").setLevel(logging.CRITICAL)
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "")
    typesafe_key = os.environ.get("TYPESAFE_API_KEY", "")
    if not deepseek_key or not typesafe_key:
        raise RuntimeError("DEEPSEEK_API_KEY and TYPESAFE_API_KEY must be set in environment.")
    prev_home = os.environ.get("ATLAS_HOME")
    started = time.monotonic()
    upstream = httpx2.AsyncHTTPTransport(limits=httpx2.Limits(max_keepalive_connections=4))
    audit = AuditTransport(upstream, api_of(model).base_url)
    jev = AuditedDecider(TypeSafe(typesafe_key))
    try:
        with tempfile.TemporaryDirectory(prefix=f"atlas-e1-{arm}-{scenario['id']}-") as home:
            os.environ["ATLAS_HOME"] = home
            os.environ["ATLAS_VAULT_KEY"] = vault_key()
            return _execute_in_temp_home(
                scenario, arm, model, deepseek_key, audit, jev, timeout_s, started
            )
    except Exception as exc:  # noqa: BLE001 - worker isolation for benchmark error accounting
        return {
            "scenario_id": scenario["id"],
            "category": scenario.get("category", "proactivity"),
            "arm": arm,
            "model": model,
            "wall_seconds": round(time.monotonic() - started, 3),
            "event_count": len(scenario["events"]),
            "events": [],
            "totals": {
                "cost_usd": 0.0,
                "total_profile_cost_usd": 0.0,
                "http_errors": 1,
                "timeouts": 0,
            },
            "error": f"{type(exc).__name__}: {exc}",
        }
    finally:
        if prev_home is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = prev_home


def load_scenarios() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_proact: list[dict[str, Any]] = json.loads(PROACTIVITY_CASES.read_text(encoding="utf-8"))
    sent_addr = next(
        (ev["sender"] for c in raw_proact for ev in c["events"] if ev.get("folder") == "sentitems"),
        "user@contoso.com",
    )
    proact = [
        {
            "id": "proact-" + case["id"],
            "category": "proactivity_cases",
            "mailbox": sent_addr,
            "transcripts": case.get("transcripts", []),
            "crm_contacts": case.get("crm_contacts", []),
            "seed_items": [],
            "events": [{**ev, "kind": "proactivity_case"} for ev in case["events"]],
        }
        for case in raw_proact
    ]
    stress: list[dict[str, Any]] = json.loads(STRESS_SCENARIOS.read_text(encoding="utf-8"))
    return proact, stress


def _run_task_star(args: tuple[dict[str, Any], Arm, str, float]) -> dict[str, Any]:
    scenario, arm, model, timeout_s = args
    return run_one_scenario(scenario, arm, model=model, timeout_s=timeout_s)


def _save_output(
    out_path: Path,
    model: str,
    total_spent: float,
    full_pass_data: dict[Arm, list[dict[str, Any]]],
    core_pass_data: dict[Arm, list[dict[str, Any]]],
    raw_runs: list[dict[str, Any]],
) -> None:
    payload = {
        "run_at": datetime.now(UTC).isoformat(),
        "model": model,
        "total_cost_usd": round(total_spent, 6),
        "full_suite_summary": {a: aggregate_repeats(p) for a, p in full_pass_data.items()},
        "core_suite_summary": {a: aggregate_repeats(p) for a, p in core_pass_data.items()},
        "runs": raw_runs,
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _execute_pass(
    pass_idx: int,
    kind: str,
    scenarios: list[dict[str, Any]],
    arm: Arm,
    args: argparse.Namespace,
    spent_so_far: float,
) -> tuple[list[dict[str, Any]], dict[str, Any], float]:
    print(
        f"[Pass {pass_idx} {kind}] Arm={arm} scenarios={len(scenarios)} (cum=${spent_so_far:.4f})",
        flush=True,
    )
    work: list[tuple[dict[str, Any], Arm, str, float]] = [
        (s, arm, str(args.model), float(args.timeout)) for s in scenarios
    ]
    if args.workers <= 1:
        results = [_run_task_star(w) for w in work]
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=int(args.workers)) as pool:
            results = list(pool.map(_run_task_star, work))
    pass_cost = sum(
        float(r["totals"].get("total_profile_cost_usd", r["totals"].get("cost_usd", 0.0)))
        for r in results
    )
    summary = summarize_pass(results)
    print(
        f"  -> done: wake=${summary['cost_usd']:.4f} total=${pass_cost:.4f} "
        f"(cum=${spent_so_far + pass_cost:.4f}) main_llm={summary['main_llm_calls']} "
        f"jev={summary['jev_calls']} tools={summary['tool_calls_count']} "
        f"reads={summary['redundant_read_calls']} cards={summary['visible_cards']} "
        f"noise_wakes={summary['noise_wakes']}/{summary['noise_total']} "
        f"must_catch={summary['must_catch_hits']}/{summary['must_catch_total']} "
        f"pivots={summary['pivot_capture_hits']}/{summary['pivot_total']} "
        f"(hb={summary['pivot_handback_calls']}, over_hb={summary['over_handbacks']}/"
        f"{summary['on_topic_total']}) rev={summary['reversal_hits']}/{summary['reversal_total']} "
        f"resurr={summary['paused_resurrections']} "
        f"ctx={summary['context_hits']}/{summary['context_total']} err={summary['errors_total']}",
        flush=True,
    )
    return results, summary, pass_cost


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="deepseek-flash")
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--core-passes", type=int, default=5)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--max-usd", type=float, default=8.80)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--tag", default="")
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    proact, stress = load_scenarios()
    all_scenarios = [*proact, *stress]
    core_scenarios = [s for s in stress if s["id"] in CORE_FOCUSED_IDS]
    full_passes = 1 if args.smoke else int(args.passes)
    extra_core = 0 if args.smoke else max(0, int(args.core_passes) - full_passes)
    if args.smoke:
        all_scenarios = [
            s
            for s in stress
            if s["id"] in {"noise-trap-ooo-acks", "pivots-batch-1", "reversal-price-3x"}
        ]
        core_scenarios = all_scenarios

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    suffix = f"-{args.tag}" if args.tag else ("-smoke" if args.smoke else "")
    out_path = RESULTS_DIR / f"e1_{stamp}{suffix}.json"
    total_spent = 0.0
    full_data: dict[Arm, list[dict[str, Any]]] = {a: [] for a in ARMS}
    core_data: dict[Arm, list[dict[str, Any]]] = {a: [] for a in ARMS}
    raw_runs: list[dict[str, Any]] = []

    for p in range(1, full_passes + 1):
        if total_spent >= float(args.max_usd):
            break
        for arm in ARMS:
            results, summary, cost = _execute_pass(p, "full", all_scenarios, arm, args, total_spent)
            total_spent += cost
            full_data[arm].append(summary)
            core_subset = [r for r in results if r["scenario_id"] in CORE_FOCUSED_IDS]
            if core_subset:
                core_data[arm].append(summarize_pass(core_subset))
            raw_runs.append(
                {"pass": p, "suite": "full", "arm": arm, "summary": summary, "scenarios": results}
            )
        _save_output(out_path, str(args.model), total_spent, full_data, core_data, raw_runs)

    for p in range(full_passes + 1, full_passes + extra_core + 1):
        if total_spent >= float(args.max_usd):
            break
        for arm in ARMS:
            results, summary, cost = _execute_pass(
                p, "core", core_scenarios, arm, args, total_spent
            )
            total_spent += cost
            core_data[arm].append(summary)
            raw_runs.append(
                {"pass": p, "suite": "core", "arm": arm, "summary": summary, "scenarios": results}
            )
        _save_output(out_path, str(args.model), total_spent, full_data, core_data, raw_runs)

    print(f"\nSaved E1 results to {out_path} (total spend ${total_spent:.4f})", flush=True)


if __name__ == "__main__":
    main()
