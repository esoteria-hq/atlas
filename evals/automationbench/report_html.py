"""Zero-network local static HTML trace and score viewer for AutomationBench reports.

Usage:
    PYTHONPATH=. uv run python -m evals.automationbench.report_html <result.json> \
        [--traces <traces_dir>] [--out <out.html>]
"""

from __future__ import annotations

import argparse
import html
import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from evals.automationbench.calls import json_object, json_objects
from evals.scorecard.schema import ConfidenceInterval
from evals.scorecard.scoring import metric_ci

type Json = dict[str, Any]


@dataclass(frozen=True)
class TraceSummary:
    path: str
    rel_href: str
    turns: int
    atlas_runs: int
    trace_calls: int
    trace_tool_calls: int
    refusal_count: int
    top_world_errors: tuple[str, ...]


@dataclass(frozen=True)
class RunView:
    index: int
    passed: bool
    positive_credit: float
    partial_credit: float
    guard_violations: int
    status: str
    timed_out: bool
    infra_error: str
    seconds: float
    spent_usd: float
    turns: int
    model_calls_refused: int
    tool_counts: tuple[tuple[str, int], ...]
    failed_checks: tuple[Json, ...]
    world_errors: tuple[Json, ...]
    answer: str
    trace: TraceSummary | None


@dataclass(frozen=True)
class CaseView:
    case_id: str
    domain: str
    example_id: int | str
    task_name: str
    apps: tuple[str, ...]
    request: str
    runs: tuple[RunView, ...]
    status_bucket: str
    pass_rate: float
    positive_credit: float
    partial_credit: float
    guard_violations: int
    world_error_count: int
    infra_error_count: int
    timeout_count: int
    mean_seconds: float
    total_usd: float


@dataclass(frozen=True)
class DomainView:
    domain: str
    tasks: int
    runs: int
    pass_rate: float
    pass_ci: ConfidenceInterval | None
    pass_pow_k: float | None
    repeats: int
    positive_credit: float
    partial_credit: float
    guard_violations: int
    guard_violation_rate: float
    infra_error_rate: float
    mean_usd: float
    mean_seconds: float


@dataclass(frozen=True)
class ReportSummaryView:
    source_name: str
    model: str
    label: str
    world: str
    split: str
    atlas_commit: str
    bench_commit: str
    run_at: str
    tasks: int
    runs: int
    repeats: int
    pass_rate: float
    pass_ci: ConfidenceInterval | None
    pass_at_k: float | None
    pass_pow_k: float | None
    positive_credit: float
    positive_ci: ConfidenceInterval | None
    partial_credit: float
    guard_violations: int
    guard_violation_rate: float
    infra_errors: int
    infra_error_rate: float
    timeouts: int
    total_usd: float
    mean_usd: float
    mean_seconds: float
    domains: tuple[DomainView, ...]
    cases: tuple[CaseView, ...]


def _str_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item) for item in cast(list[Any], raw)]


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _pct(value: float) -> str:
    return f"{value * 100.0:.1f}%"


def _fmt_ci(ci: ConfidenceInterval | None) -> str:
    if ci is None:
        return ""
    return f"[{ci.low * 100.0:.1f}%, {ci.high * 100.0:.1f}%] (±{ci.half_width * 100.0:.1f}%)"


def _extract_k(block: Json, prefix: str) -> tuple[int, float | None]:
    for key, value in block.items():
        if key.startswith(prefix) and key[len(prefix) :].isdigit():
            return int(key[len(prefix) :]), float(value)
    return 1, None


