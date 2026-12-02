#!/usr/bin/env python3
"""Summarize value-free cloud phase logs; returned phases and task success are distinct."""

import argparse
import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

_PHASES = {"admission", "readiness", "dispatch", "browser_tool", "artifact"}
_MARKER = "cloud_computer_phase "


def summarise(lines: Iterable[str]) -> dict[str, Any]:
    """Keep only known phase/duration/outcome fields; nested phase durations overlap."""
    groups: dict[str, list[tuple[float, str]]] = {}
    ignored = 0
    for line in lines:
        if _MARKER not in line:
            continue
        try:
            if line.lstrip().startswith("{"):
                envelope: object = json.loads(line)
                message = (
                    cast(dict[str, object], envelope).get("message")
                    if isinstance(envelope, dict)
                    else None
                )
                if not isinstance(message, str):
                    raise ValueError("invalid log message")
                line = message
            raw: object = json.loads(line.partition(_MARKER)[2])
            if not isinstance(raw, dict):
                raise ValueError("invalid phase")
            row = cast(dict[str, object], raw)
            name, elapsed, outcome = (
                row.get("phase"),
                row.get("elapsed_seconds"),
                row.get("outcome"),
            )
            if (
                not isinstance(name, str)
                or name not in _PHASES
                or isinstance(elapsed, bool)
                or not isinstance(elapsed, (int, float))
                or not math.isfinite(elapsed)
                or elapsed < 0
                or outcome not in ("returned", "raised")
            ):
                raise ValueError("invalid phase")
            groups.setdefault(name, []).append((float(elapsed), str(outcome)))
        except (ValueError, TypeError, OverflowError):
            ignored += 1
    phases: dict[str, dict[str, int | float]] = {}
    for name, rows in sorted(groups.items()):
        durations = sorted(elapsed for elapsed, _ in rows)
        count = len(durations)
        middle = count // 2
        median = (
            durations[middle]
            if count % 2
            else durations[middle - 1] + (durations[middle] - durations[middle - 1]) / 2
        )
        phases[name] = {
            "count": count,
            "returned": sum(outcome == "returned" for _, outcome in rows),
            "raised": sum(outcome == "raised" for _, outcome in rows),
            "median_seconds": median,
            "p95_seconds": durations[math.ceil(count * 0.95) - 1],
            "max_seconds": durations[-1],
        }
    return {
        "phases": phases,
        "ignored_phase_rows": ignored,
        "interpretation": (
            "Phases overlap; do not add their durations. Returned is not verified task success. "
            "Compare only matched workflows/builds/configuration, recording completion, "
            "calls and cost separately."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    with args.log.open(encoding="utf-8", errors="replace") as lines:
        print(json.dumps(summarise(lines), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
