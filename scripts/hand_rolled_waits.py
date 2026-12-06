"""A test waits with `until` from `tests/waits.py`, never a deadline loop of its own. `until` fails
after `HANG_GUARD` naming what it waited for; the copies it replaced (56 local `until`s and over
500 loops by 2026-12-05) failed on a bare clock assert or returned what they had seen so far.
`check_changes` runs this on the lines a change adds, so the loops from before the rule go as
their lines change. An async test's own wait (`async def`, `loop.time()`) is left alone, since
`until` blocks the thread its event loop runs on.
"""

import ast
import re
from pathlib import Path

TESTS = "tests/"
# The one loop, and the files that quote the shapes this rule and the hang check refuse.
MAY_ROLL = (
    "tests/waits.py",
    "tests/test_waits_fail_only_on_a_hang.py",
    "tests/scripts/test_hand_rolled_waits.py",
)
HELPER = re.compile(r"^\s*def\s+(_?(?:wait_)?until)\b")
DEADLINE = re.compile(r"\bmonotonic\(\) \+ HANG_GUARD\b|\bHANG_GUARD \+ (?:time\.)?monotonic\(\)")
FIX = (
    "call until(lambda: ...) from tests/waits.py, which returns what the check found and fails "
    "after HANG_GUARD naming what it waited for; a helper that waits for one thing is named for "
    "that thing and calls until"
)


def problems(root: Path, added: dict[str, list[tuple[int, str]]]) -> list[str]:
    found: list[str] = []
    for path, lines in added.items():
        if not path.startswith(TESTS) or not path.endswith(".py") or path in MAY_ROLL:
            continue
        asynchronous = _async_lines(root / path)
        for number, text in lines:
            if helper := HELPER.match(text):
                found.append(f"{path}:{number}: a local `{helper.group(1)}`: {FIX}")
            elif DEADLINE.search(text) and number not in asynchronous:
                found.append(f"{path}:{number}: a deadline loop of the test's own: {FIX}")
    return found


def _async_lines(path: Path) -> frozenset[int]:
    """The lines of `path` inside an `async def`; none when it can't be read as Python."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return frozenset()
    return frozenset(
        line
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef)
        for line in range(node.lineno, (node.end_lineno or node.lineno) + 1)
    )