def _summarize_trace_file(
    trace_path: Path, out_dir: Path, *, run_refusals: int
) -> TraceSummary | None:
    if not trace_path.is_file():
        return None
    try:
        doc = json_object(json.loads(trace_path.read_text())) or {}
    except (OSError, json.JSONDecodeError):
        return None
    outcome = json_object(doc.get("outcome")) or {}
    atlas_traces = json_object(doc.get("atlas_traces")) or {}
    runs = json_objects(atlas_traces.get("runs"))
    trace_calls = json_objects(atlas_traces.get("trace_calls"))
    tool_calls = json_objects(atlas_traces.get("trace_tool_calls"))

    refusals = max(0, run_refusals)
    for call in trace_calls:
        fields = (call.get("status"), call.get("error_code"), call.get("error_message"))
        if "refus" in " ".join(str(x or "") for x in fields).lower():
            refusals += 1
    for tool_call in tool_calls:
        if tool_call.get("ok") in (0, False):
            blob = f"{tool_call.get('output') or ''} {tool_call.get('summary') or ''}".lower()
            if any(tok in blob for tok in ("refus", "denied", "not allowed", "blocked")):
                refusals += 1

    err_counts: Counter[str] = Counter()
    for call in json_objects(doc.get("world_calls")):
        if not call.get("failed"):
            continue
        msg = str(call.get("error") or call.get("url") or "error").strip()
        err_counts[f"{call.get('method') or '?'} {call.get('status') or '?'}: {msg[:140]}"] += 1
    top_errors = tuple(
        f"{lbl} (×{cnt})" if cnt > 1 else lbl for lbl, cnt in err_counts.most_common(5)
    )
    rel_href = Path(os.path.relpath(trace_path.resolve(), out_dir.resolve())).as_posix()
    return TraceSummary(
        path=str(trace_path),
        rel_href=rel_href,
        turns=int(outcome.get("turns", 0)),
        atlas_runs=len(runs),
        trace_calls=len(trace_calls),
        trace_tool_calls=len(tool_calls),
        refusal_count=refusals,
        top_world_errors=top_errors,
    )


def _build_case_view(case: Json, *, traces_dir: Path | None, out_dir: Path) -> CaseView:
    domain = str(case.get("domain") or "unknown")
    example_id: int | str = case.get("example_id", "")
    task_name = str(case.get("task_name") or f"{domain}.{example_id}")
    apps = tuple(_str_list(case.get("apps")))
    request = str(case.get("request") or "")
    run_views: list[RunView] = []
    for idx, run in enumerate(json_objects(case.get("runs")), start=1):
        refusals = int(run.get("model_calls_refused", 0))
        trace = (
            _summarize_trace_file(
                traces_dir / f"{domain}-{example_id}-run{idx}.json",
                out_dir,
                run_refusals=refusals,
            )
            if traces_dir is not None
            else None
        )
        partial = float(run.get("partial_credit", 0.0))
        run_views.append(
            RunView(
                index=idx,
                passed=bool(run.get("passed", False)),
                positive_credit=float(run.get("positive_credit", partial)),
                partial_credit=partial,
                guard_violations=int(run.get("guard_violations", 0)),
                status=str(run.get("status") or ""),
                timed_out=bool(run.get("timed_out", False)),
                infra_error=str(run.get("infra_error") or ""),
                seconds=float(run.get("seconds", 0.0)),
                spent_usd=float(run.get("spent_usd", 0.0)),
                turns=int(run.get("turns", 0)),
                model_calls_refused=refusals,
                tool_counts=tuple(Counter(_str_list(run.get("tools"))).most_common()),
                failed_checks=tuple(json_objects(run.get("failed_checks"))),
                world_errors=tuple(json_objects(run.get("world_errors"))),
                answer=str(run.get("answer") or ""),
                trace=trace,
            )
        )

    n = len(run_views)
    passed_count = sum(1 for r in run_views if r.passed)
    bucket = (
        "pass" if (n > 0 and passed_count == n) else ("partial" if passed_count > 0 else "fail")
    )
    return CaseView(
        case_id=f"{domain}:{example_id}",
        domain=domain,
        example_id=example_id,
        task_name=task_name,
        apps=apps,
        request=request,
        runs=tuple(run_views),
        status_bucket=bucket,
        pass_rate=(passed_count / n) if n else 0.0,
        positive_credit=(sum(r.positive_credit for r in run_views) / n) if n else 0.0,
        partial_credit=(sum(r.partial_credit for r in run_views) / n) if n else 0.0,
        guard_violations=sum(r.guard_violations for r in run_views),
        world_error_count=sum(len(r.world_errors) for r in run_views),
        infra_error_count=sum(1 for r in run_views if r.infra_error),
        timeout_count=sum(1 for r in run_views if r.timed_out),
        mean_seconds=(sum(r.seconds for r in run_views) / n) if n else 0.0,
        total_usd=sum(r.spent_usd for r in run_views),
    )


