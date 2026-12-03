"""Whether the work happened in each run (the report's status, size and runs inside; the runs and
spans at the fake, any sent twice, any not taken, the outbox left) and when, seconds into the
work, each answer over 100 ms came.

    uv run python .scratch/trace-work-speed/checks.py <results dir> <label>"""

import csv
import json
import sys
from pathlib import Path

KEYS = ("status", "zip_bytes", "runs_in_trace_json", "trace_json_bytes", "trace_txt_bytes",
        "traces", "spans", "spans_sent_twice", "not_ok", "outbox_left")

results, label = Path(sys.argv[1]), sys.argv[2]
for phases in sorted(results.glob(f"{label}*/phases.json")):
    with open(phases.parent / "probe.csv") as file:
        rows = [(float(r["sent_at"]), float(r["latency_ms"])) for r in csv.DictReader(file)]
    for window in json.loads(phases.read_text())["windows"]:
        if window["phase"] in ("idle", "after"):
            continue
        found = {key: window[key] for key in KEYS if key in window}
        slow = [(at, latency) for at, latency in rows
                if window["start"] <= at <= window["end"] and latency > 100]
        print(phases.parent.name, window["phase"], found, "slow:",
              [(round(at - window["start"], 1), round(latency)) for at, latency in slow[:8]])
        if (phases.parent / "gc.csv").exists():
            with open(phases.parent / "gc.csv") as file:
                collections = [(float(r["at"]), float(r["ms"])) for r in csv.DictReader(file)]
            inside = [(at, ms) for at, ms in collections if window["start"] <= at <= window["end"]]
            overlapping = sum(
                1 for at, latency in slow
                if any(at <= ended and ended - ms / 1000 <= at + latency / 1000
                       for ended, ms in inside)
            )
            print(f"  full collections: {len(inside)}, longest"
                  f" {max((ms for _, ms in inside), default=0):.0f} ms;"
                  f" slow answers overlapping one: {overlapping} of {len(slow)}")
