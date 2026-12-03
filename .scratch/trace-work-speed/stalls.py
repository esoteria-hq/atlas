"""What each thread was doing while the probe's slow answers (over 100 ms) waited during a report:
the stack samples (`stacks_serve.py`) inside each slow answer's wait, the event loop's thread
(MainThread) and every other thread's innermost frames in Atlas's or the library's code, counted.

    uv run python .scratch/trace-work-speed/stalls.py <run folder>"""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

folder = Path(sys.argv[1])
windows = [w for w in json.loads((folder / "phases.json").read_text())["windows"]
           if w["phase"].startswith("report")]
with open(folder / "probe.csv") as file:
    slow = [(float(r["sent_at"]), float(r["latency_ms"])) for r in csv.DictReader(file)
            if float(r["latency_ms"]) > 100
            and any(w["start"] <= float(r["sent_at"]) <= w["end"] for w in windows)]
samples = [json.loads(line) for line in (folder / "stacks.jsonl").read_text().splitlines()]
idle_marks = ("select", "wait", "_worker", "sleep", "run_once", "acquire", "recv")


def where(stack: list[str]) -> str:
    return " < ".join(reversed(stack[-4:]))


for sent, latency in slow:
    inside = [s for s in samples if sent <= s["at"] <= sent + latency / 1000]
    print(f"\nslow answer: {latency:.0f} ms, {len(inside)} samples")
    seen: Counter[str] = Counter()
    for sample in inside:
        for name, stack in sample["threads"].items():
            if name == "MainThread" or not any(mark in stack[-1] for mark in idle_marks):
                seen[f"{name}: {where(stack)}"] += 1
    for line, count in seen.most_common(6):
        print(f"  {count:3d}  {line}")