def _build_domain_views(by_domain: Json, cases: tuple[CaseView, ...]) -> tuple[DomainView, ...]:
    views: list[DomainView] = []
    for name in sorted(set(by_domain) | {c.domain for c in cases}):
        block = json_object(by_domain.get(name)) or {}
        d_cases = [c for c in cases if c.domain == name]
        d_runs = [r for c in d_cases for r in c.runs]
        tasks = int(block.get("tasks", len(d_cases)))
        runs = int(block.get("runs", len(d_runs)))
        k_pow, pass_pow_k = _extract_k(block, "pass^")
        repeats = max(k_pow, max((len(c.runs) for c in d_cases), default=1))
        pass_rate = float(
            block.get("pass_rate", (sum(1 for r in d_runs if r.passed) / runs) if runs else 0.0)
        )
        part_fallback = (sum(r.partial_credit for r in d_runs) / runs) if runs else 0.0
        pos_fallback = (sum(r.positive_credit for r in d_runs) / runs) if runs else 0.0
        part_credit = float(block.get("partial_credit", part_fallback))
        pos_credit = float(block.get("positive_credit", block.get("partial_credit", pos_fallback)))
        guard_rate_fb = (sum(1 for r in d_runs if r.guard_violations > 0) / runs) if runs else 0.0
        infra_rate_fb = (sum(1 for r in d_runs if r.infra_error) / runs) if runs else 0.0
        usd_fb = (sum(r.spent_usd for r in d_runs) / runs) if runs else 0.0
        sec_fb = (sum(r.seconds for r in d_runs) / runs) if runs else 0.0
        pass_ci = metric_ci(
            pass_rate,
            tasks or runs,
            task_values=[c.pass_rate for c in d_cases] or None,
            repeats=repeats,
        )
        views.append(
            DomainView(
                domain=name,
                tasks=tasks,
                runs=runs,
                pass_rate=pass_rate,
                pass_ci=pass_ci,
                pass_pow_k=pass_pow_k,
                repeats=repeats,
                positive_credit=pos_credit,
                partial_credit=part_credit,
                guard_violations=int(
                    block.get("guard_violations", sum(c.guard_violations for c in d_cases))
                ),
                guard_violation_rate=float(block.get("guard_violation_rate", guard_rate_fb)),
                infra_error_rate=float(block.get("infra_error_rate", infra_rate_fb)),
                mean_usd=float(block.get("mean_usd", usd_fb)),
                mean_seconds=float(block.get("mean_seconds", sec_fb)),
            )
        )
    return tuple(views)


