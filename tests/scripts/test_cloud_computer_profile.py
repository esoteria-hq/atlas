"""The cloud timing report counts failures and excludes private payloads and overlapping totals."""

import json
import subprocess
import sys
from pathlib import Path


def test_profile_reports_phase_distribution_without_private_payloads(tmp_path: Path) -> None:
    log = tmp_path / "engine.log"
    log.write_text(
        "\n".join(
            [
                "INFO private-key-sentinel https://private-page.invalid",
                'INFO cloud_computer_phase {"phase":"dispatch","elapsed_seconds":1,'
                '"outcome":"returned","body":"private-body-sentinel"}',
                'INFO cloud_computer_phase {"phase":"dispatch","elapsed_seconds":3,'
                '"outcome":"raised"}',
                'INFO cloud_computer_phase {"phase":"browser_tool","elapsed_seconds":4,'
                '"outcome":"returned"}',
                'INFO cloud_computer_phase {"phase":"dispatch","elapsed_seconds":-1,'
                '"outcome":"returned"}',
                "INFO cloud_computer_phase broken-json",
            ]
        )
    )
    script = Path(__file__).parents[2] / "scripts" / "cloud_computer_profile.py"
    result = subprocess.run(
        [sys.executable, str(script), "--log", str(log)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["phases"]["dispatch"] == {
        "count": 2,
        "returned": 1,
        "raised": 1,
        "median_seconds": 2,
        "p95_seconds": 3,
        "max_seconds": 3,
    }
    assert report["ignored_phase_rows"] == 2
    assert "private" not in result.stdout
    assert "overall_seconds" not in report


def test_profile_reads_the_engine_json_log_format(tmp_path: Path) -> None:
    import io
    import logging

    from atlas import log_lines

    root = logging.getLogger()
    previous_level = root.level
    written = io.StringIO()
    handler = log_lines.configure(written, profile="private-profile-sentinel")
    try:
        logging.getLogger("atlas.integrations.cloud_computer_timings").info(
            'cloud_computer_phase {"phase":"readiness","elapsed_seconds":2.5,"outcome":"returned"}'
        )
    finally:
        root.removeHandler(handler)
        root.setLevel(previous_level)
    log = tmp_path / "engine.jsonl"
    log.write_text(written.getvalue())
    script = Path(__file__).parents[2] / "scripts" / "cloud_computer_profile.py"
    result = subprocess.run(
        [sys.executable, str(script), "--log", str(log)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["phases"]["readiness"]["median_seconds"] == 2.5
    assert report["ignored_phase_rows"] == 0
    assert "private" not in result.stdout
