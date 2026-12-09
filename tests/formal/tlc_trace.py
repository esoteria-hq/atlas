"""TLC trace validator proving real recorded engine traces match unmodified TLA+ specs."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from scripts import formal

REPO = Path(__file__).resolve().parent.parent.parent


@dataclass(frozen=True)
class TraceCheck:
    accepted: bool
    violated: frozenset[str]
    output: str


def to_tla(value: object) -> str:
    """Render a Python primitive, list/tuple, or dict as a TLA+ literal."""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, Mapping):
        mapping = cast(Mapping[object, object], value)
        entries = ", ".join(f"{k} |-> {to_tla(v)}" for k, v in mapping.items())
        return f"[{entries}]"
    if isinstance(value, Sequence):
        seq = cast(Sequence[object], value)
        items = ", ".join(to_tla(item) for item in seq)
        return f"<<{items}>>"
    raise TypeError(f"Unsupported TLA+ trace value: {value!r}")


def dedupe_snapshots(
    snapshots: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    """Collapse consecutive identical observable snapshots into distinct state steps."""
    out: list[dict[str, object]] = []
    for snap in snapshots:
        copy = dict(snap)
        if not out or out[-1] != copy:
            out.append(copy)
    return out


def validate_trace(
    model_dir: Path,
    spec_name: str,
    *,
    matches_tla: str,
    constants_cfg: str,
    invariants: Sequence[str],
    trace: Sequence[Mapping[str, object]],
    max_gap: int = 3,
) -> TraceCheck:
    """Verify `trace` is a valid execution of `model_dir/<spec_name>.tla` via TLC reachability.

    TLC checks `INVARIANT NotFinished` (`idx < Len(Trace)`) alongside every safety invariant.
    A trace is accepted iff TLC reaches `idx = Len(Trace)` without violating any safety invariant,
    producing `result.violated == frozenset({"NotFinished"})`.
    """
    assert len(trace) >= 2, "trace needs at least 2 states"
    trace_mod = f"Trace{spec_name}"
    tla_text = (
        f"---- MODULE {trace_mod} ----\n"
        f"EXTENDS {spec_name}, Sequences, Naturals\n\n"
        f"VARIABLE idx, gap\n\n"
        f"MaxGap == {max_gap}\n"
        f"Trace == {to_tla(list(trace))}\n\n"
        f"{matches_tla.strip()}\n\n"
        f"TraceInit ==\n"
        f"    /\\ Init\n"
        f"    /\\ idx = 1\n"
        f"    /\\ gap = 0\n"
        f"    /\\ Matches(Trace[1])\n\n"
        f"TraceNext ==\n"
        f"    /\\ idx < Len(Trace)\n"
        f"    /\\ Next\n"
        f"    /\\ \\/ (Matches(Trace[idx + 1]) /\\ idx' = idx + 1 /\\ gap' = 0)\n"
        f"       \\/ (gap < MaxGap /\\ Matches(Trace[idx]) /\\ idx' = idx /\\ gap' = gap + 1)\n\n"
        f"TraceSpec == TraceInit /\\ [][TraceNext]_<<vars, idx, gap>>\n"
        f"NotFinished == idx < Len(Trace)\n"
        f"====\n"
    )
    inv_lines = "\n".join(f"    {inv}" for inv in (*invariants, "NotFinished"))
    cfg_text = (
        f"SPECIFICATION TraceSpec\n"
        f"CONSTANTS\n"
        f"{constants_cfg.strip()}\n"
        f"INVARIANTS\n"
        f"{inv_lines}\n"
        f"CHECK_DEADLOCK FALSE\n"
    )
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch)
        shutil.copy(model_dir / f"{spec_name}.tla", copy / f"{spec_name}.tla")
        (copy / f"{trace_mod}.tla").write_text(tla_text, encoding="utf-8")
        (copy / f"{trace_mod}.cfg").write_text(cfg_text, encoding="utf-8")
        result = formal.run_tlc(copy, trace_mod, workers="1")
    if "Parsing or semantic analysis failed" in result.output:
        raise RuntimeError(f"Invalid generated trace spec:\n{result.output}")
    accepted = result.violated == frozenset({"NotFinished"})
    return TraceCheck(accepted=accepted, violated=result.violated, output=result.output)