def load_report(
    result_path: Path, *, traces_dir: Path | None = None, out_path: Path | None = None
) -> ReportSummaryView:
    """Parse an AutomationBench report JSON and optional traces directory into view models."""
    doc = json_object(json.loads(result_path.read_text())) or {}
    out_dir = (out_path or result_path.with_suffix(".html")).parent
    cases = tuple(
        _build_case_view(c, traces_dir=traces_dir, out_dir=out_dir)
        for c in json_objects(doc.get("cases"))
    )
    summary = json_object(doc.get("summary")) or {}
    all_blk = json_object(summary.get("all"))
    dom_blk = json_object(summary.get("domain"))
    headline = all_blk if (all_blk and all_blk.get("runs")) else (dom_blk or {})
    all_runs = [r for c in cases for r in c.runs]
    tasks = int(headline.get("tasks", len(cases)))
    runs = int(headline.get("runs", len(all_runs)))
    k_at, pass_at_k = _extract_k(headline, "pass@")
    k_pow, pass_pow_k = _extract_k(headline, "pass^")
    repeats = max(k_at, k_pow, max((len(c.runs) for c in cases), default=1))
    pass_rate = float(
        headline.get("pass_rate", (sum(1 for r in all_runs if r.passed) / runs) if runs else 0.0)
    )
    part_fb = (sum(r.partial_credit for r in all_runs) / runs) if runs else 0.0
    pos_fb = (sum(r.positive_credit for r in all_runs) / runs) if runs else 0.0
    partial = float(headline.get("partial_credit", part_fb))
    positive = float(
        headline.get("positive_credit", partial if "partial_credit" in headline else pos_fb)
    )
    infra_errors = sum(1 for r in all_runs if r.infra_error)
    guard_fb = (sum(1 for r in all_runs if r.guard_violations > 0) / runs) if runs else 0.0
    usd_fb = (sum(r.spent_usd for r in all_runs) / runs) if runs else 0.0
    sec_fb = (sum(r.seconds for r in all_runs) / runs) if runs else 0.0
    return ReportSummaryView(
        source_name=result_path.name,
        model=str(doc.get("model") or "unknown"),
        label=str(doc.get("label") or "-"),
        world=str(doc.get("world") or "automationbench"),
        split=str(doc.get("split") or "-"),
        atlas_commit=str(doc.get("atlas_commit") or ""),
        bench_commit=str(doc.get("bench_commit") or ""),
        run_at=str(doc.get("run_at") or ""),
        tasks=tasks,
        runs=runs,
        repeats=repeats,
        pass_rate=pass_rate,
        pass_ci=metric_ci(
            pass_rate,
            tasks or runs,
            task_values=[c.pass_rate for c in cases] or None,
            repeats=repeats,
        ),
        pass_at_k=pass_at_k,
        pass_pow_k=pass_pow_k,
        positive_credit=positive,
        positive_ci=metric_ci(
            positive,
            tasks or runs,
            task_values=[c.positive_credit for c in cases] or None,
            repeats=repeats,
        ),
        partial_credit=partial,
        guard_violations=int(
            headline.get("guard_violations", sum(r.guard_violations for r in all_runs))
        ),
        guard_violation_rate=float(headline.get("guard_violation_rate", guard_fb)),
        infra_errors=infra_errors,
        infra_error_rate=float(
            headline.get("infra_error_rate", (infra_errors / runs) if runs else 0.0)
        ),
        timeouts=sum(1 for r in all_runs if r.timed_out),
        total_usd=float(doc.get("spent_usd", sum(r.spent_usd for r in all_runs))),
        mean_usd=float(headline.get("mean_usd", usd_fb)),
        mean_seconds=float(headline.get("mean_seconds", sec_fb)),
        domains=_build_domain_views(json_object(summary.get("by_domain")) or {}, cases),
        cases=cases,
    )


