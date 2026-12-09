"""verify-atlas's CDP performance trace and heap snapshot summarizers."""

import json
import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
PERF = (ROOT / ".claude/skills/verify-atlas/perf-cdp.mjs").as_uri()


def _node(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )


def test_trace_summary_counts_long_tasks_frame_budget_hits_and_tbt_on_renderer_main() -> None:
    trace = {
        "traceEvents": [
            {
                "ph": "M",
                "pid": 1,
                "tid": 10,
                "name": "thread_name",
                "args": {"name": "CrRendererMain"},
            },
            {"ph": "M", "pid": 1, "tid": 20, "name": "thread_name", "args": {"name": "Worker"}},
            {"ph": "X", "pid": 1, "tid": 10, "name": "RunTask", "dur": 80_000},
            {"ph": "X", "pid": 1, "tid": 10, "name": "RunTask", "dur": 20_000},
            {"ph": "X", "pid": 1, "tid": 10, "name": "RunTask", "dur": 5_000},
            {"ph": "X", "pid": 1, "tid": 10, "name": "EvaluateScript", "dur": 12_500},
            {"ph": "X", "pid": 1, "tid": 10, "name": "Layout", "dur": 4_000},
            {"ph": "X", "pid": 1, "tid": 10, "name": "Paint", "dur": 2_000},
            {"ph": "X", "pid": 1, "tid": 20, "name": "RunTask", "dur": 900_000},
        ]
    }
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ summarizeTrace }} from {PERF!r};
const summary = summarizeTrace({json.dumps(trace)});
assert.deepEqual(summary, {{
  events: 9,
  longTasks: 1,
  overFrameBudget: 2,
  maxTaskMs: 80,
  totalBlockingTimeMs: 30,
  scriptMs: 12.5,
  layoutMs: 4,
  paintMs: 2,
}});
""")
    assert checked.returncode == 0, checked.stderr


def test_heap_summary_and_diff_report_constructor_totals_and_growth() -> None:
    meta = {
        "node_fields": ["type", "name", "id", "self_size"],
        "node_types": [["object", "string"]],
    }
    before = {
        "snapshot": {"meta": meta},
        "nodes": [0, 1, 1, 1000, 1, 3, 2, 500],
        "strings": ["", "Widget", "Array", "multiline\nstring\nbody"],
    }
    after = {
        "snapshot": {"meta": meta},
        "nodes": [0, 1, 1, 1000, 0, 1, 3, 2500, 1, 3, 2, 1500],
        "strings": ["", "Widget", "Array", "multiline\nstring\nbody"],
    }
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ summarizeHeap, diffHeaps }} from {PERF!r};
const a = summarizeHeap({json.dumps(json.dumps(before))});
const b = summarizeHeap({json.dumps(json.dumps(after))});
assert.equal(a.nodeCount, 2);
assert.equal(a.totalBytes, 1500);
assert.equal(b.nodeCount, 3);
assert.equal(b.totalBytes, 5000);
const diff = diffHeaps(a, b);
assert.equal(diff.deltaBytes, 3500);
assert.equal(diff.deltaNodes, 1);
assert.deepEqual(diff.topGrowth, [
  {{ name: 'Widget', deltaCount: 1, deltaBytes: 2500 }},
  {{ name: '(string)', deltaCount: 0, deltaBytes: 1000 }},
]);
""")
    assert checked.returncode == 0, checked.stderr
