"""Ruff's TID251 holds the engine to the clock it is handed: a new real-clock read in an engine
file fails, naming the clock to take, and a line's exemption is flagged once its read is gone."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _lint(source: str, as_file: str) -> list[dict[str, object]]:
    found = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--output-format=json", "--no-cache"]
        + ["--stdin-filename", as_file, "-"],
        input=source,
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    return json.loads(found.stdout)


def _codes(findings: list[dict[str, object]]) -> list[object]:
    return [finding["code"] for finding in findings]


def test_a_new_real_clock_read_in_an_engine_file_fails_naming_the_clock() -> None:
    findings = _lint(
        '"""A probe."""\n\nimport time\n\n\ndef stamp() -> float:\n    return time.time()\n',
        "atlas/api/a_new_handler.py",
    )

    assert _codes(findings) == ["TID251"]
    assert "take `clock` (or `now=`) from the caller" in str(findings[0]["message"])


def test_a_new_sleep_in_an_engine_file_fails_naming_the_clocks_wait() -> None:
    findings = _lint(
        '"""A probe."""\n\nimport asyncio\n\n\nasync def wait() -> None:\n'
        "    await asyncio.sleep(1)\n",
        "atlas/harness/a_new_loop.py",
    )

    assert _codes(findings) == ["TID251"]
    assert "sleep_until" in str(findings[0]["message"])


def test_an_exemption_left_after_its_read_goes_is_flagged() -> None:
    findings = _lint(
        '"""A probe."""\n\n\ndef stamp(now: float) -> float:\n'
        "    return now  # noqa: TID251 - a developer command, stamped with real time\n",
        "atlas/api/a_new_handler.py",
    )

    assert _codes(findings) == ["RUF100"]


def test_the_clocks_themselves_and_code_outside_the_engine_read_real_time() -> None:
    source = '"""A probe."""\n\nimport time\n\n\ndef stamp() -> float:\n    return time.time()\n'

    assert _lint(source, "atlas/api/engine_clock.py") == []
    assert _lint(source, "scripts/a_new_script.py") == []
    assert _lint(source, "tests/test_a_new_thing.py") == []