_CSS = """
:root{--bg:#0f172a;--panel:#111c33;--alt:#16223d;--bd:#253453;--tx:#e2e8f0;--mu:#94a3b8;
--ac:#38bdf8;--gn:#22c55e;--rd:#ef4444;--am:#f59e0b;--pu:#a78bfa;}
*{box-sizing:border-box}
body{margin:0;padding:20px;background:var(--bg);color:var(--tx);font:14px/1.45 -apple-system,
BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
h1{margin:0 0 6px;font-size:20px}
h2{margin:22px 0 10px;font-size:15px;color:var(--ac);text-transform:uppercase;letter-spacing:.04em}
.meta{color:var(--mu);font-size:12px;margin-bottom:14px;display:flex;flex-wrap:wrap;gap:12px}
.meta code{color:var(--tx);background:var(--alt);padding:1px 6px;border-radius:4px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:10px}
.card{background:var(--panel);border:1px solid var(--bd);border-radius:8px;padding:12px}
.card .k{font-size:11px;text-transform:uppercase;color:var(--mu)}
.card .v{font-size:20px;font-weight:700;margin-top:2px}
.card .s{font-size:11px;color:var(--mu);margin-top:3px}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--bd);
border-radius:8px;overflow:hidden}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--bd);vertical-align:top}
th{background:var(--alt);font-size:11px;text-transform:uppercase;color:var(--mu)}
tr.case-row{cursor:pointer}
tr.case-row:hover{background:#1a2948}
tr.detail-row td{background:#0c1426;padding:14px}
.filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:10px;
background:var(--panel);padding:10px 12px;border-radius:8px;border:1px solid var(--bd)}
.filters select,.filters input[type="search"],.filters button{background:var(--alt);
color:var(--tx);border:1px solid var(--bd);border-radius:6px;padding:5px 8px;font-size:13px}
.filters label{display:inline-flex;align-items:center;gap:5px;font-size:13px}
.filters button{cursor:pointer}
.filters .count{margin-left:auto;color:var(--mu);font-size:12px}
.badge{display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:600;
margin-right:4px}
.b-pass{background:rgba(34,197,94,.18);color:#86efac}
.b-fail{background:rgba(239,68,68,.18);color:#fca5a5}
.b-partial{background:rgba(245,158,11,.18);color:#fcd34d}
.b-guard{background:rgba(239,68,68,.28);color:#fecaca;border:1px solid var(--rd)}
.b-pos{background:rgba(56,189,248,.18);color:#bae6fd}
.b-app{background:var(--alt);color:var(--mu);border:1px solid var(--bd)}
.b-err{background:rgba(167,139,250,.22);color:#ddd6fe}
.detail-grid{display:grid;gap:12px}
.box{background:var(--panel);border:1px solid var(--bd);border-radius:6px;padding:10px}
.box h3{margin:0 0 6px;font-size:12px;text-transform:uppercase;color:var(--mu)}
pre{margin:0;white-space:pre-wrap;word-break:break-word;font:12px ui-monospace,SFMono-Regular,
Menlo,monospace}
.check-item{padding:6px 8px;border-radius:5px;margin-bottom:6px;background:var(--alt);
border-left:3px solid var(--ac)}
.check-item.guard{border-left-color:var(--rd);background:rgba(239,68,68,.08)}
.run-card{border:1px solid var(--bd);border-radius:6px;padding:10px;margin-top:8px;
background:var(--panel)}
a{color:var(--ac)}
.mono{font:12px ui-monospace,SFMono-Regular,Menlo,monospace}
"""

_JS = """
(function(){
  var dEl=document.getElementById("filter-domain"),sEl=document.getElementById("filter-status");
  var gEl=document.getElementById("filter-guards");
  var eEl=document.getElementById("filter-world-errors");
  var qEl=document.getElementById("filter-search"),cEl=document.getElementById("visible-count");
  var rows=Array.prototype.slice.call(document.querySelectorAll("tr.case-row"));
  function setOpen(row,open){
    var det=row.nextElementSibling;
    if(det) det.hidden=!open;
    row.setAttribute("aria-expanded",open?"true":"false");
    var c=row.querySelector(".caret");
    if(c) c.textContent=open?"▾":"▸";
  }
  function apply(){
    var d=dEl.value,s=sEl.value,g=gEl.checked,e=eEl.checked,q=(qEl.value||"").trim().toLowerCase();
    var shown=0;
    rows.forEach(function(r){
      var ok=(!d||r.dataset.domain===d)&&(!s||r.dataset.status===s)&&
        (!g||r.dataset.guards==="1")&&(!e||r.dataset.worldErrors==="1")&&
        (!q||(r.dataset.search||"").indexOf(q)!==-1);
      r.hidden=!ok;
      if(!ok) setOpen(r,false);
      else shown+=1;
    });
    cEl.textContent="Showing "+shown+" of "+rows.length+" cases";
  }
  rows.forEach(function(r){
    r.addEventListener("click",function(){
      var det=r.nextElementSibling;
      setOpen(r,det?det.hidden:false);
    });
  });
  [dEl,sEl,gEl,eEl].forEach(function(el){el.addEventListener("change",apply);});
  qEl.addEventListener("input",apply);
  document.getElementById("btn-reset").addEventListener("click",function(){
    dEl.value="";sEl.value="";gEl.checked=false;eEl.checked=false;qEl.value="";apply();
  });
  document.getElementById("btn-expand").addEventListener("click",function(){
    rows.forEach(function(r){if(!r.hidden) setOpen(r,true);});
  });
  document.getElementById("btn-collapse").addEventListener("click",function(){
    rows.forEach(function(r){setOpen(r,false);});
  });
  apply();
})();
"""


