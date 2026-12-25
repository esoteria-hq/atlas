"""The engine paces and schedules its work on the clock it is handed, so a test that moves that
clock ends the wait. Ruff's TID251 refuses the wall clock and real sleeps in `atlas/`; this
refuses the clocks it can't name: `time.monotonic` and `time.perf_counter` (and their `_ns`), an
event loop's own clock (`loop.time()`) and its timers (`call_later`, `call_at`). A read that
paces nothing (a timeout, a measured duration, a log's timestamp, a cache's freshness) says so on
its line, `# real clock: <why>`, or on a comment line just above it; one that allows no read fails
too, so the allowance goes with the read (docs/guides/engine/pyproject.md)."""

from __future__ import annotations

import ast
import io
import re
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = "atlas"
MONOTONIC = {"monotonic", "monotonic_ns", "perf_counter", "perf_counter_ns"}
# What hands out an event loop, whose `time()` is its clock.
LOOP_MAKERS = {"get_running_loop", "get_event_loop", "new_event_loop"}
TIMERS = {"call_later", "call_at"}
ALLOWED = re.compile(r"#\s*real clock:\s*(?P<why>.*)$")
# Any file with a real-clock read or allowance contains at least one of these substrings.
_CANDIDATE_TOKENS = (
    "import time",
    "from time ",
    "monotonic",
    "perf_counter",
    "call_later",
    "call_at",
    ".time",
    "real clock",
)

FIX = (
    "pace or schedule engine work on the clock it is handed: read `clock()` (`Using.clock`, "
    "`ToolContext.clock`, a `now=` its caller passes) and wait with `clock.sleep_until(moment)` "
    "or a `wait` its caller passes (`Providers.wait`), so a test that moves the clock ends the "
    "wait (`tests/fakes/clock.MovableClock`); a read that paces nothing says why on its line: "
    "`# real clock: a timeout` (a measured duration, a log's timestamp, a cache's freshness)"
)


def reads(source: str) -> list[tuple[int, int, str]]:
    """Each read of a real clock in `source`: the lines it spans and what it reads, in order."""
    tree = ast.parse(source)
    time_names = {"time"}
    loops = _loop_names(tree)
    found: list[tuple[int, int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "time" and alias.asname not in (None, "time"):
                    found.append((node.lineno, node.lineno, f"import time as {alias.asname}"))
        elif isinstance(node, ast.ImportFrom) and node.module == "time":
            found.extend(
                (node.lineno, node.lineno, f"from time import {alias.name}")
                for alias in node.names
                if alias.name in MONOTONIC
            )
        elif isinstance(node, ast.Attribute):
            what = _read(node, time_names, loops)
            if what is not None:
                found.append((node.lineno, node.end_lineno or node.lineno, what))
    return sorted(found)


def _read(node: ast.Attribute, time_names: set[str], loops: set[str]) -> str | None:
    value = node.value
    if isinstance(value, ast.Name) and value.id in time_names and node.attr in MONOTONIC:
        return f"time.{node.attr}"
    if node.attr in TIMERS:
        return f"{_named(value)}.{node.attr}"
    if node.attr == "time" and _is_loop(value, loops):
        return f"{_named(value)}.time"
    return None


def _loop_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign) and _makes_loop(node.value):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            if _makes_loop(node.value):
                targets = [node.target]
        elif isinstance(node, ast.NamedExpr) and _makes_loop(node.value):
            targets = [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                names.add(target.id)
            elif isinstance(target, ast.Attribute):
                names.add(target.attr)
    return names


def _makes_loop(value: ast.expr) -> bool:
    if not isinstance(value, ast.Call):
        return False
    func = value.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    return name in LOOP_MAKERS


def _is_loop(value: ast.expr, loops: set[str]) -> bool:
    if _makes_loop(value):
        return True
    name = value.attr if isinstance(value, ast.Attribute) else getattr(value, "id", "")
    return name in loops or name == "loop" or name.endswith("_loop")


def _named(value: ast.expr) -> str:
    return ast.unparse(value)


def allowances(source: str) -> dict[int, tuple[int, str]]:
    """Each `# real clock: <why>` in `source` by its line, with the line it allows and its why:
    its own line, or for a comment on a line of its own, the first line of code after it."""
    if "real clock" not in source:
        return {}
    lines = source.splitlines()
    found: dict[int, tuple[int, str]] = {}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT or not (match := ALLOWED.search(token.string)):
            continue
        line = covered = token.start[0]
        if token.line.lstrip().startswith("#"):
            covered += 1
            while covered <= len(lines) and lines[covered - 1].lstrip().startswith("#"):
                covered += 1
        found[line] = (covered, match["why"].strip())
    return found


def problems(root: Path = ROOT) -> list[str]:
    found: list[str] = []
    for path in sorted((root / ENGINE).rglob("*.py")):
        source = path.read_text()
        if not any(token in source for token in _CANDIDATE_TOKENS):
            continue
        relative = path.relative_to(root).as_posix()
        allowed = allowances(source)
        used: set[int] = set()
        for first, last, what in reads(source):
            mine = [line for line, (covered, _) in allowed.items() if first <= covered <= last]
            if not mine:
                found.append(f"{relative}:{first}: {what} reads a clock no test can move: {FIX}")
                continue
            used.update(mine)
        for line, (_, why) in sorted(allowed.items()):
            if line not in used:
                found.append(
                    f"{relative}:{line}: `# real clock:` allows no read of a real clock, on its "
                    "line or the line after it: remove it"
                )
            elif not why:
                found.append(
                    f"{relative}:{line}: `# real clock:` says no why: say what the read measures, "
                    "a timeout, a duration, a log's timestamp or a cache's freshness"
                )
    return found


def main() -> int:
    found = problems()
    for problem in found:
        print(problem)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
