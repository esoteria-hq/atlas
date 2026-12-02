"""Tests give the trace commands a window from their own clock: a relative `--since` ("30d")
counts back from the real time, which the fixed test clock (2026-10-09) falls out of as real days
pass. Two tests started failing on every machine on 2026-11-08 at 15:00 UTC that way."""

import re

from release import ROOT

RELATIVE = re.compile(r"""["']--since["'],\s*["']\d+[smhdw]["']""")


def test_no_test_passes_the_trace_commands_a_window_counted_from_the_real_time() -> None:
    found = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in sorted((ROOT / "tests").rglob("*.py"))
        for number, line in enumerate(path.read_text().splitlines(), start=1)
        if RELATIVE.search(line)
    ]

    assert found == [], (
        "pass `clock.since()` (tests/fakes/clock.py), a UTC time a day before the test's clock, "
        f"in place of a relative --since at {', '.join(found)}"
    )