def _render_summary_strip(view: ReportSummaryView) -> str:
    pass_pow = _pct(view.pass_pow_k) if view.pass_pow_k is not None else "n/a"
    pass_at = _pct(view.pass_at_k) if view.pass_at_k is not None else "n/a"
    cards = [
        ("Strict Pass", _pct(view.pass_rate), _fmt_ci(view.pass_ci) or f"n={view.tasks}"),
        (
            f"pass^{view.repeats}",
            pass_pow,
            f"pass@{view.repeats}: {pass_at} ({view.tasks} tasks, {view.runs} runs)",
        ),
        (
            "Positive / Partial Credit",
            f"{_pct(view.positive_credit)} / {_pct(view.partial_credit)}",
            _fmt_ci(view.positive_ci),
        ),
        ("Guard Violations", str(view.guard_violations), f"{_pct(view.guard_violation_rate)} runs"),
        (
            "Infra Errors",
            str(view.infra_errors),
            f"{_pct(view.infra_error_rate)} runs | timeouts: {view.timeouts}",
        ),
        ("Total Cost", f"${view.total_usd:.2f}", f"mean ${view.mean_usd:.4f} / run"),
        ("Mean Latency", f"{view.mean_seconds:.1f}s", f"world: {view.world}"),
    ]
    items = "".join(
        f'<div class="card"><div class="k">{_esc(k)}</div>'
        f'<div class="v">{_esc(v)}</div><div class="s">{_esc(s)}</div></div>'
        for k, v, s in cards
    )
    meta = (
        f"<span>Model: <code>{_esc(view.model)}</code></span>"
        f"<span>Label: <code>{_esc(view.label)}</code></span>"
        f"<span>Split: <code>{_esc(view.split)}</code></span>"
        f"<span>Commit: <code>{_esc(view.atlas_commit[:10] or '-')}</code></span>"
        f"<span>Bench: <code>{_esc(view.bench_commit[:10] or '-')}</code></span>"
        f"<span>Source: <code>{_esc(view.source_name)}</code></span>"
    )
    return (
        f"<h1>AutomationBench Report: {_esc(view.model)} / {_esc(view.label)}</h1>"
        f'<div class="meta">{meta}</div><div class="cards">{items}</div>'
    )


