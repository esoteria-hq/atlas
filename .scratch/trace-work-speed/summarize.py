"""The probe's latencies in each phase of each run, and across runs the median and range of each
phase's p50, p99 and max.

    uv run python .scratch/trace-work-speed/summarize.py <results dir> [label]

Reads every `<results dir>/<label>*/` run folder (its `probe.csv` and `phases.json`), writes
`<results dir>/<label>summary.json` and prints a table."""

import csv
import json
import statistics
import sys
from pathlib import Path


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def per_run(folder: Path) -> dict[str, dict[str, object]]:
    phases = json.loads((folder / "phases.json").read_text())
    with open(folder / "probe.csv") as file:
        samples = [(float(r["sent_at"]), float(r["latency_ms"]), r["ok"] == "1")
                   for r in csv.DictReader(file)]
    found: dict[str, dict[str, object]] = {}
    for window in phases.get("windows", []):
        inside = [(lat, ok) for at, lat, ok in samples if window["start"] <= at <= window["end"]]
        latencies = [lat for lat, _ in inside]
        if not latencies:
            continue
        found[window["phase"]] = {
            "seconds": round(window["end"] - window["start"], 2),
            "answers": len(latencies),
            "errors": sum(1 for _, ok in inside if not ok),
            "p50": round(percentile(latencies, 0.5), 2),
            "p99": round(percentile(latencies, 0.99), 2),
            "max": round(max(latencies), 2),
            "over_100ms": sum(1 for lat in latencies if lat > 100),
            **{k: v for k, v in window.items()
               if k not in ("phase", "start", "end", "readme", "files")},
        }
    return found


def main() -> None:
    results = Path(sys.argv[1])
    label = sys.argv[2] if len(sys.argv) > 2 else ""
    runs = {folder.name: per_run(folder) for folder in sorted(results.glob(f"{label}*"))
            if (folder / "phases.json").exists() and (folder / "probe.csv").exists()}
    across: dict[str, dict[str, object]] = {}
    for phase in sorted({p for found in runs.values() for p in found}):
        seen = [found[phase] for found in runs.values() if phase in found]
        across[phase] = {"runs": len(seen)}
        for metric in ("p50", "p99", "max", "seconds", "over_100ms", "errors", "zip_bytes",
                       "peak_rss_mb"):
            values = [float(s[metric]) for s in seen if metric in s]
            if not values:
                continue
            across[phase][metric] = {"median": statistics.median(values),
                                     "min": min(values), "max": max(values)}
    (results / f"{label}summary.json").write_text(json.dumps({"runs": runs, "across": across},
                                                            indent=2))
    for phase, numbers in across.items():
        line = f"{phase:<14} n={numbers['runs']}"
        for metric in ("p50", "p99", "max", "seconds", "over_100ms", "errors", "zip_bytes",
                       "peak_rss_mb"):
            if metric not in numbers:
                continue
            m = numbers[metric]
            line += f"  {metric} {m['median']:.1f} [{m['min']:.1f}-{m['max']:.1f}]"
        print(line)


if __name__ == "__main__":
    main()