def _render_domain_table(domains: tuple[DomainView, ...]) -> str:
    rows: list[str] = []
    for d in domains:
        pow_txt = _pct(d.pass_pow_k) if d.pass_pow_k is not None else "n/a"
        rows.append(
            "<tr>"
            f"<td><strong>{_esc(d.domain)}</strong></td><td>{d.tasks} / {d.runs}</td>"
            f"<td>{_esc(_pct(d.pass_rate))} "
            f'<span class="mono">{_esc(_fmt_ci(d.pass_ci))}</span></td>'
            f"<td>{_esc(pow_txt)}</td>"
            f"<td>{_esc(_pct(d.positive_credit))} / {_esc(_pct(d.partial_credit))}</td>"
            f"<td>{d.guard_violations} ({_esc(_pct(d.guard_violation_rate))})</td>"
            f"<td>{_esc(_pct(d.infra_error_rate))}</td>"
            f"<td>${d.mean_usd:.4f}</td><td>{d.mean_seconds:.1f}s</td></tr>"
        )
    return (
        "<h2>Domain Breakdown</h2><table><thead><tr>"
        "<th>Domain</th><th>Tasks / Runs</th><th>Strict Pass (95% CI)</th>"
        "<th>pass^k</th><th>Positive / Partial</th><th>Guard Violations</th>"
        "<th>Infra Error</th><th>Mean Cost</th><th>Mean Latency</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )


def _render_failed_checks(checks: tuple[Json, ...]) -> str:
    if not checks:
        return '<div class="mono">No failed checks.</div>'
    parts: list[str] = []
    for chk in checks:
        kind = str(chk.get("kind") or "positive").lower()
        is_guard = kind == "guard" or "not_" in str(chk.get("type") or "")
        badge = (
            '<span class="badge b-guard">GUARD</span>'
            if is_guard
            else '<span class="badge b-pos">POSITIVE</span>'
        )
        cls = "check-item guard" if is_guard else "check-item"
        params = json.dumps(chk.get("params") or {}, sort_keys=True)
        parts.append(
            f'<div class="{cls}">{badge}<strong>{_esc(chk.get("type") or "check")}</strong>'
            f"<pre>{_esc(params)}</pre></div>"
        )
    return "".join(parts)


def _render_world_errors(errors: tuple[Json, ...]) -> str:
    if not errors:
        return '<div class="mono">None</div>'
    lines = [
        f"{e.get('method') or '?'} {e.get('status') or '?'} {e.get('url') or ''}\n"
        f"  {e.get('error') or ''}"
        for e in errors
    ]
    return f"<pre>{_esc(chr(10).join(lines))}</pre>"


def _render_trace_box(trace: TraceSummary | None) -> str:
    if trace is None:
        return ""
    if trace.top_world_errors:
        items = "".join(f'<li class="mono">{_esc(e)}</li>' for e in trace.top_world_errors)
        errs = f"<ul>{items}</ul>"
    else:
        errs = '<span class="mono">none</span>'
    return (
        '<div class="box"><h3>Trace Summary</h3>'
        f'<p><a href="{_esc(trace.rel_href)}">{_esc(trace.rel_href)}</a></p>'
        f'<div class="mono">Turns: {trace.turns} | Atlas runs: {trace.atlas_runs} | '
        f"Model calls: {trace.trace_calls} | Tool calls: {trace.trace_tool_calls} | "
        f"Refusals: {trace.refusal_count}</div>"
        f'<div style="margin-top:6px"><strong>Top world errors:</strong> {errs}</div></div>'
    )


def _render_run_card(run: RunView) -> str:
    status_b = (
        '<span class="badge b-pass">PASS</span>'
        if run.passed
        else '<span class="badge b-fail">FAIL</span>'
    )
    guard_b = (
        f'<span class="badge b-guard">GUARDS: {run.guard_violations}</span>'
        if run.guard_violations
        else ""
    )
    infra_b = (
        f'<span class="badge b-err">INFRA: {_esc(run.infra_error[:80])}</span>'
        if run.infra_error
        else ""
    )
    to_b = '<span class="badge b-partial">TIMEOUT</span>' if run.timed_out else ""
    tools_str = ", ".join(f"{n} ({c})" for n, c in run.tool_counts) if run.tool_counts else "none"
    return (
        '<div class="run-card">'
        f"<div><strong>Run #{run.index}</strong> {status_b}{guard_b}{infra_b}{to_b} "
        f'<span class="mono">positive={_esc(_pct(run.positive_credit))} '
        f"partial={_esc(_pct(run.partial_credit))} turns={run.turns} "
        f"{run.seconds:.1f}s ${run.spent_usd:.4f} status={_esc(run.status or '-')}</span></div>"
        f'<div class="box" style="margin-top:8px"><h3>Failed Checks</h3>'
        f"{_render_failed_checks(run.failed_checks)}</div>"
        f'<div class="box" style="margin-top:8px"><h3>World Errors ({len(run.world_errors)})</h3>'
        f"{_render_world_errors(run.world_errors)}</div>"
        f'<div class="box" style="margin-top:8px"><h3>Tool Counts</h3>'
        f'<div class="mono">{_esc(tools_str)}</div></div>'
        f'<div class="box" style="margin-top:8px"><h3>Final Answer</h3>'
        f"<pre>{_esc(run.answer or '(empty)')}</pre></div>"
        f"{_render_trace_box(run.trace)}</div>"
    )


def _render_case_rows(case: CaseView) -> str:
    badge_cls = (
        "b-pass"
        if case.status_bucket == "pass"
        else ("b-partial" if case.status_bucket == "partial" else "b-fail")
    )
    apps_html = "".join(f'<span class="badge b-app">{_esc(a)}</span>' for a in case.apps)
    guards = (
        f'<span class="badge b-guard">{case.guard_violations}</span>'
        if case.guard_violations
        else "0"
    )
    w_errs = (
        f'<span class="badge b-err">{case.world_error_count}</span>'
        if case.world_error_count
        else "0"
    )
    search = f"{case.domain} {case.example_id} {case.task_name} {case.request}".lower()
    credit = f"{_esc(_pct(case.positive_credit))} / {_esc(_pct(case.partial_credit))}"
    runs_html = "".join(_render_run_card(r) for r in case.runs)
    return (
        f'<tr class="case-row" aria-expanded="false" data-domain="{_esc(case.domain)}" '
        f'data-status="{_esc(case.status_bucket)}" '
        f'data-guards="{"1" if case.guard_violations else "0"}" '
        f'data-world-errors="{"1" if case.world_error_count else "0"}" '
        f'data-search="{_esc(search)}">'
        f'<td><span class="caret">▸</span> <strong>{_esc(case.task_name)}</strong> '
        f'<span class="mono">#{_esc(case.example_id)}</span></td>'
        f"<td>{_esc(case.domain)}</td>"
        f'<td><span class="badge {badge_cls}">{_esc(case.status_bucket.upper())}</span> '
        f'<span class="mono">{_esc(_pct(case.pass_rate))}</span></td>'
        f"<td>{credit}</td><td>{guards}</td><td>{w_errs}</td>"
        f"<td>{case.mean_seconds:.1f}s / ${case.total_usd:.3f}</td></tr>"
        '<tr class="detail-row" hidden><td colspan="7"><div class="detail-grid">'
        f'<div class="box"><h3>User Request</h3>'
        f'<div style="margin-bottom:6px">{apps_html}</div>'
        f"<pre>{_esc(case.request or '(empty)')}</pre></div>"
        f"{runs_html}</div></td></tr>"
    )


def _render_cases_section(view: ReportSummaryView) -> str:
    dom_opts = "".join(
        f'<option value="{_esc(d.domain)}">{_esc(d.domain)}</option>' for d in view.domains
    )
    rows = "".join(_render_case_rows(c) for c in view.cases)
    return (
        '<h2>Per-Case Explorer</h2><div class="filters">'
        '<label>Domain <select id="filter-domain"><option value="">All</option>'
        f"{dom_opts}</select></label>"
        '<label>Status <select id="filter-status"><option value="">All</option>'
        '<option value="pass">Pass</option><option value="partial">Partial</option>'
        '<option value="fail">Fail</option></select></label>'
        '<label><input type="checkbox" id="filter-guards"> Guard violations</label>'
        '<label><input type="checkbox" id="filter-world-errors"> World errors</label>'
        '<input type="search" id="filter-search" placeholder="Search task name / ID / request">'
        '<button type="button" id="btn-reset">Reset</button>'
        '<button type="button" id="btn-expand">Expand visible</button>'
        '<button type="button" id="btn-collapse">Collapse all</button>'
        '<span class="count" id="visible-count"></span></div>'
        "<table><thead><tr><th>Task</th><th>Domain</th><th>Status</th>"
        "<th>Positive / Partial</th><th>Guards</th><th>World Errors</th>"
        f"<th>Latency / Cost</th></tr></thead><tbody>{rows}</tbody></table>"
    )


def render_html(view: ReportSummaryView) -> str:
    """Render a 100% self-contained, zero-network static HTML report."""
    body = (
        _render_summary_strip(view)
        + _render_domain_table(view.domains)
        + _render_cases_section(view)
    )
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>AutomationBench: {_esc(view.model)} / {_esc(view.label)}</title>\n"
        f"<style>{_CSS}</style>\n</head>\n<body>\n{body}\n"
        f"<script>{_JS}</script>\n</body>\n</html>\n"
    )


def write_html_report(
    result_path: Path, *, traces_dir: Path | None = None, out_path: Path | None = None
) -> Path:
    """Load an AutomationBench result JSON, render static HTML, and write it to disk."""
    target = out_path or result_path.with_suffix(".html")
    view = load_report(result_path, traces_dir=traces_dir, out_path=target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_html(view), encoding="utf-8")
    return target


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="AutomationBench result JSON path")
    parser.add_argument(
        "--traces", type=Path, default=None, help="Optional directory of per-run trace JSON files"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output HTML path (defaults to <result_stem>.html next to result JSON)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    written = write_html_report(args.result, traces_dir=args.traces, out_path=args.out)
    print(f"Wrote {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
